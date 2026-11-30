import os
from dotenv import load_dotenv

load_dotenv()

# ---- MySQL ----
DB_USER = os.getenv('DB_USER', 'root')
DB_PASS = os.getenv('DB_PASS', '')
DB_HOST = os.getenv('DB_HOST', '127.0.0.1')
DB_PORT = os.getenv('DB_PORT', '3306')
DB_NAME = os.getenv('DB_NAME', 'crypto')

# ---- 交易标的 ----
SYMBOLS = [
    'BTC/USDT', 'ETH/USDT', 'BNB/USDT', 'SOL/USDT',
    'XRP/USDT', 'ADA/USDT', 'DOGE/USDT', 'AVAX/USDT',
    'LINK/USDT', 'DOT/USDT', 'LTC/USDT', 'TRX/USDT',
]
TIMEFRAME = '1m'
LIMIT = 50

# ---- 策略开关 ----
ENABLED_STRATEGIES = ['turtle', 'ma_cross']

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

# ---- 多策略资金分配 ----
STRATEGY_WEIGHTS = {
    'turtle':   0.60,
    'ma_cross': 0.40,
}
CASH_BUFFER_PCT = 0.10
MAX_TOTAL_EXPOSURE_PCT = 0.90

# ---- 运行模式 ----
SANDBOX = True
LOG_LEVEL = 'INFO'

# 启动断言：权重之和 + 现金缓冲 <= 1
assert sum(STRATEGY_WEIGHTS.values()) <= 1.0 - CASH_BUFFER_PCT + 1e-9, \
    'STRATEGY_WEIGHTS 之和超过可用资金上限'
