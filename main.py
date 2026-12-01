import sys
import time
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import config
from db import init_db
from data_fetcher import job_fetch_all, exchange
from strategies import STRATEGY_SCANNERS
from futures_tracker import job_sync_futures, job_sync_single_orders
from gain_alert import scan_gainers
from treasury import job_sweep
from lark_notify import send_lark

def _load_markets_with_retry(attempts=3):
    """加载市场列表；弱网下 exchangeInfo 容易超时，重试几次再放弃。"""
    last = None
    for i in range(attempts):
        try:
            return exchange.load_markets()
        except Exception as e:
            last = e
            print(f'[启动] 拉取市场列表失败（{i + 1}/{attempts}）: '
                  f'{type(e).__name__}: {str(e)[:120]}')
            if i < attempts - 1:
                time.sleep(2 * (i + 1))
    raise last


def preflight():
    """启动前校验：DB 建表、币种有效性、飞书启动通知。

    市场列表拉不到时只告警、不退出：调度器照常启动，各任务自己会重试，
    网络恢复后无需人工重启。
    """
    init_db()
    markets = None
    try:
        markets = _load_markets_with_retry()
    except Exception as e:
        print(f'[警告] 无法连接币安行情接口，跳过币种校验继续启动: '
              f'{type(e).__name__}: {str(e)[:120]}')
        print('       常见原因：本机 DNS 被污染（解析到非币安 IP）或网络不通')
        print('       排查：nslookup api.binance.com 8.8.8.8 / 检查网络后重启')

    if markets:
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


def build_scheduler():
    """按 config 装配定时任务，不启动。抽出来便于离线检查任务表。"""
    scheduler = BlockingScheduler(timezone='UTC')

    # 1. 每分钟拉 K 线
    scheduler.add_job(job_fetch_all, CronTrigger(second=0),
                      id='fetch_ohlcv', max_instances=1, coalesce=True)

    # # 2. 策略扫描，按开关注册，错开秒数
    # second = 5
    # for name in config.ENABLED_STRATEGIES:
    #     fn = STRATEGY_SCANNERS.get(name)
    #     if fn:
    #         scheduler.add_job(fn, CronTrigger(second=second),
    #                           id=f'scan_{name}', max_instances=1, coalesce=True)
    #         second += 2
    #
    # # 3. 合约带单跟踪
    # if config.FUTURES_ENABLED:
    #     scheduler.add_job(job_sync_futures, IntervalTrigger(seconds=30),
    #                       id='futures_full', max_instances=1, coalesce=True)
    #     scheduler.add_job(job_sync_single_orders, IntervalTrigger(seconds=15),
    #                       id='futures_open_orders', max_instances=1, coalesce=True)
    #
    # # 4. 带单账户资金归集
    # if config.TRANSFER_ENABLED:
    #     scheduler.add_job(job_sweep, IntervalTrigger(seconds=config.TRANSFER_INTERVAL),
    #                       id='treasury_sweep', max_instances=1, coalesce=True)

    # 5. U 本位合约涨幅异动推送，每分钟一次
    if config.GAIN_ALERT_ENABLED:
        scheduler.add_job(scan_gainers,
                          IntervalTrigger(seconds=config.GAIN_ALERT_INTERVAL),
                          id='gain_alert', max_instances=1, coalesce=True)
    return scheduler


def main():
    preflight()
    scheduler = build_scheduler()
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print('停止调度器')
        send_lark('🛑 量化交易系统停止', '调度器已退出', 'grey')


# ---------- 回测入口 ----------
def run_backtest(symbol='BTC/USDT:USDT', limit=5000, strategy='turtle',
                 out='output/backtest.html'):
    import pandas as pd
    from sqlalchemy import text
    from db import engine
    from backtest import (BacktestingEngine, TurtleStrategy, MaCrossStrategy,
                          GridStrategy, render_backtest_chart)

    sql = text("""SELECT ts,open,high,low,close,volume FROM ohlcv_1m
                  WHERE symbol=:s ORDER BY ts ASC LIMIT :n""")
    with engine.connect() as conn:
        df = pd.read_sql(sql, conn, params={'s': symbol, 'n': limit})
    if df.empty:
        print(f'[回测] {symbol} 没有 K 线数据，先补历史：'
              f'python scripts/bootstrap_history.py --symbols {symbol}')
        return
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)

    eng = BacktestingEngine(cash=10000, commission=0.001)
    eng.add_data(df)
    if strategy == 'turtle':
        eng.add_strategy(TurtleStrategy,
                         entry_period=config.ENTRY_PERIOD,
                         exit_period=config.EXIT_PERIOD,
                         atr_stop=config.ATR_STOP)
    elif strategy == 'grid':
        eng.add_strategy(GridStrategy,
                         anchor_period=config.GRID_ANCHOR_PERIOD,
                         step_pct=config.GRID_STEP_PCT,
                         max_levels=config.GRID_MAX_LEVELS,
                         position_pct=config.GRID_POSITION_PCT)
    else:
        eng.add_strategy(MaCrossStrategy,
                         fast=config.MA_FAST, slow=config.MA_SLOW,
                         position_pct=config.MA_POSITION_PCT,
                         stop_pct=config.MA_STOP_PCT)
    strat, kdf = eng.run()
    render_backtest_chart(kdf, strat.trade_points, out, f'{symbol} {strategy}')


def run_compare(symbol='BTC/USDT:USDT', limit=5000, out='output/compare.html'):
    import pandas as pd
    from sqlalchemy import text
    from db import engine
    from backtest import compare

    sql = text("""SELECT ts,open,high,low,close,volume FROM ohlcv_1m
                  WHERE symbol=:s ORDER BY ts ASC LIMIT :n""")
    with engine.connect() as conn:
        df = pd.read_sql(sql, conn, params={'s': symbol, 'n': limit})
    if df.empty:
        print(f'[回测] {symbol} 没有 K 线数据，先补历史：'
              f'python scripts/bootstrap_history.py --symbols {symbol}')
        return
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)
    compare(df, out)


# ---------- CLI ----------
if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'backtest':
        sym = sys.argv[2] if len(sys.argv) > 2 else 'BTC/USDT:USDT'
        st = sys.argv[3] if len(sys.argv) > 3 else 'turtle'
        run_backtest(sym, strategy=st)
    elif len(sys.argv) > 1 and sys.argv[1] == 'compare':
        sym = sys.argv[2] if len(sys.argv) > 2 else 'BTC/USDT:USDT'
        run_compare(sym)
    elif len(sys.argv) > 1 and sys.argv[1] == 'report':
        from report import run_web
        run_web()
    else:
        main()
