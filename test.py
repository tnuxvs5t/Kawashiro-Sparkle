"""Reproducible semantic tests. Only code produced in a temporary directory is run."""
from pathlib import Path
from random import Random
import argparse
import os
import subprocess as sp
import tempfile
from textwrap import dedent
from sparklec import Compiler, Diagnostic

BASE = Path(__file__).resolve().parent
SEED = 12022
rng = Random(SEED)
P = 998244353
counts = {}


def build(folder, name, checked, source=None, reference=False):
    if source is None:
        source = (BASE / 'examples' / (name + '.sparkle')).read_text(encoding='utf8')
    c = Compiler(checked, reference)
    cpp = c.compile(source)
    if reference:
        assert 'sparkle_next' in cpp and '.swap(sparkle_next)' in cpp
        name += '_ref'
    if name == 'knapsack':
        assert '--c;' in cpp and cpp.count('std::vector<') == 1
        assert '降序' in c.notes[0]
    if name == 'neighbor':
        assert len(c.notes) == 2 and '升序' in c.notes[0] and '显式复制' in c.notes[1]
    if name == 'fhq':
        assert 'pull(a);' in cpp and 'sparkle_self(sparkle_self,' in cpp and 'std::function' not in cpp
    path = folder / (name + '.cpp')
    path.write_text(cpp, encoding='utf8')
    cmd = [os.environ.get('CXX', 'g++'), '-std=c++23', '-Wall', '-Wextra', '-Werror', '-O2']
    if checked:
        cmd.extend(['-fsanitize=undefined', '-fno-sanitize-recover=all'])
    sp.run(cmd + [str(path), '-o', str(folder / name)], check=True, timeout=30)


def run(folder, name, data, expected):
    inp = ' '.join(map(str, data)) + '\n'
    result = sp.run([str(folder / name)], input=inp, text=True, capture_output=True, timeout=4)
    if result.returncode or result.stderr or result.stdout != expected:
        raise AssertionError((name, inp, result.returncode, result.stderr, result.stdout, expected))
    counts[name] = counts.get(name, 0) + 1


