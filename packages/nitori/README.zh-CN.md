# Nitori for sparkle · 第一批组件

这是基于 sparkle 0.3 的独立源码库，不依赖 Python API、C++ 模板或题目策略。只需把本目录放进项目的库映射。它不是 NitoriSTL V4 的等价移植，也不承诺接口兼容。

~~~toml
[libraries]
nitori = "packages/nitori"
~~~

[English](README.md) · [编写和导入库](../../LIBRARIES.md) · [最短可运行示例](../../examples/library.sparkle) · [对拍记录](../../RESULTS.md)

## 选择接口

以下模块按 `import nitori.fenwick` 等形式导入。下标从 0 开始，区间为 **[l,r)**。构造参数 `a` 是具名数组，大小记为 n。操作时间按定长值与 O(1) 策略计；`log n` 在小规模时按至少常数时间计。

| 构造 | 只读 | 修改 | 代价 |
| --- | --- | --- | --- |
| [fenwick.Fenwick(a)](fenwick.sparkle) | `prefix(r)`、`fold(l,r)`、`get(i)` | `add(i,x)`、`set(i,x)` | 建 O(n)，操作 O(log n)，空间 O(n) |
| [difference.RangeAdd(a)](difference.sparkle) | `get(i)` | `add(l,r,x)` | 建 O(n)，操作 O(log n)，空间 O(n) |
| [segment.Seg(a,unit,join)](segment.sparkle) | `fold(l,r)`、`get(i)` | `set(i,x)` | 建 O(n+1)，get 为 O(1)，其余 O(log n)，空间 O(n+1) |
| [lazy.Lazy(a,unit,join,id,act,compose)](lazy.sparkle) | `fold(l,r)` | `set(i,x)`、`apply(l,r,f)` | 建 O(n+1)，操作 O(log n)，空间 O(n+1) |
| [queue.FoldQueue(unit,join)](queue.sparkle) | `size()`、`fold()` | `push(x)`、`pop()` | 均摊 O(1)，单次 pop 最坏 O(n)，空间随历史最大队长线性增长 |
| [dsu.Rollback(n)](dsu.sparkle) | `find(u)`、`same(u,v)`、`size(u)`、`time()` | `merge(u,v)`、`undo()`、`rollback(t)` | 建 O(n)，查找 O(log n)，合并均摊 O(log n)，time、undo 为 O(1)，回退 k 次 O(k+1)，空间 O(n) |

另外 [layout.capacity(n)](layout.sparkle) 返回不小于 n 的最小 2 的幂（0 返回 1）。两棵线段树通过相对导入复用它。容量及树状数组长度限制为 2²⁹，保证内部索引计算适合 int；这个上界不保证机器内存足够。

## 哪些契约要由使用者保证？

**数值结构。** Fenwick 需要 `T(0)`、加减法，适用 int、i64 和模类型。中间结果也不能溢出，尤其是 set 的增量和差分操作。RangeAdd 以从后向前的顺序构造差分，嵌套一个 Fenwick。区间加只改变两个端点，前缀和恢复点值。当前实现显式保留差分数组和树状数组两份 O(n) 存储，不会自动把前者移交给后者。

**保序折叠。** Seg 和 FoldQueue 都只要求 `join(left,right)` 结合，`unit` 是双侧单位元；不要求交换。Seg 的右侧结果要向前拼。队列前栈存从栈顶到栈底的折叠，后栈按入队顺序折叠；每个元素最多从后栈搬到前栈一次。空折叠返回 unit。`pop()` 只删除队首，不返回元素，要求队列非空。

**带标记折叠。** Lazy 额外要求恒等作用 id，以及对于长度 p、q 的摘要 x、y：

~~~text
act(id, x, p) = x
act(compose(f, g), x, p) = act(f, act(g, x, p), p)
act(f, join(x, y), p+q) = join(act(f, x, p), act(f, y, q))
~~~

`compose(newer, older)` 表示先旧后新。完整覆盖的节点摘要已含当前标记，部分查询先按顺序合并子结果，再对**实际交长**应用本层标记，不写回树。空区间 fold 返回 unit，空区间 apply 不修改状态。

[题目策略](../../problems/shared/affine.sparkle) 里 `join(left,right) = compose(right,left)`，因为按数组顺序先做左映射。对比 [区间复合](../../problems/point_set_range_composite.sparkle)、[队列复合](../../problems/queue_operate_all_composite.sparkle) 和 [仿射更新](../../problems/range_affine_range_sum.sparkle)，不要因函数签名相同就把两个次序混用。

**回滚。** 按大小合并，不压缩路径。根被挂接后所属集合大小至少翻倍，因此深度为 O(log n)。历史记录使用动态数组，一次扩容可能搬移 O(n) 个元素。`merge` 返回是否真正合并；冗余合并不压栈，`undo` 撤销最近一次成功合并，必须有历史。`time()` 是当前栈深度，**不是持久化版本号**。只能回到当前历史前缀，退出分支后不能用旧深度找回被丢弃的分支。[动态连通性](../../examples/rollback.sparkle) 只回滚连通性，不回滚答案数组。

## 贡献一个模块

1. 选择一个独立的 `.sparkle` 文件，依赖库内邻居用 `import .name`，仅公开必要的声明与方法。
2. 写明下标、空输入、复杂度、状态归属、是否可交换、是否允许溢出等实际前提。不要把题目标量、模数或策略写进通用容器。
3. 用第二份独立实例、空区间或冗余操作和小规模朴素模型检验，再尝试在多测循环内重建。可参考 [test_modules.py](../../test_modules.py) 与 [verify.py](../../verify.py)。
4. 如果一个新结构需要在编译器里登记它的名字或方法，先找出缺少的通用语言能力，不在后端追加算法分支。
