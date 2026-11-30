import pandas as pd
from sqlalchemy import text
import config
from db import engine

SIGNAL_SQL = text("""
INSERT INTO trade_signals (strategy, symbol, ts, signal, price, atr)
VALUES (:strategy, :symbol, :ts, :signal, :price, :atr)
ON DUPLICATE KEY UPDATE price=VALUES(price), atr=VALUES(atr)
""")

def load_recent(symbol, n):
    sql = text("""SELECT ts, open, high, low, close, volume FROM ohlcv_1m
                  WHERE symbol=:s ORDER BY ts DESC LIMIT :n""")
    with engine.connect() as conn:
        df = pd.read_sql(sql, conn, params={'s': symbol, 'n': n})
    return df.sort_values('ts').reset_index(drop=True)

def save_signal(symbol, ts, signal, price, atr=0.0):
    with engine.begin() as conn:
        conn.execute(SIGNAL_SQL, {'strategy': 'ma_cross', 'symbol': symbol, 'ts': ts,
                                  'signal': signal, 'price': float(price), 'atr': float(atr)})

def ma_signal(symbol):
    need = config.MA_SLOW + 2
    df = load_recent(symbol, n=need + 20)
    if len(df) < need:
        return None

    fast = df['close'].rolling(config.MA_FAST).mean()
    slow = df['close'].rolling(config.MA_SLOW).mean()
    diff = fast - slow
    if len(diff) < 2:
        return None

    cur, prev = diff.iloc[-1], diff.iloc[-2]
    last = df.iloc[-1]
    price = last['close']

    sig = None
    if prev <= 0 and cur > 0:
        sig = 'BUY'
    elif prev >= 0 and cur < 0:
        sig = 'CLOSE_LONG'

    if sig:
        save_signal(symbol, last['ts'], sig, price, 0.0)
        print(f'[{last["ts"]}] MA {symbol} 信号 {sig} @ {price:.2f} '
              f'(fast={fast.iloc[-1]:.2f}, slow={slow.iloc[-1]:.2f})')
    return sig

def job_ma_scan():
    for s in config.SYMBOLS:
        try:
            ma_signal(s)
        except Exception as e:
            print(f'MA {s} 信号失败: {e}')
