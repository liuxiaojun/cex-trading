from datetime import datetime, timezone

from sqlalchemy import create_engine, text
import config

engine = create_engine(
    f'mysql+pymysql://{config.DB_USER}:{config.DB_PASS}'
    f'@{config.DB_HOST}:{config.DB_PORT}/{config.DB_NAME}?charset=utf8mb4',
    pool_pre_ping=True,
    pool_recycle=3600,
    # 代码写入的都是 UTC naive 时间；会话时区若不是 UTC，
    # TIMESTAMP 列会被 MySQL 按服务器时区二次换算，读回差 8 小时
    connect_args={'init_command': "SET time_zone='+00:00'"},
)


def utcnow():
    """当前 UTC 时间（naive），全项目统一用它取"现在"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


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
        `signal` VARCHAR(16) NOT NULL,   -- 保留字需反引号；长度要容纳 CLOSE_SHORT(11)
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

    """CREATE TABLE IF NOT EXISTS asset_transfers (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        asset VARCHAR(10) NOT NULL,
        amount DECIMAL(20,8) NOT NULL,
        from_account VARCHAR(20) NOT NULL,
        to_account VARCHAR(20) NOT NULL,
        balance_before DECIMAL(20,8),
        status VARCHAR(16) NOT NULL,
        tran_id VARCHAR(64),
        error VARCHAR(255),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        KEY idx_created (created_at)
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

SIGNAL_MAX_LEN = 16   # BUY / SELL / CLOSE_LONG / CLOSE_SHORT 最长 11


def _migrate_signal_column(conn):
    """把已存在的 trade_signals.signal 列扩到 16。

    CREATE TABLE IF NOT EXISTS 不会改动旧表，而 CLOSE_SHORT 有 11 个字符，
    原来的 VARCHAR(10) 会让海龟信号写库失败（错误还会被任务级 try/except 吞掉）。
    """
    row = conn.execute(text("""
        SELECT character_maximum_length FROM information_schema.columns
        WHERE table_schema = DATABASE()
          AND table_name = 'trade_signals' AND column_name = 'signal'
    """)).fetchone()
    if row and (row[0] or 0) < SIGNAL_MAX_LEN:
        conn.execute(text(
            f'ALTER TABLE trade_signals MODIFY COLUMN `signal` '
            f'VARCHAR({SIGNAL_MAX_LEN}) NOT NULL'))
        print(f'[DB] trade_signals.signal 已扩容为 VARCHAR({SIGNAL_MAX_LEN})')


def init_db():
    with engine.begin() as conn:
        for ddl in DDL:
            conn.execute(text(ddl))
        _migrate_signal_column(conn)
    print('[DB] 表结构已就绪')
