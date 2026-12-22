"""Type and policy arguments of a source component, independent of C++ spelling."""
from dataclasses import dataclass

from .symbols import Fn, Namespace, Template, owner
from .syntax import Diagnostic


@dataclass(frozen=True)
class Value:
    type: str
    expression: str


@dataclass(frozen=True)
class Specialization:
    scope: Namespace
    values: dict[str, Value]


def specialize(template: Template, arguments: list[Value | Fn]) -> Specialization:
    decl = template.decl
    scope = template.scope.fork()
    if len(decl.parameters) != len(arguments):
        raise Diagnostic(f'{decl.name} 需要 {len(decl.parameters)} 个参数')
    values = {}
    # Bind type variables from data first. Policy order is never used for inference.
    for p, arg in zip(decl.parameters, arguments):
        if p.inputs is not None:
            continue
        if not isinstance(arg, Value):
            raise Diagnostic(f'{p.name} 需要值参数')
        is_array = p.type.endswith('[]')
        key = p.type.removesuffix('[]')
        if is_array != arg.type.startswith('array:'):
            raise Diagnostic(f'{p.name} 期望 {p.type}，得到 {arg.type}')
        actual = arg.type.removeprefix('array:')
        if owner(actual) or actual.startswith('pair:') or actual == 'void':
            raise Diagnostic(f'{p.name} 的元素必须是标量或定长记录')
        if key in decl.variables and key not in scope.types:
            scope.types[key] = actual
        expected = scope.resolve(key)
        if expected != actual and not (not is_array and actual == 'int' and expected == 'i64'):
            raise Diagnostic(f'{p.name} 期望 {expected}，得到 {actual}')
        values[p.name] = Value('array:' + expected if is_array else expected, arg.expression)

    for name in decl.variables:
        if name not in scope.types:
            raise Diagnostic(f'无法从值参数推断类型变量 {name}')
    for p, f in zip(decl.parameters, arguments):
        if p.inputs is None:
            continue
        args = tuple(scope.resolve(t) for t in p.inputs)
        ret = scope.resolve(p.type)
        if not isinstance(f, Fn) or f.args != args or f.ret != ret:
            raise Diagnostic(f'策略 {p.name} 需要签名 {args} -> {ret}')
        if f.writes or f.unstable or f.recursive:
            raise Diagnostic(f'策略 {p.name} 必须无写入、不读外部可变状态且非自递归')
        scope.funcs[p.name] = f
    return Specialization(scope, values)
