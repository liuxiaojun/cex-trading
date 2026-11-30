import math
import config
from strategies.base import load_recent, save_signal


def grid_level(price, anchor):
    """价格落在第几层网格。

    anchor 是慢速均线（只随行情缓慢漂移），step = anchor × GRID_STEP_PCT，
    层号向下为负、向上为正。上穿 / 下穿一格各对应一次卖出 / 买入。
    """
    step = anchor * config.GRID_STEP_PCT
    if step <= 0:
        return 0
    return int(math.floor((price - anchor) / step))


def grid_signal(symbol):
    """网格信号：价格下穿一格 → GRID_BUY，上穿一格 → GRID_SELL。

    - 锚点用 GRID_ANCHOR_PERIOD 根均线，保证网格不随最新价格乱跳
    - 只在锚点下方 GRID_MAX_LEVELS 层内买入，避免单边下跌无限补仓
    - 信号层只记录穿格事件、不判断仓位：GRID_SELL 表示"该减一格"，
      是否有仓可减由执行层（当前已下线）决定
    """
    need = config.GRID_ANCHOR_PERIOD + 2
    df = load_recent(symbol, n=need + 20)
    if len(df) < need:
        return None

    anchor = float(df['close'].rolling(config.GRID_ANCHOR_PERIOD).mean().iloc[-1])
    if anchor <= 0:
        return None

    prev_price = float(df['close'].iloc[-2])
    price = float(df['close'].iloc[-1])
    prev_level = grid_level(prev_price, anchor)
    level = grid_level(price, anchor)

    sig = None
    if level < prev_level and level >= -config.GRID_MAX_LEVELS:
        sig = 'GRID_BUY'
    elif level > prev_level:
        sig = 'GRID_SELL'

    if sig:
        last = df.iloc[-1]
        save_signal('grid', symbol, last['ts'], sig, price, 0.0)
        print(f'[{last["ts"]}] Grid {symbol} 信号 {sig} @ {price:.4f} '
              f'(锚点={anchor:.4f}, 层 {prev_level}→{level})')
    return sig


def job_grid_scan():
    """遍历所有配置币种，计算网格信号并写库"""
    for s in config.SYMBOLS:
        try:
            grid_signal(s)
        except Exception as e:
            print(f'Grid {s} 信号失败: {e}')
