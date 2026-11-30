def run_compare(symbol='BTC/USDT', limit=5000, out='output/compare.html'):
    import pandas as pd
    from sqlalchemy import text
    from db import engine
    from backtest_compare import compare

    sql = text("""SELECT ts,open,high,low,close,volume FROM ohlcv_1m
                  WHERE symbol=:s ORDER BY ts ASC LIMIT :n""")
    with engine.connect() as conn:
        df = pd.read_sql(sql, conn, params={'s': symbol, 'n': limit})
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)
    compare(df, out)

# 用法: python main.py compare BTC/USDT
if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'compare':
        sym = sys.argv[2] if len(sys.argv) > 2 else 'BTC/USDT'
        run_compare(sym)
    elif len(sys.argv) > 1 and sys.argv[1] == 'backtest':
        ...
    else:
        main()
