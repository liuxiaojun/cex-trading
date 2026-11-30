import json
import os


def render_backtest_chart(df, trade_points, path='output/backtest.html', title='Backtest'):
    """
    单策略回测图：ECharts K 线 + 买卖点 + 成交量。
    - df: index 为 datetime，列含 open/high/low/close/volume
    - trade_points: [{'ts': datetime, 'price': float, 'type': 'buy'|'sell'}]
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)

    ohlc = df[['open', 'close', 'low', 'high']].values.tolist()
    dates = df.index.strftime('%Y-%m-%d %H:%M').tolist()
    vols = [[i, df['volume'].iloc[i], 1 if df['close'].iloc[i] >= df['open'].iloc[i] else -1]
            for i in range(len(df))]

    d2i = {d: i for i, d in enumerate(dates)}
    buys, sells = [], []
    for p in trade_points:
        key = p['ts'].strftime('%Y-%m-%d %H:%M')
        idx = d2i.get(key)
        if idx is None:
            for d in dates:
                if d.startswith(key):
                    idx = d2i[d]
                    break
        if idx is None:
            continue
        (buys if p['type'] == 'buy' else sells).append({'value': [idx, p['price']]})

    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
</head><body><div id="main" style="width:100%;height:750px;"></div>
<script>
const dates={json.dumps(dates)}, ohlc={json.dumps(ohlc)}, vols={json.dumps(vols)};
const buys={json.dumps(buys)}, sells={json.dumps(sells)};
const c=echarts.init(document.getElementById('main'));
c.setOption({{
 title:{{text:'{title}'}},
 tooltip:{{trigger:'axis',axisPointer:{{type:'cross'}}}},
 axisPointer:{{link:[{{xAxisIndex:'all'}}]}},
 grid:[{{left:'6%',right:'6%',top:'8%',height:'58%'}},
       {{left:'6%',right:'6%',top:'72%',height:'16%'}}],
 xAxis:[{{type:'category',data:dates,boundaryGap:false,axisLine:{{onZero:false}},splitLine:{{show:false}},min:'dataMin',max:'dataMax'}},
        {{type:'category',gridIndex:1,data:dates,boundaryGap:false,axisLine:{{onZero:false}},axisTick:{{show:false}},splitLine:{{show:false}},axisLabel:{{show:false}},min:'dataMin',max:'dataMax'}}],
 yAxis:[{{scale:true,splitArea:{{show:true}}}},{{scale:true,gridIndex:1,splitNumber:2,axisLabel:{{show:false}},splitLine:{{show:false}}}}],
 dataZoom:[{{type:'inside',xAxisIndex:[0,1],start:70,end:100}},{{type:'slider',xAxisIndex:[0,1],top:'92%',start:70,end:100}}],
 series:[
  {{name:'K线',type:'candlestick',data:ohlc,itemStyle:{{color:'#ef232a',color0:'#14b143',borderColor:'#ef232a',borderColor0:'#14b143'}}}},
  {{name:'买',type:'scatter',data:buys,symbol:'triangle',symbolSize:14,itemStyle:{{color:'#00c853'}},z:10}},
  {{name:'卖',type:'scatter',data:sells,symbol:'triangle',symbolRotate:180,symbolSize:14,itemStyle:{{color:'#d50000'}},z:10}},
  {{name:'成交量',type:'bar',xAxisIndex:1,yAxisIndex:1,data:vols,itemStyle:{{color:p=>p.data[2]>0?'#ef232a':'#14b143'}}}}
 ]
}});
window.addEventListener('resize',()=>c.resize());
</script></body></html>"""
    with open(path, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f'图表已生成: {path}')
