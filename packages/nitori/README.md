# Nitori for Sparkle

Six data structures written in [Kawashiro Sparkle](../../README.md). Each module is an ordinary source file. Copy this directory into another project, map it to a local package name, and import only what you need.

[简体中文](README.zh-CN.md) · [Runnable example](../../examples/library.sparkle) · [Contract tests](../../test_modules.py)

## Getting started

In `sparkle.toml`, set the path relative to that file:

~~~toml
[libraries]
nitori = "packages/nitori"
~~~

~~~text
import nitori.fenwick as fw

read n, a[n]: i64
var bit = fw.Fenwick(a)
print bit.fold(0, n)
~~~

Indices are zero-based. All ranges are half-open: **[left, right)**. Constructors borrow named arrays only while building their own state. Mutating a structure does not change the original array.

## Choose a component

The table assumes fixed-size values and constant-time policies. The two segment trees also support empty arrays.

| Module and constructor | Read operations | Mutating operations | Cost |
| :--- | :--- | :--- | :--- |
| [`fenwick.Fenwick(a)`](fenwick.sparkle) | `prefix(r)`, `fold(l,r)`, `get(i)` | `add(i,d)`, `set(i,x)` | Linear build, logarithmic operations |
| [`difference.RangeAdd(a)`](difference.sparkle) | `get(i)` | `add(l,r,d)` | Linear build, logarithmic operations |
| [`segment.Seg(a,unit,join)`](segment.sparkle) | `fold(l,r)`, `get(i)` | `set(i,x)` | Linear build, constant-time get, logarithmic fold and set |
| [`lazy.Lazy(a,unit,join,id,act,compose)`](lazy.sparkle) | `fold(l,r)` | `apply(l,r,f)`, `set(i,x)` | Linear build, logarithmic operations |
| [`queue.FoldQueue(unit,join)`](queue.sparkle) | `size()`, `fold()` | `push(x)`, `pop()` | Amortized constant time; a single pop may be linear |
| [`dsu.Rollback(n)`](dsu.sparkle) | `find(u)`, `same(u,v)`, `size(u)`, `time()` | `merge(u,v)`, `undo()`, `rollback(t)` | Logarithmic find, amortized logarithmic merge, constant-time undo |

The array-based structures use linear space. Queue storage follows the largest queue reached, and the rollback history stores only successful merges. [`layout.capacity(n)`](layout.sparkle) rounds up to a power of two, returning 1 for zero. The Fenwick and tree implementations limit the input length to 2²⁹ for index arithmetic; actual memory limits can be much lower.

## Contracts that the type checker cannot prove

**Numeric updates.** Fenwick needs `T(0)`, addition and subtraction. Use `int`, `i64` or a modular type, and account for intermediate values such as `new - old`. RangeAdd keeps a difference array and builds a separate Fenwick instance over it. The current implementation retains both arrays.

**Ordered folds.** `join(left, right)` must be associative and have `unit` as a two-sided identity. Commutativity is not required. Empty folds return the identity. The queue preserves input order when it reverses its back stack. Its `pop()` removes the first element without returning it and requires a nonempty queue.

**Lazy actions.** For summaries `x` and `y` of widths `p` and `q`, the policies must satisfy:

~~~text
act(id, x, p) = x
act(compose(f, g), x, p) = act(f, act(g, x, p), p)
act(f, join(x, y), p+q) = join(act(f, x, p), act(f, y, q))
~~~

`compose(newer, older)` applies the older update first. A fully covered node already includes its own tag. A partial query combines children before applying the pending tag to the actual overlap width. Queries do not push tags or mutate the tree.

For affine maps, the left map is applied first, so `join(left, right) = compose(right, left)`. Compare the [shared policy](../../problems/shared/affine.sparkle) with [range composition](../../problems/point_set_range_composite.sparkle) and [range updates](../../problems/range_affine_range_sum.sparkle).

**Rollback.** The disjoint-set structure uses union by size without path compression. A redundant `merge` returns false and creates no history entry. `time()` is a stack depth, **not a persistent version ID**. Rolling back k successful merges costs O(k + 1). See [offline dynamic connectivity](../../examples/rollback.sparkle) for the save, recurse and restore pattern.

## Adding a module

Use relative imports such as `import .fenwick as fw` inside the package. Keep state private and declare only the methods you intend to export with `pub fn`. Add a small independent oracle, include a second instance, and test empty ranges or redundant updates where relevant. No change to the compiler is required.
