"""数据库连接与建表。

建表语句全部是手写的原始 SQL，表注释和字段注释直接写在语句里，
方便直接复制到客户端执行、也方便阅读和 diff。
"""
import re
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


# 建表顺序：行情与信号 → 合约订单 → 台账 → 涨幅记录
DDL_OHLCV = """
CREATE TABLE IF NOT EXISTS `ohlcv_1m` (
    `id`         BIGINT       NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `symbol`     VARCHAR(100)  NOT NULL                COMMENT '交易对，如 BTC/USDT:USDT',
    `ts`         DATETIME     NOT NULL                COMMENT 'K 线开始时间（UTC）',
    `open`       DECIMAL(20,8) NOT NULL               COMMENT '开盘价',
    `high`       DECIMAL(20,8) NOT NULL               COMMENT '最高价',
    `low`        DECIMAL(20,8) NOT NULL               COMMENT '最低价',
    `close`      DECIMAL(20,8) NOT NULL               COMMENT '收盘价',
    `volume`     DECIMAL(30,8) NOT NULL               COMMENT '成交量，以基础币计',
    `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP  COMMENT '入库时间（UTC）',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_symbol_ts` (`symbol`, `ts`),
    KEY `idx_ts` (`ts`)
) ENGINE=InnoDB COMMENT='1 分钟 K 线行情，按 (symbol, ts) 唯一，重复抓取走 UPSERT 覆盖'
"""

DDL_TRADE_SIGNALS = """
CREATE TABLE IF NOT EXISTS `trade_signals` (
    `id`          BIGINT      NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `strategy`    VARCHAR(20) NOT NULL                COMMENT '策略名：turtle / ma_cross / grid',
    `symbol`      VARCHAR(100) NOT NULL                COMMENT '交易对，如 BTC/USDT:USDT',
    `ts`          DATETIME    NOT NULL                COMMENT '信号所属 K 线时间（UTC）',
    `signal`      VARCHAR(16) NOT NULL                COMMENT '信号类型：BUY / SELL / CLOSE_LONG / CLOSE_SHORT / GRID_BUY / GRID_SELL',
    `price`       DECIMAL(20,8)                       COMMENT '触发价，取该根 K 线收盘价',
    `atr`         DECIMAL(20,8)                       COMMENT '触发时的 ATR，网格策略恒为 0',
    `executed`    TINYINT DEFAULT 0                   COMMENT '是否已执行：0 未执行，1 已执行',
    `executed_at` DATETIME NULL                       COMMENT '执行时间（UTC）',
    `order_id`    VARCHAR(64) NULL                    COMMENT '下单返回的订单号或跳过原因',
    `retry_count` INT DEFAULT 0                       COMMENT '执行重试次数',
    `created_at`  TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '写入时间（UTC）',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_strat_symbol_ts_signal` (`strategy`, `symbol`, `ts`, `signal`)
) ENGINE=InnoDB COMMENT='策略信号，只入库不执行'
"""

DDL_POSITIONS = """
CREATE TABLE IF NOT EXISTS `positions` (
    `symbol`      VARCHAR(100)  NOT NULL COMMENT '交易对，如 BTC/USDT',
    `strategy`    VARCHAR(20)  NOT NULL COMMENT '策略名',
    `side`        VARCHAR(10)  NOT NULL COMMENT '持仓方向',
    `size`        DECIMAL(30,8) NOT NULL COMMENT '持仓数量',
    `entry_price` DECIMAL(20,8) NOT NULL COMMENT '开仓均价',
    `stop_price`  DECIMAL(20,8)         COMMENT '止损价',
    `opened_at`   DATETIME              COMMENT '开仓时间（UTC）',
    `updated_at`  TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间（UTC，自动维护）',
    PRIMARY KEY (`symbol`, `strategy`)
) ENGINE=InnoDB COMMENT='合约持仓表'
"""

DDL_TRADE_HISTORY = """
CREATE TABLE IF NOT EXISTS `trade_history` (
    `id`             BIGINT      NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `strategy`       VARCHAR(20) NOT NULL                COMMENT '策略名',
    `symbol`         VARCHAR(20) NOT NULL                COMMENT '交易对',
    `side`           VARCHAR(10) NOT NULL                COMMENT '方向',
    `size`           DECIMAL(30,8) NOT NULL              COMMENT '平仓数量',
    `entry_price`    DECIMAL(20,8) NOT NULL              COMMENT '开仓均价',
    `exit_price`     DECIMAL(20,8) NOT NULL              COMMENT '平仓均价',
    `pnl`            DECIMAL(20,8) NOT NULL              COMMENT '盈亏（USDT，未扣手续费）',
    `pnl_pct`        DECIMAL(10,4) NOT NULL              COMMENT '盈亏百分比（%）',
    `reason`         VARCHAR(50)                         COMMENT '平仓原因：唐奇安出场 / 死叉平多 / 止损',
    `order_open_id`  VARCHAR(64)                         COMMENT '开仓订单号',
    `order_close_id` VARCHAR(64)                         COMMENT '平仓订单号',
    `opened_at`      DATETIME                            COMMENT '开仓时间（UTC）',
    `closed_at`      DATETIME NOT NULL                   COMMENT '平仓时间（UTC）',
    `created_at`     TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '写入时间（UTC）',
    PRIMARY KEY (`id`),
    KEY `idx_strategy_closed` (`strategy`, `closed_at`),
    KEY `idx_symbol_closed` (`symbol`, `closed_at`)
) ENGINE=InnoDB COMMENT='合约成交历史'
"""

