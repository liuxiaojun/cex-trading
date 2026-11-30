"""合约带单账户同步任务。

职责：
- job_sync_single_orders  每 15 秒刷新 FUTURES_SYMBOLS 的未成交订单状态
- job_sync_futures        每 30 秒同步近 3 天订单 + 资金费用 / 已实现盈亏

设计约定：
- ccxt 实例惰性创建，导入本模块不产生任何网络请求，
  所以回测、报表在没有配置密钥的机器上也能正常 import。
- 未配置 BINANCE_COPYTRADING_KEY 时任务安静跳过，不打断调度器。
- 时间统一为 UTC naive datetime，与 ohlcv_1m.ts 口径一致。
"""
import os
import ccxt
from datetime import datetime, timedelta, timezone
from sqlalchemy import text

import config
from db import engine
from lark_notify import notify_futures_order, notify_funding

ORDER_SYNC_DAYS = 3       # 每次回看多少天的订单
INCOME_LOOKBACK_DAYS = 7  # 资金费用 / 已实现盈亏回看天数
ORDER_LIMIT = 100

UPSERT_ORDER_SQL = text("""
INSERT INTO futures_orders
    (order_id, client_order_id, symbol, side, type, status, price, amount,
     filled, remaining, cost, average, fee_cost, fee_currency, realized_pnl)
VALUES
    (:order_id, :client_order_id, :symbol, :side, :type, :status, :price, :amount,
     :filled, :remaining, :cost, :average, :fee_cost, :fee_currency, :realized_pnl)
ON DUPLICATE KEY UPDATE
    status=VALUES(status), filled=VALUES(filled), remaining=VALUES(remaining),
    cost=VALUES(cost), average=VALUES(average), fee_cost=VALUES(fee_cost),
    fee_currency=VALUES(fee_currency), realized_pnl=VALUES(realized_pnl)
""")

UPSERT_INCOME_SQL = text("""
INSERT INTO futures_funding_history
    (symbol, income_type, income, asset, trade_id, ts, info)
VALUES
    (:symbol, :income_type, :income, :asset, :trade_id, :ts, :info)
ON DUPLICATE KEY UPDATE income=VALUES(income), info=VALUES(info)
""")

_exchange = None
_disabled_logged = False

# .env.example / 网页生成时常见的占位符，避免把 'xxx' 当成真 Key
_PLACEHOLDERS = {'', 'xxx', 'xx', 'xxx...', 'your_key', 'your_secret',
                 'your_api_key', 'your_api_secret', 'changeme', 'change_me',
                 'none', 'null', 'todo'}


def _looks_unset(value):
    v = (value or '').strip().lower()
    return v in _PLACEHOLDERS or len(v) < 16


