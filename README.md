# crypto-turtle

基于 **CCXT + MySQL + Backtrader + APScheduler + ECharts + 飞书** 的虚拟货币量化交易系统。支持海龟交易法（唐奇安通道突破）与双均线交叉两套策略并行运行，具备多策略资金分配、实时止损巡检、飞书推送通知和回测可视化能力。

---

## 功能特性

- **数据采集**：CCXT 每分钟拉取多币种 1m K 线，幂等写入 MySQL
- **双策略并行**：
  - 🐢 海龟交易法：唐奇安通道突破入场，ATR 动态仓位 + ATR 止损
  - 📈 双均线：快慢均线金叉/死叉，固定比例仓位 + 百分比止损
- **多策略资金分配**：按权重分配资金池，全局仓位上限 + 现金缓冲
- **实盘执行**：CCXT 测试网下单，信号表消费、持仓表管理、10 秒止损巡检
- **飞书通知**：开仓/平仓/止损/异常实时推送，卡片式消息
- **回测与可视化**：
  - 单策略回测 + ECharts K 线买卖点图
  - 双策略对比回测 + 权益曲线对比图
- **幂等与可审计**：`UNIQUE` 键去重，信号执行状态可追溯

---

## 目录结构  
crypto-turtle/  
├── .env # 环境变量（不入库）  
├── .gitignore  
├── requirements.txt  
├── config.py # 全局配置   
├── db.py # MySQL 连接 + 建表   
├── lark_notify.py # 飞书推送   
├── allocator.py # 多策略资金分配   
├── indicators.py # ATR / 唐奇安 / 均线指标   
├── data_fetcher.py # CCXT 拉取 → MySQL   
├── strategy_turtle.py # 海龟信号计算   
├── strategy_ma.py # 双均线信号计算   
├── live_trader.py # 消费信号 → 下单 / 止损   
├── backtest_engine.py # Backtrader 策略与引擎   
├── backtest_chart.py # 单策略回测图   
├── backtest_compare.py # 双策略对比回测图   
├── main.py # 入口（调度器 / 回测 / 对比）   
├── scripts/    
│ ├── bootstrap_history.py # 首次补历史数据   
│ └── test_lark.py # 测试飞书连通   
└── output/ # 回测图表输出   

text

---

## 环境要求

- Python 3.9+
- MySQL 5.7+ / 8.0+
- Binance 测试网账号（实盘需额外配置）

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
TA-Lib 非必需，项目内 ATR 用 pandas 实现。

2. 配置环境变量
复制 .env.example 为 .env，填写：

bash
# MySQL
DB_USER=root
DB_PASS=your_password
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=crypto

# Binance 测试网（https://testnet.binance.vision 申请）
BINANCE_TEST_KEY=xxx
BINANCE_TEST_SECRET=xxx

# 飞书机器人（群设置 → 群机器人 → 自定义机器人）
LARK_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/xxx
LARK_SECRET=xxx
3. 初始化数据库
bash
python -c "from db import init_db; init_db()"
4. 测试飞书连通
bash
python scripts/test_lark.py
5. 补历史数据（首次运行）
bash
python scripts/bootstrap_history.py
6. 启动实盘调度器
bash
python main.py
调度时序：

时间	任务
每分钟 :00	拉取 12 币种 1m K 线入库
每分钟 :05	海龟信号扫描
每分钟 :07	双均线信号扫描
每分钟 :10	消费未执行信号 → CCXT 下单
每 10 秒	持仓止损巡检
回测使用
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

策略说明
海龟交易法
要素	规则
入场	收盘价突破前 20 根最高价 → 做多
出场	跌破前 10 根最低价 或 触发 ATR 止损
止损	入场价 − 2 × ATR(20)
仓位	资金 × 1% / (2 × ATR)，上限单币种 20%
双均线
要素	规则
入场	MA(10) 上穿 MA(30) 金叉 → 做多
出场	MA(10) 下穿 MA(30) 死叉 或 触发止损
止损	入场价 × (1 − 3%)
仓位	资金 × 10%（固定比例）
多策略资金分配
python
STRATEGY_WEIGHTS = {'turtle': 0.60, 'ma_cross': 0.40}
CASH_BUFFER_PCT = 0.10        # 保留 10% 现金
MAX_TOTAL_EXPOSURE_PCT = 0.90 # 总仓位上限 90%
开仓前经过 allocator.clamp_amount() 裁剪：

本策略剩余额度 = 总权益 × 权重 − 已占用市值

全局剩余额度 = 总权益 × 90% − 全部持仓市值

现金约束 = 可用 USDT − 总权益 × 10%

数据库表
表	说明
ohlcv_1m	1 分钟 K 线，UNIQUE(symbol, ts)
trade_signals	交易信号，UNIQUE(strategy, symbol, ts, signal)
positions	当前持仓，主键 (symbol, strategy)
飞书通知示例
🟢 开仓通知 · 🐢 海龟：币种、方向、数量、成交价、止损价、ATR、订单号

✅ 平仓通知 · 📈 双均线：币种、方向、数量、平仓价、盈亏（USDT / %）、原因、订单号

🛑 止损触发：币种、方向、数量、触发价、止损价、订单号

⚠️ 异常：策略名 + 错误信息

飞书自定义机器人限频 20 条/分钟，多币种高频时注意合并。

安全须知
默认测试网：config.SANDBOX = True，实盘前务必小额验证。

API Key 权限：只开现货交易，禁止开提现；实盘加 IP 白名单。

密钥管理：.env 已在 .gitignore 中，切勿提交到 Git。

通知失败不影响交易：send_lark 内部 try/except，主流程继续。

幂等保障：executed 字段 + positions 主键双重防重；下单失败不标记，下轮重试。

1m 噪音：1 分钟 K 线做趋势策略噪音极大，建议回测/实盘改用 1h/4h，或调大周期参数。