DDL_FUTURES_ORDERS = """
CREATE TABLE IF NOT EXISTS `futures_orders` (
    `id`              BIGINT      NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `order_id`        VARCHAR(64) NOT NULL                COMMENT '交易所订单号',
    `client_order_id` VARCHAR(64)                         COMMENT '客户端订单号',
    `symbol`          VARCHAR(100) NOT NULL                COMMENT '合约交易对，如 BTC/USDT:USDT',
    `side`            VARCHAR(10) NOT NULL                COMMENT '方向：buy / sell',
    `type`            VARCHAR(20) NOT NULL                COMMENT '订单类型：limit / market',
    `status`          VARCHAR(20) NOT NULL                COMMENT '状态：new / open / partially_filled / closed / canceled / expired',
    `price`           DECIMAL(20,8)                       COMMENT '委托价',
    `amount`          DECIMAL(30,8)                       COMMENT '委托数量',
    `filled`          DECIMAL(30,8) DEFAULT 0             COMMENT '已成交数量',
    `remaining`       DECIMAL(30,8) DEFAULT 0             COMMENT '未成交数量',
    `cost`            DECIMAL(20,8)                       COMMENT '成交额（计价币）',
    `average`         DECIMAL(20,8)                       COMMENT '成交均价',
    `fee_cost`        DECIMAL(20,8)                       COMMENT '手续费金额',
    `fee_currency`    VARCHAR(10)                         COMMENT '手续费币种',
    `realized_pnl`    DECIMAL(20,8)                       COMMENT '已实现盈亏（币安订单对象通常不返回，报表以收入流水为准）',
    `funding_fee`     DECIMAL(20,8) DEFAULT 0             COMMENT '资金费用，预留字段，当前不写入',
    `updated_at`      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间（UTC，自动维护）',
    `created_at`      TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间（UTC）',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_order_id` (`order_id`),
    KEY `idx_symbol_status` (`symbol`, `status`)
) ENGINE=InnoDB COMMENT='合约带单账户订单快照，按 order_id 唯一，状态变化时覆盖更新'
"""

DDL_FUTURES_FUNDING = """
CREATE TABLE IF NOT EXISTS `futures_funding_history` (
    `id`          BIGINT      NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `symbol`      VARCHAR(20) NOT NULL                COMMENT '合约交易对，如 BTC/USDT:USDT',
    `income_type` VARCHAR(20) NOT NULL DEFAULT 'FUNDING_FEE' COMMENT '收入类型：FUNDING_FEE 资金费用 / REALIZED_PNL 已实现盈亏',
    `income`      DECIMAL(20,8) NOT NULL              COMMENT '金额，正为收入、负为支出',
    `asset`       VARCHAR(10) NOT NULL                COMMENT '结算资产，通常为 USDT',
    `trade_id`    VARCHAR(64)                         COMMENT '交易所流水号，用于去重',
    `ts`          DATETIME    NOT NULL                COMMENT '发生时间（UTC）',
    `info`        TEXT                                COMMENT '交易所原始返回内容',
    `created_at`  TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '写入时间（UTC）',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_income` (`symbol`, `trade_id`, `income_type`, `ts`)
) ENGINE=InnoDB COMMENT='合约账户收入流水：资金费用与已实现盈亏'
"""

DDL_ASSET_TRANSFERS = """
CREATE TABLE IF NOT EXISTS `asset_transfers` (
    `id`             BIGINT      NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `asset`          VARCHAR(10) NOT NULL                COMMENT '资产，通常为 USDT',
    `amount`         DECIMAL(20,8) NOT NULL              COMMENT '划转数量',
    `from_account`   VARCHAR(20) NOT NULL                COMMENT '转出账户：UMFUTURE（U 本位合约）',
    `to_account`     VARCHAR(20) NOT NULL                COMMENT '转入账户：FUNDING（资金账户）',
    `balance_before` DECIMAL(20,8)                       COMMENT '划转前可用余额',
    `status`         VARCHAR(16) NOT NULL                COMMENT '结果：dry_run 干跑 / success 成功 / failed 失败',
    `tran_id`        VARCHAR(64)                         COMMENT '交易所划转单号',
    `error`          VARCHAR(255)                        COMMENT '失败原因',
    `created_at`     TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '记录时间（UTC）',
    PRIMARY KEY (`id`),
    KEY `idx_created` (`created_at`)
) ENGINE=InnoDB COMMENT='带单账户资金归集台账：可用余额超保留额度时向资金账户划转'
"""

