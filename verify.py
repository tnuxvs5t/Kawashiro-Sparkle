"""End-to-end checks for the contest programs. No network or judge account."""
import argparse
import os
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory
from textwrap import dedent
from sparklec import Compiler, Diagnostic
from sparklec.modules import project_roots

ROOT = Path(__file__).resolve().parent
P = 998244353
SEED = 85301


class Runner:
    def __init__(self, tmp, check, reference=False):
        self.tmp = tmp
        self.check = check
        self.reference = reference
        self.count = 0

    def build(self, name, source=None):
        compiler = Compiler(self.check, self.reference, libraries=project_roots(__file__))
        if source is None:
            code = compiler.compile_file(ROOT / 'problems' / (name + '.sparkle'))
        else:
            code = compiler.compile(source)
        path = self.tmp / (name + '.cpp')
        path.write_text(code, 'utf8')
        flags = ['-O2', '-std=c++23', '-Wall', '-Wextra', '-Werror']
        if self.check:
            flags += ['-fsanitize=undefined', '-fno-sanitize-recover=all']
        exe = self.tmp / name
        sp.run([os.getenv('CXX', 'g++'), *flags, path, '-o', exe], check=True, timeout=60)

        def run(data, expect=None, failure=None):
            text = data if isinstance(data, str) else ' '.join(map(str, data)) + '\n'
            r = sp.run([exe], input=text, text=True, capture_output=True, timeout=5)
            if failure is not None:
                if r.returncode == 1 and failure in r.stderr:
                    self.count += 1
                    return
            elif not r.returncode and not r.stderr and (expect is None or r.stdout == expect):
                self.count += 1
                return r.stdout
            raise AssertionError((name, text, expect, r.stdout, r.stderr))
        return run


def shortest_path(r, rng):
    solve = r.build('shortest_path')
    fixed = [(4, {(0, 1): 9, (0, 2): 1, (2, 1): 1, (2, 3): 8, (1, 3): 0}),
             (4, {(0, 1): 0, (1, 0): 0, (1, 2): 1}),
             (6, {(i, i+1): 10**9 for i in range(5)}), (2, {(0, 1): 0})]
    for case in range(100):
        if case < len(fixed):
            n, es = fixed[case]
            s, t = 0, n-1
        else:
            n = rng.randint(2, 16)
            s, t = rng.sample(range(n), 2)
            es = {(u, v): rng.choice([0, 1, 10**9, rng.randrange(30)])
                  for u in range(n) for v in range(n) if u != v and rng.random() < 0.21}
            if not es:
                es[t, s] = 1
        inf = 10**30
        d = [inf]*n
        d[s] = 0
        for _ in range(n-1):
            for (u, v), cost in es.items():
                d[v] = min(d[v], d[u] + cost)
        data = [n, len(es), s, t] + [x for (u, v), w in es.items() for x in (u, v, w)]
        lines = solve(data).splitlines()
        if d[t] == inf:
            assert lines == ['-1'], (data, lines)
            continue
        total, length = map(int, lines[0].split())
        assert len(lines) == length+1 and total == d[t]
        reached, u, cost = {s}, s, 0
        for line in lines[1:]:
            a, b = map(int, line.split())
            assert a == u and b not in reached
            cost += es[a, b]
            reached.add(b)
            u = b
        assert u == t and total == cost, (data, lines)


def string_z(r, rng):
    solve = r.build('zalgorithm')
    cases = ['a', 'a'*255, 'ab'*73, 'abcababcabd']
    cases += [''.join(rng.choices('aab', k=rng.randint(1, 200))) for _ in range(76)]
    for s in cases:
        expected = []
        for i in range(len(s)):
            k = 0
            while k+i < len(s) and s[k] == s[k+i]:
                k += 1
            expected.append(k)
        solve(s+'\n', ' '.join(map(str, expected))+'\n')


