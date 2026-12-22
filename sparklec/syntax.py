"""Line-oriented syntax; no filesystem access or code generation."""
from dataclasses import dataclass
import keyword
import re


class Diagnostic(Exception):
    pass


@dataclass
class Line:
    n: int
    text: str
    body: list | None


def parse(text):
    # Source is line-oriented. Expressions use only a whitelisted subset
    # of Python's expression grammar; nothing from the source is executed.
    root = []
    levels = [root]
    for n, raw in enumerate(text.splitlines(), 1):
        raw = raw.partition('#')[0].rstrip()
        if not raw:
            continue
        s = raw.lstrip(' ')
        d, rem = divmod(len(raw) - len(s), 4)
        if rem or '\t' in raw or d >= len(levels):
            raise Diagnostic(f'{n}: 缩进应为四个空格，不能跳层')
        if not re.fullmatch(r'[ -~]+', s):
            raise Diagnostic(f'{n}: 代码使用 ASCII；注释可用中文')
        del levels[d+1:]
        node = Line(n, s, [] if s.endswith(':') else None)
        levels[-1].append(node)
        if node.body is not None:
            levels.append(node.body)
    # Desugar adjacent elif blocks without changing the source line of a guard.
    def chains(lines):
        out = []
        for item in reversed(lines):
            if item.body is not None:
                item.body = chains(item.body)
            if item.text.startswith('elif ') and item.body:
                body = [Line(item.n, item.text[2:], item.body)]
                if out and out[-1].text == 'else:':
                    body.append(out.pop())
                item = Line(item.n, 'else:', body)
            out.append(item)
        return out[::-1]
    return chains(root)


WORD = r'[A-Za-z][A-Za-z0-9_]*'
PATTERN = rf'(?:{WORD}|\(\s*{WORD}\s*,\s*{WORD}\s*\))'
NUM = ('int', 'i64')
RESERVED = set(('fn writes io let var read print for where in repeat step require '
                'if else return true false and or not bool int i64 record type mod '
                'array rows copy min max len void rev str vec minheap maxheap '
                'lower_bound upper_bound edit pub import component as').split())


QUALIFIED = rf'{WORD}(?:\.{WORD})?'


def valid_name(name):
    return (bool(re.fullmatch(WORD, name)) and not name.startswith('sparkle_')
            and '__' not in name and not keyword.iskeyword(name) and name not in RESERVED)


@dataclass(frozen=True)
class Parameter:
    name: str
    type: str
    # None: value/array. Empty tuple: a function of zero arguments.
    inputs: tuple[str, ...] | None = None


@dataclass(frozen=True)
class FunctionDecl:
    name: str
    parameters: tuple[Parameter, ...]
    result: str
    writes: frozenset[str]
    body: list[Line]


@dataclass(frozen=True)
class RecordDecl:
    name: str
    fields: list[Line]


@dataclass(frozen=True)
class ModDecl:
    name: str
    modulus: int


@dataclass(frozen=True)
class ComponentDecl:
    name: str
    variables: tuple[str, ...]
    parameters: tuple[Parameter, ...]
    body: list[Line]


def _split(text):
    """Separate formal parameters, keeping commas inside function types."""
    if not text.strip():
        return ()
    depth = start = 0
    fields = []
    for i, ch in enumerate(text):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth < 0:
                raise Diagnostic('参数中多余的右括号')
        elif ch == ',' and not depth:
            fields.append(text[start:i].strip())
            start = i + 1
    if depth:
        raise Diagnostic('参数括号未闭合')
    fields.append(text[start:].strip())
    return tuple(fields)


def _parameters(text, policies=False):
    params = []
    names = set()
    for item in _split(text):
        name, _, annotation = item.partition(':')
        name, annotation = name.strip(), annotation.strip()
        if not valid_name(name) or name in names:
            raise Diagnostic(f'非法或重复的参数 {name}')
        names.add(name)
        if re.fullmatch(rf'{QUALIFIED}(?:\[\])?', annotation):
            params.append(Parameter(name, annotation))
        elif policies and (m := re.fullmatch(rf'fn\((.*)\)\s*->\s*({QUALIFIED})', annotation)):
            inputs = _split(m[1])
            if any(not re.fullmatch(QUALIFIED, t) for t in inputs):
                raise Diagnostic('策略参数必须为值类型')
            params.append(Parameter(name, m[2], inputs))
        else:
            raise Diagnostic(f'不支持的参数声明 {item}')
    return tuple(params)


def declaration(line):
    """Recognize declarations only at top level, not by splitting source text."""
    public = line.text.startswith('pub ')
    text = line.text.removeprefix('pub ')
    if line.body is None:
        if m := re.fullmatch(rf'type ({WORD}) *= *mod\(([0-9]+)\)', text):
            return public, ModDecl(m[1], int(m[2]))
        if m := re.fullmatch(rf'fn ({WORD})\((.*?)\) -> ({QUALIFIED}) *= *(.+)', text):
            return public, FunctionDecl(m[1], _parameters(m[2]), m[3], frozenset(),
                                        [Line(line.n, 'return ' + m[4], None)])
    else:
        if m := re.fullmatch(rf'record ({WORD}):', text):
            return public, RecordDecl(m[1], line.body)
        if m := re.fullmatch(rf'fn ({WORD})\((.*?)\)(?: -> ({QUALIFIED}))?(?: writes (.+))?:', text):
            writes = _split(m[4] or '')
            if len(set(writes)) != len(writes):
                raise Diagnostic('writes 中有重复根')
            return public, FunctionDecl(m[1], _parameters(m[2]), m[3] or 'void',
                                        frozenset(writes), line.body)
        if m := re.fullmatch(rf'component ({WORD})(?:\[([^]]+)\])?\((.*)\):', text):
            variables = _split(m[2] or '')
            params = _parameters(m[3], policies=True)
            names = (*variables, *(p.name for p in params))
            if len(set(names)) != len(names) or not all(map(valid_name, names)):
                raise Diagnostic('组件形参或类型变量冲突')
            return public, ComponentDecl(m[1], variables, params, line.body)
    if public or text.startswith(('type ', 'record ', 'fn ', 'component ')):
        raise Diagnostic(f'声明格式错误：{line.text}')
    return False, None
