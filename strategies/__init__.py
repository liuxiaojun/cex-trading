from .turtle import turtle_signal, job_turtle_scan
from .ma_cross import ma_signal, job_ma_scan
from .grid import grid_signal, job_grid_scan

# 策略名 → 扫描任务，main.py 按 ENABLED_STRATEGIES 动态注册
STRATEGY_SCANNERS = {
    'turtle': job_turtle_scan,
    'ma_cross': job_ma_scan,
    'grid': job_grid_scan,
}

# 策略名 → 单次信号函数，回测/测试可直接调用
STRATEGY_SIGNAL_FUNCS = {
    'turtle': turtle_signal,
    'ma_cross': ma_signal,
    'grid': grid_signal,
}
