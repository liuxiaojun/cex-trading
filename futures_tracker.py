import os
import ccxt
import pandas as pd
from sqlalchemy import text
from datetime import datetime
import config
from db import engine
from lark_notify import notify_futures_order, notify_funding

futures_exchange = ccxt.binance({
    'apiKey': os.getenv('BINANCE_COPYTRADING_KEY'),
    'secret': os.getenv('BINANCE_COPYTRADING_SECRET'),
    'enableRateLimit': True,
    'options': {'defaultType': 'future'},
})
futures_exchange.load_markets()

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
    realized_pnl=VALUES(realized_pnl)
""")

def _order_row(o):
    fee = o.get('fee') or {}
    return {
        'order_id': str(o['id']),
        'client_order_id': o.get('clientOrderId'),
        'symbol': o['symbol'],
        'side': o['side'],
        'type': o['type'],
        'status': o['status'],
        'price': o.get('price') or 0,
        'amount': o.get('amount') or 0,
        'filled': o.get('filled') or 0,
        'remaining': o.get('remaining') or 0,
        'cost': o.get('cost') or 0,
        'average': o.get('average') or 0,
        'fee_cost