def ranges(r, rng):
    lazy = r.build('range_affine_range_sum')
    ordered = r.build('point_set_range_composite')
    for name, solve in [('lazy', lazy), ('ordered', ordered)]:
        for n in [1, 2, 3, 5, 7, 8, 13, 16, 31, 64, 91, 129]:
            q = 400
            vals = [rng.randrange(P) for _ in range(n)]
            maps = [(rng.randrange(1, P), rng.randrange(P)) for _ in range(n)]
            data = [n, q] + (vals[:] if name == 'lazy' else [x for pair in maps for x in pair])
            lines = []
            for i in range(q):
                l, end = sorted(rng.sample(range(n+1), 2))
                if i % 11 in (0, 1):
                    l, end = 0, n
                if i % 11 in (0, 1, 3, 5, 6, 9):
                    a, b = rng.randrange(1, P), rng.randrange(P)
                    if name == 'lazy':
                        data.extend([0, l, end, a, b])
                        for j in range(l, end):
                            vals[j] = (a*vals[j]+b) % P
                    else:
                        data.extend([0, l, a, b])
                        maps[l] = a, b
                elif name == 'lazy':
                    data.extend([1, l, end])
                    lines.append(sum(vals[l:end]) % P)
                else:
                    x = rng.randrange(P)
                    data.extend([1, l, end, x])
                    for a, b in maps[l:end]:
                        x = (a*x+b) % P
                    lines.append(x)
            solve(data, ''.join(f'{v}\n' for v in lines))
    # compose(f,g) must not be silently reversed, and partial reads must
    # leave the root's pending state and subsequent answers unchanged.
    lazy([4, 5, 1,2,3,4, 0,0,4,2,1, 0,0,4,3,7, 1,1,2, 1,2,4, 1,0,4], '22\n62\n100\n')


def convolution(r, rng):
    solve = r.build('convolution_mod')
    sizes = [(1, 1), (1, 63), (32, 33), (32, 34), (51, 81), (255, 262)]
    sizes += [(rng.randint(1, 50), rng.randint(1, 50)) for _ in range(54)]
    for n, m in sizes:
        a = [rng.choice([0, P-1, rng.randrange(P)]) for _ in range(n)]
        b = [rng.choice([1, P-2, rng.randrange(P)]) for _ in range(m)]
        ans = [0]*(n+m-1)
        for i, v in enumerate(a):
            for j, w in enumerate(b):
                ans[i+j] += v*w
        solve([n,m,*a,*b], ' '.join(str(x%P) for x in ans)+'\n')


def temporal(r, rng):
    solve = r.build('rollback', (ROOT/'examples/rollback.sparkle').read_text())
    for _ in range(60):
        n, t = rng.randint(1, 10), rng.randint(1, 10)
        edges = []
        for _ in range(rng.randrange(28)):
            l, end = sorted([rng.randrange(t+1), rng.randrange(t+1)])
            edges.append((rng.randrange(n), rng.randrange(n), l, end))
        queries = [(rng.randrange(t), rng.randrange(n), rng.randrange(n)) for _ in range(32)]
        ans = []
        for time, a, b in queries:
            g = [[] for _ in range(n)]
            for u, v, l, end in edges:
                if l <= time < end:
                    g[u].append(v)
                    g[v].append(u)
            seen, todo = {a}, [a]
            for x in todo:
                for v in g[x]:
                    if v not in seen:
                        seen.add(v)
                        todo.append(v)
            ans.append(int(b in seen))
        data = [n,t,len(edges),len(queries)] + [x for row in edges+queries for x in row]
        solve(data, ' '.join(map(str, ans))+'\n')


def laws(r, rng):
    solve = r.build('laws', dedent("""
        import nitori.segment
        import nitori.lazy
        fn plus(x: int, y: int) -> int = x + y
        fn add(f: int, s: int, width: int) -> int = s + f*width
        var a = array(5, 1)
        var st = lazy.Lazy(a, 0, plus, 0, add, plus)
        st.apply(0, 5, 2)
        st.apply(2, 2, 1)
        st.set(2, 9)
        print st.fold(1, 1), st.fold(1, 4), st.fold(0, 5)
        let empty = vec(int)
        let tree = segment.Seg(empty, 0, plus)
        print tree.fold(0, 0)
        fn load(dst: int[], src: int[]) writes dst:
            for i in 0 ..< len(src):
                dst[i] = src[i]
        let src = array(5, 8)
        load(edit(a), src)
        print a
        read q
        repeat q:
            read x: i64, d: i64
            print x // d, x % d
    """))
    pairs = [(-2**63, 1), (-2**63, 2**63-1), (2**63-1, 1)]
    pairs += [(rng.randrange(-2**63, 2**63), rng.randrange(1, 2**63)) for _ in range(300)]
    solve([len(pairs)] + [x for pair in pairs for x in pair],
          '0 15 21\n0\n8 8 8 8 8\n'+''.join(f'{a//d} {a%d}\n' for a, d in pairs))
    solve([1, 2, 0], failure='positive divisor')
    if r.check:
        r.build('oob', 'var a = array(3, 1)\nprint a[-1]')('', failure='sparkle:2: index -1')


