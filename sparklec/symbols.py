"""Resolved identities. Names in two modules do not share a symbol table."""
from __future__ import annotations

from dataclasses import dataclass, field
from .syntax import NUM, ComponentDecl, Diagnostic


INSTANCE = '@component'


def owner(t):
    return t in ('str', INSTANCE) or t.startswith(('array:', 'rows:', 'minheap:', 'maxheap:'))


def scalar(t):
    return t in ('int', 'i64', 'bool') or t.startswith('mod:')


def pair_types(t):
    return t[5:].split(',')


def ordered(t):
    return t in NUM or (t.startswith('pair:') and all(u in NUM for u in pair_types(t)))


@dataclass(frozen=True)
class Binding:
    type: str
    mutable: bool = False
    methods: dict[str, Fn] | None = None


@dataclass(eq=False)
class Fn:
    name: str
    args: tuple
    ret: str
    writes: frozenset
    params: tuple
    symbol: str
    recursive: bool = False
    unstable: bool = False

    @property
    def borrowed(self):
        return any(owner(t) for t in self.args)

    def external_writes(self, receiver):
        """Array arguments are checked separately. Private fields share one root."""
        roots = self.writes.difference(self.params)
        if receiver is None:
            return roots
        return {'io' if root == 'io' else receiver for root in roots}


@dataclass(frozen=True)
class Template:
    decl: ComponentDecl
    scope: Namespace
    location: str


@dataclass
class Namespace:
    """Each source module owns one namespace. Only exports cross an import."""
    types: dict[str, str] = field(default_factory=dict)
    funcs: dict[str, Fn] = field(default_factory=dict)
    templates: dict[str, Template] = field(default_factory=dict)
    imports: dict[str, Namespace] = field(default_factory=dict)
    exports: set[str] = field(default_factory=set)

    def contains(self, name):
        return (name in self.imports or name in self.types
                or name in self.funcs or name in self.templates)

    def fork(self):
        # Components see declarations that precede their definition.
        return Namespace(self.types.copy(), self.funcs.copy(), self.templates.copy(),
                         self.imports.copy())

    def lookup(self, name):
        if '.' not in name:
            return self, name
        alias, member = name.split('.', 1)
        if alias not in self.imports:
            raise Diagnostic(f'未导入模块 {alias}')
        scope = self.imports[alias]
        if member not in scope.exports:
            raise Diagnostic(f'{name} 未公开或不存在')
        return scope, member

    def resolve(self, name):
        if name in (*NUM, 'bool'):
            return name
        scope, key = self.lookup(name)
        if key not in scope.types:
            raise Diagnostic(f'未知值类型 {name}')
        return scope.types[key]
