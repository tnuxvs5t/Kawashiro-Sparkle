# Kawashiro Sparkle 0.3 · 算法竞赛实验语言

把算法写在 `.sparkle` 文件里，生成可独立编译的 C++23。**编译器提供语言机制；数据结构是普通用户库；题目的代数策略由解题者提供。** 这三层可以分别替换。

[English](README.md) · [写自己的库](LIBRARIES.md) · [Nitori for Sparkle](packages/nitori/README.zh-CN.md) · [语言与调度](DESIGN.md) · [测试与复现](RESULTS.md)

## 从两个独立实例开始

需要 Python 3.11+ 和支持 C++23 的编译器，Python 侧只用标准库。在本目录执行：

~~~bash
printf '4 1 2 3 4\n' | python3 -B sparkle.py examples/library.sparkle --run --deps --check
# stdout: 17 11 1
~~~

[完整源码](examples/library.sparkle)：

~~~text
import nitori.fenwick as fw
import nitori.difference as diff

read n, a[n]: i64
require n > 0
var points = fw.Fenwick(a)
var ranges = diff.RangeAdd(a)
points.add(0, 7)
ranges.add(0, n, 10)
print points.fold(0, n), ranges.get(0), a[0]
~~~

两棵结构从同一个输入构造。第一棵总和是 10+7，第二棵首项是 1+10，输入仍为 1。第二个模块内部也导入树状数组；`--deps` 中只出现一次该模块，但两个实例不共享可变状态。

- **要写库**：在 [sparkle.toml](sparkle.toml) 注册一个目录；新增模块只需新建源码文件，不用逐个登记算法。
- **要移植编译器**：带走 [sparkle.py](sparkle.py) 和 [sparklec/](sparklec/)，保留目录结构。库按需另放，不构建压缩版或单文件版编译器。
- **要交题**：生成的 C++ 是单个翻译单元，不依赖 Python、库源码路径或外部头文件包。这与打包编译器是两回事。使用工具前请确认比赛规则。
- **从 0.2 迁移**：原内建 `seg(...)` / `lazyseg(...)` 改为导入 `nitori.segment` / `nitori.lazy` 后使用 `segment.Seg(...)` / `lazy.Lazy(...)`。没有暗中自动导入的兼容分支。

~~~bash
python3 -B sparkle.py problems/range_affine_range_sum.sparkle --deps -o main.cpp
g++ -std=c++23 -O2 main.cpp -o main
printf '3 2\n1 2 3\n0 0 2 2 1\n1 0 3\n' | ./main
# 3+5+3 = 11
~~~

## 一份策略，三道题

[contest.affine](problems/shared/affine.sparkle) 固定了题目所需的模数、仿射映射记录及两种复合次序。它与 Nitori 是两个独立的本地库，互不导入。只有入口文件负责选择并组合它们。

| 程序 | 算法在哪一层 |
| --- | --- |
| [队列函数复合](problems/queue_operate_all_composite.sparkle) | `FoldQueue` 只负责双栈的顺序；传入 `af.join` |
| [单点修改、区间函数复合](problems/point_set_range_composite.sparkle) | `Seg` 用同一个 `af.join` 保序合并 |
| [区间仿射、区间和](problems/range_affine_range_sum.sparkle) | `Lazy` 使用 `af.plus`、`af.act`、`af.compose`，新标记作用于旧标记之后 |
| [离线动态连通性](examples/rollback.sparkle) | DFS 在入口；`Rollback` 只管连通性和历史栈 |
| [最短路](problems/shortest_path.sparkle) · [LIS](problems/longest_increasing_subsequence.sparkle) · [Z 函数](problems/zalgorithm.sparkle) · [模卷积](problems/convolution_mod.sparkle) | 都可以只用语言本身，不导入任何库 |

## 先做一个能看出区别的实验

只有一件物品，重 2、价值 3，背包容量 4。只用一次答案是 3，允许重复则是 6。**差别不在公式，而在公式读的是哪一轮。**

