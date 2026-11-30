from allocator import clamp_amount

# 开仓分支里：
if strategy == 'turtle':
    amt = calc_amount_turtle(symbol, price, atr, equity)
    stop = price - config.ATR_STOP * atr if atr > 0 else price * 0.97
elif strategy == 'ma_cross':
    amt = calc_amount_ma(symbol, price, equity)
    stop = price * (1 - config.MA_STOP_PCT)

amt = clamp_amount(exchange, symbol, strategy, price, amt)   # ← 新增
if amt <= 0:
    mark_executed(sid, 'SKIP_ALLOC'); continue