# ---------- 基础设施 ----------
def utcnow():
    """当前 UTC 时间（naive），与库内其他时间字段保持一致"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _num(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def get_exchange():
    """惰性创建合约交易所实例；无密钥时返回 None。

    带单账户 Key 只能从带单界面创建且只支持主网，因此默认不套用
    SANDBOX 测试网，需要时用 config.FUTURES_SANDBOX 单独打开。
    """
    global _exchange, _disabled_logged
    if _exchange is not None:
        return _exchange

    key = (os.getenv('BINANCE_COPYTRADING_KEY') or '').strip()
    secret = (os.getenv('BINANCE_COPYTRADING_SECRET') or '').strip()
    if _looks_unset(key) or _looks_unset(secret):
        if not _disabled_logged:
            print('[Futures] BINANCE_COPYTRADING_KEY/SECRET 未填写或仍是占位符，合约同步已停用')
            _disabled_logged = True
        return None

    ex = ccxt.binance({
        'apiKey': key,
        'secret': secret,
        'enableRateLimit': True,
        'options': {'defaultType': 'future'},
    })
    if getattr(config, 'FUTURES_SANDBOX', False):
        ex.set_sandbox_mode(True)
    try:
        ex.load_markets()
    except Exception as e:
        print(f'[Futures] 连接币安合约失败，本轮跳过: {type(e).__name__}: {str(e)[:120]}')
        return None
    _exchange = ex
    return ex


# ---------- 订单 ----------
def _order_row(o):
    fee = o.get('fee') or {}
    info = o.get('info') or {}
    return {
        'order_id': str(o.get('id')),
        'client_order_id': o.get('clientOrderId') or info.get('clientOrderId'),
        'symbol': o.get('symbol') or '',
        'side': o.get('side') or '',
        'type': o.get('type') or '',
        'status': o.get('status') or 'unknown',
        'price': _num(o.get('price')),
        'amount': _num(o.get('amount')),
        'filled': _num(o.get('filled')),
        'remaining': _num(o.get('remaining')),
        'cost': _num(o.get('cost')),
        'average': _num(o.get('average')),
        'fee_cost': _num(fee.get('cost')),
        'fee_currency': fee.get('currency') or '',
        'realized_pnl': _num(info.get('realizedPnl')),
    }


def _existing_order(order_id):
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, filled FROM futures_orders WHERE order_id=:o"),
            {'o': order_id}
        ).fetchone()
    return (row[0], float(row[1] or 0)) if row else None


def _save_order(row):
    """写入订单；只有状态或成交量变化时才推送飞书，避免刷屏"""
    prev = _existing_order(row['order_id'])
    with engine.begin() as conn:
        conn.execute(UPSERT_ORDER_SQL, row)
    changed = (prev is None
               or prev[0] != row['status']
               or abs(prev[1] - row['filled']) > 1e-12)
    if changed:
        notify_futures_order(row['symbol'], row['order_id'], row['side'],
                             row['status'], row['filled'], row['average'],
                             row['fee_cost'], row['realized_pnl'])


def _sync_orders(ex, symbol, since_ms=None, limit=ORDER_LIMIT, open_only=False):
    try:
        if open_only:
            orders = ex.fetch_open_orders(symbol)
        else:
            orders = ex.fetch_orders(symbol, since=since_ms, limit=limit)
    except Exception as e:
        print(f'[Futures] {symbol} 拉取订单失败: {e}')
        return 0

    n = 0
    for o in orders:
        try:
            _save_order(_order_row(o))
            n += 1
        except Exception as e:
            print(f'[Futures] {symbol} 订单 {o.get("id")} 入库失败: {e}')
    return n


# ---------- 资金费用 / 已实现盈亏 ----------
def _to_millis(days):
    return int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000)


def _fetch_income(ex, income_type, since_ms, limit=200):
    """直接调用 fapiPrivateGetIncome 取原始收入记录。

    比 fetch_funding_history 多拿到 REALIZED_PNL，且字段口径统一。
    """
    try:
        return ex.fapiPrivateGetIncome({
            'incomeType': income_type,
            'startTime': since_ms,
            'limit': limit,
        }) or []
    except Exception as e:
        print(f'[Futures] 拉取 {income_type} 失败: {e}')
        return []


def _save_income(item, income_type):
    raw_symbol = item.get('symbol') or ''
    try:
        # 原始交易对 -> ccxt 统一符号，例如 BTCUSDT -> BTC/USDT:USDT
        symbol = _exchange.safe_symbol(raw_symbol, None, 'swap') if raw_symbol else 'UNKNOWN'
    except Exception:
        symbol = raw_symbol or 'UNKNOWN'

    ts_ms = item.get('time') or 0
    ts = datetime.fromtimestamp(int(ts_ms) / 1000, tz=timezone.utc).replace(tzinfo=None)
    trade_id = str(item.get('tradeId') or item.get('tranId') or f'{raw_symbol}-{ts_ms}')

    row = {
        'symbol': symbol,
        'income_type': income_type,
        'income': _num(item.get('income')),
        'asset': item.get('asset') or 'USDT',
        'trade_id': trade_id,
        'ts': ts,
        'info': str(item.get('info') or ''),
    }
    with engine.begin() as conn:
        result = conn.execute(UPSERT_INCOME_SQL, row)
    # MySQL: 真正插入时 affected=1，命中唯一键更新时为 0 或 2
    is_new = result.rowcount == 1
    if is_new and income_type == 'FUNDING_FEE':
        notify_funding(row['symbol'], row['income'], row['asset'], row['ts'])
    return is_new


def _sync_incomes(ex, since_ms):
    n = 0
    for income_type in ('FUNDING_FEE', 'REALIZED_PNL'):
        for item in _fetch_income(ex, income_type, since_ms):
            try:
                n += 1 if _save_income(item, income_type) else 0
            except Exception as e:
                print(f'[Futures] {income_type} 记录入库失败: {e}')
    return n


# ---------- 调度入口 ----------
def job_sync_single_orders():
    """每 15 秒：只刷新未成交订单，轻量"""
    if not config.FUTURES_ENABLED:
        return
    try:
        ex = get_exchange()
        if ex is None:
            return
        total = sum(_sync_orders(ex, sym, open_only=True)
                    for sym in config.FUTURES_SYMBOLS)
        if total:
            print(f'[Futures] 刷新未成交订单 {total} 条')
    except Exception as e:
        # 调度器任务不能抛异常，否则 APScheduler 会打印整段堆栈并跳过本轮
        print(f'[Futures] 未成交订单同步失败: {type(e).__name__}: {e}')


def job_sync_futures():
    """每 30 秒：订单全量增量 + 资金费用 / 已实现盈亏"""
    if not config.FUTURES_ENABLED:
        return
    try:
        ex = get_exchange()
        if ex is None:
            return

        since_ms = _to_millis(ORDER_SYNC_DAYS)
        orders = sum(_sync_orders(ex, sym, since_ms=since_ms)
                     for sym in config.FUTURES_SYMBOLS)
        incomes = _sync_incomes(ex, _to_millis(INCOME_LOOKBACK_DAYS))
        if orders or incomes:
            print(f'[Futures] 同步订单 {orders} 条，新增收入记录 {incomes} 条')
    except Exception as e:
        print(f'[Futures] 合约同步失败: {type(e).__name__}: {e}')