~~~text
# 01 背包：整行使用进入 step 时的值
step dp[c in w ..< cap + 1] = max(dp[c], dp[c-w] + v)

# 完全背包：顺序执行，能看见本轮已经写过的值
for c in w ..< cap + 1:
    dp[c] = max(dp[c], dp[c-w] + v)
~~~

以下命令使用 Bash。

~~~bash
for name in knapsack unbounded; do
    python3 sparkle.py examples/$name.sparkle --explain -o "$name.cpp"
    g++ -std=c++23 -O2 "$name.cpp" -o "$name"
    printf '1 4\n2 3\n' | "./$name"
done
# 标准输出依次是 3 和 6。调度说明走标准错误。
~~~

也可以只执行 `python3 sparkle.py examples/dfs.sparkle`，把生成物写到标准输出。这里不提供自动在线提交；实际参赛时需先确认规则允许使用自己的代码生成工具。

## 把优化当作可检查的选择

~~~bash
python3 sparkle.py examples/knapsack.sparkle --reference --check -o ref.cpp
python3 sparkle.py examples/knapsack.sparkle --explain -o fast.cpp
diff -u ref.cpp fast.cpp
~~~

| 开关 | 作用 |
| --- | --- |
| 默认 | 只在可证明单向覆盖安全时接受裸 `step`；`step[K]` 另允许最多 K 个待写槽。普通下标走 `[]`。 |
| `--reference` | 对同一批合法程序，`step` 先复制整个目标数组，再读旧写新并交换。方便定位调度错误，**不会**让未通过检查的程序合法化。 |
| `--check` | 检查下标并输出源行号映射；搭配 `--run` 时另开 UBSan。仅生成 C++ 时需自己传 sanitizer 编译选项。 |
| `--run` | 使用 `CXX` 指定的编译器（默认 g++）临时构建并运行，仅运行可信源程序。 |
| `--explain` | 报告每个 `step` 的方向和显式 `copy`，不声称推导整段程序的复杂度。 |
| `--lib NAME=PATH` | 显式添加本地库根，可重复使用；不覆盖项目中的不同路径。 |
| `--deps` | 按依赖在先的顺序向 stderr 输出模块名及物理路径，不污染程序输出。 |

## 八个独立实验

| 程序 | 输入和输出 | 要验证的设计 |
| --- | --- | --- |
| [01 背包](examples/knapsack.sparkle) | `n cap`，其后 n 对正重量和价值；最大价值，允许空选 | 左侧依赖自动降序 |
| [完全背包](examples/unbounded.sparkle) | 同上，物品可重复 | 普通循环不被重排 |
| [DFS](examples/dfs.sparkle) | `n m`，其后 m 条 0-based 有向边；从 0 出发，每行输出一个先序顶点 | `where` 逐项实时判定 |
| [FHQ 合并](examples/fhq.sparkle) | n 和 n 个优先级；输出根编号，再按 1..n 输出左右儿子和大小 | 原地写节点池；不靠传回整个池模拟更新 |
| [蝶形](examples/butterfly.sparkle) | q 和 q 组 `a b w`；输出 `a+b*w` 与 `a-b*w` 对 998244353 的标准剩余 | 模数进入类型；这里只是一个蝶形，不是完整 NTT |
| [邻域更新](examples/neighbor.sparkle) | n > 0 和 n 个数；输出两轮更新后的每个元素 | 读右侧时升序；双向读取时显式复制 |
| [行走计数](examples/walks.sparkle) | n、步数、起点，逐行输出到各点的走法数 | 一个待写槽与整行复制对照 |
| [离线动态连通性](examples/rollback.sparkle) | n、时间数、边数、问数；随后是 (u,v,l,r) 和 (t,u,v) | 回滚并查集，不回滚已填的答案 |

更多见[复现命令与已知边界](RESULTS.md)。所有题例仅做本地验证，没有在线提交。
