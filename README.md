<p align="center">
  <img src="docs/banner.svg" width="100%" alt="Kawashiro Sparkle — Write the recurrence. Inspect the loop.">
</p>

<p align="center">
  <strong>An experimental language for competitive programming that compiles to standalone C++23.</strong>
</p>

<p align="center">
  <code>v0.3</code> &nbsp;·&nbsp; <code>Python 3.11+</code> &nbsp;·&nbsp; <code>No pip dependencies</code>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> &nbsp; / &nbsp;
  <a href="#the-same-recurrence-two-different-answers">The language</a> &nbsp; / &nbsp;
  <a href="packages/nitori/README.md">Nitori</a> &nbsp; / &nbsp;
  <a href="#problem-gallery">Problems</a> &nbsp; / &nbsp;
  <a href="README.zh-CN.md">简体中文</a>
</p>

## Quick start

Clone the repository and run a 0/1 knapsack solution. You need Python 3.11 or newer and a C++23 compiler. The examples below use Bash and G++.

~~~bash
git clone https://github.com/tnuxvs5t/Kawashiro-Sparkle.git
cd Kawashiro-Sparkle
printf '1 4\n2 3\n' | python3 sparkle.py examples/knapsack.sparkle --run
# 3
~~~

To inspect the generated code, emit a single translation unit instead:

~~~bash
python3 sparkle.py examples/knapsack.sparkle --explain -o main.cpp
g++ -std=c++23 -O2 main.cpp -o main
printf '1 4\n2 3\n' | ./main
# 3
~~~

The generated file needs only the C++ standard library. You can move it out of the checkout, read it, or compile it on another machine. Use `--run` only with trusted source, and check your contest's rules before using a code generator.

## The same recurrence, two different answers

One item weighs **2**, is worth **3**, and fits twice in a knapsack of capacity **4**. Can you take it twice? In Sparkle, the answer depends on which version of the array you read.

**0/1 knapsack · answer 3** — a `step` reads the state at the start of the update.

~~~text
read n, cap
require cap >= 0
var dp = array(cap + 1, i64(0))
repeat n:
    read w, v: i64
    require w > 0
    step dp[c in w ..< cap + 1] = max(dp[c], dp[c-w] + v)
print dp[cap]
~~~

**Unbounded knapsack · answer 6** — replace the `step` with an ordinary loop. Each iteration sees earlier writes.

~~~text
    for c in w ..< cap + 1:
        dp[c] = max(dp[c], dp[c-w] + v)
~~~

At capacity 4, the first program reads the **old** `dp[2] = 0`. The second reads the **new** `dp[2] = 3`. The compiler uses the positive-weight check to prove that a descending loop preserves the first program's semantics without copying the array.

[Compare the 0/1 solution](examples/knapsack.sparkle) · [Unbounded solution](examples/unbounded.sparkle) · [Scheduling rules](sparklec/schedule.py)

### When neither direction works

A walk on a line reads both neighbors from the previous tick. Updating in either direction would overwrite a value that is still needed.

~~~text
step[1] ways[i in 1 ..< n+1] = ways[i-1] + ways[i+1]
~~~

The `1` permits **one pending result**. Compute the next result before committing the previous one. If the compiler cannot prove a schedule within the requested budget, it rejects the update rather than silently allocating a second array. Use `--reference` to compare an accepted program with an explicit copy.

[Run the complete walk example](examples/walks.sparkle) · [Read the rolling buffer](sparklec/runtime/roll.hpp)

## Libraries written in Sparkle

[Nitori for Sparkle](packages/nitori/README.md) is a collection of ordinary source modules. The compiler understands modules, types, components and write permissions. It has no built-in names for segment trees or Fenwick trees.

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

~~~bash
printf '4 1 2 3 4\n' | python3 sparkle.py examples/library.sparkle --run --deps
# stdout: 17 11 1
~~~

The first structure now sums to **17**, the second starts at **11**, and the input still starts at **1**. Both structures use the same Fenwick module, but they own separate state.

