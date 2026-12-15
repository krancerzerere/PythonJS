"""Command-line interface and interactive REPL for PythonJS."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .analyzer import SemanticError
from .lexer import LexerError
from .parser import ParseError
from .runtime import Interpreter
from .runtime.builtins import format_js_value
from .runtime.errors import ExecutionLimitExceeded, JSErrorException
from .runtime.values import UNDEFINED


def cmd_run(filepath: str) -> int:
    path = Path(filepath)
    if not path.is_file():
        print(f"Error: File not found: {filepath}", file=sys.stderr)
        return 1
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"Error reading file {filepath}: {exc}", file=sys.stderr)
        return 1
    interp = Interpreter()
    try:
        interp.execute(source, filename=str(path.resolve()))
        return 0
    except (LexerError, ParseError, SemanticError, JSErrorException, ExecutionLimitExceeded) as exc:
        print(str(exc), file=sys.stderr)
        return 1


def cmd_check(filepath: str) -> int:
    path = Path(filepath)
    if not path.is_file():
        print(f"Error: File not found: {filepath}", file=sys.stderr)
        return 1
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"Error reading file {filepath}: {exc}", file=sys.stderr)
        return 1
    interp = Interpreter()
    try:
        sem = interp.check(source, filename=str(path))
        print(f"OK: {filepath} ({len(sem.program.body)} top-level statements, {len(sem.root_scope.bindings)} module bindings)")
        return 0
    except (LexerError, ParseError, SemanticError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


def cmd_repl() -> int:
    print(f"PythonJS v{__version__} Interactive REPL (type .exit or Ctrl+D to quit)")
    interp = Interpreter()
    buf: List[str] = []
    while True:
        prompt = "... " if buf else "js> "
        try:
            line = input(prompt)
        except EOFError:
            print()
            break
        except KeyboardInterrupt:
            print()
            buf.clear()
            continue

        stripped = line.strip()
        if not buf and stripped in (".exit", "exit"):
            break
        if not buf and stripped == ".help":
            print("Commands: .exit, .clear, .gc, .help")
            continue
        if not buf and stripped == ".gc":
            reclaimed = interp.gc.collect()
            stats = interp.gc.stats()
            print(f"GC collected {reclaimed} cycles (live JS objects: {stats.live_objects})")
            continue
        if stripped == ".clear":
            buf.clear()
            continue

        buf.append(line)
        code = "\n".join(buf)
        try:
            res = interp.execute(code, filename="<repl>")
            buf.clear()
            if res is not UNDEFINED:
                print(format_js_value(res, interp))
        except (LexerError, ParseError) as exc:
            # Allow multi-line input if EOF reached unexpectedly
            if "EOF" in str(exc) or "Unterminated" in str(exc) or "Expected '}'" in str(exc):
                continue
            print(str(exc), file=sys.stderr)
            buf.clear()
        except (SemanticError, JSErrorException) as exc:
            print(str(exc), file=sys.stderr)
            buf.clear()
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="pythonjs", description="PythonJS — JavaScript Engine in Python")
    sub = parser.add_subparsers(dest="command")

    run_p = sub.add_parser("run", help="Execute a JavaScript file")
    run_p.add_argument("file", help="Path to .js file")

    chk_p = sub.add_parser("check", help="Lex, parse, and statically check a JavaScript file")
    chk_p.add_argument("file", help="Path to .js file")

    sub.add_parser("repl", help="Start interactive JavaScript REPL")
    sub.add_parser("version", help="Print PythonJS version")

    args = parser.parse_args(argv)
    if args.command == "run":
        return cmd_run(args.file)
    if args.command == "check":
        return cmd_check(args.file)
    if args.command == "repl":
        return cmd_repl()
    if args.command == "version":
        print(f"PythonJS {__version__}")
        return 0
    parser.print_help()
    return 0
