"""Public library contract tests. The lab package is authored in a fresh folder."""
import os
from pathlib import Path
from random import Random
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest

from sparklec import Compiler, Diagnostic


BASE = Path(__file__).resolve().parent
NITORI = BASE / 'packages' / 'nitori'


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix='sparkle-libs-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lab = self.root / 'arbitrary-directory'
        self.lab.mkdir()
        self.cc = Compiler(checked=True, libraries={'lab': self.lab})

    def put(self, name, source):
        path = self.lab / (name + '.sparkle')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dedent(source).strip() + '\n', encoding='utf8')
        return path

    def reject(self, src, message):
        with self.assertRaisesRegex(Diagnostic, message):
            self.cc.compile(dedent(src).strip())

    def build(self, cpp):
        exe = self.root / 'run'
        flags = ['-std=c++23', '-O1', '-Wall', '-Wextra', '-Werror',
                 '-fsanitize=undefined', '-fno-sanitize-recover=all']
        sp.run([os.getenv('CXX', 'g++'), *flags, '-x', 'c++', '-', '-o', exe],
               input=cpp, text=True, check=True, timeout=60)

        def solve(data, expected=None, failure=None):
            result = sp.run([exe], input=data, text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 1 if failure else 0, result.stderr)
            if failure:
                self.assertIn(failure, result.stderr)
            else:
                self.assertEqual(result.stderr, '')
                self.assertEqual(result.stdout, expected)
        return solve

    def test_diamond_and_nominal_records(self):
        self.put('math/common', '''
            pub type Z = mod(7)
            pub record Point:
                x: Z
            pub fn bump(a: int[]) writes a:
                a[0] += 1
        ''')
        self.put('math/left', '''
            import .common as c
            fn hidden(x: c.Z) -> c.Z = x + c.Z(1)
            pub fn make(x: c.Z) -> c.Point = c.Point(hidden(x))
        ''')
        self.put('math/right', '''
            import .common
            fn hidden(x: common.Z) -> common.Z = x * common.Z(2)
            pub fn score(p: common.Point) -> common.Z = hidden(p.x)
        ''')
        imports = 'import lab.math.left as l\nimport lab.math.right as r\nimport lab.math.common as c\n'
        program = imports + dedent('''
            read x: c.Z
            var a = array(1, 2)
            c.bump(edit(a))
            print r.score(l.make(x)), a[0]
        ''')
        cpp = self.cc.compile(program)
        self.assertEqual(list(self.cc.dependencies),
                         ['lab.math.common', 'lab.math.left', 'lab.math.right'])
        self.assertEqual(self.cc.compile(program), cpp)
        self.build(cpp)('8\n', '4 3\n')
        self.reject(imports + 'print l.hidden(c.Z(0))', '未公开')
        self.reject(imports + 'print l.c', '未知变量')
        self.reject(imports + 'var a = vec(int)\nc.bump(a)', 'edit')
        self.reject(imports + 'record Point:\n    x: c.Z\nprint r.score(Point(c.Z(1)))', '需要')
        self.reject(imports + 'print hidden(c.Z(1))', '未知调用')
        self.reject(imports + 'var l = 1', '重复')

    def test_instances_and_local_scope(self):
        self.put('store', '''
            pub component Store[T](items: T[], join: fn(T, T) -> T):
                var data = copy(items)
                fn first() -> T = data[0]
                pub fn get() -> T = first()
                pub fn push(v: T) writes data:
                    data[0] = join(first(), v)
        ''')
        decl = 'import lab.store as s\nfn plus(a: int, b: int) -> int = a+b\n'
        prog = decl + dedent('''
            fn times(a: i64, b: i64) -> i64 = a*b
            fn local(src: int[]) -> int:
                var box = s.Store(src, plus)
                box.push(5)
                return box.get()
            var a = array(1, 7)
            let b = array(1, i64(3000000000))
            var u = s.Store(a, plus)
            let v = s.Store(a, plus)
            var w = s.Store(b, times)
            fn change() writes u:
                u.push(2)
            change()
            w.push(3)
            a[0] = 100
            print u.get(), v.get(), w.get(), a[0], local(a)
            repeat 3:
                var fresh = s.Store(a, plus)
                fresh.push(1)
                print fresh.get()
        ''')
        self.build(self.cc.compile(prog))('', '9 7 9000000000 100 105\n101\n101\n101\n')
        base = decl + 'let a = array(1, 2)\n'
        for suffix, error in [
            ('let x = s.Store(a, plus)\nx.push(2)', '不是可写'),
            ('var x = s.Store(a, plus)\nfn bad():\n    x.push(2)', '未声明 writes x'),
            ('var x = s.Store(a, plus)\nprint x.first()', '未公开'),
            ('var x = s.Store(a, plus)\nprint x.data', '没有字段'),
            ('var x = s.Store(a, plus)\nlet y = x', '不隐式复制'),
            ('var x = s.Store(a, plus)\nprint x.push(1)', '独立成句'),
            ('fn f(x: int) -> int = x\nvar y = s.Store(a, f)', '签名'),
            ('fn f(x: int, y: int) -> int = f(y,x)\nvar b = s.Store(a, f)', '自递归'),
            ('var v = 1\nfn f(x: int, y: int) -> int = v+x+y\nvar b = s.Store(a, f)', '可变状态'),
            ('fn f(x: int, y: int) -> int:\n    let z = s.Store(a, f)\n    return x+y', '正在定义'),
        ]:
            with self.subTest(suffix=suffix):
                self.reject(base+suffix, error)

    def test_boundaries_and_source_locations(self):
        self.put('bad', 'pub component Box(a: int[]):\n    pub fn readAt() -> int = a[0]')
        self.reject('import lab.bad\nlet x = vec(int)\nlet b = bad.Box(x)', r'bad\.sparkle:2: .*初始化期')
        self.put('bad', 'pub component Box():\n    let k = magic')
        self.reject('import lab.bad\nlet magic = 1\nlet b = bad.Box()', '未知变量 magic')
        self.put('bad', 'pub component Box():\n    print 9')
        self.reject('import lab.bad\nlet b = bad.Box()', '隐式 I/O')
        self.put('bad', 'read n')
        self.reject('import lab.bad', '库顶层')
        self.put('bad', 'record Secret:\n    x: int\npub fn leak() -> Secret = Secret(2)')
        self.reject('import lab.bad', '私有记录')
        self.put('bad', 'pub fn readAt(a: int[]) -> int = a[2]')
        src = 'import lab.bad\nlet a = array(1, 0)\nprint bad.readAt(a)'
        self.build(self.cc.compile(src))('', failure='lab/bad.sparkle:1: index 2')

    def test_graph_errors_and_invalidation(self):
        self.put('a', 'import .b')
        self.put('b', 'import .a')
        self.reject('import lab.a', 'lab.a → lab.b → lab.a')
        self.put('b', 'pub fn n() -> int = 1')
        before = self.cc.compile('import lab.b\nprint b.n()')
        self.put('b', 'pub fn n() -> int = 2')
        self.assertNotEqual(before, self.cc.compile('import lab.b\nprint b.n()'))
        self.reject('import lab.a\nimport lab.b as a', '重复')
        self.reject('import unknown.a', '未知库')
        self.reject('import lab.gone', '找不到模块')
        self.reject('import .b', '入口文件')
        self.reject('let x = 1\nimport lab.b', '开头')
        self.reject('import lab.a\nprint a.n()', '未公开')
        outside = self.root / 'outside.sparkle'
        outside.write_text('pub fn x() -> int = 1')
        (self.lab / 'escape.sparkle').symlink_to(outside)
        self.reject('import lab.escape', '越过库根')

    def test_composed_effects(self):
        self.put('atom', '''
            pub component Atom(start: int):
                var value = start
                pub fn add(v: int) writes value:
                    value += v
                pub fn show() writes io:
                    print value
        ''')
        self.put('wrapper', '''
            import .atom
            pub component Wrapper():
                var cell = atom.Atom(1)
                pub fn update() writes cell:
                    cell.add(2)
                pub fn report() writes io:
                    cell.show()
        ''')
        src = 'import lab.wrapper\nvar w = wrapper.Wrapper()\n'
        self.reject(src + 'fn bad() writes io:\n    w.update()', '未声明 writes w')
        self.reject(src + 'fn bad() writes w:\n    w.report()', '未声明 writes io')
        self.put('bad', 'import .atom\npub component Box():\n    let cell = atom.Atom(1)\n    cell.show()')
        self.reject('import lab.bad\nlet b = bad.Box()', '隐式 I/O')
        valid = src + 'fn run() writes w, io:\n    w.update()\n    w.report()\nrun()'
        self.build(self.cc.compile(valid))('', '3\n')

    def test_nearest_manifest(self):
        self.put('v', 'pub fn value() -> int = 4')
        entry = self.root / 'app' / 'src' / 'main.sparkle'
        entry.parent.mkdir(parents=True)
        entry.write_text('import lab.v\nprint v.value()\n')
        (self.root / 'sparkle.toml').write_text('[libraries]\nlab = "wrong"\n')
        config = entry.parents[1] / 'sparkle.toml'
        config.write_text('[libraries]\nlab = "../arbitrary-directory"\n')
        c = Compiler()
        c.compile_file(entry)
        self.assertEqual(c.dependencies['lab.v'], self.lab.resolve() / 'v.sparkle')
        with self.assertRaisesRegex(Diagnostic, '冲突'):
            Compiler(libraries={'lab': self.root}).compile_file(entry)
        config.write_text('[libraries]\nlab = 123\n')
        with self.assertRaisesRegex(Diagnostic, '非空字符串'):
            c.compile_file(entry)
        self.assertEqual(c.dependencies, {})

    def test_cli_relocates_package(self):
        # Copy only the compiler, not its project manifest or any of its packages.
        cli = self.root / 'tools' / 'sparkle.py'
        shutil.copytree(BASE / 'sparklec', cli.parent / 'sparklec')
        shutil.copyfile(BASE / 'sparkle.py', cli)
        relocated = self.root / 'vendor' / 'something-else'
        shutil.copytree(NITORI, relocated)
        entry = self.root / 'main.sparkle'
        entry.write_text('import kit.difference as d\nlet a = array(1, 2)\n'
                         'var u = d.RangeAdd(a)\nu.add(0, 1, 5)\nprint u.get(0)\n')
        cmd = [sys.executable, '-B', cli, entry,
               '--lib', f'kit={relocated}', '--deps', '--check']
        r = sp.run(cmd, cwd=self.root, text=True, capture_output=True, check=True)
        self.assertEqual([s.split()[0] for s in r.stderr.splitlines()], ['kit.fenwick', 'kit.difference'])
        self.assertNotIn(str(relocated), r.stdout)
        self.assertNotIn('nitori', r.stdout)
        self.build(r.stdout)('', '7\n')

    def test_numeric_components(self):
        src = dedent('''
            import kit.fenwick as fw
            import kit.difference as df
            type M = mod(17)
            let zero = vec(int)
            let empty = fw.Fenwick(zero)
            print empty.fold(0, 0)
            let mods = array(3, M(15))
            var bit = fw.Fenwick(mods)
            bit.add(1, M(9))
            print bit.prefix(3)
            read t
            repeat t:
                read n, q, a[n]: i64
                var x = fw.Fenwick(a)
                var y = df.RangeAdd(a)
                repeat q:
                    read op, i, l, r, d: i64
                    if op == 0:
                        x.add(i, d)
                    elif op == 1:
                        x.set(i, d)
                    else:
                        y.add(l, r, d)
                    print x.fold(l, r), x.get(i), y.get(i)
        ''')
        solve = self.build(Compiler(True, libraries={'kit': NITORI}).compile(src))
        rng = Random(2303)
        sizes = [1, 2, 3, 4, 7, 8, 9, 32, 57, 105]
        data, lines = [len(sizes)], ['0', '3']
        for n in sizes:
            a = [rng.randrange(-10**10, 10**10) for _ in range(n)]
            b = a[:]
            data.extend([n, 300, *a])
            for _ in range(300):
                op, i = rng.randrange(3), rng.randrange(n)
                l, r = sorted(rng.choices(range(n+1), k=2))
                d = rng.randrange(-10**8, 10**8)
                data.extend([op, i, l, r, d])
                if op == 0:
                    a[i] += d
                elif op == 1:
                    a[i] = d
                else:
                    for j in range(l, r):
                        b[j] += d
                lines.append(f'{sum(a[l:r])} {a[i]} {b[i]}')
        solve(' '.join(map(str, data)), '\n'.join(lines)+'\n')
        solve('1 1 1 8 0 -1 0 1 4', failure='require: kit/fenwick.sparkle:')

    def test_rollback_history(self):
        src = dedent('''
            import kit.dsu
            var u = dsu.Rollback(4)
            let ok = u.merge(2, 3)
            let redundant = u.merge(3, 2)
            let checkpoint = u.time()
            u.merge(0, 1)
            u.merge(0, 3)
            print ok, redundant, checkpoint, u.size(2), u.time()
            u.undo()
            print u.same(0, 2), u.size(3)
            u.rollback(checkpoint)
            print u.size(0), u.size(2), u.time()
            read target
            u.rollback(target)
            print u.size(3)
        ''')
        solve = self.build(Compiler(True, libraries={'kit': NITORI}).compile(src))
        solve('0', '1 0 1 4 3\n0 2\n1 2 1\n1\n')
        solve('2', failure='require: kit/dsu.sparkle:')


if __name__ == '__main__':
    unittest.main(verbosity=2)
