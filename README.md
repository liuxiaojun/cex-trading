# crypto-trading 使用说明

基于 **CCXT + MySQL + Backtrader + APScheduler + ECharts + 飞书** 的虚拟货币量化交易系统。支持海龟交易法、双均线两套策略并行，具备多策略资金分配、合约带单跟踪、涨幅异动推送、回测可视化和 Web 报表。

---

## 一、环境要求

| 依赖 | 版本 |
|---|---|
| Python | 3.9+ |
| MySQL | 5.7+ / 8.0+ |
| Binance 账号 | 现货测试网（必填）、合约带单账户（可选） |
| 飞书群机器人 | 自定义 Webhook（可选） |

---

## 二、安装

### 1. 克隆项目并安装依赖

```bash
cd crypto-turtle
pip install -r requirements.txt
```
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
# Binance 现货测试网（交易必填）
# 申请地址：https://testnet.binance.vision
BINANCE_TEST_KEY=xxx
BINANCE_TEST_SECRET=xxx

# Binance 合约带单账户（仅合约跟踪需要）
# 必须从带单账户界面创建 API Key，不支持测试网
BINANCE_COPYTRADING_KEY=xxx
BINANCE_COPYTRADING_SECRET=xxx

# 飞书机器人（推送通知需要）
# 群设置 → 群机器人 → 自定义机器人
LARK_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/xxx
LARK_SECRET=xxx

# 报表服务
REPORT_HOST=0.0.0.0
REPORT_PORT=5000
### 3. 初始化数据库
bash
# 先手动建库
mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS crypto DEFAULT CHARACTER SET utf8mb4;"

# 再建表
python -c "from db import init_db; init_db()"
建表结果（7 张）：

表	用途
ohlcv_1m	1 分钟 K 线
trade_signals	策略信号
positions	当前持仓
trade_history	已平仓历史
futures_orders	合约订单
futures_funding_history	合约资金费用
gain_alerts	涨幅异动推送记录
### 4. 测试飞书连通
bash
python scripts/test_lark.py
收到测试卡片即配置成功。

### 5. 首次补历史 K 线
bash
python scripts/bootstrap_history.py
默认补 2000 根 1m K 线，供策略和回测使用。不补历史则策略无法计算信号。

## 三、配置说明（config.py）
交易标的
python
SYMBOLS = ['BTC/USDT', 'ETH/USDT', ...]   # 现货监控币种
TIMEFRAME = '1m'
LIMIT = 50                                 # 每次拉取根数
策略开关
python
ENABLED_STRATEGIES = ['turtle', 'ma_cross']   # 注释掉即关闭
海龟参数
python
ENTRY_PERIOD = 20     # 入场通道周期
EXIT_PERIOD = 10      # 出场通道周期
ATR_PERIOD = 20
ATR_STOP = 2.0        # 止损 = 2 × ATR
RISK_PCT = 0.01       # 单笔风险 1%
MAX_POSITION_PCT = 0.20
双均线参数
python
MA_FAST = 10
MA_SLOW = 30
MA_POSITION_PCT = 0.10   # 固定 10% 仓位
MA_STOP_PCT = 0.03       # 固定 3% 止损
资金分配
python
STRATEGY_WEIGHTS = {'turtle': 0.60, 'ma_cross': 0.40}
CASH_BUFFER_PCT = 0.10          # 保留 10% 现金
MAX_TOTAL_EXPOSURE_PCT = 0.90   # 总仓位上限 90%
涨幅推送
python
GAIN_ALERT_ENABLED = True
GAIN_ALERT_THRESHOLD = 100.0     # 24h 涨幅阈值 %
GAIN_ALERT_INTERVAL = 60         # 每 60 秒扫描
GAIN_ALERT_COOLDOWN_MIN = 30     # 同币种 30 分钟冷却
运行模式
python
SANDBOX = True   # True=测试网；实盘前改为 False 并换主网 Key
## 四、启动
启动实盘调度器
bash
python main.py
启动后自动执行：