def core(r, rng):
    source = """type Large = mod(2147483647)
type Small = mod(2)
read q
repeat q:
    read x: i64, y: i64
    let a = Large(x)
    let b = Large(y)
    print a+b, a-b, a*b, Small(x)+Small(y)
read var nums[5]
nums.sort()
print nums
print lower_bound(nums, 3), upper_bound(nums, 3)
var heap = maxheap(int)
for v in nums:
    heap.push(v)
while len(heap) > 0:
    let k = heap.pop()
    if k < 0:
        print "negative"
    elif k == 0:
        print "zero"
    elif k == 3:
        print "three"
    else:
        print k
"""
    solve = r.build('core', source)
    p = (1<<31)-1
    pairs = [(p-1, p-1), (0, p-1), (-2**63, 2**63-1)]
    pairs.extend((rng.randrange(-2**63, 2**63), rng.randrange(-2**63, 2**63)) for _ in range(1000))
    lines = [f'{(a+b)%p} {(a-b)%p} {(a*b)%p} {(a+b)%2}\n' for a,b in pairs]
    solve([len(pairs), *(x for pair in pairs for x in pair), 3, 0, 7, 3, -1],
          ''.join(lines)+'-1 0 3 3 7\n2 4\n7\nthree\nthree\nzero\nnegative\n')
    if r.check:
        solve = r.build('checked', 'read a\nprint a*a')
        solve([50000], failure='input.sparkle:2')


def windows(r, rng):
    walks = r.build('walks', (ROOT/'examples/walks.sparkle').read_text())
    for _ in range(36):
        n, ticks = rng.randint(1,25), rng.randrange(60)
        start = rng.randrange(n)
        ans = [int(j == start) for j in range(n)]
        for _ in range(ticks):
            old, ans = ans, [0]*n
            for i, v in enumerate(old):
                for j in (i-1, i+1):
                    if 0 <= j < n:
                        ans[j] = (ans[j]+v) % P
        walks([n, ticks, start], ''.join(f'{x}\n' for x in ans))
    # Both scan directions, partially written ranges shorter than the lag,
    # empty ranges and data-dependent guards on accesses to the old row.
    program = """read q
repeat q:
    read n, l, r, d
    require d >= 0
    read var a[n]
    step[2] a[i in l ..< r] = (a[i-2] if i >= 2 else 5) - (a[i+d] if i+d < n else 7)
    print a
    step[3] a[i in l ..< r] = a[i] + (a[i-d] if i >= d else 4) + (a[i+3] if i+3 < n else 0)
    print a
"""
    c = Compiler()
    c.compile(program)
    assert '升序，延迟 2' in c.notes[0] and '降序，延迟 3' in c.notes[1]
    solve = r.build('lags', program)
    data, lines = [1400], []
    for _ in range(data[0]):
        n = rng.randrange(50)
        l, end = rng.randrange(n+1), rng.randrange(n+1)
        d = rng.randrange(60)
        a = [rng.randint(-1000, 1000) for _ in range(n)]
        data.extend([n, l, end, d, *a])
        b = a[:]
        for i in range(l, end):
            b[i] = (a[i-2] if i >= 2 else 5) - (a[i+d] if i+d < n else 7)
        new = b[:]
        for i in range(l, end):
            new[i] = b[i] + (b[i-d] if i >= d else 4) + (b[i+3] if i+3 < n else 0)
        lines.extend(' '.join(map(str, row))+'\n' for row in (b, new))
    solve(data, ''.join(lines))


