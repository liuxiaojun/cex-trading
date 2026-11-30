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
        `signal` VARCHAR(10) NOT NULL,   -- signal 是 MySQL 8.0.32+ 保留字，必须加反引号
        price DECIMAL(20,8),
        atr DECIMAL(20,8),
        executed TINYINT DEFAULT 0,
        executed_at DATETIME NULL,
        order_id VARCHAR(64) NULL,
        retry_count INT DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_strat_symbol_ts_signal (strategy, symbol, ts, `signal`)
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

    """CREATE TABLE IF NOT EXISTS trade_history (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        strategy VARCHAR(20) NOT NULL,
        symbol VARCHAR(20) NOT NULL,
        side VARCHAR(10) NOT NULL,
        size DECIMAL(30,8) NOT NULL,
        entry_price DECIMAL(20,8) NOT NULL,
        exit_price DECIMAL(20,8) NOT NULL,
        pnl DECIMAL(20,8) NOT NULL,
        pnl_pct DECIMAL(10,4) NOT NULL,
        reason VARCHAR(50),
        order_open_id VARCHAR(64),
        order_close_id VARCHAR(64),
        opened_at DATETIME,
        closed_at DATETIME NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        KEY idx_strategy_closed (strategy, closed_at),
        KEY idx_symbol_closed (symbol, closed_at)
    ) ENGINE=InnoDB""",

    """CREATE TABLE IF NOT EXISTS futures_orders (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        order_id VARCHAR(64) NOT NULL,
        client_order_id VARCHAR(64),
        symbol VARCHAR(20) NOT NULL,
        side VARCHAR(10) NOT NULL,
        type VARCHAR(20) NOT NULL,
        status VARCHAR(20) NOT NULL,
        price DECIMAL(20,8),
        amount DECIMAL(30,8),
        filled DECIMAL(30,8) DEFAULT 0,
        remaining DECIMAL(30,8) DEFAULT 0,
        cost DECIMAL(20,8),
        average DECIMAL(20,8),
        fee_cost DECIMAL(20,8),
        fee_currency VARCHAR(10),
        realized_pnl DECIMAL(20,8),
        funding_fee DECIMAL(20,8) DEFAULT 0,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_order_id (order_id),
        KEY idx_symbol_status (symbol, status)
    ) ENGINE=InnoDB""",

    """CREATE TABLE IF NOT EXISTS futures_funding_history (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        symbol VARCHAR(20) NOT NULL,
        income_type VARCHAR(20) NOT NULL DEFAULT 'FUNDING_FEE',
        income DECIMAL(20,8) NOT NULL,
        asset VARCHAR(10) NOT NULL,
        trade_id VARCHAR(64),
        ts DATETIME NOT NULL,
        info TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_income (symbol, trade_id, income_type, ts)
    ) ENGINE=InnoDB""",

    """CREATE TABLE IF NOT EXISTS gain_alerts (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        symbol VARCHAR(30) NOT NULL,
        price DECIMAL(20,8),
        change_pct DECIMAL(10,4),
        volume_24h DECIMAL(30,8),
        quote_volume_24h DECIMAL(30,8),
        alerted_at DATETIME NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        KEY idx_symbol_alerted (symbol, alerted_at)
    ) ENGINE=InnoDB""",
]

def init_db():
    with engine.begin() as conn:
        for ddl in DDL:
            conn.execute(text(ddl))
    print('[DB] 表结构已就绪')
