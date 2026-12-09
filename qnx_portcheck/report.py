"""Output formats: terminal text, Markdown, JSON and SARIF 2.1.0 (GitHub code scanning)."""
from __future__ import annotations

import json
from collections import Counter, defaultdict

from . import __version__
from .scanner import Finding, Rule, PLATFORM_FILES

SEV_ICON = {"error": "E", "warning": "W", "info": "I"}


def backend_advice() -> list[str]:
    """Explain per-OS backend files: the project dispatches by OS, so QNX needs its own file."""
    if not PLATFORM_FILES:
        return []
    out = ["Per-OS backend files were skipped (they never compile for QNX):"]
    for plat, files in sorted(PLATFORM_FILES.items(), key=lambda kv: -len(kv[1])):
        shown = ", ".join(files[:4]) + (f" (+{len(files) - 4} more)" if len(files) > 4 else "")
        out.append(f"  {plat:8} {len(files):3} file(s): {shown}")
    if "qnx" in PLATFORM_FILES:
        out.append("  -> A QNX backend already exists; start from it.")
    elif "linux" in PLATFORM_FILES:
        out.append("  -> This project selects a backend per OS. Plan a QNX backend modelled on the linux "
                   "file(s) above, and add it to the build where the linux one is selected.")
    return out


def summary(findings: list[Finding]) -> dict:
    c = Counter(f.severity for f in findings)
    return {"error": c.get("error", 0), "warning": c.get("warning", 0), "info": c.get("info", 0),
            "files": len({f.path for f in findings})}


def text(findings: list[Finding], rules: dict[str, Rule], root: str) -> str:
    out = []
    for f in findings:
        r = rules[f.rule]
        out.append(f"{f.path}:{f.line}:{f.col}: {f.severity}: [{f.rule}] {r.title}")
        out.append(f"    {f.text}")
        out.append(f"    QNX 8.0: {r.qnx}")
    s = summary(findings)
    out.append("")
    out += backend_advice()
    out.append(f"qnx-portcheck: {s['error']} errors, {s['warning']} warnings, {s['info']} notes "
               f"in {s['files']} files under {root}")
    return "\n".join(out)


def markdown(findings: list[Finding], rules: dict[str, Rule], root: str) -> str:
    s = summary(findings)
    by_rule: dict[str, list[Finding]] = defaultdict(list)
    for f in findings:
        by_rule[f.rule].append(f)
    lines = [f"# QNX 8.0 porting report: `{root}`", "",
             f"**{s['error']}** blocking, **{s['warning']}** behavioural, **{s['info']}** informational "
             f"findings in **{s['files']}** files.", "",
             "| Severity | Rule | Hits | What to do on QNX 8.0 |", "|---|---|---|---|"]
    order = {"error": 0, "warning": 1, "info": 2}
    for rid, fs in sorted(by_rule.items(), key=lambda kv: (order[rules[kv[0]].severity], -len(kv[1]))):
        r = rules[rid]
        lines.append(f"| {r.severity} | `{rid}` {r.title} | {len(fs)} | {r.qnx} |")
    adv = backend_advice()
    if adv:
        lines += ["", "## Per-OS backends", "", "```", *adv, "```"]
    lines += ["", "## Locations", ""]
    for rid, fs in by_rule.items():
        r = rules[rid]
        lines.append(f"### `{rid}`: {r.title}")
        if r.docs:
            lines.append(f"Docs: {r.docs}")
        lines.append("")
        for f in fs[:50]:
            lines.append(f"- `{f.path}:{f.line}`: `{f.text}`")
        if len(fs) > 50:
            lines.append(f"- ... and {len(fs) - 50} more")
        lines.append("")
    return "\n".join(lines)


def as_json(findings: list[Finding], rules: dict[str, Rule], root: str) -> str:
    return json.dumps({"tool": "qnx-portcheck", "version": __version__, "root": root,
                       "summary": summary(findings), "platform_files": PLATFORM_FILES,
                       "findings": [dict(f.__dict__, qnx=rules[f.rule].qnx) for f in findings]},
                      indent=2)


def sarif(findings: list[Finding], rules: dict[str, Rule], root: str) -> str:
    level = {"error": "error", "warning": "warning", "info": "note"}
    used = sorted({f.rule for f in findings})
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "qnx-portcheck", "version": __version__,
                "informationUri": "https://github.com/iampoteto/qnx-portcheck",
                "rules": [{
                    "id": rid,
                    "shortDescription": {"text": rules[rid].title},
                    "help": {"text": rules[rid].qnx},
                    **({"helpUri": rules[rid].docs} if rules[rid].docs else {}),
                    "defaultConfiguration": {"level": level[rules[rid].severity]},
                } for rid in used]}},
            "results": [{
                "ruleId": f.rule,
                "level": level[f.severity],
                "message": {"text": f"{rules[f.rule].title}. QNX 8.0: {rules[f.rule].qnx}"},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": f.path},
                    "region": {"startLine": f.line, "startColumn": f.col}}}],
            } for f in findings],
        }],
    }
    return json.dumps(doc, indent=2)


FORMATS = {"text": text, "md": markdown, "json": as_json, "sarif": sarif}
