import os, ccxt
from sqlalchemy import text
from datetime import datetime
import config
from db import engine
from allocator import clamp_amount, get_total_equity
from lark_notify import notify_open, notify_close, notify_stop, notify_error

# 现货交易所实例（测试网可切换）
# 注意：这里不在导入期调用 load_markets()，否则 python main.py backtest
# 这类纯本地命令也会被网络阻塞，markets 改为按需加载。
exchange = ccxt.binance({
    'apiKey': os.getenv('BINANCE_TEST_KEY'),
    'secret': os.getenv('BINANCE_TEST_SECRET'),
    'enableRateLimit': True,
    'options': {'defaultType': 'spot'},
})
if config.SANDBOX:
    exchange.set_sandbox_mode(True)

_markets_loaded = False


def ensure_markets():
    """首次用到 precision / limits 时再加载交易规则"""
    global _markets_loaded
    if not _markets_loaded:
        exchange.load_markets()
        _markets_loaded = True
    return exchange


def fill_price(order, fallback):
    """以交易所返回的成交均价为准，取不到才退回信号价"""
    return float(order.get('average') or order.get('price') or fallback)


# ---------- 持仓 / 信号读写 ----------
def get_position(symbol, strategy):
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM positions WHERE symbol=:s AND strategy=:st"),
            {'s': symbol, 'st': strategy}
        ).fetchone()
    return dict(row._mapping) if row else None


def save_position(symbol, strategy, side, size, entry, stop):
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO positions
            (symbol, strategy, side, size, entry_price, stop_price, opened_at)
            VALUES (:s, :st, :side, :size, :entry, :stop, :ts)
            ON DUPLICATE KEY UPDATE side=VALUES(side), size=VALUES(size),
                entry_price=VALUES(entry_price), stop_price=VALUES(stop_price),
                opened_at=VALUES(opened_at)"""),
            {'s': symbol, 'st': strategy, 'side': side, 'size': size,
             'entry': entry, 'stop': stop, 'ts': datetime.utcnow()})


def close_position(symbol, strategy):
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM positions WHERE symbol=:s AND strategy=:st"),
                     {'s': symbol, 'st': strategy})


def record_trade_history(strategy, symbol, side, size, entry, exit_price,
                         pnl, pnl_pct, reason, open_id, close_id, opened_at):
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO trade_history
            (strategy, symbol, side, size, entry_price, exit_price, pnl, pnl_pct,
             reason, order_open_id, order_close_id, opened_at, closed_at)
            VALUES (:strategy, :symbol, :side, :size, :entry, :exit, :pnl, :pnl_pct,
             :reason, :open_id, :close_id, :opened_at, :closed_at)"""),
            {'strategy': strategy, 'symbol': symbol, 'side': side, 'size': size,
             'entry': entry, 'exit': exit_price, 'pnl': pnl, 'pnl_pct': pnl_pct,
             'reason': reason, 'open_id': open_id, 'close_id': close_id,
             'opened_at': opened_at, 'closed_at': datetime.utcnow()})


def mark_executed(sid, oid, status=1):
    with engine.begin() as conn:
        conn.execute(text("""UPDATE trade_signals SET executed=:st, executed_at=:ts,
            order_id=:oid WHERE id=:id"""),
            {'st': status, 'ts': datetime.utcnow(), 'oid': oid, 'id': sid})


# ---------- 仓位计算 ----------
def calc_amount_turtle(symbol, price, atr, equity):
    market = ensure_markets().market(symbol)
    if atr <= 0:
        return 0
    raw = (equity * config.RISK_PCT) / (config.ATR_STOP * atr)
    max_amt = (equity * config.MAX_POSITION_PCT) / price
    amt = min(raw, max_amt)
    amt = float(exchange.amount_to_precision(symbol, amt))
    if amt < market['limits']['amount']['min']:
        return 0
    if amt * price < market['limits']['cost']['min']:
        return 0
    return amt


def calc_amount_ma(symbol, price, equity):
    market = ensure_markets().market(symbol)
    amt = (equity * config.MA_POSITION_PCT) / price
    amt = float(exchange.amount_to_precision(symbol, amt))
    if amt < market['limits']['amount']['min']:
        return 0
    if amt * price < market['limits']['cost']['min']:
        return 0
    return amt


