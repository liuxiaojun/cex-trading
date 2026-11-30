import backtrader as bt
import json
import os
import config
from backtest.engine import SHARPE_KWARGS
from backtest.strategies import TurtleStrategy, MaCrossStrategy


class EquityRecorder(bt.Analyzer):
    """记录每根 K 线的组合总权益，用于画权益曲线"""

    def start(self):
        self.values = []
        self.dates = []

    def next(self):
        self.values.append(self.strategy.broker.getvalue())
        self.dates.append(self.strategy.datas[0].datetime.datetime(0))

    def get_analysis(self):
        return {'dates': self.dates, 'values': self.values}


def run_single(df, strategy_cls, **params):
    """跑单个策略，返回权益曲线、买卖点、回撤、夏普"""
    cerebro = bt.Cerebro()
    cerebro.broker.setcash(10000)
    cerebro.broker.setcommission(commission=0.001)
    cerebro.adddata(bt.feeds.PandasData(
        dataname=df, timeframe=bt.TimeFrame.Minutes))
    cerebro.addstrategy(strategy_cls, **params)
    cerebro.addanalyzer(EquityRecorder, _name='equity')
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name='dd')
    cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name='sharpe', **SHARPE_KWARGS)

    strat = cerebro.run()[0]
    eq = strat.analyzers.equity.get_analysis()
    return {
        'dates': eq['dates'],
        'values': eq['values'],
        'trade_points': strat.trade_points,
        'dd': strat.analyzers.dd.get_analysis(),
        'sharpe': strat.analyzers.sharpe.get_analysis(),
        'final': cerebro.broker.getvalue(),
    }


def compare(df, out='output/compare.html'):
    """
    双策略对比回测：
    - 上方 K 线 + 两策略买卖点（不同颜色/形状）
    - 下方两条权益曲线
    """
    turtle = run_single(
        df, TurtleStrategy,
        entry_period=config.ENTRY_PERIOD,
        exit_period=config.EXIT_PERIOD,
        atr_stop=config.ATR_STOP,
    )
    ma = run_single(
        df, MaCrossStrategy,
        fast=config.MA_FAST, slow=config.MA_SLOW,
        position_pct=config.MA_POSITION_PCT,
        stop_pct=config.MA_STOP_PCT,
    )

    print(f"海龟   最终权益: {turtle['final']:.2f}, "
          f"夏普: {turtle['sharpe'].get('sharperatio')}, "
          f"回撤: {turtle['dd']['max']['drawdown']:.2f}%")
    print(f"双均线 最终权益: {ma['final']:.2f}, "
          f"夏普: {ma['sharpe'].get('sharperatio')}, "
          f"回撤: {ma['dd']['max']['drawdown']:.2f}%")

    _render_compare_chart(df, turtle, ma, out)
    return turtle, ma


def _render_compare_chart(df, turtle, ma, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)

    dates = [d.strftime('%Y-%m-%d %H:%M') for d in turtle['dates']]
    ohlc = df[['open', 'close', 'low', 'high']].values.tolist()

    d2i = {d: i for i, d in enumerate(dates)}

    def map_points(points):
        out = []
        for p in points:
            key = p['ts'].strftime('%Y-%m-%d %H:%M')
            idx = d2i.get(key)
            if idx is not None:
                out.append({'value': [idx, p['price']]})
        return out

    tb = map_points([p for p in turtle['trade_points'] if p['type'] == 'buy'])
    ts = map_points([p for p in turtle['trade_points'] if p['type'] == 'sell'])
    mb = map_points([p for p in ma['trade_points'] if p['type'] == 'buy'])
    ms = map_points([p for p in ma['trade_points'] if p['type'] == 'sell'])

    # 两策略 K 线根数一致，截断对齐
    n = min(len(turtle['values']), len(ma['values']))
    turtle_eq = turtle['values'][:n]
    ma_eq = ma['values'][:n]
    eq_dates = dates[:n]

    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
</head><body>
<div id="main" style="width:100%;height:900px;"></div>
<script>
const dates={json.dumps(eq_dates)};
const ohlc={json.dumps(ohlc)};
const turtleEq={json.dumps(turtle_eq)};
const maEq={json.dumps(ma_eq)};
const tb={json.dumps(tb)}, ts={json.dumps(ts)};
const mb={json.dumps(mb)}, ms={json.dumps(ms)};

const c=echarts.init(document.getElementById('main'));
c.setOption({{
  title:[
    {{text:'双策略回测对比',left:'center'}},
    {{text:'K线 + 买卖点',left:'6%',top:'6%',textStyle:{{fontSize:12}}}},
    {{text:'权益曲线',left:'6%',top:'56%',textStyle:{{fontSize:12}}}}
  ],
  tooltip:{{trigger:'axis',axisPointer:{{type:'cross'}}}},
  legend:{{top:'3%',data:['海龟买','海龟卖','双均线买','双均线卖','海龟权益','双均线权益']}},
  axisPointer:{{link:[{{xAxisIndex:'all'}}]}},
  grid:[
    {{left:'6%',right:'6%',top:'10%',height:'42%'}},
    {{left:'6%',right:'6%',top:'60%',height:'30%'}}
  ],
  xAxis:[
    {{type:'category',data:dates,boundaryGap:false,axisLine:{{onZero:false}},splitLine:{{show:false}},min:'dataMin',max:'dataMax'}},
    {{type:'category',gridIndex:1,data:dates,boundaryGap:false,axisLine:{{onZero:false}},splitLine:{{show:false}},min:'dataMin',max:'dataMax'}}
  ],
  yAxis:[
    {{scale:true,splitArea:{{show:true}}}},
    {{scale:true,gridIndex:1,splitLine:{{show:true}}}}
  ],
  dataZoom:[
    {{type:'inside',xAxisIndex:[0,1],start:60,end:100}},
    {{type:'slider',xAxisIndex:[0,1],top:'93%',start:60,end:100}}
  ],
  series:[
    {{name:'K线',type:'candlestick',data:ohlc,
      itemStyle:{{color:'#ef232a',color0:'#14b143',borderColor:'#ef232a',borderColor0:'#14b143'}}}},
    {{name:'海龟买',type:'scatter',data:tb,symbol:'triangle',symbolSize:12,itemStyle:{{color:'#00c853'}},z:10}},
    {{name:'海龟卖',type:'scatter',data:ts,symbol:'triangle',symbolRotate:180,symbolSize:12,itemStyle:{{color:'#d50000'}},z:10}},
    {{name:'双均线买',type:'scatter',data:mb,symbol:'circle',symbolSize:10,itemStyle:{{color:'#2196f3'}},z:10}},
    {{name:'双均线卖',type:'scatter',data:ms,symbol:'circle',symbolSize:10,itemStyle:{{color:'#ff9800'}},z:10}},
    {{name:'海龟权益',type:'line',xAxisIndex:1,yAxisIndex:1,data:turtleEq,smooth:true,
      lineStyle:{{width:2,color:'#00c853'}},showSymbol:false}},
    {{name:'双均线权益',type:'line',xAxisIndex:1,yAxisIndex:1,data:maEq,smooth:true,
      lineStyle:{{width:2,color:'#2196f3'}},showSymbol:false}}
  ]
}});
window.addEventListener('resize',()=>c.resize());
</script></body></html>"""
    with open(path, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f'对比图已生成: {path}')
