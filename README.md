# crypto-trading 使用说明

基于 **CCXT + MySQL + Backtrader + APScheduler + ECharts + 飞书** 的虚拟货币量化系统。支持海龟交易法、双均线、网格三套策略并行扫描，具备合约带单跟踪、涨幅异动推送、回测可视化和 Web 报表。

> **现货下单已移除**：`live_trader.py`（下单/持仓/止损）与 `allocator.py`（现货资金分配）已删除，`trade_signals` 里的信号只入库、不再执行。策略扫描、回测、报表与合约跟踪均保留。

---

## 一、环境要求

| 依赖 | 版本 |
|---|---|
| Python | 3.9+（已在 3.12 上完整验证） |
| MySQL | 8.0+（已在 26.10 上验证；注意 8.0.32+ 的 `signal` 是保留字，代码里已加反引号） |
| Binance 账号 | 现货测试网（必填）、合约带单账户（可选） |
| 飞书群机器人 | 自定义 Webhook（可选） |

---

## 二、安装

### 1. 克隆项目并安装依赖

```bash
cd cex-trading

# 方式一：uv（快，本机已验证）
uv venv --python 3.12 .venv
uv pip install -r requirements.txt

# 方式二：标准 venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

> 后续所有命令都用 `.venv/bin/python` 执行，例如 `.venv/bin/python main.py`。
### 2. 配置环境变量
复制模板并填写：
```
bash
cp .env.example .env
.env 内容说明：

bash
# MySQL（必填）
DB_USER=root
DB_PASS=your_password
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=crypto
```
Binance 现货测试网（交易必填）
申请地址：https://testnet.binance.vision
BINANCE_TEST_KEY=xxx
BINANCE_TEST_SECRET=xxx

Binance 合约带单账户（仅合约跟踪需要）
必须从带单账户界面创建 API Key，不支持测试网
BINANCE_COPYTRADING_KEY=xxx
BINANCE_COPYTRADING_SECRET=xxx

飞书机器人（推送通知需要）
群设置 → 群机器人 → 自定义机器人
LARK_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/xxx
LARK_SECRET=xxx

报表服务
REPORT_HOST=0.0.0.0
REPORT_PORT=5000
### 3. 初始化数据库
```
先手动建库
mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS crypto DEFAULT CHARACTER SET utf8mb4;"

再建表
python -c "from db import init_db; init_db()"
建表结果（8 张）：
```
表	用途
ohlcv_1m	1 分钟 K 线
trade_signals	策略信号
positions	当前持仓（现货下单下线后不再写入）
trade_history	已平仓历史（同上）
futures_orders	合约订单
futures_funding_history	合约资金费用 / 已实现盈亏流水
asset_transfers	资金归集台账
gain_alerts	涨幅异动推送记录
### 4. 测试飞书连通
```
python scripts/test_lark.py
```
收到测试卡片即配置成功。

### 5. 首次补历史 K 线
```
python scripts/bootstrap_history.py
```
默认补 2000 根 1m K 线，供策略和回测使用。不补历史则策略无法计算信号。

## 三、配置说明（config.py）
```
交易标的
SYMBOLS = ['BTC/USDT:USDT', 'ETH/USDT:USDT', ...]   # U 本位永续合约（注意 :USDT 后缀）
TIMEFRAME = '1m'
LIMIT = 50                                 # 每次拉取根数

策略开关
ENABLED_STRATEGIES = ['turtle', 'ma_cross']   # 注释掉即关闭

海龟参数
ENTRY_PERIOD = 20     # 入场通道周期
EXIT_PERIOD = 10      # 出场通道周期
ATR_PERIOD = 20
ATR_STOP = 2.0        # 止损 = 2 × ATR
RISK_PCT = 0.01       # 单笔风险 1%
MAX_POSITION_PCT = 0.20

双均线参数
MA_FAST = 10
MA_SLOW = 30
MA_POSITION_PCT = 0.10   # 固定 10% 仓位
MA_STOP_PCT = 0.03       # 固定 3% 止损

