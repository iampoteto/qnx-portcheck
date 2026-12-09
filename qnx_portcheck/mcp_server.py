"""MCP server: lets a coding agent (Claude Code, Codex, Cursor...) port Linux C/C++ to QNX 8.0
in a closed loop: scan -> look up -> patch -> build with qcc -> run tests on a QNX QEMU target.

Run:  python -m qnx_portcheck.mcp_server        (stdio transport)
Add to Claude Code:  claude mcp add --transport stdio qnx-port -- python -m qnx_portcheck.mcp_server
"""
from __future__ import annotations

import json
import re
from pathlib import Path

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from . import qnxenv
from .scanner import load_rules, scan

RULES = load_rules()
BY_ID = {r.id: r for r in RULES}

INSTRUCTIONS = """Tools for porting Linux C/C++ code to QNX 8.0.
Workflow: 1) portcheck_scan the tree; 2) for each finding, qnx_lookup the API and patch the code,
guarding Linux-only paths with `#if defined(__QNX__)` rather than deleting them; 3) qnx_build;
4) read the returned diagnostics, fix, rebuild; 5) qnx_run the test binaries on the QNX target and
report pass/fail honestly. Never claim a port works without a qnx_run result from a real QNX target."""

server = _Server(name="qnx-port", instructions=INSTRUCTIONS)


@server.tool()
def portcheck_scan(path: str, include_guarded: bool = False, max_findings: int = 200) -> str:
    """Scan a C/C++ source tree for Linux-specific APIs, headers, /proc paths and build flags that
    need changes on QNX 8.0. Returns JSON findings, each with the QNX 8.0 guidance."""
    root = Path(path).expanduser()
    if not root.is_dir():
        return json.dumps({"error": f"{path} is not a directory"})
    fs = scan(root, RULES, include_guarded=include_guarded)
    out = [dict(f.__dict__, title=BY_ID[f.rule].title, qnx=BY_ID[f.rule].qnx) for f in fs[:max_findings]]
    return json.dumps({"total": len(fs), "shown": len(out), "findings": out}, indent=1)


@server.tool()
def qnx_lookup(api: str) -> str:
    """Look up a Linux API, header or path (e.g. 'epoll_wait', 'sys/inotify.h', '/proc/self/exe')
    and return whether QNX 8.0 has it and what to use instead."""
    hits = [r for r in RULES if r.rx.search(api) or api.lower() in (r.id + " " + r.title).lower()
            or (len(api) > 3 and re.search(rf"\b{re.escape(api)}\b", r.pattern.replace("\\b", " ").replace("\\s", " ")))]
    if not hits:
        return json.dumps({"api": api, "known": False,
                           "note": "Not in the rule base; it is probably POSIX and available. "
                                   "Confirm in the QNX 8.0 C Library Reference."})
    return json.dumps({"api": api, "known": True, "matches": [
        {"rule": r.id, "severity": r.severity, "title": r.title, "qnx": r.qnx, "docs": r.docs} for r in hits]},
        indent=1)


@server.tool()
def qnx_sdp_status() -> str:
    """Report whether the QNX SDP 8.0 toolchain (qcc, QNX_HOST, QNX_TARGET) is available."""
    return json.dumps(qnxenv.sdp_status(), indent=1)


@server.tool()
def qnx_build(path: str, arch: str = "x86_64", system: str = "auto", cmake_args: list[str] | None = None,
              make_args: list[str] | None = None) -> str:
    """Cross-compile a project for QNX 8.0 with the SDP toolchain (CMake or make).
    cmake_args go to the CMake configure step; make_args are make targets/variables (e.g. ["LDL=", "all"]).
    Returns parsed compiler and linker diagnostics, each with a QNX hint where known."""
    if arch not in qnxenv.ARCH_TO_V:
        return json.dumps({"error": f"arch must be one of {sorted(qnxenv.ARCH_TO_V)}"})
    return json.dumps(qnxenv.build(Path(path).expanduser(), arch, system, extra=(cmake_args or []) + (make_args or [])), indent=1)


@server.tool()
def qnx_run(binary: str, args: str = "", timeout: int = 120, extra_files: list[str] | None = None) -> str:
    """Copy a QNX binary (plus optional data files) to the QNX target over SSH and run it.
    Returns stdout, stderr, exit code and the target's `uname -a` as proof it ran on QNX."""
    return json.dumps(qnxenv.run_on_target(Path(binary).expanduser(), args, timeout,
                                           extra_files=[Path(p).expanduser() for p in (extra_files or [])]),
                      indent=1)


@server.tool()
def qnx_target_exec(command: str, timeout: int = 60) -> str:
    """Run a shell command on the QNX target (e.g. `pidin`, `ls /proc`, `use -i libfoo.so`)."""
    t = qnxenv.Target()
    if not t.ready():
        return json.dumps({"ok": False, "error": "No QNX target configured (set QNX_TARGET_HOST)."})
    return json.dumps(t.exec(command, timeout).as_dict(), indent=1)


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
