import os, time, hmac, hashlib, base64, requests
from datetime import datetime, timezone
from dotenv import load_dotenv
load_dotenv()

LARK_WEBHOOK = os.getenv('LARK_WEBHOOK', '')
LARK_SECRET  = os.getenv('LARK_SECRET', '')

def _gen_sign(secret: str, timestamp: int) -> str:
    s = f'{timestamp}\n{secret}'
    h = hmac.new(s.encode(), digestmod=hashlib.sha256).digest()
    return base64.b64encode(h).decode()

def send_lark(title: str, content: str, color: str = 'blue'):
    if not LARK_WEBHOOK:
        print('[Lark] 未配置 Webhook，跳过')
        return
    payload = {
        'msg_type': 'interactive',
        'card': {
            'header': {'title': {'tag': 'plain_text', 'content': title}, 'template': color},
            'elements': [
                {'tag': 'div', 'text': {'tag': 'lark_md', 'content': content}},
                {'tag': 'hr'},
                {'tag': 'note', 'elements': [
                    {'tag': 'plain_text', 'content': f'🕐 {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC'}
                ]},
            ],
        },
    }
    if LARK_SECRET:
        ts = int(time.time())
        payload['timestamp'] = str(ts)
        payload['sign'] = _gen_sign(LARK_SECRET, ts)
    try:
        r = requests.post(LARK_WEBHOOK, json=payload, timeout=5)
        if r.status_code != 200 or r.json().get('code') != 0:
            print(f'[Lark] 推送失败: {r.status_code} {r.text}')
    except Exception as e:
        print(f'[Lark] 推送异常: {e}')

def _tag(strategy):
    return '🐢 海龟' if strategy == 'turtle' else '📈 双均线'

def notify_open(strategy, symbol, side, size, price, stop_price, atr, order_id):
    color = 'green' if side == 'LONG' else 'red'
    icon = '🟢' if side == 'LONG' else '🔴'
    content = (f'**{icon} 开仓通知 · {_tag(strategy)}**\n'
               f'- 币种：**{symbol}**\n- 方向：**{side}**\n'
               f'- 数量：`{size}`\n- 成交价：`{price}`\n'
               f'- 止损价：`{stop_price}`\n- ATR：`{atr:.4f}`\n'
               f'- 订单号：`{order_id}`')
    send_lark(f'{icon} 开仓 {symbol} {side} · {_tag(strategy)}', content, color)

def notify_close(strategy, symbol, side, size, price, pnl, pnl_pct, reason, order_id):
    color = 'green' if pnl >= 0 else 'red'
    icon = '✅' if pnl >= 0 else '❌'
    content = (f'**{icon} 平仓通知 · {_tag(strategy)}**\n'
               f'- 币种：**{symbol}**\n- 方向：**{side}**\n'
               f'- 数量：`{size}`\n- 平仓价：`{price}`\n'
               f'- 盈亏：**{pnl:+.4f} USDT ({pnl_pct:+.2f}%)**\n'
               f'- 原因：`{reason}`\n- 订单号：`{order_id}`')
    send_lark(f'{icon} 平仓 {symbol} {pnl:+.2f} USDT · {_tag(strategy)}', content, color)

def notify_stop(strategy, symbol, side, size, price, stop_price, order_id):
    content = (f'**🛑 止损触发 · {_tag(strategy)}**\n'
               f'- 币种：**{symbol}**\n- 方向：**{side}**\n'
               f'- 数量：`{size}`\n- 触发价：`{price}`\n'
               f'- 止损价：`{stop_price}`\n- 订单号：`{order_id}`')
    send_lark(f'🛑 止损 {symbol} · {_tag(strategy)}', content, 'orange')

def notify_futures_order(symbol, order_id, side, status, filled, average, fee, realized_pnl):
    icon = '📥' if status in ('open', 'new') else '📤'
    content = (f'**{icon} 合约订单更新**\n'
               f'- 币种：**{symbol}**\n- 订单号：`{order_id}`\n'
               f'- 方向：**{side}**\n- 状态：`{status}`\n'
               f'- 已成交：`{filled}` @ `{average}`\n'
               f'- 手续费：`{fee}`\n- 已实现盈亏：`{realized_pnl}`')
    send_lark(f'{icon} 合约订单 {symbol} {status}', content, 'blue')

def notify_funding(symbol, income, asset, ts):
    icon = '💰' if income >= 0 else '💸'
    content = (f'**{icon} 资金费用**\n'
               f'- 币种：**{symbol}**\n- 金额：**{income:+.8f} {asset}**\n'
               f'- 时间：`{ts}`')
    send_lark(f'{icon} 资金费用 {symbol}', content, 'grey')

def notify_gain_alert(hits, threshold):
    lines = [f'**🚀 24h 涨幅 > {threshold:.0f}% 的 U 本位合约**\n']
    for h in hits:
        lines.append(
            f'- **{h["symbol"]}**  '
            f'涨幅 `+{h["change_pct"]:.2f}%`  '
            f'最新价 `{h["price"]}`  '
            f'24h成交额 `{h["quote_volume"]:,.0f} USDT`'
        )
    send_lark(f'🚀 合约涨幅异动（{len(hits)} 个）', '\n'.join(lines), 'red')

def notify_error(tag, msg):
    send_lark(f'⚠️ 异常 {tag}', f'`{msg}`', 'red')
