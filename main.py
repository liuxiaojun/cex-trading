from strategy_turtle import job_turtle_scan
from strategy_ma import job_ma_scan

def main():
    preflight()
    scheduler = BlockingScheduler(timezone='Asia/Shanghai')
    scheduler.add_job(job_fetch_all, CronTrigger(second=0))

    if 'turtle' in config.ENABLED_STRATEGIES:
        scheduler.add_job(job_turtle_scan, CronTrigger(second=5))
    if 'ma_cross' in config.ENABLED_STRATEGIES:
        scheduler.add_job(job_ma_scan, CronTrigger(second=7))   # 错开 2 秒

    scheduler.add_job(execute_pending_signals, CronTrigger(second=10))
    scheduler.add_job(check_stops, IntervalTrigger(seconds=10))
    ...
