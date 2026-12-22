"""Proof obligations for a one-dimensional simultaneous update."""
import ast

from .syntax import Diagnostic


def choose_schedule(x, dst, idx, budget, nonnegative_names):
    # We need the read of a cell to precede its overwrite. For old[i-d]
    # the larger index must go first. We deliberately never guess a sign.
    def is_index(y):
        return isinstance(y, ast.Name) and y.id == idx

    def nonnegative(y):
        return ((isinstance(y, ast.Constant) and type(y.value) is int and y.value >= 0)
                or (isinstance(y, ast.Name) and y.id in nonnegative_names))

    # For an ascending pass delay each store by the greatest left
    # distance. A descending pass is symmetric. None = no static bound.
    reach = {-1: 0, 1: 0}
    for sub in ast.walk(x):
        if not (isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name)
                and sub.value.id == dst):
            continue
        k = sub.slice
        if is_index(k):
            continue
        if (isinstance(k, ast.BinOp) and is_index(k.left)
                and isinstance(k.op, (ast.Add, ast.Sub)) and nonnegative(k.right)):
            sign = -1 if isinstance(k.op, ast.Sub) else 1
            if not isinstance(k.right, ast.Constant):
                reach[sign] = None
            elif reach[sign] is not None:
                reach[sign] = max(reach[sign], k.right.value)
        else:
            raise Diagnostic(f'step 无法证明 {dst}[{ast.unparse(k)}] 的偏移方向；'
                      '用 require 证明不可变偏移非负，或显式 copy')
    plans = [(d, side == 1) for side, d in reach.items() if d is not None]
    if not plans:
        raise Diagnostic('step 左右偏移都没有静态上界；请显式 copy 或另写缓冲')
    delay, reverse = min(plans)
    if delay > budget:
        hint = f'可写 step[{delay}] 或显式 copy' if delay <= 64 else '请显式 copy 或另写缓冲'
        raise Diagnostic(f'step 同时读取左右旧值，当前单向方案需要 {delay} 个延迟槽；{hint}')
    return reverse, delay