网格参数
GRID_ANCHOR_PERIOD = 240   # 锚点均线周期，1m 下约 4 小时
GRID_STEP_PCT = 0.005      # 网格间距 0.5%
GRID_MAX_LEVELS = 10       # 锚点下方最多买几格
GRID_POSITION_PCT = 0.05   # 每格投入占总资金比例

资金分配（现货下单下线后已无消费方，保留配置以便恢复）
STRATEGY_WEIGHTS = {'turtle': 0.60, 'ma_cross': 0.40}
CASH_BUFFER_PCT = 0.10          # 保留 10% 现金
MAX_TOTAL_EXPOSURE_PCT = 0.90   # 总仓位上限 90%

合约带单跟踪
FUTURES_ENABLED = True
FUTURES_SYMBOLS = ['BTC/USDT:USDT', 'ETH/USDT:USDT']
FUTURES_SANDBOX = False   # 带单 Key 只支持主网，别跟着 SANDBOX 一起切

带单账户资金归集
TRANSFER_ENABLED = True
TRANSFER_KEEP_USDT = 10000.0   # 合约账户保留额度，超出部分转出
TRANSFER_MIN_AMOUNT = 10.0     # 小于该金额不划转
TRANSFER_INTERVAL = 300        # 检查间隔（秒）
TRANSFER_DRY_RUN = True        # ⚠️ 干跑开关，False 才真正划转

涨幅推送
GAIN_ALERT_ENABLED = True
GAIN_ALERT_THRESHOLD = 100.0     # 24h 涨幅阈值 %
GAIN_ALERT_INTERVAL = 60         # 每 60 秒扫描
GAIN_ALERT_COOLDOWN_MIN = 30     # 同币种 30 分钟冷却
GAIN_ALERT_ERROR_COOLDOWN_MIN = 10   # 拉取失败时的告警冷却，避免每分钟刷卡片

运行模式
SANDBOX = True   # True=测试网；实盘前改为 False 并换主网 Key
```
## 四、启动
启动实盘调度器
python main.py
启动后自动执行：

时间	任务
每分钟 :00	拉取 12 币种 1m K 线入库
每分钟 :05	海龟信号扫描（写入 trade_signals，不执行）
每分钟 :07	双均线信号扫描（写入 trade_signals，不执行）
每分钟 :09	网格信号扫描（写入 trade_signals，不执行）
每 5 分钟	带单账户余额检查，超额度自动划转到资金账户
每 15 秒	合约未成交订单状态刷新
每 30 秒	合约挂单 + 资金费用同步
每 60 秒	U 本位合约 24h 涨幅 > 100% 推送
Ctrl+C 退出，会推送飞书“系统停止”通知。

启动报表 Web 服务
python main.py report
浏览器打开 http://localhost:5000，页面分四块：

区块	内容
概览卡片	现货盈亏、合约盈亏、手续费、资金费用、净盈亏
正在执行的订单	现货持仓（浮盈/市值）+ 合约挂单
盈亏统计	近 30 天按策略每日盈亏曲线（现货仓位已停写，现货区块会一直为空）
历史订单	现货信号 / 现货成对盈亏 / 合约历史订单
页面每 30 秒自动刷新。

## 五、回测
单策略回测
### 海龟
python main.py backtest BTC/USDT:USDT turtle

### 双均线
python main.py backtest BTC/USDT:USDT ma_cross

### 网格
python main.py backtest BTC/USDT:USDT grid
输出：output/backtest.html（K 线 + 买卖点 + 成交量）

> 网格规则：以 `GRID_ANCHOR_PERIOD` 均线为锚点，按 `GRID_STEP_PCT` 分层；
> 价格下穿一层买一格、上穿一层卖一格，锚点下方最多买 `GRID_MAX_LEVELS` 格。
> 注意：输出文件是固定路径，连续跑多个币种会互相覆盖。

双策略对比回测
python main.py compare BTC/USDT:USDT
输出：output/compare.html（K 线 + 双策略买卖点 + 权益曲线对比）

控制台同时打印两策略的最终权益、夏普比率、最大回撤。

## 六、飞书通知示例
类型	触发时机	内容. 
🚀 系统启动	调度器启动	币种数、合约跟踪开关.  
🛑 系统停止	Ctrl+C 退出	调度器已退出.  
📥 合约订单	挂单/成交状态变化	币种、订单号、方向、状态、已成交、均价、手续费、已实现盈亏.  
💰 资金费用	同步到新记录	币种、金额、时间.  
💰 资金归集	余额超保留额度	可用余额、转出金额、划转单号（干跑/成功各一种卡片）.  
🚀 涨幅异动	24h 涨幅 > 100%	币种列表、涨幅、最新价、24h 成交额.  
⚠️ 异常	查询失败	模块名、错误信息.  
飞书自定义机器人限频 20 条/分钟，涨幅推送每分钟最多 1 条汇总，安全。   

> 开仓 / 平仓 / 止损三类通知随现货下单一起下线，`lark_notify` 中已无调用方。

## 七、数据流
```
币安合约公共行情(fapi) ──► ohlcv_1m
              │
              ▼
        strategies/ ──► trade_signals（只入库，无人消费）
              │
              ▼
        report/api ──► Web 报表

