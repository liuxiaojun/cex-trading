from sqlalchemy import text
import config
from db import engine

def _positions(exchange):
    with engine.connect() as conn:
        return [dict(r._mapping) for r in
                conn.execute(text("SELECT symbol, strategy, size FROM positions")).fetchall()]

def get_total_equity(exchange):
    bal = exchange.fetch_balance()
    usdt_free = float(bal['free'].get('USDT', 0))
    usdt_used = float(bal['used'].get('USDT', 0))
    pos_value = 0.0
    for p in _positions(exchange):
        try:
            last = float(exchange.fetch_ticker(p['symbol'])['last'])
            pos_value += float(p['size']) * last
        except Exception:
            pass
    return usdt_free + usdt_used + pos_value

def get_strategy_exposure(exchange, strategy):
    total = 0.0
    for p in _positions(exchange):
        if p['strategy'] != strategy:
            continue
        try:
            last = float(exchange.fetch_ticker(p['symbol'])['last'])
            total += float(p['size']) * last
        except Exception:
            pass
    return total

def get_global_exposure(exchange):
    total = 0.0
    for p in _positions(exchange):
        try:
            last = float(exchange.fetch_ticker(p['symbol'])['last'])
            total += float(p['size']) * last
        except Exception:
            pass
    return total

def available_for_strategy(exchange, strategy, price, amount):
    equity = get_total_equity(exchange)
    weight = config.STRATEGY_WEIGHTS.get(strategy, 0)
    strat_quota = equity * weight
    strat_used = get_strategy_exposure(exchange, strategy)
    strat_remain = max(strat_quota - strat_used, 0)

    global_cap = equity * config.MAX_TOTAL_EXPOSURE_PCT
    global_used = get_global_exposure(exchange)
    global_remain = max(global_cap - global_used, 0)

    bal = exchange.fetch_balance()
    usdt_free = float(bal['free'].get('USDT', 0))
    cash_remain = max(usdt_free - equity * config.CASH_BUFFER_PCT, 0)

    need = amount * price
    return min(strat_remain, global_remain, cash_remain, need)

def clamp_amount(exchange, symbol, strategy, price, amount):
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