# ---------- 信号执行 ----------
def _execute_pending_signals():
    with engine.connect() as conn:
        rows = conn.execute(text("""SELECT id, strategy, symbol, ts, `signal`, price, atr
            FROM trade_signals WHERE executed=0 ORDER BY ts ASC LIMIT 40""")).fetchall()
    if not rows:
        return

    equity = get_total_equity(ensure_markets())
    for r in rows:
        r = dict(r._mapping)
        sid, strategy, symbol = r['id'], r['strategy'], r['symbol']
        sig, price, atr = r['signal'], float(r['price']), float(r['atr'] or 0)
        pos = get_position(symbol, strategy)

        try:
            # ===== 开仓 =====
            if sig == 'BUY' and not pos:
                if strategy == 'turtle':
                    amt = calc_amount_turtle(symbol, price, atr, equity)
                elif strategy == 'ma_cross':
                    amt = calc_amount_ma(symbol, price, equity)
                else:
                    mark_executed(sid, 'UNKNOWN_STRATEGY')
                    continue

                amt = clamp_amount(exchange, symbol, strategy, price, amt)
                if amt <= 0:
                    mark_executed(sid, 'SKIP_ALLOC')
                    continue

                order = exchange.create_market_buy_order(symbol, amt)
                fill = fill_price(order, price)
                # 止损价以真实成交价重算，避免用扫描价导致止损位偏移
                if strategy == 'turtle':
                    stop = fill - config.ATR_STOP * atr if atr > 0 else fill * 0.97
                else:
                    stop = fill * (1 - config.MA_STOP_PCT)
                save_position(symbol, strategy, 'LONG', amt, fill, stop)
                mark_executed(sid, order['id'])
                print(f'✅ [{strategy}] 开多 {symbol} {amt} @ {fill}')
                notify_open(strategy, symbol, 'LONG', amt, fill, stop, atr, order['id'])

            # ===== 平多 =====
            elif sig == 'CLOSE_LONG' and pos and pos['side'] == 'LONG':
                amt = float(exchange.amount_to_precision(symbol, pos['size']))
                order = exchange.create_market_sell_order(symbol, amt)
                exit_price = fill_price(order, price)
                entry = float(pos['entry_price'])
                pnl = (exit_price - entry) * amt
                pnl_pct = (exit_price / entry - 1) * 100
                reason = '唐奇安出场' if strategy == 'turtle' else '死叉平多'
                record_trade_history(strategy, symbol, 'LONG', amt, entry, exit_price,
                                     pnl, pnl_pct, reason, None, order['id'],
                                     pos.get('opened_at'))
                close_position(symbol, strategy)
                mark_executed(sid, order['id'])
                print(f'✅ [{strategy}] 平多 {symbol} {amt} @ {exit_price}, PnL {pnl:+.4f}')
                notify_close(strategy, symbol, 'LONG', amt, exit_price, pnl, pnl_pct,
                             reason, order['id'])

            elif sig in ('SELL', 'CLOSE_SHORT'):
                mark_executed(sid, 'SKIP_SPOT_SHORT')
            else:
                mark_executed(sid, 'NO_ACTION')

        except Exception as e:
            print(f'❌ [{strategy}] {symbol} {sig} 下单失败: {e}')
            notify_error(f'{strategy}:{symbol}', str(e))


def execute_pending_signals():
    """调度入口：异常不外抛，避免 APScheduler 打印整段堆栈后跳过本轮"""
    try:
        _execute_pending_signals()
    except Exception as e:
        print(f'[执行] 信号处理失败: {type(e).__name__}: {e}')
        notify_error('execute_pending_signals', str(e))


# ---------- 止损巡检 ----------
def _check_stops():
    ensure_markets()
    with engine.connect() as conn:
        positions = [dict(x._mapping) for x in
                     conn.execute(text("SELECT * FROM positions")).fetchall()]
    for p in positions:
        symbol, strategy = p['symbol'], p['strategy']
        try:
            last = float(exchange.fetch_ticker(symbol)['last'])
            stop = float(p['stop_price'])
            if p['side'] == 'LONG' and last <= stop:
                amt = float(exchange.amount_to_precision(symbol, p['size']))
                order = exchange.create_market_sell_order(symbol, amt)
                exit_price = fill_price(order, last)
                entry = float(p['entry_price'])
                pnl = (exit_price - entry) * amt
                pnl_pct = (exit_price / entry - 1) * 100
                record_trade_history(strategy, symbol, 'LONG', amt, entry, exit_price,
                                     pnl, pnl_pct, '止损', None, order['id'],
                                     p.get('opened_at'))
                close_position(symbol, strategy)
                print(f'🛑 [{strategy}] 止损平多 {symbol} @ {exit_price}')
                notify_stop(strategy, symbol, 'LONG', amt, exit_price, stop, order['id'])
                notify_close(strategy, symbol, 'LONG', amt, exit_price, pnl, pnl_pct,
                             '止损', order['id'])
        except Exception as e:
            print(f'[{strategy}] {symbol} 止损检查失败: {e}')


def check_stops():
    """调度入口：网络/接口异常只记录，不影响下一轮"""
    try:
        _check_stops()
    except Exception as e:
        print(f'[止损] 巡检失败: {type(e).__name__}: {e}')
