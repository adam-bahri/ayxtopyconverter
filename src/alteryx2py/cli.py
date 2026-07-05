"""Command-line interface: ``python -m alteryx2py workflow.yxmd [-o out.py]``."""

from __future__ import annotations

import argparse
import runpy
import sys
from pathlib import Path

from alteryx2py import __version__
from alteryx2py.api import convert_file
from alteryx2py.errors import Alteryx2PyError


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="alteryx2py",
        description="Transpile an Alteryx workflow (.yxmd) into a standalone "
                    "pandas script.",
    )
    parser.add_argument("workflow", help="path to the .yxmd workflow file")
    parser.add_argument(
        "-o", "--output",
        help="output .py path (default: workflow name with a .py extension)",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="fail on unsupported tools instead of passing data through",
    )
    parser.add_argument(
        "--run", action="store_true",
        help="execute the generated script after writing it",
    )
    parser.add_argument(
        "--no-runtime", action="store_true",
        help="do not copy axruntime.py next to the output script",
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="suppress warning output"
    )
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code."""
    args = build_parser().parse_args(argv)
    src = Path(args.workflow)
    out = Path(args.output) if args.output else src.with_suffix(".py")
    try:
        result = convert_file(src, strict=args.strict)
    except Alteryx2PyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    result.write(out, runtime=not args.no_runtime)
    if not args.quiet:
        for warning in result.warnings:
            print(f"warning: {warning}", file=sys.stderr)
        print(f"wrote {out}")
    if args.run:
        sys.path.insert(0, str(out.parent.resolve()))
        try:
            runpy.run_path(str(out), run_name="__main__")
        except Exception as exc:  # surface script failures as exit code 3
            print(f"error while running {out}: {exc}", file=sys.stderr)
            return 3
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
