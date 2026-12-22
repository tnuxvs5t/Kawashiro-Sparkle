"""Reproducible large checks. Linux + /usr/bin/time. No external data."""
from bisect import bisect_left
from pathlib import Path
from random import Random
from statistics import median
import argparse
import os
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter
import sys
from sparklec import Compiler

ROOT = Path(__file__).resolve().parent
P = 998244353
N = 500000


def line(f, xs):
    f.write(' '.join(map(str, xs))+'\n')


def shortest_path(inp, out):
    n = 100001
    print(n, 500000, 0, n-1, file=inp)
    print(10**9+n-2, n-1, file=out)
    for u in range(n-1):
        print(u, u+1, 1 if u < n-2 else 10**9, file=inp)
        print(u, u+1, file=out)
    # A shortcut always costs strictly more than the forward progress it makes.
    rng = Random(23)
    for u in range(n-1):
        for delta in (497, 9097, 39001, 70001):
            v = (u+delta) % (n-1)
            print(u, v, max(0, v-u)+rng.randint(1, 10**8), file=inp)


def longest_increasing_subsequence(inp, out):
    rng = Random(24)
    a = [rng.randrange(1000000) for _ in range(N)]
    print(N, file=inp)
    line(inp, a)
    tails, pos, prev = [], [], []
    for i, x in enumerate(a):
        k = bisect_left(tails, x)
        prev.append(pos[k-1] if k else -1)
        if k == len(tails):
            tails.append(x)
            pos.append(i)
        else:
            tails[k], pos[k] = x, i
    i, path = pos[-1], []
    while i != -1:
        path.append(i)
        i = prev[i]
    print(len(path), file=out)
    line(out, reversed(path))


def queue_operate_all_composite(inp, out):
    print(N, file=inp)
    fs = [(i+1, 2*i+3) for i in range(N//4)]
    # Stream a single input value through prefixes; queries after removing the
    # front are answered by the suffix functions, calculated in reverse order.
    v = 2
    for a, b in fs:
        print(0, a, b, file=inp)
        print(2, 2, file=inp)
        v = (a*v+b) % P
        print(v, file=out)
    s, t, vals = 1, 0, []
    for a, b in reversed(fs):
        vals.append((s*5+t)%P)
        s, t = s*a%P, (s*b+t)%P
    for v in reversed(vals):
        print(1, file=inp)
        print(2, 5, file=inp)
        print(v, file=out)


def zalgorithm(inp, out):
    print('a'*N, file=inp)
    line(out, range(N, 0, -1))


def convolution_mod(inp, out):
    n = 1 << 19
    print(n, n, file=inp)
    print('1 '*(n-1)+'1', file=inp)
    line(inp, range(n))
    def coefficient(k):
        l, r = max(k-n+1, 0), min(k, n-1)
        return (l+r)*(r-l+1)//2 % P
    line(out, (coefficient(k) for k in range(2*n-1)))


def point_set_range_composite(inp, out):
    print(N, N, file=inp)
    inp.write('1 0\n'*N)
    x = 7
    for i in range(N//2):
        print(0, 2*i, i+1, i, file=inp)
        print(1, 0, 2*i+2, 7, file=inp)
        x = (x*(i+1)+i) % P
        print(x, file=out)


def range_affine_range_sum(inp, out):
    rng = Random(25)
    print(N, N, file=inp)
    line(inp, range(N))
    def total(l, r):
        return (l+r-1)*max(0, r-l)//2
    inverse = [0] + [pow(i, -1, P) for i in range(1, 201)]
    for _ in range(N//4):
        l, r = sorted(rng.sample(range(N+1), 2))
        s, t = sorted(rng.sample(range(N+1), 2))
        a, b = rng.randint(1, 200), rng.randrange(P)
        u, v = max(l, s), min(r, t)
        print(0, l, r, a, b, file=inp)
        print(1, s, t, file=inp)
        print((total(s,t)+(a-1)*total(u,v)+b*max(v-u,0))%P, file=out)
        print(0, l, r, inverse[a], (-b*inverse[a])%P, file=inp)
        print(1, l, r, file=inp)
        print(total(l, r)%P, file=out)


def size(code, comment):
    code = '\n'.join(line.partition(comment)[0] for line in code.splitlines())
    return len(''.join(code.split()))


def bench(folder, make, runs, cxx):
    name = make.__name__
    src = (ROOT/'problems'/(name+'.sparkle')).read_text()
    base = ROOT/'baseline'/(name+'.cpp')
    cpp = Compiler().compile_file(ROOT/'problems'/(name+'.sparkle'))
    sources = {'sparkle': cpp}
    lengths = [size(src, '#')]
    if base.exists():
        sources['cpp'] = base.read_text()
        lengths.append(size(sources['cpp'], '//'))
    print(name, 'nonspace input chars:', lengths, 'cpp bytes:', len(cpp.encode()), flush=True)
    for k, code in sources.items():
        sp.run([cxx,'-std=c++23','-O2','-x','c++','-','-o',folder/k], input=code,
               text=True, check=True, timeout=60)
    with (folder/'in').open('w') as inp, (folder/'expected').open('w') as out:
        make(inp, out)
    expected = (folder/'expected').read_bytes()
    samples = {k: [] for k in sources}
    peak = {k: [] for k in sources}
    # One warmup per binary. Alternate which implementation runs first.
    for i in range(runs+1):
        for k in (list(sources) if i%2 else list(reversed(sources))):
            with (folder/'in').open('rb') as inp, (folder/'out').open('wb') as out:
                start = perf_counter()
                # wait(timeout=...) polls with sleeps up to 50ms on this host.
                # Use a blocking wait here; delegate the guard to coreutils.
                sp.run(['timeout','30s','/usr/bin/time','-o',folder/'stats','-f','%M',folder/k],
                       stdin=inp, stdout=out, check=True)
                elapsed = perf_counter()-start
            if (folder/'out').read_bytes() != expected:
                raise AssertionError(f'{name}: {k} output mismatch, round={i}')
            if i:
                samples[k].append(round(1000*elapsed, 2))
                peak[k].append(int((folder/'stats').read_text()))
    for k in sources:
        print(' ',k, 'ms',samples[k], 'median_ms', median(samples[k]),
              'max_KiB',max(peak[k]), 'OK', flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--runs', type=int, default=3)
    p.add_argument('cases', nargs='*')
    args = p.parse_args()
    tasks = [shortest_path, longest_increasing_subsequence, queue_operate_all_composite,
             zalgorithm, convolution_mod, point_set_range_composite, range_affine_range_sum]
    if args.runs < 1 or set(args.cases)-{fn.__name__ for fn in tasks}:
        p.error('bad count or unknown problem')
    cxx = os.environ.get('CXX','g++')
    print(sys.version.split()[0], sp.check_output([cxx,'--version'],text=True).splitlines()[0], flush=True)
    with TemporaryDirectory(prefix='sparkle-bench-') as tmp:
        for task in tasks:
            if not args.cases or task.__name__ in args.cases:
                bench(Path(tmp), task, args.runs, cxx)
