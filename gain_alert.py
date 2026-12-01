import time

import ccxt
from datetime import timedelta
from sqlalchemy import text
import config
from db import engine, utcnow
from lark_notify import notify_gain_alert, notify_error

# U 本位合约公共接口（无需 API Key）
# 涨幅异动看的是真实市场，固定走主网公共行情，不跟随 SANDBOX 走测试网。
futures_public = ccxt.binance({
    'enableRateLimit': True,
    'timeout': 30000,
    'options': {'defaultType': 'future'},
})

# 拉取失败时的告警节流：同一进程内 N 分钟只推一张卡片
_last_error_at = None


def _unified(item):
    """把交易所原始 24h 行情整理成统一结构；非 USDT 本位永续返回 None。"""
    symbol = item.get('symbol') or ''
    if '/' in symbol:                      # 已是 ccxt 统一符号 BTC/USDT:USDT
        if not symbol.endswith('/USDT:USDT'):
            return None
        unified = symbol
    else:                                  # 原始符号 BTCUSDT；带下划线的是季度合约
        if '_' in symbol or not symbol.endswith('USDT'):
            return None
        unified = f'{symbol[:-4]}/USDT:USDT'

    if 'priceChangePercent' in item:       # /fapi/v1/ticker/24hr 原始字段
        change, price = item.get('priceChangePercent'), item.get('lastPrice')
        volume, quote_volume = item.get('volume'), item.get('quoteVolume')
    else:                                  # ccxt 统一字段
        change, price = item.get('percentage'), item.get('last')
        volume, quote_volume = item.get('baseVolume'), item.get('quoteVolume')

    try:
        change = float(change)
    except (TypeError, ValueError):
        return None

    def _num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0

    return {
        'symbol': unified,
        'change_pct': change,
        'price': _num(price),
        'volume': _num(volume),
        'quote_volume': _num(quote_volume),
    }


def _fetch_24h_tickers(attempts=3):
    """优先用 /fapi/v1/ticker/24hr 原始接口。

    它只打一个轻量接口，不需要 exchangeInfo（load_markets），
    而 exchangeInfo 体积大、在弱网下最容易超时，正是之前报错的原因。
    """
    last_error = None
    for i in range(attempts):
        try:
            if hasattr(futures_public, 'fapiPublicGetTicker24hr'):
                return futures_public.fapiPublicGetTicker24hr()
            futures_public.load_markets()
            return list(futures_public.fetch_tickers().values())
        except Exception as e:
            last_error = e
            if i < attempts - 1:
                time.sleep(1.5 * (i + 1))
    raise last_error


def _notify_error_throttled(message):
    """拉取失败时按冷却时间推送，避免每分钟刷一张告警卡片。"""
    global _last_error_at
    now = utcnow()
    cooldown = timedelta(minutes=config.GAIN_ALERT_ERROR_COOLDOWN_MIN)
    if _last_error_at and (now - _last_error_at) < cooldown:
        print(f'[GainAlert] 拉取失败（{config.GAIN_ALERT_ERROR_COOLDOWN_MIN} 分钟内已告警，本次仅记录）: {message}')
        return
    _last_error_at = now
    print(f'[GainAlert] 拉取失败: {message}')
    notify_error('gain_alert', message)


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
               'since': utcnow() - timedelta(minutes=minutes)}).fetchone()
    return row is not None


def _save_alert(symbol, price, change_pct, volume, quote_volume):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO gain_alerts
                (symbol, price, change_pct, volume_24h, quote_volume_24h, alerted_at)
            VALUES (:s, :p, :c, :v, :qv, :ts)
        """), {'s': symbol, 'p': price, 'c': change_pct,
               'v': volume, 'qv': quote_volume, 'ts': utcnow()})


def scan_gainers():
    """扫描 U 本位合约 24h 涨幅，超阈值且不在冷却期则推飞书"""
    if not config.GAIN_ALERT_ENABLED:
        return

    _ensure_table()

    try:
        items = _fetch_24h_tickers()
    except Exception as e:
        _notify_error_throttled(f'拉取 24h 行情失败: {type(e).__name__}: {e}')
        return

    hits = []
    for item in items:
        row = _unified(item)
        if row is None or row['change_pct'] < config.GAIN_ALERT_THRESHOLD:
            continue
        if _recent_alerted(row['symbol'], config.GAIN_ALERT_COOLDOWN_MIN):
            continue
        hits.append(row)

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
