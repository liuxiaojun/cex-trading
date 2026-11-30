import pandas as pd

def compute_atr(df: pd.DataFrame, period=20) -> pd.Series:
    high, low, close = df['high'], df['low'], df['close']
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(period).mean()

def donchian(df: pd.DataFrame, entry=20, exit_=10):
    eh = df['high'].rolling(entry).max().shift(1)
    el = df['low'].rolling(entry).min().shift(1)
    xh = df['high'].rolling(exit_).max().shift(1)
    xl = df['low'].rolling(exit_).min().shift(1)
    return eh, el, xh, xl

def ma_cross_signals(df: pd.DataFrame, fast=10, slow=30):
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    diff = ma_fast - ma_slow
    cross = pd.Series(0, index=df.index)
    cross[(diff > 0) & (diff.shift(1) <= 0)] = 1
    cross[(diff < 0) & (diff.shift(1) >= 0)] = -1
    return ma_fast, ma_slow, cross