def bags(folder):
    cases = [(4, [(2, 3)]), (0, []), (0, [(1, 99)]), (5, [(5, -1), (8, 20)]),
             (4, [(2, 3), (2, 3)]), (2, [(1, 2**40)])]
    for _ in range(114):
        cases.append((rng.randrange(16), [(rng.randint(1, 12), rng.randint(-9, 20))
                                        for _ in range(rng.randrange(9))]))
    for cap, items in cases:
        inp = [len(items), cap] + [x for pair in items for x in pair]
        # 0/1: independent exhaustive subset oracle.
        ans = 0
        for mask in range(1 << len(items)):
            wt = value = 0
            for i, (w, v) in enumerate(items):
                if mask >> i & 1:
                    wt += w
                    value += v
            if wt <= cap:
                ans = max(ans, value)
        run(folder, 'knapsack', inp, f'{ans}\n')
        run(folder, 'knapsack_ref', inp, f'{ans}\n')
        # Unbounded: choose the multiplicity of each item from an immutable previous row.
        row = [0] * (cap + 1)
        for w, v in items:
            row = [max(row[c - k*w] + k*v for k in range(c//w+1)) for c in range(cap+1)]
        run(folder, 'unbounded', inp, f'{row[cap]}\n')


def graphs(folder):
    graphs = [[[1, 2], [2], []], [[0, 0]], [[1, 1], [0], [1]]]
    for _ in range(77):
        n = rng.randint(1, 14)
        graphs.append([[rng.randrange(n) for _ in range(rng.randrange(10))] for _ in range(n)])
    for adj in graphs:
        edges = [(u, v) for u, row in enumerate(adj) for v in row]
        order, visited, stack = [], set(), [0]
        while stack:
            u = stack.pop()
            if u not in visited:
                visited.add(u)
                order.append(u)
                stack.extend(reversed(adj[u]))
        run(folder, 'dfs', [len(adj), len(edges)] + [x for e in edges for x in e],
            ''.join(f'{u}\n' for u in order))


def trees(folder):
    # Reconstruct directly by leftmost range maximum, with no merge operations.
    cases = [[], [1], [0]*12, list(range(30)), list(range(30, 0, -1))]
    cases.extend([rng.randint(-5, 5) for _ in range(rng.randrange(50))] for _ in range(75))
    for ps in cases:
        tree = [None] * len(ps)

        def solve(l, r):
            if l == r:
                return 0
            h = max(range(l, r), key=ps.__getitem__)
            tree[h] = (solve(l, h), solve(h+1, r), r-l)
            return h+1

        root = solve(0, len(ps))
        run(folder, 'fhq', [len(ps)] + ps, f'{root}\n' + ''.join(f'{l} {r} {s}\n' for l, r, s in tree))


def neighbors(folder):
    for n in range(1, 61):
        a = [rng.randint(-10**10, 10**10) for _ in range(n)]
        b = [x+y for x, y in zip(a, a[1:])] + [a[-1]]
        c = [b[i-1]+b[i+1] if 0 < i < n-1 else b[i] for i in range(n)]
        run(folder, 'neighbor', [n] + a, ''.join(f'{v}\n' for v in c))
        run(folder, 'neighbor_ref', [n] + a, ''.join(f'{v}\n' for v in c))


def schedules(folder, checked):
    # Two dependent steps, each with two different offsets. Exercise zero
    # offsets and empty/subranges; no DP objective to hide wrong cells.
    source = """read q
repeat q:
    read n, k
    require k >= 0
    var a = array(n, 0)
    for j in 0 ..< n:
        read x
        a[j] = x
    step a[i in max(k, 1) ..< n] = a[i] + a[i-k] - a[i-1]
    step a[i in 0 ..< n - max(k, 1)] = a[i] + a[i+k] - a[i+1]
    for v in a:
        print v
"""
    data, expected = [1024], []
    for _ in range(data[0]):
        n = rng.randrange(32)
        k = rng.randrange(n + 4)
        a = [rng.randint(-500, 500) for _ in range(n)]
        data.extend([n, k, *a])
        b = [x+a[i-k]-a[i-1] if i >= max(k, 1) else x for i, x in enumerate(a)]
        c = [x+b[i+k]-b[i+1] if i+max(k, 1) < n else x for i, x in enumerate(b)]
        expected.extend(f'{v}\n' for v in c)
    for ref in (False, True):
        build(folder, 'schedule', checked, source, ref)
        run(folder, 'schedule_ref' if ref else 'schedule', data, ''.join(expected))


def modular(folder):
    vals = [(-2**63, 2**63-1, -1), (0, -1, P), (1, 2, 3)]
    vals += [tuple(rng.randrange(-2**63, 2**63) for _ in range(3)) for _ in range(997)]
    run(folder, 'butterfly', [len(vals)] + [x for triple in vals for x in triple],
        ''.join(f'{(x+y*w)%P} {(x-y*w)%P}\n' for x, y, w in vals))


def rejections():
    tests = [
        ('var a = array(4, 0)\nstep a[i in 1 ..< 3] = a[i-1] + a[i+1]', '左右'),
        ('read w\nvar a = array(4, 0)\nstep a[i in 1 ..< 3] = a[i-w]', '偏移'),
        ('var k = 1\nrequire k > 0\nvar a = array(4, 0)\nstep a[i in 1 ..< 3] = a[i-k]', '偏移'),
        ('var a = array(4, 0)\nstep a[i in 1 ..< 3] = a[a[i]]', '偏移'),
        ('var a = array(4, 0)\nlet b = a', '隐式复制'),
        ('read k\nk = 3', '不是可写'),
        ('type A = mod(7)\ntype B = mod(11)\nprint A(2) * B(3)', '混算'),
        ('var a = array(4, 0)\nfor v in a:\n    a.push(v)', '遍历'),
        ('var a = 0\nfn f():\n    a = 1', 'writes a'),
        ('fn f(x: int) -> int:\n    if x > 0:\n        return 2', '所有分支'),
        ('var a = 1\na = i64(2)', '需要 int'),
        ("""
            var a = array(4, 1)
            fn readback(i: int) -> int:
                return a[i]
            step a[i in 0 ..< 3] = readback(i)
        """, '间接读取'),
        ("""
            var a = array(4, 1)
            fn change() writes a:
                a.push(0)
            for v in a:
                change()
        """, '遍历'),
        ("""
            var seen = false
            fn check() -> bool writes seen:
                seen = true
                return seen
            for v in 0 ..< 3 where check():
                print v
        """, '独立成句'),
        ("""
            var x = 1
            fn g() writes x:
                x = 2
            fn f():
                g()
        """, 'writes x'),
    ]
    for source, marker in tests:
        try:
            Compiler().compile(dedent(source))
        except Diagnostic as exc:
            if marker not in str(exc):
                raise AssertionError((source, str(exc), marker)) from exc
        else:
            raise AssertionError(('wrongly accepted', source))
    return len(tests)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='checked indexing + C++ UBSan')
    args = ap.parse_args()
    rejected = rejections()
    with tempfile.TemporaryDirectory(prefix='sparkle-') as tmp:
        folder = Path(tmp)
        for name in ('knapsack', 'unbounded', 'dfs', 'fhq', 'neighbor', 'butterfly'):
            build(folder, name, args.check)
        for name in ('knapsack', 'neighbor'):
            build(folder, name, args.check, reference=True)
        bags(folder)
        graphs(folder)
        trees(folder)
        neighbors(folder)
        modular(folder)
        schedules(folder, args.check)
        fail = sp.run([folder/'knapsack'], input='1 3\n0 4\n', capture_output=True, text=True)
        assert fail.returncode == 1 and 'require:' in fail.stderr
        if args.check:
            fail = sp.run([folder/'dfs'], input='2 1\n0 2\n', capture_output=True, text=True)
            assert fail.returncode == 1 and fail.stderr
    print(f'OK seed={SEED} check={args.check} rejected={rejected} runs={sum(counts.values())}')
    print(counts, 'butterfly triples=1000, schedule cases=1024')


if __name__ == '__main__':
    main()
