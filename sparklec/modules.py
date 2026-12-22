"""Local package roots, explicit import edges and dependency order. No backend imports."""
from dataclasses import dataclass
from pathlib import Path
import re
import tomllib

from .syntax import Diagnostic, Line, WORD, parse, valid_name


def project_roots(entry):
    """Only the nearest project applies. Never search cwd or global installations."""
    for directory in Path(entry).resolve().parents:
        config = directory / 'sparkle.toml'
        if not config.is_file():
            continue
        try:
            with config.open('rb') as f:
                doc = tomllib.load(f)
        except tomllib.TOMLDecodeError as exc:
            raise Diagnostic(f'{config}: {exc}') from exc
        paths = doc.get('libraries', {})
        if set(doc) - {'libraries'} or not isinstance(paths, dict):
            raise Diagnostic(f'{config}: 仅支持 [libraries] 表')
        if any(not isinstance(v, str) or not v for v in paths.values()):
            raise Diagnostic(f'{config}: 库路径必须是非空字符串')
        return {k: directory / v for k, v in paths.items()}
    return {}


def resolve_roots(entry, explicit):
    roots = project_roots(entry) if entry else {}
    for name, path in explicit.items():
        if name in roots and roots[name].resolve() != Path(path).resolve():
            raise Diagnostic(f'库 {name} 的项目声明和显式路径冲突')
        roots[name] = path
    return roots


@dataclass(frozen=True)
class Module:
    name: str
    path: Path | None
    lines: list[Line]
    imports: dict[str, Path]


class Resolver:
    def __init__(self, roots):
        self.roots = {}
        for key, path in roots.items():
            if not valid_name(key):
                raise Diagnostic(f'非法库名 {key}')
            self.roots[key] = Path(path).resolve()
        self.loaded: dict[Path, Module] = {}
        self.stack: list[tuple[Path | None, str]] = []

    def locate(self, dotted):
        package, *tail = dotted.split('.')
        if package not in self.roots:
            raise Diagnostic(f'未知库 {package}；在 [libraries] 或 --lib 中声明')
        root = self.roots[package]
        path = root.joinpath(*tail).with_suffix('.sparkle').resolve()
        if not path.is_relative_to(root):
            raise Diagnostic(f'模块越过库根目录：{dotted}')
        if not path.is_file():
            raise Diagnostic(f'找不到模块 {dotted}：{path}')
        return path

    def visit(self, source, label, path=None):
        self.stack.append((path, label))
        imports = {}
        body = []
        try:
            for item in parse(source):
                if not item.text.startswith('import '):
                    body.append(item)
                    continue
                if body or item.body is not None:
                    raise Diagnostic(f'{item.n}: import 必须位于文件开头')
                m = re.fullmatch(rf'import ({WORD}(?:\.{WORD})+|\.{WORD}(?:\.{WORD})*)(?: as ({WORD}))?', item.text)
                if not m:
                    raise Diagnostic(f'{item.n}: 应写 import package.module [as alias]')
                ref = m[1]
                if ref.startswith('.'):
                    if len(self.stack) == 1:
                        raise Diagnostic(f'{item.n}: 入口文件必须使用完整库名')
                    ref = label.rsplit('.', 1)[0] + ref
                alias = m[2] or ref.rsplit('.', 1)[-1]
                if alias in imports or not valid_name(alias):
                    raise Diagnostic(f'{item.n}: 非法或重复的模块别名 {alias}')
                try:
                    target = self.locate(ref)
                    if any(target == p for p, _ in self.stack):
                        chain = ' → '.join([k for _, k in self.stack] + [ref])
                        raise Diagnostic(f'循环导入：{chain}')
                    if target not in self.loaded:
                        text = target.read_text(encoding='utf8')
                        self.loaded[target] = self.visit(text, ref, target)
                    imports[alias] = target
                except (OSError, UnicodeError, Diagnostic) as exc:
                    raise Diagnostic(f'{item.n}: import {ref}\n  {exc}') from exc
            return Module(label, path, body, imports)
        except Diagnostic as exc:
            raise Diagnostic(f'{path or label}:{exc}') from exc
        finally:
            self.stack.pop()
