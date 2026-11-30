import os
import ccxt
from datetime import datetime, timedelta
from sqlalchemy import text
import config
from db import engine
from lark_notify import notify_gain_alert, notify_error

# U 本位合约公共接口（无需 API Key）
# 涨幅异动看的是真实市场，固定走主网公共行情，不跟随 SANDBOX 走测试网。
futures_public = ccxt.binance({
    'enableRateLimit': True,
    'options': {'defaultType': 'future'},
})

_public_ready = False


def _ensure_public():
    """惰性加载交易规则，避免导入期发起网络请求"""
    global _public_ready
    if not _public_ready:
        futures_public.load_markets()
        _public_ready = True
    return futures_public


def _ensure_table():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS gain_alerts (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                symbol VARCHAR(30) NOT NULL,
                price DECIMAL(20,8),
                change_pct DECIMAL(10,4),
                volume_24h DECIMAL(30,8),
                quote_volume_24h DECIMAL(30,8),
                alerted_at DATETIME NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                KEY idx_symbol_alerted (symbol, alerted_at)
            ) ENGINE=InnoDB
        """))


def _recent_alerted(symbol, minutes):
    """检查该币种最近 minutes 分钟内是否已推送，避免刷屏"""
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT 1 FROM gain_alerts
            WHERE symbol=:s AND alerted_at >= :since
            LIMIT 1
        """), {'s': symbol,
               'since': datetime.utcnow() - timedelta(minutes=minutes)}).fetchone()
    return row is not None


def _save_alert(symbol, price, change_pct, volume, quote_volume):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO gain_alerts
                (symbol, price, change_pct, volume_24h, quote_volume_24h, alerted_at)
            VALUES (:s, :p, :c, :v, :qv, :ts)
        """), {'s': symbol, 'p': price, 'c': change_pct,
               'v': volume, 'qv': quote_volume, 'ts': datetime.utcnow()})


def scan_gainers():
    """扫描 U 本位合约 24h 涨幅，超阈值且不在冷却期则推飞书"""
    if not config.GAIN_ALERT_ENABLED:
        return

    _ensure_table()

    try:
        tickers = _ensure_public().fetch_tickers()
    except Exception as e:
        notify_error('gain_alert', f'拉取 tickers 失败: {e}')
        return

    hits = []
    for symbol, t in tickers.items():
        if not symbol.endswith('/USDT'):
            continue
        change = t.get('percentage')
        if change is None or change < config.GAIN_ALERT_THRESHOLD:
            continue
        if _recent_alerted(symbol, config.GAIN_ALERT_COOLDOWN_MIN):
            continue
        hits.append({
            'symbol': symbol,
            'price': t.get('last'),
            'change_pct': change,
            'volume': t.get('baseVolume') or 0,
            'quote_volume': t.get('quoteVolume') or 0,
        })

    if not hits:
        return

    hits.sort(key=lambda x: x['change_pct'], reverse=True)
    hits = hits[:config.GAIN_ALERT_TOP_N]

    notify_gain_alert(hits, config.GAIN_ALERT_THRESHOLD)

    for h in hits:
        _save_alert(h['symbol'], h['price'], h['change_pct'],
                    h['volume'], h['quote_volume'])

    print(f'[GainAlert] 推送 {len(hits)} 个异动币种: '
          f'{[h["symbol"] for h in hits]}')