合约带单账户 ──► futures_tracker ──► futures_orders / futures_funding_history
             └──► treasury ──► asset_transfers（超额度自动划转到资金账户）
U 本位合约公共接口 ──► gain_alert ──► gain_alerts + 飞书推送
```
## 八、新增策略步骤
在 strategies/ 下新建 my_strategy.py，实现：
```
def my_signal(symbol): ...
def job_my_scan(): ...
```
在 strategies/__init__.py 注册：
```
from .my_strategy import my_signal, job_my_scan
STRATEGY_SCANNERS['my_strategy'] = job_my_scan
STRATEGY_SIGNAL_FUNCS['my_strategy'] = my_signal
```
在 config.py 的 ENABLED_STRATEGIES 加入 'my_strategy'，并配置资金权重 STRATEGY_WEIGHTS。

main.py 无需改动，调度器自动注册。

## 九、带单账户资金归集

带单账户（U 本位合约钱包）的**可用余额**超过 `TRANSFER_KEEP_USDT` 时，
自动把超出部分划转到**资金账户（Funding）**，合约账户始终保留该额度。

```
每次检查：可用余额 = free.USDT（不含已占用保证金）
超出部分 = 可用余额 − TRANSFER_KEEP_USDT
转出金额 = 向下取整到两位小数，需 ≥ TRANSFER_MIN_AMOUNT
调用：transfer('USDT', 金额, 'linear', 'funding', {'type': 'UMFUTURE_FUNDING'})
```

几点必须知道：

- **默认干跑**：`TRANSFER_DRY_RUN = True` 只写台账 + 推飞书，不动钱。
  核对过余额、权限、日志后，改成 `False` 才会真正划转。
- **只动可用余额**：已占用保证金不碰，避免有持仓时把保证金划走触发风险。
- **台账**：每次判定（含跳过原因外的实际动作）都写入 `asset_transfers` 表，含
  `dry_run` / `success` / `failed` 三种状态和划转单号 `tranId`。
- **API 权限**：Key 必须开启「允许划转 / Universal Transfer」，且合约账户未限制提现。
  带单账户从带单界面创建的 Key 往往没有划转权限，会返回权限错误并落到 `failed` 台账。

## 十、安全须知
默认测试网：SANDBOX = True，实盘前务必小额验证一天。

API Key 权限：只开现货交易，禁止开提现；实盘 Key 加 IP 白名单。

密钥管理：.env 已在 .gitignore，切勿提交 Git。

通知失败不影响交易：send_lark 内部 try/except。

幂等保障：trade_signals 仍按 (strategy, symbol, ts, signal) 唯一，重复扫描不会重复写；`executed` 字段保留但不再有人更新。

1m 噪音大：1 分钟 K 线做趋势策略噪音极大，建议回测/实盘改用 1h/4h，或调大周期参数。

合约带单只读：带单账户 Key 通常不支持 API 下单，本系统只做订单/资金费用同步，不程序化交易带单账户。

## 十一、常见问题排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `AssertionError: STRATEGY_WEIGHTS 之和超过 100%` | 权重合计 > 1.0 | 调整 `STRATEGY_WEIGHTS`；`CASH_BUFFER_PCT` 由资金分配器单独扣减，不参与该校验 |
| 建表报 `1064 ... near 'signal VARCHAR(10)'` | MySQL 8.0.32+ 把 `signal` 列为保留字 | 代码里已统一加反引号，自定义 SQL 时记得同样处理 |
| `SSLError: EOF occurred in violation of protocol` / `NetworkError` | 网络无法访问币安接口 | 检查本机网络/DNS 是否可达 `api.binance.com`、`fapi.binance.com` |
| 浏览器能打开币安接口，程序却 `NetworkError` | **DNS 被污染**：系统解析到非币安 IP（如 `185.60.216.36`），而公共 DNS 返回 `13.32.36.6` | `nslookup api.binance.com 8.8.8.8` 对比系统解析结果；把系统 DNS 改成 `223.5.5.5` 或开启 DoH。程序侧已加 3 次重试 + 降级启动，弱网下不再直接退出 |
| `API-key format invalid` | `.env` 里还是 `xxx` 占位符 | 换成测试网真实 Key；合约同步会自动跳过未配置的占位符 |
| 回测结束资金恒等于起始资金、回撤 0 | 仓位超过账户现金，订单被 Margin 拒绝 | 已修：海龟回测加入 `max_position_pct` 上限 |
| 资金归集一直 `failed`，报 permission / -1002 之类 | Key 没有「允许划转」权限 | 去币安 API 管理里勾选 Universal Transfer；带单 Key 可能无法开启 |
| 资金归集一直 `dry_run` | `TRANSFER_DRY_RUN` 仍是 True | 确认无误后改为 False |
| 推送 `拉取 24h 行情失败: ... exchangeInfo` | 弱网下 `load_markets()` 超时 | 已改为只调 `/fapi/v1/ticker/24hr`，不再依赖 exchangeInfo，并带 3 次重试；失败告警 10 分钟只推一次 |
| 飞书返回 `code 19001 token invalid` | Webhook 地址不对或机器人已移除 | 重新复制群机器人 Webhook，用 `python scripts/test_lark.py` 验证 |
| 所有时间显示比北京时间早 8 小时 | 全链路统一 UTC+0 | 预期行为；需要看北京时间请自行 +8 |

**时间口径（全链路 UTC+0）**：

- 数据库：连接建立时执行 `SET time_zone='+00:00'`，`NOW()`、`CURRENT_TIMESTAMP`、
  `TIMESTAMP` 列的读写全部按 UTC，与 `DATETIME` 列口径一致
- 代码：统一用 `db.utcnow()` 取当前时间（UTC naive），不使用本地时间
- 调度器：`BlockingScheduler(timezone='UTC')`
- 行情：`ohlcv_1m.ts` 来自交易所毫秒时间戳，天然 UTC
- 通知：飞书卡片时间戳显式标注 `UTC`
- 报表：`/api/pnl_summary?days=N` 的窗口、`DATE(ts)` 的日分组均按 UTC 自然日

## 附：合约符号写法

ccxt 里 U 本位永续用「基础/计价:结算」三段式，和现货的「基础/计价」不同：

| 想取的标的 | 正确写法 | 错误写法（会落到现货市场） |
|---|---|---|
| BTC 永续 | `BTC/USDT:USDT` | `BTC/USDT` |
| ETH 永续 | `ETH/USDT:USDT` | `ETH/USDT` |

`data_fetcher` 里的 ccxt 客户端带 `options.defaultType='future'`，
K 线请求会走 `fapi/v1/klines`（合约）而不是 `api/v3/klines`（现货）。
