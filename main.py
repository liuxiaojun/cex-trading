import sys
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import config
from db import init_db
from data_fetcher import job_fetch_all
from strategies import STRATEGY_SCANNERS
from live_trader import execute_pending_signals, check_stops, exchange
from futures_tracker import job_sync_futures, job_sync_single_orders
from gain_alert import scan_gainers
from lark_notify import send_lark


def preflight():
    """启动前校验：DB 建表、币种有效性、飞书启动通知"""
    init_db()
    markets = exchange.load_markets()
    valid = [s for s in config.SYMBOLS if s in markets]
    missing = [s for s in config.SYMBOLS if s not in markets]
    if missing:
        print(f'[警告] 以下币种不存在，已跳过: {missing}')
    config.SYMBOLS = valid
    print(f'[启动] 监控 {len(config.SYMBOLS)} 个币种, sandbox={config.SANDBOX}')
    send_lark('🚀 量化交易系统启动',
              f'- 币种数：{len(config.SYMBOLS)}\n'
              f'- 模式：{"测试网" if config.SANDBOX else "⚠️实盘"}',
              'blue')


def main():
    preflight()
    scheduler = BlockingScheduler(timezone='Asia/Shanghai')

    # 1. 每分钟拉 K 线
    scheduler.add_job(job_fetch_all, CronTrigger(second=0))

    # 2. 策略扫描，按开关注册，错开秒数
    second = 5
    for name in config.ENABLED_STRATEGIES:
        fn = STRATEGY_SCANNERS.get(name)
        if fn:
            scheduler.add_job(fn, CronTrigger(second=second))
            second += 2

    # 3. 信号执行 + 止损
    scheduler.add_job(execute_pending_signals, CronTrigger(second=10))
    scheduler.add_job(check_stops, IntervalTrigger(seconds=10))

    # 4. 合约带单跟踪
    if config.FUTURES_ENABLED:
        scheduler.add_job(job_sync_futures, IntervalTrigger(seconds=30))
        scheduler.add_job(job_sync_single_orders, IntervalTrigger(seconds=15))

    # 5. U 本位合约涨幅异动推送，每分钟一次
    if config.GAIN_ALERT_ENABLED:
        scheduler.add_job(scan_gainers,
                          IntervalTrigger(seconds=config.GAIN_ALERT_INTERVAL))

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print('停止调度器')
        send_lark('🛑 量化交易系统停止', '调度器已退出', 'grey')


# ---------- 回测入口 ----------
def run_backtest(symbol='BTC/USDT', limit=5000, strategy='turtle',
                 out='output/backtest.html'):
    import pandas as pd
    from sqlalchemy import text
    from db import engine
    from backtest import (BacktestingEngine, TurtleStrategy, MaCrossStrategy,
                          render_backtest_chart)

    sql = text("""SELECT ts,open,high,low,close,volume FROM ohlcv_1m
                  WHERE symbol=:s ORDER BY ts ASC LIMIT :n""")
    with engine.connect() as conn:
        df = pd.read_sql(sql, conn, params={'s': symbol, 'n': limit})
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)

    eng = BacktestingEngine(cash=10000, commission=0.001)
    eng.add_data(df)
    if strategy == 'turtle':
        eng.add_strategy(TurtleStrategy,
                         entry_period=config.ENTRY_PERIOD,
                         exit_period=config.EXIT_PERIOD,
                         atr_stop=config.ATR_STOP)
    else:
        eng.add_strategy(MaCrossStrategy,
                         fast=config.MA_FAST, slow=config.MA_SLOW,
                         position_pct=config.MA_POSITION_PCT,
                         stop_pct=config.MA_STOP_PCT)
    strat, kdf = eng.run()
    render_backtest_chart(kdf, strat.trade_points, out, f'{symbol} {strategy}')


def run_compare(symbol='BTC/USDT', limit=5000, out='output/compare.html'):
    import pandas as pd
    from sqlalchemy import text
    from db import engine
    from backtest import compare

    sql = text("""SELECT ts,open,high,low,close,volume FROM ohlcv_1m
                  WHERE symbol=:s ORDER BY ts ASC LIMIT :n""")
    with engine.connect() as conn:
        df = pd.read_sql(sql, conn, params={'s': symbol, 'n': limit})
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)
    compare(df, out)


# ---------- CLI ----------
if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'backtest':
        sym = sys.argv[2] if len(sys.argv) > 2 else 'BTC/USDT'
        st = sys.argv[3] if len(sys.argv) > 3 else 'turtle'
        run_backtest(sym, strategy=st)
    elif len(sys.argv) > 1 and sys.argv[1] == 'compare':
        sym = sys.argv[2] if len(sys.argv) > 2 else 'BTC/USDT'
        run_compare(sym)
    elif len(sys.argv) > 1 and sys.argv[1] == 'report':
        from report import run_web
        run_web()
    else:
        main()
