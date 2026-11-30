# ---- 多策略资金分配 ----
# 权重之和 <= 1，剩余为现金缓冲（防滑点/手续费）
STRATEGY_WEIGHTS = {
    'turtle':   0.60,
    'ma_cross': 0.40,
}
CASH_BUFFER_PCT = 0.10        # 全局保留 10% 现金不动
MAX_TOTAL_EXPOSURE_PCT = 0.90 # 总仓位上限 90%