时间	任务
每分钟 :00	拉取 12 币种 1m K 线入库
每分钟 :05	海龟信号扫描
每分钟 :07	双均线信号扫描
每分钟 :10	消费信号 → 现货下单
每 10 秒	现货持仓止损巡检
每 15 秒	合约未成交订单状态刷新
每 30 秒	合约挂单 + 资金费用同步
每 60 秒	U 本位合约 24h 涨幅 > 100% 推送
Ctrl+C 退出，会推送飞书“系统停止”通知。

启动报表 Web 服务
bash
python main.py report
浏览器打开 http://localhost:5000，页面分四块：

区块	内容
概览卡片	现货盈亏、合约盈亏、手续费、资金费用、净盈亏
正在执行的订单	现货持仓（浮盈/市值）+ 合约挂单
盈亏统计	近 30 天按策略每日盈亏曲线
历史订单	现货信号 / 现货成对盈亏 / 合约历史订单
页面每 30 秒自动刷新。

## 五、回测
单策略回测
bash
# 海龟
python main.py backtest BTC/USDT turtle

# 双均线
python main.py backtest BTC/USDT ma_cross
输出：output/backtest.html（K 线 + 买卖点 + 成交量）

双策略对比回测
bash
python main.py compare BTC/USDT
输出：output/compare.html（K 线 + 双策略买卖点 + 权益曲线对比）

控制台同时打印两策略的最终权益、夏普比率、最大回撤。

## 六、飞书通知示例
类型	触发时机	内容
🚀 系统启动	调度器启动	币种数、模式
🟢 开仓	现货买入成交	策略、币种、方向、数量、成交价、止损价、ATR、订单号
✅ 平仓	现货卖出成交	策略、币种、方向、数量、平仓价、盈亏 USDT、盈亏 %、原因、订单号
🛑 止损	触发止损价	策略、币种、方向、数量、触发价、止损价、订单号
📥 合约订单	挂单/成交变化	币种、订单号、方向、状态、已成交、均价、手续费、已实现盈亏
💰 资金费用	同步到新记录	币种、金额、时间
🚀 涨幅异动	24h 涨幅 > 100%	币种列表、涨幅、最新价、24h 成交额
⚠️ 异常	下单/查询失败	模块名、错误信息
飞书自定义机器人限频 20 条/分钟，涨幅推送每分钟最多 1 条汇总，安全。

## 七、数据流
text
CCXT ──► ohlcv_1m ──► strategies/ ──► trade_signals
                                            │
                                            ▼
                          live_trader（资金分配 + 下单）
                                            │
                          ┌─────────────────┼─────────────────┐
                          ▼                 ▼                 ▼
                     positions        trade_history     飞书通知
                          │
                          ▼
                    report/api ──► Web 报表

合约带单账户 ──► futures_tracker ──► futures_orders / futures_funding_history
U 本位合约公共接口 ──► gain_alert ──► gain_alerts + 飞书推送

## 八、新增策略步骤
在 strategies/ 下新建 my_strategy.py，实现：

python
def my_signal(symbol): ...
def job_my_scan(): ...
在 strategies/__init__.py 注册：

python
from .my_strategy import my_signal, job_my_scan
STRATEGY_SCANNERS['my_strategy'] = job_my_scan
STRATEGY_SIGNAL_FUNCS['my_strategy'] = my_signal
在 config.py 的 ENABLED_STRATEGIES 加入 'my_strategy'，并配置资金权重 STRATEGY_WEIGHTS。

main.py 无需改动，调度器自动注册。

## 九、安全须知
默认测试网：SANDBOX = True，实盘前务必小额验证一天。

API Key 权限：只开现货交易，禁止开提现；实盘 Key 加 IP 白名单。

密钥管理：.env 已在 .gitignore，切勿提交 Git。

通知失败不影响交易：send_lark 内部 try/except。

幂等保障：trade_signals 唯一键 + executed 字段 + positions 主键三重防重。

1m 噪音大：1 分钟 K 线做趋势策略噪音极大，建议回测/实盘改用 1h/4h，或调大周期参数。

合约带单只读：带单账户 Key 通常不支持 API 下单，本系统只做订单/资金费用同步，不程序化交易带单账户。
