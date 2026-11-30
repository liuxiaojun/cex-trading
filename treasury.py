"""带单账户资金归集。

规则：带单账户（U 本位合约钱包）的**可用余额**超过 TRANSFER_KEEP_USDT 时，
把超出部分自动划转到资金账户（Funding），合约账户始终留 TRANSFER_KEEP_USDT。

安全约定：
- 默认干跑：TRANSFER_DRY_RUN = True 时只记录 + 推送，不真正动钱。
- 只划「可用余额」(free)，已占用保证金不动，避免影响持仓保证金率。
- 低于 TRANSFER_MIN_AMOUNT 不操作，避免碎钱反复调接口。
- 每次判定都落库 asset_transfers，便于对账和事后审计。
- 任何异常只记录并推送，不抛给调度器。
"""
import math

from sqlalchemy import text

import config
from db import engine
from futures_tracker import get_exchange
from lark_notify import notify_error, send_lark

# 币安统一划转类型：U 本位合约 → 资金账户。
# 注意 ccxt 的 accountsByType 里没有 'future'，只有 'linear'/'swap'，
# 传错会拼出 UMFUTURE_FUNDING 之外的类型，所以这里显式指定 type。
TRANSFER_TYPE = 'UMFUTURE_FUNDING'
FROM_ACCOUNT = 'linear'    # ccxt 账户名，映射为 UMFUTURE
TO_ACCOUNT = 'funding'     # 映射为 FUNDING


def _free_usdt(balance):
    """合约钱包可用余额（不含已占用保证金）"""
    free = balance.get('free') or {}
    try:
        return float(free.get('USDT') or 0)
    except (TypeError, ValueError):
        return 0.0


def _floor2(amount):
    """向下取两位小数，避免转出金额大于可用余额"""
    return math.floor(amount * 100) / 100


def _record(asset, amount, before, status, tran_id=None, error=None):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO asset_transfers
                (asset, amount, from_account, to_account, balance_before,
                 status, tran_id, error)
            VALUES
                (:asset, :amount, :from_account, :to_account, :before,
                 :status, :tran_id, :error)
        """), {
            'asset': asset,
            'amount': amount,
            'from_account': 'UMFUTURE',
            'to_account': 'FUNDING',
            'before': before,
            'status': status,
            'tran_id': tran_id,
            'error': (error or '')[:255] or None,
        })


def sweep_once():
    """执行一次余额检查 + 划转判定"""
    if not config.TRANSFER_ENABLED:
        return None

    ex = get_exchange()
    if ex is None:
        return None

    asset = config.TRANSFER_ASSET
    try:
        balance = ex.fetch_balance()
        free = _free_usdt(balance)
        excess = free - config.TRANSFER_KEEP_USDT

        if excess <= 0:
            return {'action': 'skip', 'free': free,
                    'reason': f'可用 {free:.2f} ≤ 保留额度 {config.TRANSFER_KEEP_USDT:.2f}'}

        amount = _floor2(excess)
        if amount < config.TRANSFER_MIN_AMOUNT:
            return {'action': 'skip', 'free': free,
                    'reason': f'可转 {amount:.2f} < 最小划转额 {config.TRANSFER_MIN_AMOUNT:.2f}'}

        if config.TRANSFER_DRY_RUN:
            _record(asset, amount, free, 'dry_run')
            print(f'[Treasury][干跑] 可用 {free:.2f}，计划转出 {amount:.2f} {asset} '
                  f'→ 资金账户（保留 {config.TRANSFER_KEEP_USDT:.2f}）')
            send_lark('💰 资金归集·干跑',
                      f'- 合约可用余额：`{free:.2f} {asset}`\n'
                      f'- 计划转出：**{amount:.2f} {asset}** → 资金账户\n'
                      f'- 保留额度：`{config.TRANSFER_KEEP_USDT:.2f} {asset}`\n'
                      f'- 说明：TRANSFER_DRY_RUN=True，本次未实际划转',
                      'grey')
            return {'action': 'dry_run', 'amount': amount, 'free': free}

        result = ex.transfer(asset, amount, FROM_ACCOUNT, TO_ACCOUNT,
                             {'type': TRANSFER_TYPE})
        tran_id = str(result.get('id') or result.get('tranId') or '')
        _record(asset, amount, free, 'success', tran_id=tran_id)
        print(f'[Treasury] 已转出 {amount:.2f} {asset} → 资金账户, tranId={tran_id}')
        send_lark('💰 资金归集完成',
                  f'- 合约可用余额：`{free:.2f} {asset}`\n'
                  f'- 已转出：**{amount:.2f} {asset}** → 资金账户\n'
                  f'- 保留额度：`{config.TRANSFER_KEEP_USDT:.2f} {asset}`\n'
                  f'- 划转单号：`{tran_id or "N/A"}`',
                  'green')
        return {'action': 'transferred', 'amount': amount, 'free': free}

    except Exception as e:
        msg = f'{type(e).__name__}: {e}'
        print(f'[Treasury] 资金归集失败: {msg}')
        try:
            _record(asset, 0, 0, 'failed', error=msg)
        except Exception as db_err:
            print(f'[Treasury] 失败记录入库也失败: {db_err}')
        notify_error('treasury', msg)
        return {'action': 'failed', 'error': msg}


def job_sweep():
    """调度入口：异常不外抛"""
    try:
        sweep_once()
    except Exception as e:
        print(f'[Treasury] 任务异常: {type(e).__name__}: {e}')
