import os
from dotenv import load_dotenv

load_dotenv()

# ---- MySQL ----
DB_USER = os.getenv('DB_USER', 'root')
DB_PASS = os.getenv('DB_PASS', '')
DB_HOST = os.getenv('DB_HOST', '127.0.0.1')
DB_PORT = os.getenv('DB_PORT', '3306')
DB_NAME = os.getenv('DB_NAME', 'crypto')

# ---- 行情标的：U 本位永续合约 ----
# ccxt 统一符号格式为「基础/计价:结算」，BTC/USDT:USDT 即 BTCUSDT 永续。
# 不要写成 BTC/USDT —— 那是现货，会解析到 spot 市场。
SYMBOLS = [
    'BTC/USDT:USDT', 'ETH/USDT:USDT', 'BNB/USDT:USDT', 'SOL/USDT:USDT',
    'XRP/USDT:USDT', 'ADA/USDT:USDT', 'DOGE/USDT:USDT', 'AVAX/USDT:USDT',
    'LINK/USDT:USDT', 'DOT/USDT:USDT', 'LTC/USDT:USDT', 'TRX/USDT:USDT',
    'FIGHT/USDT:USDT',
]
TIMEFRAME = '1m'
LIMIT = 50

# ---- 策略开关 ----
ENABLED_STRATEGIES = ['turtle', 'ma_cross', 'grid']

# ---- 海龟参数 ----
ENTRY_PERIOD = 20
EXIT_PERIOD = 10
ATR_PERIOD = 20
ATR_STOP = 2.0
RISK_PCT = 0.01
MAX_POSITION_PCT = 0.20

# ---- 双均线参数 ----
MA_FAST = 10
MA_SLOW = 30
MA_POSITION_PCT = 0.10
MA_STOP_PCT = 0.03

# ---- 网格参数 ----
GRID_ANCHOR_PERIOD = 240     # 锚点均线周期，1m 下约 4 小时
GRID_STEP_PCT = 0.005        # 网格间距 0.5%
GRID_MAX_LEVELS = 10         # 锚点下方最多买几格（防止单边下跌无限补仓）
GRID_POSITION_PCT = 0.05     # 每格投入占总资金比例（回测与仓位计算用）

# ---- 多策略资金分配 ----
# 注意：资金分配器 allocator.py 已随现货下单一起删除，这里只剩配置留档，
# 网格策略也未纳入权重（合计仍须 ≤ 100%）。恢复资金分配时记得给 grid 配权重。
STRATEGY_WEIGHTS = {
    'turtle':   0.60,
    'ma_cross': 0.40,
}
CASH_BUFFER_PCT = 0.10
MAX_TOTAL_EXPOSURE_PCT = 0.90

# ---- 合约带单跟踪 ----
FUTURES_ENABLED = True
FUTURES_SYMBOLS = ['BTC/USDT:USDT', 'ETH/USDT:USDT']
FUTURES_IS_LEAD_TRADER = True
FUTURES_SANDBOX = False   # 带单账户 Key 仅支持主网，测试网需自行改 True

# ---- 带单账户资金归集 ----
TRANSFER_ENABLED = True
TRANSFER_ASSET = 'USDT'
TRANSFER_KEEP_USDT = 10000.0   # 合约账户保留额度，可用余额超出部分转出
TRANSFER_MIN_AMOUNT = 10.0     # 小于该金额不划转，避免碎钱反复调接口
TRANSFER_INTERVAL = 300        # 余额检查间隔（秒）
# ⚠️ 默认干跑：只记录 + 推送不真转账。核对过日志与权限后再改 False。
TRANSFER_DRY_RUN = True

# ---- 涨幅异动推送 ----
GAIN_ALERT_ENABLED = True
GAIN_ALERT_THRESHOLD = 100.0       # 24h 涨幅阈值（%）
GAIN_ALERT_INTERVAL = 60           # 推送间隔（秒），每分钟一次
GAIN_ALERT_TOP_N = 20              # 每次最多推送前 N 个
GAIN_ALERT_COOLDOWN_MIN = 1       # 同一币种冷却时间（分钟）
GAIN_ALERT_ERROR_COOLDOWN_MIN = 10   # 拉取失败时的告警冷却（分钟），避免每分钟刷一张卡片

# ---- 行情数据源 ----
# 现货下单已下线，这个开关现在只决定 K 线从主网还是测试网拉取。
# 监控/回测都应使用主网真实行情，所以默认关闭。
SANDBOX = False
LOG_LEVEL = 'INFO'

# ---- 报表服务 ----
REPORT_HOST = os.getenv('REPORT_HOST', '0.0.0.0')
REPORT_PORT = int(os.getenv('REPORT_PORT', '5000'))

# 权重是策略之间的相对配额，合计不得超过 100%；
# 10% 现金缓冲由 allocator.clamp_amount 在每次下单前独立扣减，
# 不参与这里的校验，否则 0.60+0.40 的默认配置会被误判为非法。
assert sum(STRATEGY_WEIGHTS.values()) <= 1.0 + 1e-9, \
    'STRATEGY_WEIGHTS 之和超过 100%'