def witnesses(r, rng):
    solve = r.build('longest_increasing_subsequence')
    for a in [[7], [1]*40, list(range(70, 0, -1)), list(range(60))] + [
            [rng.randint(0, 15) for _ in range(rng.randint(1, 70))] for _ in range(126)]:
        dp = []
        for i, v in enumerate(a):
            dp.append(1+max((dp[j] for j in range(i) if a[j] < v), default=0))
        lines = solve([len(a), *a]).splitlines()
        assert len(lines) == 2
        path = list(map(int, lines[1].split()))
        assert int(lines[0]) == len(path) == max(dp)
        assert all(0 <= i < len(a) for i in path)
        assert all(i < j and a[i] < a[j] for i,j in zip(path, path[1:])), (a, path)


def queues(r, rng):
    solve = r.build('queue_operate_all_composite')
    for _ in range(40):
        data, ans, queue = [500], [], []
        for i in range(data[0]):
            kind = rng.randrange(3) if queue else rng.choice([0,2])
            data.append(kind)
            if kind == 0:
                a, b = rng.randrange(1, P), rng.randrange(P)
                data.extend([a, b])
                queue.append((a, b))
            elif kind == 1:
                queue.pop(0)
            else:
                x = rng.randrange(P)
                data.append(x)
                for a, b in queue:
                    x = (a*x+b) % P
                ans.append(f'{x}\n')
        solve(data, ''.join(ans))


def rejects():
    root = """var a = array(4, 1)
fn put(x: int[], y: int[]) writes x:
    x[0] = y[0]
"""
    tests = [
        (root+'put(edit(a), a)', '重复借用'),
        (root+'put(a, a)', 'edit'),
        (root+'let b = copy(a)\nput(edit(b), a)', '不是可写'),
        (root+'let b = copy(a)\nfor x in a:\n    put(edit(a), b)', '正在遍历'),
        ('var a = array(2, 1)\nfn f(x: int[]) -> int = a[0]', '捕获外部'),
        ('var a = array(2, 1)\nfn g() -> int = a[0]\nfn f(x: int[]) -> int = g()', '间接访问'),
        ('var q = minheap(int)\nprint 1 + q.pop()', '独立'),
        ('import nitori.segment\nvar x = 1\nfn f(a: int, b: int) -> int = a+b+x\nlet v = vec(int)\nvar t = segment.Seg(v, 0, f)', '可变状态'),
        ('break', '循环内'),
        ('let a = vec(int)\na.push(0)', '不是可写'),
        ('var a = vec(int)\na.push(i64(1))', '需要 int'),
        ('let a = true\nprint a & a', '不支持'),
        ('var a = array(9, 0)\nstep[1] a[i in 2 ..< 6] = a[i-2]+a[i+3]', '需要 2'),
        ('var a = array(9, 0)\nstep[99] a[i in 1 ..< 8] = a[i-1]+a[i+1]', '最大'),
        ('read d\nrequire d > 0\nvar a = array(9, 0)\nstep[2] a[i in 2 ..< 6] = a[i-d]+a[i+d]', '上界'),
    ]
    for source, error in tests:
        try:
            Compiler(libraries=project_roots(__file__)).compile(source)
        except Diagnostic as exc:
            assert error in str(exc), (source, error, exc)
        else:
            raise AssertionError(('unexpectedly accepted',source))
    return len(tests)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--reference', action='store_true')
    ap.add_argument('tests', nargs='*')
    args = ap.parse_args()
    tasks = [shortest_path, string_z, ranges, convolution, temporal, laws, windows, witnesses, queues, core]
    if set(args.tests) - {fn.__name__ for fn in tasks}:
        ap.error('unknown test name')
    print('rejections:', rejects(), 'seed:', SEED, flush=True)
    with TemporaryDirectory(prefix='sparkle-verify-') as tmp:
        r = Runner(Path(tmp), args.check, args.reference)
        for task in tasks:
            if not args.tests or task.__name__ in args.tests:
                before = r.count
                task(r, Random(f'{SEED}:{task.__name__}'))
                print(task.__name__, r.count-before, 'OK', flush=True)
    print('total', r.count, 'check', args.check, 'reference', args.reference)


if __name__ == '__main__':
    main()
