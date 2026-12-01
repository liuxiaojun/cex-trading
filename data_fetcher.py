import ccxt, pandas as pd
from sqlalchemy import text
import config
from db import engine

# defaultType='future' → K 线走 fapi（U 本位永续）
exchange = ccxt.binance({
    'enableRateLimit': True,
    'timeout': 30000,        # 弱网下 exchangeInfo 这类大响应 10s 不够
    'options': {'defaultType': 'future'},
})
if config.SANDBOX:
    exchange.set_sandbox_mode(True)

UPSERT_SQL = text("""
INSERT INTO ohlcv_1m (symbol, ts, open, high, low, close, volume)
VALUES (:symbol, :ts, :open, :high, :low, :close, :volume)
ON DUPLICATE KEY UPDATE open=VALUES(open), high=VALUES(high),
    low=VALUES(low), close=VALUES(close), volume=VALUES(volume)
""")

def fetch_ohlcv(symbol, timeframe=config.TIMEFRAME, limit=config.LIMIT, since=None):
    ohlcv = exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=limit)
    df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df['ts'] = pd.to_datetime(df['timestamp'], unit='ms')
    df['symbol'] = symbol
    return df[['symbol', 'ts', 'open', 'high', 'low', 'close', 'volume']]

def save_df(df):
    if df.empty:
        return 0
    with engine.begin() as conn:
        conn.execute(UPSERT_SQL, df.to_dict('records'))
    return len(df)

def job_fetch_all():
    now = pd.Timestamp.now(tz='UTC').tz_localize(None)
    stamp = now.strftime('%H:%M:%S')
    for symbol in config.SYMBOLS:
        try:
            df = fetch_ohlcv(symbol)
            df = df[df['ts'] < now.floor('min')]
            n = save_df(df)
            latest = df['close'].iloc[-1] if not df.empty else 'N/A'
            print(f'[{stamp} UTC] {symbol:10s} 写入 {n:3d} 行，最新 {latest}')
        except Exception as e:
            print(f'[{stamp} UTC] {symbol:10s} 失败: {e}')
