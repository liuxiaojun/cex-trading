import math

import backtrader as bt


class TurtleStrategy(bt.Strategy):
    """
    海龟交易法回测策略：
    - 突破前 entry_period 根最高价 → 做多
    - 跌破前 exit_period 根最低价 或 触发 ATR 止损 → 平多
    - 仓位按 资金 × risk_pct / (atr_stop × ATR) 计算
    """

    params = dict(
        entry_period=20,
        exit_period=10,
        atr_period=20,
        risk_pct=0.01,
        atr_stop=2.0,
        max_position_pct=0.20,
        allow_short=False,
    )

    def __init__(self):
        self.entry_high = bt.indicators.Highest(self.data.high, period=self.p.entry_period)
        self.entry_low  = bt.indicators.Lowest(self.data.low,  period=self.p.entry_period)
        self.exit_high  = bt.indicators.Highest(self.data.high, period=self.p.exit_period)
        self.exit_low   = bt.indicators.Lowest(self.data.low,  period=self.p.exit_period)
        self.atr = bt.indicators.ATR(self.data, period=self.p.atr_period)
        self.order = None
        self.stop_price = None
        self.trade_points = []

    def log(self, txt):
        print(f'[{self.datas[0].datetime.datetime(0)}] {txt}')

    def next(self):
        if self.order:
            return
        price, atr = self.data.close[0], self.atr[0]

        if not self.position:
            # 突破前 entry_period 根最高价（用 [-1] 排除当前未完成 K 线）
            if price > self.entry_high[-1]:
                size = self._calc_size(atr)
                if size > 0:
                    self.order = self.buy(size=size)
                    self.stop_price = price - self.p.atr_stop * atr
                    self.log(f'做多 {size:.6f} @ {price:.2f} 止损 {self.stop_price:.2f}')
        else:
            if self.position.size > 0:
                if price < self.exit_low[-1] or price < self.stop_price:
                    self.order = self.close()
                    self.log(f'平多 @ {price:.2f}')

    def _calc_size(self, atr):
        """风险定仓 + 单笔仓位上限双重约束。

        只按 risk/ATR 计算会算出超过账户现金的仓位，买单被回测引擎以
        Margin 拒单，于是整段回测一笔都不成交、收益恒为 0。
        """
        if atr <= 0:
            return 0
        price = self.data.close[0]
        risk = self.broker.getvalue() * self.p.risk_pct
        risk_size = risk / (self.p.atr_stop * atr)
        cap_size = self.broker.getvalue() * self.p.max_position_pct / price
        return round(min(risk_size, cap_size), 6)

    def notify_order(self, order):
        if order.status == order.Completed:
            dt = self.datas[0].datetime.datetime(0)
            typ = 'buy' if order.isbuy() else 'sell'
            self.trade_points.append({
                'ts': dt,
                'price': order.executed.price,
                'type': typ,
            })
        if order.status in [order.Completed, order.Canceled, order.Margin]:
            self.order = None


class MaCrossStrategy(bt.Strategy):
    """
    双均线回测策略：
    - MA(fast) 上穿 MA(slow) → 做多
    - MA(fast) 下穿 MA(slow) 或 触发百分比止损 → 平多
    - 仓位 = 资金 × position_pct / price
    """

    params = dict(
        fast=10,
        slow=30,
        position_pct=0.10,
        stop_pct=0.03,
    )

    def __init__(self):
        self.ma_fast = bt.indicators.SMA(self.data.close, period=self.p.fast)
        self.ma_slow = bt.indicators.SMA(self.data.close, period=self.p.slow)
        self.crossover = bt.indicators.CrossOver(self.ma_fast, self.ma_slow)
        self.order = None
        self.stop_price = None
        self.trade_points = []

    def log(self, txt):
        print(f'[{self.datas[0].datetime.datetime(0)}] {txt}')

    def next(self):
        if self.order:
            return
        price = self.data.close[0]

        if not self.position:
            if self.crossover > 0:
                size = (self.broker.getvalue() * self.p.position_pct) / price
                size = round(size, 6)
                if size > 0:
                    self.order = self.buy(size=size)
                    self.stop_price = price * (1 - self.p.stop_pct)
                    self.log(f'金叉做多 {size:.6f} @ {price:.2f} 止损 {self.stop_price:.2f}')
        else:
            if self.crossover < 0 or price < self.stop_price:
                self.order = self.close()
                self.log(f'死叉/止损平多 @ {price:.2f}')

    def notify_order(self, order):
        if order.status == order.Completed:
            dt = self.datas[0].datetime.datetime(0)
            typ = 'buy' if order.isbuy() else 'sell'
            self.trade_points.append({
                'ts': dt,
                'price': order.executed.price,
                'type': typ,
            })
        if order.status in [order.Completed, order.Canceled, order.Margin]:
            self.order = None


class GridStrategy(bt.Strategy):
    """
    网格回测策略：
    - 以 anchor_period 均线为锚点，按 step_pct 划分网格层
    - 价格下穿一格 → 买入一格；上穿一格 → 卖出一格
    - 锚点下方最多买 max_levels 格，避免单边下跌把资金打光
    - 每格仓位 = 组合权益 × position_pct / 价格

    与 strategies/grid.py 的层号算法保持一致，保证回测与扫描口径相同。
    """

    params = dict(
        anchor_period=240,
        step_pct=0.005,
        max_levels=10,
        position_pct=0.05,
    )

    def __init__(self):
        self.anchor = bt.indicators.SMA(self.data.close, period=self.p.anchor_period)
        self.order = None
        self.prev_level = None
        self.trade_points = []

    def log(self, txt):
        print(f'[{self.datas[0].datetime.datetime(0)}] {txt}')

    def _level(self, price, anchor):
        step = anchor * self.p.step_pct
        if step <= 0:
            return 0
        return int(math.floor((price - anchor) / step))

    def next(self):
        if self.order:
            return

        anchor = float(self.anchor[0])
        if anchor <= 0:
            return

        price = float(self.data.close[0])
        level = self._level(price, anchor)
        if self.prev_level is None:
            self.prev_level = level
            return
        prev, self.prev_level = self.prev_level, level

        unit = self.broker.getvalue() * self.p.position_pct / price

        if level < prev and level >= -self.p.max_levels:
            size = round(unit, 6)
            if size > 0:
                self.order = self.buy(size=size)
                self.log(f'下穿第 {level} 层 买入 {size:.6f} @ {price:.2f}')
        elif level > prev and self.position.size > 0:
            size = round(min(unit, self.position.size), 6)
            if size > 0:
                self.order = self.sell(size=size)
                self.log(f'上穿第 {level} 层 卖出 {size:.6f} @ {price:.2f}')

    def notify_order(self, order):
        if order.status == order.Completed:
            self.trade_points.append({
                'ts': self.datas[0].datetime.datetime(0),
                'price': order.executed.price,
                'type': 'buy' if order.isbuy() else 'sell',
            })
        if order.status in [order.Completed, order.Canceled, order.Margin]:
            self.order = None
