import config
from strategies.base import load_recent, save_signal


def ma_signal(symbol):
    """
    双均线信号：
    - 快线 MA(MA_FAST) 上穿慢线 MA(MA_SLOW) → BUY（金叉）
    - 快线下穿慢线 → CLOSE_LONG（死叉平多）
    用最后两根 diff 判断穿越，最后根为已收盘 K 线。
    """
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
        sig = 'BUY'          # 金叉
    elif prev >= 0 and cur < 0:
        sig = 'CLOSE_LONG'   # 死叉平多（现货不做空）

    if sig:
        save_signal('ma_cross', symbol, last['ts'], sig, price, 0.0)
        print(f'[{last["ts"]}] MA {symbol} 信号 {sig} @ {price:.2f} '
              f'(fast={fast.iloc[-1]:.2f}, slow={slow.iloc[-1]:.2f})')
    return sig


def job_ma_scan():
    """遍历所有配置币种，计算双均线信号并写库"""
    for s in config.SYMBOLS:
        try:
            ma_signal(s)
        except Exception as e:
            print(f'MA {s} 信号失败: {e}')
