"""Type-check and lower one isolated scope into a shared translation unit."""
import ast
import json
import re

from .backend import FunctionHeader, cpp, ctype
from .components import Value
from .schedule import choose_schedule
from .symbols import INSTANCE, Binding, Fn, Template, ordered, owner, pair_types, scalar
from .syntax import (NUM, WORD, PATTERN, QUALIFIED, Diagnostic, declaration,
                     ComponentDecl, FunctionDecl, RecordDecl, ModDecl, valid_name)


class Lowerer:
    def __init__(self, build, scope, file, kind, depth=2):
        self.build = build
        self.unit = build.unit
        self.scope = scope
        self.file = file
        self.kind = kind
        self.prefix = '' if kind == 'entry' else self.unit.prefix()
        self.env = {}
        self.init_only = set()
        self.n = 0
        self.depth = depth
        self.nonneg, self.active = set(), set()
        self.fn = None
        self.in_step = False
        self.loops = 0

    def ident(self, name):
        return self.prefix + name if self.prefix else cpp(name)

    def emit(self, text):
        self.unit.emit(self.depth, text, self.file, self.n)

    def note(self, text):
        self.build.notes.append(f'{self.file}:{text}')

    @property
    def site(self):
        return json.dumps(f'{self.file}:{self.n}')

    def fail(self, msg):
        raise Diagnostic(msg)

    def fresh(self, name):
        if not valid_name(name) or name in self.env or self.scope.contains(name):
            self.fail(f'非法、保留或重复的名字 {name}')

    def qualified(self, node):
        if isinstance(node, ast.Name):
            return node.id
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in self.scope.imports):
            return f'{node.value.id}.{node.attr}'
        return None

    def bind(self, name, t, mutable=False):
        self.fresh(name)
        self.env[name] = Binding(t, mutable)

    def pattern(self, p, ty, mutable=False):
        if not p.startswith('('):
            self.bind(p, ty, mutable)
            return self.ident(p), [p]
        if not ty.startswith('pair:'):
            self.fail('只有二元组能解构')
        names = [v.strip() for v in p[1:-1].split(',')]
        for k, t in zip(names, pair_types(ty)):
            self.bind(k, t, mutable)
        return '[' + ', '.join(map(self.ident, names)) + ']', names

    def product(self, types):
        if len(types) != 2 or any(owner(t) or t == 'void' or t.startswith('pair:') for t in types):
            self.fail('需要两个非容器、非元组值')
        self.unit.headers.add('utility')
        return 'pair:' + ','.join(types)

    def type_expr(self, x):
        if (name := self.qualified(x)) is not None:
            return self.scope.resolve(name)
        if isinstance(x, ast.Tuple):
            return self.product([self.type_expr(y) for y in x.elts])
        self.fail('需要类型名或类型对')

    def same(self, got, want):
        if got.startswith('pair:') and want.startswith('pair:'):
            for a, b in zip(pair_types(got), pair_types(want)):
                self.same(a, b)
            return
        if got != want and not (got == 'int' and want == 'i64'):
            self.fail(f'需要 {want}，得到 {got}')

    def writable_root(self, root):
        if root != 'io' and (root not in self.env or not self.env[root].mutable):
            self.fail(f'{root} 不是可写变量')

    def write(self, root):
        self.writable_root(root)
        if self.kind == 'component' and root == 'io' and not self.fn:
            self.fail('组件初始化不允许隐式 I/O')
        if self.fn and root in self.captured and root not in self.fn.writes:
            self.fail(f'{self.fn.name} 未声明 writes {root}')
        if root in self.active:
            self.fail(f'正在遍历 {root}，不能直接或间接改写该容器')

    def expr(self, text):
        try:
            return ast.parse(text.strip(), mode='eval').body
        except SyntaxError:
            self.fail(f'表达式不合法：{text}')

    def need(self, node, t):
        got, s = self.val(node)
        self.same(got, t)
        return s

    def index(self, a, i):
        if not self.unit.checked:
            return f'{a}[{i}]'
        self.unit.helpers.add('index')
        return f'sparkle_at({a}, {i}, {self.site})'

    def val(self, x, effects=False):
        # An expression yields a value and code. Owners are only consumed by
        # explicitly supported operations. Effectful calls are never nested.
        if isinstance(x, ast.Constant) and type(x.value) is int:
            if 0 <= x.value < 2**31:
                return 'int', str(x.value)
            if 0 <= x.value < 2**63:
                return 'i64', str(x.value) + 'LL'
            self.fail('整数字面量超出 i64')
        if isinstance(x, ast.Name):
            if x.id in ('true', 'false'):
                return 'bool', x.id
            if x.id not in self.env:
                self.fail(f'未知变量 {x.id}')
            if self.fn and x.id in self.init_only:
                self.fail(f'构造数组 {x.id} 只在初始化期有效；若要保存请显式 copy')
            if self.fn and x.id in self.captured and self.env[x.id].mutable:
                if self.fn.borrowed:
                    self.fail(f'有数组形参时不能捕获外部可变状态 {x.id}；请改为显式参数')
                self.fn.unstable = True
            return self.env[x.id].type, self.ident(x.id)
        if isinstance(x, ast.Tuple):
            items = [self.val(y) for y in x.elts]
            t = self.product([k for k, _ in items])
            return t, ctype(t) + '{' + ', '.join(s for _, s in items) + '}'
        if isinstance(x, ast.Attribute):
            t, s = self.val(x.value)
            if x.attr not in self.build.records.get(t, {}):
                self.fail(f'{t} 没有字段 {x.attr}')
            return self.build.records[t][x.attr], s + '.' + cpp(x.attr)
        if isinstance(x, ast.Subscript):
            t, a = self.val(x.value)
            i = self.need(x.slice, 'int')
            if t == 'str':
                return 'int', f'int(static_cast<unsigned char>({self.index(a, i)}))'
            if not t.startswith(('array:', 'rows:')):
                self.fail(f'{t} 不能下标访问')
            part = t.split(':', 1)[1]
            ty = 'array:' + part if t.startswith('rows:') else part
            return ty, self.index(a, i)
        if isinstance(x, ast.UnaryOp):
            if isinstance(x.op, ast.Not):
                return 'bool', f"(!{self.need(x.operand, 'bool')})"
            t, a = self.val(x.operand)
            if t in NUM and isinstance(x.op, ast.USub):
                return t, f'(-{a})'
            if t in NUM and isinstance(x.op, ast.Invert):
                return t, f'(~{a})'
        if isinstance(x, ast.IfExp):
            cond = self.need(x.test, 'bool')
            l, a = self.val(x.body)
            r, b = self.val(x.orelse)
            if l in NUM and r in NUM:
                l = 'i64' if 'i64' in (l, r) else 'int'
            elif l != r or owner(l) or l == 'void':
                self.fail('条件表达式两侧需要相容的值类型')
            return l, f'({cond} ? {a} : {b})'
        if isinstance(x, ast.BoolOp):
            op = ' && ' if isinstance(x.op, ast.And) else ' || '
            return 'bool', '(' + op.join(self.need(y, 'bool') for y in x.values) + ')'
        if isinstance(x, (ast.BinOp, ast.Compare)):
            if isinstance(x, ast.Compare) and len(x.ops) != 1:
                self.fail('不要连写比较；请用 and')
            comp = isinstance(x, ast.Compare)
            op = x.ops[0] if comp else x.op
            l, a = self.val(x.left)
            r, b = self.val(x.comparators[0] if comp else x.right)
            sym = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Lt: '<',
                   ast.FloorDiv: '//', ast.Mod: '%', ast.BitAnd: '&', ast.BitOr: '|',
                   ast.BitXor: '^', ast.LShift: '<<', ast.RShift: '>>',
                   ast.Gt: '>', ast.LtE: '<=', ast.GtE: '>=', ast.Eq: '==',
                   ast.NotEq: '!='}.get(type(op))
            if not sym:
                self.fail('不支持此运算；整数向下取整用 //，除数必须为正')
            if l in NUM and r in NUM:
                t = 'i64' if 'i64' in (l, r) else 'int'
                if sym in ('//', '%'):
                    self.unit.helpers.add('integer')
                    op = 'div' if sym == '//' else 'rem'
                    return t, f'sparkle_{op}<{ctype(t)}>({a}, {b}, {self.site})'
                if sym in ('<<', '>>'):
                    t = l
            elif l == r and (l.startswith('mod:') or l == 'bool'):
                if sym not in ('==', '!=') and (l == 'bool' or sym not in ('+', '-', '*')):
                    self.fail(f'{l} 不支持 {sym}')
                t = l
            else:
                self.fail(f'不能混算 {l} {sym} {r}')
            return 'bool' if comp else t, f'({a} {sym} {b})'
        if isinstance(x, ast.Call) and not x.keywords:
            if (name := self.qualified(x.func)) is not None:
                return self.call(name, x.args, effects)
            if isinstance(x.func, ast.Attribute):
                return self.method(x.func.value, x.func.attr, x.args, effects)
        self.fail('不支持的表达式')

    def call(self, name, args, effects):
        if name in ('min', 'max') and len(args) == 2:
            l, a = self.val(args[0])
            r, b = self.val(args[1])
            if l not in NUM or r not in NUM:
                self.fail('min/max 仅接受整数')
            t = 'i64' if 'i64' in (l, r) else 'int'
            return t, f'std::{name}<{ctype(t)}>({a}, {b})'
        if name == 'len' and len(args) == 1:
            t, a = self.val(args[0])
            if not owner(t) or t == INSTANCE:
                self.fail('len 需要容器')
            return 'int', f'int({a}.size())'
        if name in ('lower_bound', 'upper_bound') and len(args) == 2:
            t, a = self.val(args[0])
            if not t.startswith('array:') or not ordered(t[6:]):
                self.fail('二分查找需要已排序的整数或整数对数组')
            k = self.need(args[1], t[6:])
            return 'int', f'int(std::{name}({a}.begin(), {a}.end(), static_cast<{ctype(t[6:])}>({k})) - {a}.begin())'
        ns, key = self.scope.lookup(name)
        if key in ns.types or name == 'i64':
            t = 'i64' if name == 'i64' else ns.types[key]
            if t in self.build.records:
                fields = self.build.records[t]
                if len(fields) != len(args):
                    self.fail(f'{name} 字段数不匹配')
                s = ', '.join(self.need(x, field) for x, field in zip(args, fields.values()))
                return t, ctype(t) + '{' + s + '}'
            if len(args) == 1 and (t.startswith('mod:') or t in NUM):
                value = self.need(args[0], t if t == 'int' else 'i64')
                return t, f'static_cast<{ctype(t)}>({value})'
        if key in ns.templates:
            self.fail('组件必须绑定到 let 或 var')
        if key not in ns.funcs:
            self.fail(f'未知调用或参数数目错误：{name}')
        return self.invoke(ns.funcs[key], args, effects)

    def invoke(self, f, args, effects, receiver=None):
        # For a method, val(receiver) already checked the caller's actual root.
        # Private mutable storage of a local instance is not an outer capture.
        if self.fn and receiver is None and f.unstable:
            if self.fn.borrowed:
                self.fail(f'有数组形参时不能通过 {f.name} 间接访问外部可变状态')
            self.fn.unstable = True
        if self.in_step:
            self.fail('step 禁止用户函数调用，避免闭包间接读取目标')
        if f.writes and not effects:
            self.fail(f'有写入的 {f.name} 必须独立成句或独占赋值右侧')
        for root in sorted(f.external_writes(receiver)):
            self.write(root)
        if len(f.args) != len(args):
            self.fail(f'{f.name} 参数数目不匹配')
        s, roots = [], {}
        for k, x, t in zip(f.params, args, f.args):
            if owner(t):
                mutable = k in f.writes
                if mutable:
                    if not (isinstance(x, ast.Call) and isinstance(x.func, ast.Name)
                            and x.func.id == 'edit' and not x.keywords and len(x.args) == 1):
                        self.fail(f'参数 {k} 会被修改，调用处请写 edit(数组名)')
                    x = x.args[0]
                if not isinstance(x, ast.Name):
                    self.fail('只接受具名数组参数，不接受临时值或子位置')
                if x.id in roots and (mutable or roots[x.id]):
                    self.fail(f'数组 {x.id} 在同一调用中重复借用且至少一处可写')
                roots[x.id] = mutable
                if mutable:
                    self.write(x.id)
            s.append(self.need(x, t))
        if f is self.fn:
            f.recursive = True
        callee = 'sparkle_self' if f is self.fn else f.symbol
        if f.recursive:
            s.insert(0, callee)
        return f.ret, callee + '(' + ', '.join(s) + ')'

    def method(self, target, name, args, effects):
        t, a = self.val(target)
        if t == INSTANCE:
            entry = self.env[target.id].methods.get(name)
            if entry is None:
                self.fail(f'{target.id}.{name} 未公开或不存在')
            return self.invoke(entry, args, effects, target.id)
        if not effects:
            self.fail(f'{name} 可能写入容器，必须独立成句或独占赋值右侧')
        self.write(self.root(target))
        if t.startswith(('array:', 'minheap:', 'maxheap:')):
            e = t.split(':', 1)[1]
            seq = t.startswith('array:')
            if name == 'push' and len(args) == 1:
                op = 'push_back' if seq else 'push'
                return 'void', f'{a}.{op}({self.need(args[0], e)})'
            if name == 'pop' and not args:
                self.unit.helpers.add('pop')
                op = 'back' if seq else 'top'
                return e, f'sparkle_pop_{op}({a}, {self.site})'
            if seq and not args and name == 'reverse':
                return 'void', f'std::reverse({a}.begin(), {a}.end())'
            if seq and name == 'resize' and len(args) == 2:
                self.unit.helpers.add('size')
                size, fill = self.need(args[0], 'int'), self.need(args[1], e)
                return 'void', f'{a}.resize(sparkle_size({size}), {fill})'
            if seq and not args and name == 'sort' and ordered(e):
                return 'void', f'std::sort({a}.begin(), {a}.end())'
        self.fail(f'{t} 没有匹配的 {name} 操作')

    def root(self, x):
        while isinstance(x, (ast.Attribute, ast.Subscript)):
            x = x.value
        if not isinstance(x, ast.Name):
            self.fail('写入必须基于具名变量')
        return x.id

    def initializer(self, x):
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and not x.keywords:
            name, args = x.func.id, x.args
            if name == 'copy' and len(args) == 1:
                t, a = self.val(args[0])
                if t in ('str', INSTANCE) or not owner(t):
                    self.fail('copy 仅用于容器')
                self.note(f'{self.n}: 显式复制 {ast.unparse(args[0])}，成本与容器大小成正比')
                return t, a
            if name in ('minheap', 'maxheap') and len(args) in (1, 2):
                e = self.type_expr(args[0]) if len(args) == 1 else self.product([self.type_expr(x) for x in args])
                if not ordered(e):
                    self.fail('堆按整数或两个整数的字典序排列')
                self.unit.headers.update(('queue', 'functional'))
                t = name + ':' + e
                return t, ctype(t) + '()'
            if name == 'vec' and len(args) == 1:
                t = 'array:' + self.type_expr(args[0])
                return t, ctype(t) + '()'
            if name in ('array', 'rows') and len(args) == 2:
                self.unit.helpers.add('size')
                n = self.need(args[0], 'int')
                if name == 'rows':
                    t = 'rows:' + self.type_expr(args[1])
                    return t, f'{ctype(t)}(sparkle_size({n}))'
                e, v = self.val(args[1])
                if owner(e) or e == 'void':
                    self.fail('array 初值应为单个值')
                t = 'array:' + e
                return t, f'{ctype(t)}(sparkle_size({n}), {v})'
        t, v = self.val(x, effects=True)
        if owner(t):
            self.fail('容器不隐式复制；需要独立副本时写 copy(...)')
        if t == 'void':
            self.fail('无返回值')
        return t, v

    def loop(self, name, lo, hi, reverse):
        tag = f'{self.prefix}sparkle_{self.n}'
        self.emit(f'const int {tag}_lo = {lo}, {tag}_hi = {hi};')
        i = self.ident(name)
        if reverse:
            self.emit(f'for (int {i} = {tag}_hi; {i} > {tag}_lo;) {{')
            self.depth += 1
            self.emit(f'--{i};')
        else:
            self.emit(f'for (int {i} = {tag}_lo; {i} < {tag}_hi; ++{i}) {{')
            self.depth += 1

    def close(self, suffix=''):
        self.depth -= 1
        self.emit('}' + suffix)

    def step(self, budget, dst, idx, lower, upper, rhs):
        budget = int(budget or 0)
        if budget > 64:
            self.fail('step 延迟预算最大为 64 个标量槽')
        if dst not in self.env:
            self.fail(f'未知数组 {dst}')
        self.write(dst)
        t = self.env[dst].type
        if not t.startswith('array:'):
            self.fail('step 目标必须是一维数组')
        lo = self.need(self.expr(lower), 'int')
        hi = self.need(self.expr(upper), 'int')
        self.bind(idx, 'int')
        expr = self.expr(rhs)
        self.in_step = True
        v = self.need(expr, t[6:])
        reverse, delay = choose_schedule(expr, dst, idx, budget, self.nonneg)
        self.in_step = False
        if delay and not scalar(t[6:]):
            self.fail('带延迟的 step 只支持标量数组')
        if delay and not self.build.reference:
            self.unit.headers.add('array')
            self.unit.helpers.add('roll')
            order = '降序' if reverse else '升序'
            self.note(f'{self.n}: step {dst} → {order}，延迟 {delay} 个标量槽（预算 {budget}）')
            direction = 'true' if reverse else 'false'
            self.emit(f'sparkle_roll<{delay}, {direction}>({self.ident(dst)}, {lo}, {hi}, {self.site},')
            self.emit(f'    [&](int {self.ident(idx)}) -> {ctype(t[6:])} {{ return {v}; }});')
            del self.env[idx]
            return
        if self.build.reference:
            # Compile the same accepted language, but write a separate result.
            # Reads still refer to the old owner, including inside index terms.
            self.note(f'{self.n}: step {dst} → 参考模式，复制整个数组后升序写入')
            self.emit('{')
            self.depth += 1
            self.emit(f'auto sparkle_next = {self.ident(dst)};')
            target, reverse = 'sparkle_next', False
        else:
            self.note(f'{self.n}: step {dst} → ' + ('降序' if reverse else '升序')
                              + '原地更新，额外空间 O(1)')
            target = self.ident(dst)
        self.loop(idx, lo, hi, reverse)
        i = self.ident(idx)
        a = self.index(target, i)
        self.emit(f'{a} = {v};')
        self.close()
        if self.build.reference:
            self.emit(f'{self.ident(dst)}.swap(sparkle_next);')
            self.close()
        del self.env[idx]

    def function(self, decl):
        name, w = decl.name, decl.writes
        args = []
        for p in decl.parameters:
            t = p.type
            ty = ('array:' + self.scope.resolve(t[:-2])
                  if t.endswith('[]') else self.scope.resolve(t))
            args.append((p.name, ty))
        borrowed = {k for k, t in args if owner(t)}
        for root in sorted(w.difference(borrowed)):
            # A method declaration grants a permission; it executes no effect.
            self.writable_root(root)
            if borrowed and root != 'io':
                self.fail('有数组形参时不允许再写外部变量')
        ret = self.scope.resolve(decl.result) if decl.result != 'void' else 'void'
        f = Fn(name, tuple(t for _, t in args), ret, w, tuple(k for k, _ in args), self.ident(name))
        self.scope.funcs[name] = self.fn = f
        self.captured = set(self.env) | {'io'}
        sig = []
        for k, t in args:
            prefix = '' if k in w else 'const '
            ref = '&' if owner(t) else ''
            sig.append(f'{prefix}{ctype(t)}{ref} {self.ident(k)}')
        self.emit(FunctionHeader(f, tuple(sig), bool(self.prefix)))
        self.depth += 1
        returned = self.block(decl.body, args)
        self.close(';')
        self.fn = None
        if not returned and ret != 'void':
            self.fail(f'{name} 不是所有分支都返回值')

    def loop_body(self, body):
        self.loops += 1
        self.block(body)
        self.loops -= 1
        self.close()

    def block(self, lines, args=(), top=False):
        env, facts = self.env, self.nonneg
        self.env, self.nonneg = env.copy(), facts.copy()
        for k, t in args:
            self.bind(k, t, k in self.fn.writes)
        returned = False
        it = iter(lines)
        line = next(it, None)
        while line:
            self.n, s, body = line.n, line.text, line.body
            if body == []:
                self.fail('空代码块')
            if top:
                public, decl = declaration(line)
                if decl:
                    self.declare(decl, public)
                    line = next(it, None)
                    continue
                if self.kind == 'library':
                    self.fail('库顶层只能声明类型、函数或组件，不允许执行语句')
            if body is None:
                returned |= self.simple(s)
            elif m := re.fullmatch(r'if (.+):', s):
                cond = self.need(self.expr(m[1]), 'bool')
                self.emit(f'if ({cond}) {{')
                self.depth += 1
                yes = self.block(body)
                self.close()
                line = next(it, None)
                if line and line.text == 'else:':
                    if not line.body:
                        self.n = line.n
                        self.fail('空 else')
                    self.emit('else {')
                    self.depth += 1
                    no = self.block(line.body)
                    self.close()
                    returned |= yes and no
                    line = next(it, None)
                continue
            elif m := re.fullmatch(r'while (.+):', s):
                cond = self.need(self.expr(m[1]), 'bool')
                self.emit(f'while ({cond}) {{')
                self.depth += 1
                self.loop_body(body)
            elif m := re.fullmatch(r'repeat (.+):', s):
                hi = self.need(self.expr(m[1]), 'int')
                self.loop('sparkle_repeat_' + str(self.n), '0', hi, False)
                self.loop_body(body)
            elif m := re.fullmatch(rf'for ({PATTERN}) in (.+?)(?: where (.+))?:', s):
                idx, domain, guard = m.groups()
                root = None
                reverse = domain.startswith('rev ')
                if reverse:
                    domain = domain[4:].strip()
                if '..<' in domain:
                    a, b = domain.split('..<', 1)
                    lo, hi = (self.need(self.expr(k), 'int') for k in (a, b))
                    _, names = self.pattern(idx, 'int')
                    self.loop(idx, lo, hi, reverse)
                else:
                    x = self.expr(domain)
                    t, v = self.val(x)
                    if not t.startswith('array:'):
                        self.fail('for 需要数组、一行邻接表或半开整数区间')
                    ty = t[6:]
                    root = self.root(x)
                    pattern, names = self.pattern(idx, ty)
                    if reverse:
                        self.unit.headers.add('ranges')
                        v = f'std::views::reverse({v})'
                    decl = 'const auto&' if idx.startswith('(') else f'const {ctype(ty)}'
                    self.emit(f'for ({decl} {pattern} : {v}) {{')
                    self.depth += 1
                before = self.active
                if root:
                    self.active = before | {root}
                if guard:
                    ok = self.need(self.expr(guard), 'bool')
                    self.emit(f'if (!({ok})) continue;')
                self.loop_body(body)
                self.active = before
                for k in names:
                    del self.env[k]
            else:
                self.fail(f'未识别的块头：{s}')
            line = next(it, None)
        self.env, self.nonneg = env, facts
        return returned

    def read(self, text):
        self.write('io')
        mutable = text.startswith('var ')
        if mutable:
            text = text[4:]
        for part in text.split(','):
            m = re.fullmatch(rf'({WORD})(?:\[(.+)\])?(?:\s*:\s*({QUALIFIED}))?', part.strip())
            if not m:
                self.fail('输入格式：read n, a[n]: i64')
            name, size, typename = m.groups()
            if typename == 'str':
                if size or mutable:
                    self.fail('str 只能按只读的单个词输入')
                self.unit.headers.add('string')
                t = 'str'
            else:
                t = self.scope.resolve(typename or 'int')
                if t not in NUM and not t.startswith('mod:'):
                    self.fail('read 仅支持整数、模数、str 和数值数组')
            var = self.ident(name)
            if size:
                self.unit.helpers.add('size')
                length = self.need(self.expr(size), 'int')
                ty = 'array:' + t
                self.bind(name, ty, mutable)
                self.emit(f'{ctype(ty)} {var}(sparkle_size({length}));')
                self.emit(f'for (auto& sparkle_item : {var}) {{')
                self.depth += 1
                var = 'sparkle_item'
            else:
                self.bind(name, t, mutable)
                self.emit(f'{ctype(t)} {var};')
            self.emit(f'if (!(std::cin >> {var})) throw std::runtime_error("read: " {self.site});')
            if size:
                self.close()

    def output(self, text):
        self.write('io')
        x = self.expr(text)
        items = x.elts if isinstance(x, ast.Tuple) else [x]
        vals = []
        for item in items:
            if isinstance(item, ast.Constant) and isinstance(item.value, str) and all(
                    32 <= ord(ch) < 127 for ch in item.value):
                vals.append(json.dumps(item.value))
                continue
            t, v = self.val(item)
            if len(items) == 1 and t.startswith('array:') and scalar(t[6:]):
                self.unit.helpers.add('print')
                self.emit(f'sparkle_print({v});')
                return
            if not scalar(t) and t != 'str':
                self.fail('print 只接受标量、文本或一个标量数组')
            vals.append(v)
        if not vals:
            self.fail('print 需要非空实参')
        self.emit("std::cout << " + " << ' ' << ".join(vals) + r" << '\n';")

    def simple(self, s):
        if s.startswith('read '):
            self.read(s[5:])
        elif s.startswith('print '):
            self.output(s[6:])
        elif s in ('break', 'continue'):
            if not self.loops:
                self.fail(f'{s} 只能在循环内使用')
            self.emit(s + ';')
        elif m := re.fullmatch(rf'(let|var) ({PATTERN}) *= *(.+)', s):
            rhs = self.expr(m[3])
            if isinstance(rhs, ast.Call) and (key := self.qualified(rhs.func)):
                ns, name = self.scope.lookup(key)
                if name in ns.templates:
                    self.construct(m[2], ns.templates[name], rhs, m[1] == 'var')
                    return False
            t, v = self.initializer(rhs)
            target, _ = self.pattern(m[2], t, m[1] == 'var')
            const = 'const ' if m[1] == 'let' else ''
            ty = 'auto' if owner(t) or m[2].startswith('(') else ctype(t)
            self.emit(f'{const}{ty} {target} = {v};')
        elif s.startswith('require '):
            x = self.expr(s[8:])
            v = self.need(x, 'bool')
            self.emit(f'if (!({v})) throw std::runtime_error("require: " {self.site});')
            if (isinstance(x, ast.Compare) and isinstance(x.left, ast.Name)
                    and isinstance(x.ops[0], (ast.Gt, ast.GtE))
                    and isinstance(x.comparators[0], ast.Constant) and x.comparators[0].value == 0
                    and not self.env[x.left.id].mutable):
                self.nonneg.add(x.left.id)
        elif m := re.fullmatch(rf'step(?:\[([0-9]+)\])? ({WORD})\[({WORD}) in (.+?)\.\.<(.+?)\] *= *(.+)', s):
            self.step(*m.groups())
        elif s == 'return' or s.startswith('return '):
            if self.fn is None:
                self.fail('return 只能在函数内使用')
            if self.fn.ret == 'void':
                if s != 'return':
                    self.fail('无返回值函数不能返回值')
                self.emit('return;')
            else:
                self.emit('return ' + self.need(self.expr(s[6:]), self.fn.ret) + ';')
            return True
        elif m := re.fullmatch(r'(.+?)(?<![=<>!])([+*^|&-]?=)(?!=)(.+)', s):
            x = self.expr(m[1])
            self.write(self.root(x))
            t, target = self.val(x)
            if owner(t):
                self.fail('不能对整个容器赋值')
            op = m[2]
            got, val = self.val(self.expr(m[3]), effects=True)
            self.same(got, t)
            if op != '=' and t not in NUM and not (t.startswith('mod:') and op in ('+=', '-=', '*=')):
                self.fail(f'{t} 不支持 {op}')
            self.emit(f'{target} {op} {val};')
        else:
            x = self.expr(s)
            if not isinstance(x, ast.Call):
                self.fail('应为声明、赋值或调用')
            _, val = self.val(x, effects=True)
            self.emit(val + ';')
        return False


    def declare(self, decl, public):
        line = self.n
        if self.kind == 'entry' and public:
            self.fail('pub 只用于库声明或组件方法')
        if self.kind == 'component' and not isinstance(decl, FunctionDecl):
            self.fail('组件内只允许初始化语句与方法')
        name = decl.name
        self.fresh(name)
        signature = []
        if isinstance(decl, FunctionDecl):
            self.function(decl)
            f = self.scope.funcs[name]
            signature = [*f.args, f.ret]
        elif isinstance(decl, ModDecl):
            if not 2 <= decl.modulus < 2**31:
                self.fail('模数范围为 [2, 2^31)')
            self.scope.types[name] = f'mod:{decl.modulus}'
            self.unit.helpers.add('mod')
        elif isinstance(decl, RecordDecl):
            fields = {}
            for field in decl.fields:
                self.n = field.n
                key, _, ty = field.text.partition(':')
                if not valid_name(key) or key in fields or key == name or field.body is not None:
                    self.fail(f'重复或非法字段 {key}')
                fields[key] = self.scope.resolve(ty.strip())
            symbol = self.ident(name)
            self.scope.types[name] = symbol
            self.build.records[symbol] = fields
            if self.kind == 'library' and not public:
                self.build.private_types.add(symbol)
            signature = fields.values()
            parts = ' '.join(f'{ctype(t)} {cpp(k)};' for k, t in fields.items())
            self.emit(f'struct {symbol} {{ {parts} }};')
        elif isinstance(decl, ComponentDecl):
            if self.kind != 'library':
                self.fail('component 必须在库模块中声明')
            for key in (*decl.variables, *(p.name for p in decl.parameters)):
                self.fresh(key)
            for p in decl.parameters:
                for t in (*(p.inputs or ()), p.type.removesuffix('[]')):
                    if t not in decl.variables:
                        signature.append(self.scope.resolve(t))
            self.scope.templates[name] = Template(decl, self.scope.fork(), self.file)
        else:
            self.fail('未知声明')
        self.n = line
        if public:
            if any(t.removeprefix('array:') in self.build.private_types for t in signature):
                self.fail(f'{name} 的公共签名泄漏了私有记录')
            self.scope.exports.add(name)

    def construct(self, name, template, call, mutable):
        self.fresh(name)
        decl = template.decl
        if call.keywords or len(call.args) != len(decl.parameters):
            self.fail(f'{decl.name} 需要 {len(decl.parameters)} 个位置参数')
        args = []
        for p, x in zip(decl.parameters, call.args):
            if p.inputs is not None:
                key = self.qualified(x)
                if not key:
                    self.fail(f'策略 {p.name} 需要具名函数')
                ns, member = self.scope.lookup(key)
                if member not in ns.funcs:
                    self.fail(f'{key} 不是函数')
                if ns.funcs[member] is self.fn:
                    self.fail('不能将正在定义的函数作为组件策略')
                args.append(ns.funcs[member])
            else:
                if p.type.endswith('[]') and not isinstance(x, ast.Name):
                    self.fail(f'{p.name} 构造输入必须是具名数组')
                args.append(Value(*self.val(x)))
        methods = self.build.instantiate(template, args, self.depth)
        self.env[name] = Binding(INSTANCE, mutable, methods)

    def parameters(self, values):
        # Input arrays are only borrowed for initialization. Persistent
        # state must be materialized by ordinary source code.
        for name, arg in values.items():
            self.bind(name, arg.type)
            if owner(arg.type):
                self.init_only.add(name)
            ref = '&' if owner(arg.type) else ''
            self.emit(f'[[maybe_unused]] const {ctype(arg.type)}{ref} '
                      f'{self.ident(name)} = {arg.expression};')

    def lower(self, lines):
        try:
            self.block(lines, top=True)
        except Diagnostic as exc:
            raise Diagnostic(f'{self.file}:{self.n}: {exc}') from exc
