import pandas as pd
from sqlalchemy import text
import config
from db import engine
from indicators import compute_atr

SIGNAL_SQL = text("""
INSERT INTO trade_signals (strategy, symbol, ts, signal, price, atr)
VALUES (:strategy, :symbol, :ts, :signal, :price, :atr)
ON DUPLICATE KEY UPDATE price=VALUES(price), atr=VALUES(atr)
""")

def load_recent(symbol, n=200):
    sql = text("""SELECT ts, open, high, low, close, volume FROM ohlcv_1m
                  WHERE symbol=:s ORDER BY ts DESC LIMIT :n""")
    with engine.connect() as conn:
        df = pd.read_sql(sql, conn, params={'s': symbol, 'n': n})
    return df.sort_values('ts').reset_index(drop=True)

def save_signal(symbol, ts, signal, price, atr):
    with engine.begin() as conn:
        conn.execute(SIGNAL_SQL, {'strategy': 'turtle', 'symbol': symbol, 'ts': ts,
                                  'signal': signal, 'price': float(price), 'atr': float(atr)})

def turtle_signal(symbol):
    need = max(config.ENTRY_PERIOD, config.EXIT_PERIOD, config.ATR_PERIOD) + 2
    df = load_recent(symbol, n=need + 50)
    if len(df) < need:
        return None

    df['atr'] = compute_atr(df, config.ATR_PERIOD)
    last = df.iloc[-1]
    price = last['close']

    entry_high = df['high'].iloc[-config.ENTRY_PERIOD-1:-1].max()
    entry_low  = df['low'].iloc[-config.ENTRY_PERIOD-1:-1].min()
    exit_high  = df['high'].iloc[-config.EXIT_PERIOD-1:-1].max()
    exit_low   = df['low'].iloc[-config.EXIT_PERIOD-1:-1].min()

    sig = None
    if price > entry_high:
        sig = 'BUY'
    elif price < entry_low:
        sig = 'SELL'
    elif price < exit_low:
        sig = 'CLOSE_LONG'
    elif price > exit_high:
        sig = 'CLOSE_SHORT'

    if sig:
        save_signal(symbol, last['ts'], sig, price, last['atr'])
        print(f'[{last["ts"]}] Turtle {symbol} 信号 {sig} @ {price:.2f}, ATR={last["atr"]:.2f}')
    return sig

def job_turtle_scan():
    for s in config.SYMBOLS:
        try:
            turtle_signal(s)
        except Exception as e:
            print(f'Turtle {s} 信号失败: {e}')
