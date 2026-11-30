import ccxt, os
from sqlalchemy import text
import config
from db import engine

def get_total_equity(exchange):
    """总权益 = USDT 可用 + 所有持仓按最新价折算市值"""
    bal = exchange.fetch_balance()
    usdt_free = float(bal['free'].get('USDT', 0))
    usdt_used = float(bal['used'].get('USDT', 0))

    with engine.connect() as conn:
        positions = [dict(r._mapping) for r in
                     conn.execute(text("SELECT symbol, strategy, size FROM positions")).fetchall()]

    pos_value = 0.0
    for p in positions:
        try:
            last = float(exchange.fetch_ticker(p['symbol'])['last'])
            pos_value += float(p['size']) * last
        except Exception:
            pass
    return usdt_free + usdt_used + pos_value


def get_strategy_exposure(exchange, strategy):
    """某策略当前已占用市值"""
    with engine.connect() as conn:
        positions = [dict(r._mapping) for r in conn.execute(
            text("SELECT symbol, size FROM positions WHERE strategy=:st"),
            {'st': strategy}).fetchall()]
    total = 0.0
    for p in positions:
        try:
            last = float(exchange.fetch_ticker(p['symbol'])['last'])
            total += float(p['size']) * last
        except Exception:
            pass
    return total


def get_global_exposure(exchange):
    with engine.connect() as conn:
        positions = [dict(r._mapping) for r in
                     conn.execute(text("SELECT symbol, size FROM positions")).fetchall()]
    total = 0.0
    for p in positions:
        try:
            last = float(exchange.fetch_ticker(p['symbol'])['last'])
            total += float(p['size']) * last
        except Exception:
            pass
    return total


def available_for_strategy(exchange, strategy, price, amount):
    """
    返回该策略当前可开仓的 USDT 额度（已考虑权重、已占用、全局上限）
    amount 为拟开仓数量，price 为价格，用于计算本次拟占用
    """
    equity = get_total_equity(exchange)
    weight = config.STRATEGY_WEIGHTS.get(strategy, 0)
    strat_quota = equity * weight
    strat_used = get_strategy_exposure(exchange, strategy)
    strat_remain = max(strat_quota - strat_used, 0)

    # 全局上限
    global_cap = equity * config.MAX_TOTAL_EXPOSURE_PCT
    global_used = get_global_exposure(exchange)
    global_remain = max(global_cap - global_used, 0)

    # 现金缓冲：可用 USDT 不能被全部用光
    bal = exchange.fetch_balance()
    usdt_free = float(bal['free'].get('USDT', 0))
    cash_remain = max(usdt_free - equity * config.CASH_BUFFER_PCT, 0)

    need = amount * price
    return min(strat_remain, global_remain, cash_remain, need)


def clamp_amount(exchange, symbol, strategy, price, amount):
    """按分配器额度裁剪 amount，返回最终可下单数量（0 表示不够）"""
    if amount <= 0:
        return 0
    allowed_usdt = available_for_strategy(exchange, strategy, price, amount)
    if allowed_usdt <= 0:
        return 0
    max_amt = allowed_usdt / price
    final = min(amount, max_amt)
    final = float(exchange.amount_to_precision(symbol, final))
    market = exchange.market(symbol)
    if final < market['limits']['amount']['min']:
        return 0
    if final * price < market['limits']['cost']['min']:
        return 0
    return final
