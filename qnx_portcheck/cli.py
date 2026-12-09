"""Command-line entry point: `qnx-portcheck scan <dir>`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .report import FORMATS
from .scanner import load_rules, scan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="qnx-portcheck",
                                 description="Find Linux-only APIs in C/C++ code before porting it to QNX 8.0.")
    ap.add_argument("--version", action="version", version=f"qnx-portcheck {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="scan a source tree")
    s.add_argument("root", type=Path)
    s.add_argument("-f", "--format", choices=sorted(FORMATS), default="text")
    s.add_argument("-o", "--output", type=Path, help="write report to a file instead of stdout")
    s.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                   help="skip paths matching GLOB (relative to root); repeatable")
    s.add_argument("--include-guarded", action="store_true",
                   help="also report code already inside #ifdef __linux__/__QNX__ blocks")
    s.add_argument("--include-platform-files", action="store_true",
                   help="also scan files named for another OS (linux.c, kqueue.c, win32.c, ...)")
    s.add_argument("--rules", type=Path, help="custom rules.json")
    s.add_argument("--fail-on", choices=["error", "warning", "never"], default="error",
                   help="exit 1 when findings at this severity or worse exist (default: error)")

    r = sub.add_parser("rules", help="list the built-in rules")
    r.add_argument("--rules", type=Path)

    a = ap.parse_args(argv)
    rules = load_rules(a.rules)
    by_id = {r.id: r for r in rules}

    if a.cmd == "rules":
        for r in rules:
            print(f"{r.severity:7} {r.id:28} {r.title}\n        -> {r.qnx}")
        return 0

    if not a.root.is_dir():
        ap.error(f"{a.root} is not a directory")
    findings = scan(a.root, rules, a.exclude, a.include_guarded, a.include_platform_files)
    out = FORMATS[a.format](findings, by_id, a.root.as_posix())
    if a.output:
        a.output.write_text(out + "\n")
    else:
        print(out)
    worst = {f.severity for f in findings}
    if a.fail_on == "error" and "error" in worst:
        return 1
    if a.fail_on == "warning" and worst & {"error", "warning"}:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
