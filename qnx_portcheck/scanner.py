"""Source scanner: finds Linux-specific API usage that needs attention on QNX 8.0."""
from __future__ import annotations

import fnmatch
import json
import os
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

SOURCE_EXT = {".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".inl", ".ipp"}
BUILD_FILES = {"CMakeLists.txt", "Makefile", "makefile", "GNUmakefile", "configure.ac", "meson.build"}
SKIP_DIRS = {".git", "build", "out", "node_modules", "third_party", "3rdparty", "vendor", ".svn"}

# Files that are, by name, the backend for one other OS. They are never compiled for QNX,
# so their findings are noise; instead they tell the porter which backend file QNX needs.
PLATFORM_FILE_RX = re.compile(
    r"(^|[-_/.])(linux|darwin|macos|apple|ios|kqueue|freebsd|openbsd|netbsd|dragonfly|bsd|sunos|solaris|"
    r"illumos|aix|os390|zos|ibmi|cygwin|msys|mingw|win32|win|windows|haiku|android|hurd|qnx)([-_.]|$)", re.I)


def platform_of(rel_path: str) -> str | None:
    m = PLATFORM_FILE_RX.search(Path(rel_path).name)
    return m.group(2).lower() if m else None


@dataclass
class Rule:
    id: str
    pattern: str
    severity: str          # "error" (won't build/run), "warning" (behaves differently), "info"
    title: str
    qnx: str               # what to do on QNX 8.0
    files: str = "source"  # "source" | "build"
    docs: str = ""
    _rx: re.Pattern | None = field(default=None, repr=False, compare=False)

    @property
    def rx(self) -> re.Pattern:
        if self._rx is None:
            self._rx = re.compile(self.pattern)
        return self._rx


@dataclass
class Finding:
    rule: str
    severity: str
    path: str
    line: int
    col: int
    text: str


def load_rules(path: Path | None = None) -> list[Rule]:
    path = path or Path(__file__).with_name("rules.json")
    data = json.loads(path.read_text())
    return [Rule(**r) for r in data["rules"]]


_COMMENT_RX = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_STRING_RX = re.compile(r'"(?:\\.|[^"\\\n])*"')


def _blank(m: re.Match) -> str:
    # keep newlines so line numbers stay correct
    return re.sub(r"[^\n]", " ", m.group(0))


def strip_comments(src: str, keep_strings: bool = True) -> str:
    """Blank out comments (and optionally string literals) without moving text."""
    out = _COMMENT_RX.sub(_blank, src)
    if not keep_strings:
        out = _STRING_RX.sub(_blank, out)
    return out


def iter_files(root: Path, exclude: list[str]):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, pat) for pat in exclude):
                continue
            if p.suffix in SOURCE_EXT:
                yield p, "source"
            elif name in BUILD_FILES or name.endswith(".cmake") or name.endswith(".mk"):
                yield p, "build"


_FEATURE_MACRO_RX = re.compile(r"\b(HAVE|HAS|USE|ENABLE)_[A-Z0-9_]+\b|\bdefined\s*\(\s*(MADV|AT|SYS|O|SO|MSG|EPOLL|IN|SCHED|CPU|CLONE)_[A-Z0-9_]+")


def guard_kind(lines: list[str], idx: int) -> str | None:
    """Classify the innermost enclosing #if around line idx.

    'os'      -> already conditional on QNX or on Linux/glibc (skip)
    'feature' -> conditional on a feature-test macro (HAVE_FOO, defined(MADV_X)): the build system
                 decides; on QNX it must detect the API as missing (downgrade to info)
    None      -> unguarded
    """
    depth = 0
    for j in range(idx - 1, -1, -1):
        s = lines[j].strip()
        if not s.startswith("#"):
            continue
        d = s[1:].lstrip()
        if d.startswith("endif"):
            depth += 1
        elif d.startswith("if"):
            if depth == 0:
                if re.search(r"__QNX(NTO)?__|\bQNX\b|__linux__|__gnu_linux__|__GLIBC__|__ANDROID__", d):
                    return "os"
                if _FEATURE_MACRO_RX.search(d):
                    return "feature"
                # innermost guard is something else (e.g. an arch check): look further out
                continue
            depth -= 1
        elif d.startswith(("elif", "else")) and depth == 0:
            # inside a later branch: the condition that selects this branch is on the elif line itself
            if d.startswith("elif"):
                if re.search(r"__QNX(NTO)?__|__linux__|__gnu_linux__|__GLIBC__|__ANDROID__", d):
                    return "os"
                if _FEATURE_MACRO_RX.search(d):
                    return "feature"
    return None


def _guarded_by_qnx(lines: list[str], idx: int) -> bool:  # kept for API compatibility
    return guard_kind(lines, idx) == "os"


_PP_COND_RX = re.compile(r"^\s*#\s*(if|ifdef|ifndef|elif)\b")

PLATFORM_FILES: dict[str, list[str]] = {}


def scan(root: Path, rules: list[Rule], exclude: list[str] | None = None,
         include_guarded: bool = False, include_platform_files: bool = False) -> list[Finding]:
    exclude = exclude or []
    findings: list[Finding] = []
    PLATFORM_FILES.clear()
    for path, kind in iter_files(root, exclude):
        rel = path.relative_to(root).as_posix()
        plat = platform_of(rel) if kind == "source" else None
        if plat and not include_platform_files:
            PLATFORM_FILES.setdefault(plat, []).append(rel)
            continue
        try:
            raw = path.read_text(errors="replace")
        except OSError:
            continue
        text = strip_comments(raw) if kind == "source" else raw
        lines = text.splitlines()
        raw_lines = raw.splitlines()
        for rule in rules:
            if rule.files != kind:
                continue
            for m in rule.rx.finditer(text):
                line_no = text.count("\n", 0, m.start())
                severity = rule.severity
                if kind == "source" and not include_guarded:
                    if _PP_COND_RX.match(lines[line_no]):
                        continue
                    g = guard_kind(lines, line_no)
                    if g == "os":
                        continue
                    if g == "feature" and severity != "info":
                        severity = "info"   # build system decides; verify it detects absence on QNX
                col = m.start() - (text.rfind("\n", 0, m.start()) + 1)
                snippet = raw_lines[line_no].strip() if line_no < len(raw_lines) else ""
                findings.append(Finding(rule.id, severity, path.relative_to(root).as_posix(),
                                        line_no + 1, col + 1, snippet[:200]))
    # one finding per (rule, file, line)
    seen, uniq = set(), []
    for f in findings:
        k = (f.rule, f.path, f.line)
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    order = {"error": 0, "warning": 1, "info": 2}
    uniq.sort(key=lambda f: (order.get(f.severity, 9), f.path, f.line))
    return uniq


def to_dicts(findings: list[Finding]) -> list[dict]:
    return [asdict(f) for f in findings]
