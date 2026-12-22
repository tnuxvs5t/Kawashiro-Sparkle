"""Orchestration. One isolated Build per entry, with no persistent module cache."""
from pathlib import Path

from .backend import CppUnit
from .components import specialize
from .lowering import Lowerer
from .modules import Resolver, resolve_roots
from .symbols import Namespace
from .syntax import Diagnostic


class Build:
    def __init__(self, checked, reference):
        self.unit = CppUnit(checked)
        self.reference = reference
        self.notes = []
        self.records = {}
        self.private_types = set()
        self.namespaces = {}

    def module(self, module, entry=False):
        imports = {k: self.namespaces[path] for k, path in module.imports.items()}
        ns = Namespace(imports=imports)
        file = module.name if entry else module.name.replace('.', '/') + '.sparkle'
        kind = 'entry' if entry else 'library'
        try:
            Lowerer(self, ns, file, kind).lower(module.lines)
        except Diagnostic as exc:
            if not entry:
                raise Diagnostic(f'{module.path}\n  {exc}') from exc
            raise
        if not entry:
            self.namespaces[module.path] = ns

    def instantiate(self, template, arguments, depth):
        plan = specialize(template, arguments)
        child = Lowerer(self, plan.scope, template.location, 'component', depth)
        child.parameters(plan.values)
        try:
            child.lower(template.decl.body)
        except Diagnostic as exc:
            raise Diagnostic(f'实例化 {template.decl.name} 时：\n  {exc}') from exc
        return {name: plan.scope.funcs[name] for name in sorted(plan.scope.exports)}


class Compiler:
    def __init__(self, checked=False, reference=False, *, libraries=None):
        self.checked = checked
        self.reference = reference
        self.libraries = dict(libraries or {})
        self.notes = []
        self.dependencies = {}

    def compile_file(self, filename):
        return self._build(entry=Path(filename).resolve())

    def compile(self, src):
        """In-memory compilation deliberately has no implicit project."""
        return self._build(src=src)

    def _build(self, *, src=None, entry=None):
        self.notes, self.dependencies = [], {}
        graph = Resolver(resolve_roots(entry, self.libraries))
        if entry:
            src = entry.read_text(encoding='utf8')
        main = graph.visit(src, entry.name if entry else 'input.sparkle', entry)
        job = Build(self.checked, self.reference)
        for module in graph.loaded.values():
            job.module(module)
        job.module(main, entry=True)
        result = job.unit.render()
        self.dependencies = {m.name: path for path, m in graph.loaded.items()}
        self.notes = job.notes
        return result
