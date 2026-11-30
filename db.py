from sqlalchemy import create_engine, text
import config

engine = create_engine(
    f'mysql+pymysql://{config.DB_USER}:{config.DB_PASS}'
    f'@{config.DB_HOST}:{config.DB_PORT}/{config.DB_NAME}?charset=utf8mb4',
    pool_pre_ping=True,
    pool_recycle=3600,
)

DDL = [
    """CREATE TABLE IF NOT EXISTS ohlcv_1m (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        symbol VARCHAR(20) NOT NULL,
        ts DATETIME NOT NULL,
        open DECIMAL(20,8) NOT NULL,
        high DECIMAL(20,8) NOT NULL,
        low DECIMAL(20,8) NOT NULL,
        close DECIMAL(20,8) NOT NULL,
        volume DECIMAL(30,8) NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_symbol_ts (symbol, ts),
        KEY idx_ts (ts)
    ) ENGINE=InnoDB""",

    """CREATE TABLE IF NOT EXISTS trade_signals (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        strategy VARCHAR(20) NOT NULL,
        symbol VARCHAR(20) NOT NULL,
        ts DATETIME NOT NULL,
        signal VARCHAR(10) NOT NULL,
        price DECIMAL(20,8),
        atr DECIMAL(20,8),
        executed TINYINT DEFAULT 0,
        executed_at DATETIME NULL,
        order_id VARCHAR(64) NULL,
        retry_count INT DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_strat_symbol_ts_signal (strategy, symbol, ts, signal)
    ) ENGINE=InnoDB""",

    """CREATE TABLE IF NOT EXISTS positions (
        symbol VARCHAR(20) NOT NULL,
        strategy VARCHAR(20) NOT NULL,
        side VARCHAR(10) NOT NULL,
        size DECIMAL(30,8) NOT NULL,
        entry_price DECIMAL(20,8) NOT NULL,
        stop_price DECIMAL(20,8),
        opened_at DATETIME,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (symbol, strategy)
    ) ENGINE=InnoDB""",
]

def init_db():
    with engine.begin() as conn:
        for ddl in DDL:
            conn.execute(text(ddl))
    print('[DB] 表结构已就绪')