DDL_GAIN_ALERTS = """
CREATE TABLE IF NOT EXISTS `gain_alerts` (
    `id`                BIGINT      NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `symbol`            VARCHAR(100) NOT NULL                COMMENT '合约交易对，如 BTC/USDT:USDT',
    `price`             DECIMAL(20,8)                       COMMENT '触发时最新价',
    `change_pct`        DECIMAL(10,4)                       COMMENT '24h 涨幅（%）',
    `volume_24h`        DECIMAL(30,8)                       COMMENT '24h 成交量，以基础币计',
    `quote_volume_24h`  DECIMAL(30,8)                       COMMENT '24h 成交额（USDT）',
    `alerted_at`        DATETIME    NOT NULL                COMMENT '推送时间（UTC）',
    `created_at`        TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '写入时间（UTC）',
    PRIMARY KEY (`id`),
    KEY `idx_symbol_alerted` (`symbol`, `alerted_at`)
) ENGINE=InnoDB COMMENT='U 本位合约 24h 涨幅异动推送记录'
"""

TABLES = {
    'ohlcv_1m': DDL_OHLCV,
    'trade_signals': DDL_TRADE_SIGNALS,
    'positions': DDL_POSITIONS,
    'trade_history': DDL_TRADE_HISTORY,
    'futures_orders': DDL_FUTURES_ORDERS,
    'futures_funding_history': DDL_FUTURES_FUNDING,
    'asset_transfers': DDL_ASSET_TRANSFERS,
    'gain_alerts': DDL_GAIN_ALERTS,
}

DDL = list(TABLES.values())

# 从建表语句里解析列定义与注释，供存量库补齐注释用（避免注释写两份）
_COLUMN_RE = re.compile(
    r"^\s*`(?P<name>\w+)`\s+(?P<definition>.+?)\s+COMMENT\s+'(?P<comment>(?:[^']|'')*)'",
    re.MULTILINE,
)
_TABLE_COMMENT_RE = re.compile(r"\)\s*ENGINE\s*=\s*InnoDB\s+COMMENT\s*='(?P<c>(?:[^']|'')*)'")

SIGNAL_MAX_LEN = 16   # BUY / SELL / CLOSE_LONG / CLOSE_SHORT 最长 11


def _unescape(value):
    return value.replace("''", "'")


def _schema(sql):
    """从建表语句里取出 (表注释, [(列名, 列定义, 列注释)])"""
    table_comment = _TABLE_COMMENT_RE.search(sql)
    columns = [
        (m.group('name'), m.group('definition').strip(), _unescape(m.group('comment')))
        for m in _COLUMN_RE.finditer(sql)
    ]
    return (_unescape(table_comment.group('c')) if table_comment else ''), columns


def _quote(value):
    return "'" + str(value).replace('\\', '\\\\').replace("'", "''") + "'"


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


def _sync_comments(conn):
    """给已存在的表和列补齐注释（幂等，只改与建表语句不一致的）"""
    changed = 0
    for name, sql in TABLES.items():
        table_comment, columns = _schema(sql)
        row = conn.execute(text("""
            SELECT table_comment FROM information_schema.tables
            WHERE table_schema = DATABASE() AND table_name = :n
        """), {'n': name}).fetchone()
        if row is None:          # 表不存在
            continue

        if (row[0] or '') != table_comment:
            conn.execute(text(
                f"ALTER TABLE `{name}` COMMENT = {_quote(table_comment)}"))
            changed += 1

        existing = {
            r[0]: (r[1] or '') for r in conn.execute(text("""
                SELECT column_name, column_comment FROM information_schema.columns
                WHERE table_schema = DATABASE() AND table_name = :n
            """), {'n': name}).fetchall()
        }
        for column, definition, comment in columns:
            if existing.get(column, '') != comment:
                conn.execute(text(
                    f"ALTER TABLE `{name}` MODIFY COLUMN `{column}` "
                    f"{definition} COMMENT {_quote(comment)}"))
                changed += 1
    return changed


def init_db():
    with engine.begin() as conn:
        for sql in DDL:
            conn.execute(text(sql))
        _migrate_signal_column(conn)
        changed = _sync_comments(conn)
    print(f'[DB] 表结构已就绪（同步注释 {changed} 项）')
