import backtrader as bt

# 1m K 线：显式声明周期并按分钟年化，否则 SharpeRatio 恒返回 None
SHARPE_KWARGS = dict(timeframe=bt.TimeFrame.Minutes, annualize=True,
                     factor=525600, riskfreerate=0.0)


class BacktestingEngine:
    """
    Backtrader 回测引擎封装。
    用法：
        eng = BacktestingEngine(cash=10000, commission=0.001)
        eng.add_data(df)
        eng.add_strategy(TurtleStrategy, entry_period=20, atr_stop=2.0)
        strat, kdf = eng.run()
    """

    def __init__(self, cash=10000, commission=0.001):
        self.cerebro = bt.Cerebro()
        self.cerebro.broker.setcash(cash)
        self.cerebro.broker.setcommission(commission=commission)
        self.cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name='sharpe',
                                 **SHARPE_KWARGS)
        self.cerebro.addanalyzer(bt.analyzers.DrawDown, _name='dd')

    def add_data(self, df):
        """df 需为 pandas DataFrame，index 为 datetime，列含 open/high/low/close/volume"""
        self.df = df
        self.cerebro.adddata(bt.feeds.PandasData(
            dataname=df, timeframe=bt.TimeFrame.Minutes))

    def add_strategy(self, strategy, **kwargs):
        self.cerebro.addstrategy(strategy, **kwargs)

    def run(self):
        """运行回测，返回 (策略实例, 原始 K 线 df)"""
        print(f'起始资金: {self.cerebro.broker.getvalue():.2f}')
        results = self.cerebro.run()
        strat = results[0]
        print(f'结束资金: {self.cerebro.broker.getvalue():.2f}')
        print(f'最大回撤: {strat.analyzers.dd.get_analysis()}')
        print(f'夏普比率: {strat.analyzers.sharpe.get_analysis()}')
        return strat, self.df