**Write your own library.** Map a name to a local directory in [`sparkle.toml`](sparkle.toml), then add a `.sparkle` file. No compiler change or registry entry is needed.

~~~toml
[libraries]
lab = "lib"
~~~

`lib/stats.sparkle`:

~~~text
pub component Counter[T](start: T):
    var value = start
    pub fn add(delta: T) writes value:
        value += delta
    pub fn get() -> T = value
~~~

`main.sparkle`:

~~~text
import lab.stats as stats

var score = stats.Counter(10)
score.add(5)
print score.get()
~~~

Only `pub` declarations cross a module boundary. The field `value` stays private. A function that mutates an outer `score` declares `writes score`, not the name of its private field. Binding the instance with `let` instead of `var` makes the call to `add` a compile-time error.

## Problem gallery

Three of these programs share [one affine-map module](problems/shared/affine.sparkle). The queue and segment tree compose functions in left-to-right order. The lazy tree composes updates in time order. The distinction lives in the source, not in the compiler.

| Problem | What to look for |
| :--- | :--- |
| [Queue Operate All Composite](problems/queue_operate_all_composite.sparkle) | Two stacks with a noncommutative fold |
| [Point Set Range Composite](problems/point_set_range_composite.sparkle) | Left and right accumulators that preserve order |
| [Range Affine Range Sum](problems/range_affine_range_sum.sparkle) | Length-aware actions and read-only lazy queries |
| [Offline dynamic connectivity](examples/rollback.sparkle) | Roll back the partition, keep the answers |
| [Shortest path](problems/shortest_path.sparkle) | Adjacency lists, a min-heap and path reconstruction |
| [Longest increasing subsequence](problems/longest_increasing_subsequence.sparkle) | Binary search and index recovery |
| [Z algorithm](problems/zalgorithm.sparkle) | Byte indexing and short-circuit bounds checks |
| [Convolution modulo 998244353](problems/convolution_mod.sparkle) | One in-place transform reused through explicit array borrowing |

## Compiler guide

| Option | Effect |
| :--- | :--- |
| `-o main.cpp` | Write standalone C++23. Without `-o` or `--run`, code goes to stdout. |
| `--run` | Build in a temporary directory with `CXX` (default: `g++`) and run with standard input. |
| `--check` | Emit bounds checks and source locations. With `--run`, also enable UBSan. |
| `--explain` | Report the schedule and explicit copies on stderr. |
| `--reference` | Lower accepted `step` updates to a separate result buffer for comparison. |
| `--lib name=path` | Add a local package root. May be repeated. |
| `--deps` | List loaded modules in dependency order on stderr. |

The compiler lives in [`sparklec/`](sparklec/). Start with the [build driver](sparklec/compiler.py), then follow [module resolution](sparklec/modules.py), [component specialization](sparklec/components.py), [type and effect checking](sparklec/lowering.py) and [C++ emission](sparklec/backend.py).

<details>
<summary><strong>Reproduce the local checks</strong></summary>

~~~bash
python3 -B test_modules.py
python3 -B verify.py --check
python3 -B test.py --check
python3 -B verify.py --reference windows convolution
~~~

The [module tests](test_modules.py) create independent packages in temporary directories. They check visibility, imports, generic instances, borrowing, nested effects and relocation. The [problem tests](verify.py) compare compiled programs with independent reference implementations.

[Recorded test output](evidence/v03-full.log) · [Large-input runs](evidence/v03-large.log) · [Test methodology in Chinese](RESULTS.md)

</details>

## Project status

**Experimental, v0.3.** Generic components are specialized at each construction site. They cannot yet be passed around as ordinary values. The compiler checks policy signatures, not associativity or other algebraic laws. Integer overflow and recursion depth remain the programmer's responsibility.

The examples have been tested locally, not submitted to an online judge. Compiler diagnostics and the longer design notes are currently in Chinese.

[Language design · 中文](DESIGN.md) &nbsp; / &nbsp; [Library authoring · 中文](LIBRARIES.md) &nbsp; / &nbsp; [Validation · 中文](RESULTS.md)
