import config
from indicators import compute_atr
from strategies.base import load_recent, save_signal


def turtle_signal(symbol):
    """
    海龟交易法信号：
    - 突破前 ENTRY_PERIOD 根最高价 → BUY
    - 跌破前 ENTRY_PERIOD 根最低价 → SELL（现货跳过）
    - 跌破前 EXIT_PERIOD 根最低价 → CLOSE_LONG
    - 突破前 EXIT_PERIOD 根最高价 → CLOSE_SHORT
    通道计算均排除当前未收盘 K 线，避免未来函数。
    """
    need = max(config.ENTRY_PERIOD, config.EXIT_PERIOD, config.ATR_PERIOD) + 2
    df = load_recent(symbol, n=need + 50)
    if len(df) < need:
        return None

    df['atr'] = compute_atr(df, config.ATR_PERIOD)
    last = df.iloc[-1]
    price = last['close']

    # 前 N 根（不含当前根）的高低点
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
        save_signal('turtle', symbol, last['ts'], sig, price, last['atr'])
        print(f'[{last["ts"]}] Turtle {symbol} 信号 {sig} @ {price:.2f}, '
              f'ATR={last["atr"]:.2f}')
    return sig


def job_turtle_scan():
    """遍历所有配置币种，计算海龟信号并写库"""
    for s in config.SYMBOLS:
        try:
            turtle_signal(s)
        except Exception as e:
            print(f'Turtle {s} 信号失败: {e}')
