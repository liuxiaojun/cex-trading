import pandas as pd
from sqlalchemy import text
from db import engine


def load_recent(symbol, n=200):
    """
    从 MySQL 读取最近 n 根 1m K 线，按时间正序返回。
    用于策略信号计算，不包含当前未收盘 K 线由调用方自行裁剪。
    """
    sql = text("""
        SELECT ts, open, high, low, close, volume
        FROM ohlcv_1m
        WHERE symbol = :s
        ORDER BY ts DESC
        LIMIT :n
    """)
    with engine.connect() as conn:
        df = pd.read_sql(sql, conn, params={'s': symbol, 'n': n})
    return df.sort_values('ts').reset_index(drop=True)


def save_signal(strategy, symbol, ts, signal, price, atr=0.0):
    """
    写入 trade_signals 表。
    唯一键 (strategy, symbol, ts, signal) 保证幂等，重复写入只更新 price/atr。
    """
    sql = text("""
        INSERT INTO trade_signals (strategy, symbol, ts, `signal`, price, atr)
        VALUES (:strategy, :symbol, :ts, :signal, :price, :atr)
        ON DUPLICATE KEY UPDATE price = VALUES(price), atr = VALUES(atr)
    """)
    with engine.begin() as conn:
        conn.execute(sql, {
            'strategy': strategy,
            'symbol': symbol,
            'ts': ts,
            'signal': signal,
            'price': float(price),
            'atr': float(atr),
        })
