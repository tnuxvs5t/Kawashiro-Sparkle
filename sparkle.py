#!/usr/bin/env python3
"""sparkle command-line frontend. The reusable API is in sparklec."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from sparklec import Compiler, Diagnostic


def main():
    ap = argparse.ArgumentParser(description='sparkle 0.3 → standalone C++23')
    ap.add_argument('--version', action='version', version='sparkle 0.3')
    ap.add_argument('source', type=Path)
    ap.add_argument('-o', '--output', type=Path)
    ap.add_argument('--check', action='store_true', help='use bounds-checked indexing')
    ap.add_argument('--reference', action='store_true', help='lower step to an explicit second buffer')
    ap.add_argument('--explain', action='store_true', help='report scheduling and copies')
    ap.add_argument('--run', action='store_true', help='compile a trusted program and run it with standard input')
    ap.add_argument('--lib', action='append', default=[], metavar='NAME=PATH',
                    help='explicit local library root; may be repeated')
    ap.add_argument('--deps', action='store_true', help='show compiled modules in dependency order')
    args = ap.parse_args()
    roots = {}
    for spec in args.lib:
        name, sep, path = spec.partition('=')
        if not sep or not name or not path or name in roots:
            ap.error('each --lib requires a unique NAME=PATH')
        roots[name] = Path(path)
    c = Compiler(args.check, args.reference, libraries=roots)
    try:
        result = c.compile_file(args.source)
        if args.deps:
            for name, path in c.dependencies.items():
                print(f'{name} -> {path}', file=sys.stderr)
        if args.explain:
            for message in c.notes:
                print(message, file=sys.stderr)
        if args.output:
            if args.output.resolve() in {args.source.resolve(), *c.dependencies.values()}:
                raise Diagnostic('请勿以源文件为输出')
            args.output.write_text(result, encoding='utf8')
        if args.run:
            with tempfile.TemporaryDirectory(prefix='sparkle-') as tmp:
                exe = Path(tmp) / 'main'
                flags = ['-O1', '-g', '-fsanitize=undefined', '-fno-sanitize-recover=all'] if args.check else ['-O2']
                cmd = [os.environ.get('CXX', 'g++'), '-std=c++23', *flags, '-x', 'c++', '-', '-o', str(exe)]
                built = subprocess.run(cmd, input=result, text=True)
                if built.returncode:
                    sys.exit(built.returncode)
                sys.exit(subprocess.run([exe]).returncode)
        if not args.output:
            sys.stdout.write(result)
    except (Diagnostic, OSError, ValueError, RecursionError) as exc:
        sys.exit(str(exc))


if __name__ == '__main__':
    main()
