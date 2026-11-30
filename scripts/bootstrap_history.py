"""首次运行前补历史 K 线。

用法：
    python scripts/bootstrap_history.py                    # 补全部币种 2000 根 1m
    python scripts/bootstrap_history.py --limit 5000       # 补 5000 根
    python scripts/bootstrap_history.py --symbols BTC/USDT,ETH/USDT
    python scripts/bootstrap_history.py --days 7           # 按天数计算（7 天 ≈ 10080 根）

说明：
- 用币安主网公共行情接口抓历史，不需要 API Key，也不受 SANDBOX 影响
  （测试网历史深度不足，用它回测没有意义）。
- 已存在的 (symbol, ts) 会走 UPSERT 覆盖，重复执行安全。
"""
import argparse
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ccxt
import pandas as pd

import config
from data_fetcher import save_df

BAR_MS = 60_000  # 1m
PAGE = 1000      # 币安单次上限


def make_client():
    return ccxt.binance({
        'enableRateLimit': True,
        'timeout': 30000,
        'options': {'defaultType': 'spot'},
    })


def retry(fn, label, attempts=3, delay=2.0):
    """境内到币安的连接时通时断，失败重试几次再放弃"""
    last = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:
            last = e
            print(f'  [重试] {label} 第 {i + 1}/{attempts} 次失败: {type(e).__name__}')
            time.sleep(delay * (i + 1))
    raise last


def fetch_history(ex, symbol, total):
    """从当前时间往前抓 total 根已收盘 1m K 线"""
    now = int(time.time() * 1000)
    since = now - total * BAR_MS
    end = now - now % BAR_MS  # 丢弃未收盘的当前根
    frames = []
    got = 0

    while since < end:
        batch = ex.fetch_ohlcv(symbol, config.TIMEFRAME, since=since, limit=PAGE)
        if not batch:
            break
        batch = [b for b in batch if b[0] < end]
        if not batch:
            break
        frames.append(pd.DataFrame(
            batch, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume']))
        got += len(batch)
        last_ts = batch[-1][0]
        if last_ts + BAR_MS <= since:  # 没有前进，避免死循环
            break
        since = last_ts + BAR_MS
        print(f'  {symbol}: 已抓 {got}/{total}', end='\r')
        if got >= total:
            break

    if not frames:
        return pd.DataFrame()

    df = pd.concat(frames, ignore_index=True)
    df = df.drop_duplicates(subset='timestamp').tail(total)
    df['ts'] = pd.to_datetime(df['timestamp'], unit='ms')
    df['symbol'] = symbol
    return df[['symbol', 'ts', 'open', 'high', 'low', 'close', 'volume']]


def main():
    ap = argparse.ArgumentParser(description='补历史 1m K 线到 MySQL')
    ap.add_argument('--symbols', default=','.join(config.SYMBOLS),
                    help='逗号分隔，默认 config.SYMBOLS 全部')
    ap.add_argument('--limit', type=int, default=2000, help='每个币种补多少根，默认 2000')
    ap.add_argument('--days', type=int, default=0, help='按天数换算根数，优先于 --limit')
    args = ap.parse_args()

    total = args.days * 1440 if args.days else args.limit
    symbols = [s.strip() for s in args.symbols.split(',') if s.strip()]

    ex = make_client()
    print(f'[bootstrap] 目标 {len(symbols)} 个币种 × {total} 根 1m K 线')
    try:
        retry(ex.load_markets, 'load_markets')
    except Exception as e:
        print(f'[bootstrap] 无法连接币安: {type(e).__name__}: {str(e)[:120]}')
        print('  境内网络需要代理：export HTTPS_PROXY=http://127.0.0.1:7890')
        return 1

    ok, empty, failed = 0, [], []
    for symbol in symbols:
        if symbol not in ex.markets:
            print(f'[跳过] {symbol} 在币安现货不存在')
            failed.append(symbol)
            continue
        try:
            df = retry(lambda: fetch_history(ex, symbol, total), f'{symbol} 拉取')
            if df.empty:
                empty.append(symbol)
                continue
            n = save_df(df)
            first, last = df['ts'].iloc[0], df['ts'].iloc[-1]
            print(f'[OK] {symbol:10s} {n:5d} 根  {first} → {last}')
            ok += 1
        except Exception as e:
            print(f'[失败] {symbol}: {type(e).__name__}: {e}')
            failed.append(symbol)

    print(f'\n[bootstrap] 完成：成功 {ok}，无数据 {len(empty)}，失败 {len(failed)}')
    if empty:
        print(f'  无数据: {empty}')
    if failed:
        print(f'  失败: {failed}')
    print(f'[bootstrap] 结束时间 {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC')
    return 0 if not failed else 1


if __name__ == '__main__':
    raise SystemExit(main())
