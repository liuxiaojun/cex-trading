from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import text
from datetime import datetime, timedelta, timezone
from db import engine

bp = Blueprint('report', __name__)


def utcnow():
    """库内时间统一为 UTC naive，报表查询用同一口径"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


@bp.route('/')
def index():
    return render_template('report.html')


@bp.route('/api/active_orders')
def api_active_orders():
    """正在执行的订单：现货持仓（positions）+ 合约未成交订单"""
    with engine.connect() as conn:
        # 现货持仓，附带最新价
        pos_rows = conn.execute(text("""
            SELECT symbol, strategy, side, size, entry_price, stop_price, opened_at,
                   (SELECT close FROM ohlcv_1m o
                    WHERE o.symbol = p.symbol ORDER BY ts DESC LIMIT 1) AS last_price
            FROM positions p
            ORDER BY opened_at DESC
        """)).fetchall()

        positions = []
        for r in pos_rows:
            d = dict(r._mapping)
            last = float(d['last_price'] or d['entry_price'])
            entry = float(d['entry_price'])
            size = float(d['size'])
            if d['side'] == 'LONG':
                pnl = (last - entry) * size
                pnl_pct = (last / entry - 1) * 100 if entry else 0
            else:
                pnl = (entry - last) * size
                pnl_pct = (entry / last - 1) * 100 if last else 0
            d.update({
                'last_price': last,
                'pnl': round(pnl, 4),
                'pnl_pct': round(pnl_pct, 2),
                'market_value': round(last * size, 4),
            })
            positions.append(d)

        # 合约未成交订单
        fut_rows = conn.execute(text("""
            SELECT order_id, symbol, side, type, status, price, amount,
                   filled, remaining, average, created_at
            FROM futures_orders
            WHERE status IN ('open', 'new', 'partially_filled')
            ORDER BY created_at DESC
        """)).fetchall()
        futures = [dict(r._mapping) for r in fut_rows]

    return jsonify({'positions': positions, 'futures_orders': futures})


@bp.route('/api/history_orders')
def api_history_orders():
    """历史订单：已执行信号 + 现货成对历史 + 已关闭合约订单"""
    limit = int(request.args.get('limit', 100))
    with engine.connect() as conn:
        sig_rows = conn.execute(text("""
            SELECT strategy, symbol, ts, `signal` AS `signal`, price, atr, order_id, executed_at
            FROM trade_signals
            WHERE executed = 1
            ORDER BY executed_at DESC
            LIMIT :n
        """), {'n': limit}).fetchall()
        signals = [dict(r._mapping) for r in sig_rows]

        hist_rows = conn.execute(text("""
            SELECT strategy, symbol, side, size, entry_price, exit_price,
                   pnl, pnl_pct, reason, opened_at, closed_at
            FROM trade_history
            ORDER BY closed_at DESC
            LIMIT :n
        """), {'n': limit}).fetchall()
        history = [dict(r._mapping) for r in hist_rows]

        fut_rows = conn.execute(text("""
            SELECT order_id, symbol, side, type, status, price, amount, filled,
                   cost, average, fee_cost, realized_pnl, funding_fee, updated_at
            FROM futures_orders
            WHERE status IN ('closed', 'canceled', 'expired')
            ORDER BY updated_at DESC
            LIMIT :n
        """), {'n': limit}).fetchall()
        futures = [dict(r._mapping) for r in fut_rows]

    return jsonify({
        'signals': signals,
        'history': history,
        'futures_orders': futures,
    })


@bp.route('/api/pnl_summary')
def api_pnl_summary():
    """盈亏统计：按策略汇总 + 每日盈亏 + 合约资金费用"""
    days = int(request.args.get('days', 30))
    since = utcnow() - timedelta(days=days)

    with engine.connect() as conn:
        # 现货已平仓按策略汇总
        spot_rows = conn.execute(text("""
            SELECT strategy,
                   SUM(pnl) AS total_pnl,
                   AVG(pnl_pct) AS avg_pnl_pct,
                   COUNT(*) AS trade_count,
                   SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) AS win_count
            FROM trade_history
            WHERE closed_at >= :since
            GROUP BY strategy
        """), {'since': since}).fetchall()
        spot_pnl = [dict(r._mapping) for r in spot_rows]

        # 合约已实现盈亏
        fut_rows = conn.execute(text("""
            SELECT symbol,
                   SUM(realized_pnl) AS total_pnl,
                   SUM(fee_cost) AS total_fee,
                   SUM(funding_fee) AS total_funding,
                   COUNT(*) AS trade_count
            FROM futures_orders
            WHERE status = 'closed' AND updated_at >= :since
            GROUP BY symbol
        """), {'since': since}).fetchall()
        futures_pnl = [dict(r._mapping) for r in fut_rows]

        # 已实现盈亏按币种汇总（来自收入流水，订单对象的 realizedPnl 币安不返回）
        income_rows = conn.execute(text("""
            SELECT symbol, SUM(income) AS total_pnl, COUNT(*) AS count
            FROM futures_funding_history
            WHERE income_type = 'REALIZED_PNL' AND ts >= :since
            GROUP BY symbol
        """), {'since': since}).fetchall()
        realized_income = [dict(r._mapping) for r in income_rows]

        # 资金费用汇总
        fund_rows = conn.execute(text("""
            SELECT symbol, SUM(income) AS total_funding, COUNT(*) AS count
            FROM futures_funding_history
            WHERE income_type = 'FUNDING_FEE' AND ts >= :since
            GROUP BY symbol
        """), {'since': since}).fetchall()
        funding = [dict(r._mapping) for r in fund_rows]

        # 每日盈亏（现货）
        daily_rows = conn.execute(text("""
            SELECT DATE(closed_at) AS day, strategy,
                   SUM(pnl) AS pnl, COUNT(*) AS cnt
            FROM trade_history
            WHERE closed_at >= :since
            GROUP BY DATE(closed_at), strategy
            ORDER BY day
        """), {'since': since}).fetchall()
        daily = [dict(r._mapping) for r in daily_rows]

    spot_total = sum(float(s['total_pnl'] or 0) for s in spot_pnl)
    order_total = sum(float(f['total_pnl'] or 0) for f in futures_pnl)
    income_total = sum(float(r['total_pnl'] or 0) for r in realized_income)
    # 订单字段与收入流水互斥：币安订单对象不带 realizedPnl，以流水为准
    futures_total = income_total if income_total else order_total
    total_fee = sum(float(f['total_fee'] or 0) for f in futures_pnl)
    total_funding = sum(float(f['total_funding'] or 0) for f in funding)

    return jsonify({
        'spot_pnl': spot_pnl,
        'futures_pnl': futures_pnl,
        'realized_income': realized_income,
        'funding': funding,
        'daily': daily,
        'summary': {
            'spot_realized_pnl': round(spot_total, 4),
            'futures_realized_pnl': round(futures_total, 4),
            'total_fee': round(total_fee, 4),
            'total_funding': round(total_funding, 4),
            'net_pnl': round(spot_total + futures_total - total_fee + total_funding, 4),
        }
    })
