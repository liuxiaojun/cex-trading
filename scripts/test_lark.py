"""飞书机器人连通性测试。

用法：
    python scripts/test_lark.py

会往 .env 里配置的 LARK_WEBHOOK 推送一张测试卡片，
收到卡片即说明 Webhook / Secret 配置正确。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()

from lark_notify import LARK_SECRET, LARK_WEBHOOK, send_lark


def main():
    if not LARK_WEBHOOK:
        print('[FAIL] 未配置 LARK_WEBHOOK，请在 .env 中填写群机器人 Webhook 地址')
        return 1

    masked = LARK_WEBHOOK[:38] + '...' if len(LARK_WEBHOOK) > 40 else LARK_WEBHOOK
    print(f'[INFO] Webhook: {masked}')
    print(f'[INFO] Secret : {"已配置" if LARK_SECRET else "未配置（仅用签名校验时才需要）"}')

    send_lark(
        '🧪 飞书连通性测试',
        '- 状态：**发送成功**\n'
        '- 来源：`scripts/test_lark.py`\n'
        '- 说明：能看到这张卡片，说明量化系统的预警推送链路是通的。',
        'turquoise',
    )
    print('[DONE] 已发起推送。若 5 秒内没收到卡片，请检查：')
    print('       1) 群机器人是否被移出群聊或被限频')
    print('       2) LARK_SECRET 是否与机器人「签名校验」开关一致')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
