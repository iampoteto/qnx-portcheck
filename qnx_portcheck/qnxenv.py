"""Thin wrappers around the QNX SDP 8.0 toolchain and a QEMU target built with mkqnximage.

Everything here shells out to the real tools; nothing is simulated. When the SDP
environment (QNX_HOST / QNX_TARGET from qnxsdp-env.sh) is missing, calls return a
clear error instead of guessing.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

ARCH_TO_V = {"x86_64": "gcc_ntox86_64", "aarch64": "gcc_ntoaarch64le"}
ARCH_TO_CMAKE = {"x86_64": "x86_64", "aarch64": "aarch64"}
DIAG_RX = re.compile(r"^(?P<file>[^:\n]+):(?P<line>\d+):(?:(?P<col>\d+):)?\s*(?P<kind>error|warning|fatal error|note):\s*(?P<msg>.*)$",
                     re.M)


@dataclass
class Result:
    ok: bool
    exit_code: int
    stdout: str
    stderr: str
    cmd: str

    def as_dict(self, limit: int = 12000) -> dict:
        return {"ok": self.ok, "exit_code": self.exit_code, "cmd": self.cmd,
                "stdout": self.stdout[-limit:], "stderr": self.stderr[-limit:]}


def sdp_status() -> dict:
    host, target = os.environ.get("QNX_HOST"), os.environ.get("QNX_TARGET")
    qcc = shutil.which("qcc")
    return {"QNX_HOST": host, "QNX_TARGET": target, "qcc": qcc,
            "ready": bool(host and target and qcc),
            "hint": None if (host and target and qcc) else
            "Source the SDP environment first: `source ~/qnx800/qnxsdp-env.sh`"}


def run(cmd: list[str] | str, cwd: Path | None = None, timeout: int = 900, env: dict | None = None) -> Result:
    shell = isinstance(cmd, str)
    try:
        p = subprocess.run(cmd, cwd=cwd, shell=shell, capture_output=True, text=True,
                           timeout=timeout, env={**os.environ, **(env or {})})
        return Result(p.returncode == 0, p.returncode, p.stdout, p.stderr,
                      cmd if shell else shlex.join(cmd))
    except subprocess.TimeoutExpired as e:
        return Result(False, -1, (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""),
                      f"timed out after {timeout}s", cmd if shell else shlex.join(cmd))
    except FileNotFoundError as e:
        return Result(False, 127, "", f"command not found: {e.filename} (install it on the host)",
                      cmd if shell else shlex.join(cmd))


LD_MISSING_LIB_RX = re.compile(r"ld: cannot find -l(?P<lib>[\w+.-]+)")
LD_UNDEF_RX = re.compile(r"(?P<file>[^:\s]+):(?:\([^)]*\))?:? ?undefined reference to `(?P<sym>[^']+)'")
LIB_HINTS = {
    "dl": "QNX has dlopen()/dlsym() in libc: drop -ldl for QNX (e.g. pass LDL= or guard it in CMake with if(NOT QNX)).",
    "rt": "QNX has the POSIX realtime API in libc: drop -lrt.",
    "pthread": "pthreads are in QNX libc: drop -lpthread (qcc also ignores -pthread).",
    "anl": "getaddrinfo_a()/libanl does not exist on QNX.",
}


POSIX_UNDECLARED = {"strdup", "strndup", "close", "read", "write", "unlink", "rmdir", "fileno", "fdopen", "getpid",
                    "usleep", "pread", "pwrite", "fsync", "ftruncate", "mkstemp", "realpath", "strcasecmp",
                    "strtok_r", "localtime_r", "gmtime_r", "setenv", "unsetenv", "popen", "pclose", "isatty"}


def _hint_for(msg: str) -> str | None:
    m = re.search(r"'(\w+)' was not declared|implicit declaration of function '(\w+)'|no matching function for call to '(stat)::", msg)
    if m and (m.group(1) or m.group(2) or m.group(3)) in POSIX_UNDECLARED | {"stat"}:
        return ("QNX headers hide POSIX declarations under strict -std=c++NN/cNN: define _QNX_SOURCE "
                "(the bundled CMake toolchain does), or use -std=gnu++NN.")
    return None


def parse_diagnostics(output: str, max_items: int = 60) -> list[dict]:
    diags = []
    for m in LD_MISSING_LIB_RX.finditer(output):
        lib = m["lib"]
        diags.append({"file": "<link>", "line": 0, "col": 0, "kind": "error",
                      "message": f"linker cannot find -l{lib}",
                      "hint": LIB_HINTS.get(lib, "library not in the QNX target sysroot: port it or drop it")})
    for m in LD_UNDEF_RX.finditer(output):
        diags.append({"file": m["file"], "line": 0, "col": 0, "kind": "error",
                      "message": f"undefined reference to {m['sym']}",
                      "hint": "symbol not in QNX libs: try qnx_lookup on it, or add -lsocket / -lm"})
    for m in DIAG_RX.finditer(output):
        d = {"file": m["file"], "line": int(m["line"]), "col": int(m["col"] or 0),
             "kind": m["kind"], "message": m["msg"].strip()}
        h = _hint_for(d["message"])
        if h:
            d["hint"] = h
        diags.append(d)
        if len(diags) >= max_items:
            break
    return diags


def toolchain_file(arch: str = "x86_64") -> Path:
    """Path of the bundled CMake toolchain file for QNX 8.0."""
    return Path(__file__).with_name("cmake") / f"qnx-{ARCH_TO_CMAKE[arch]}.cmake"


def build(project: Path, arch: str = "x86_64", system: str = "auto", build_dir: str = "build-qnx",
          extra: list[str] | None = None, jobs: int = 2) -> dict:
    st = sdp_status()
    if not st["ready"]:
        return {"ok": False, "error": "QNX SDP environment not found", **st}
    project = project.resolve()
    if system == "auto":
        system = "cmake" if (project / "CMakeLists.txt").exists() else "make"
    bdir = project / build_dir
    steps = []
    if system == "cmake":
        bdir.mkdir(exist_ok=True)
        steps.append(run(["cmake", "-S", str(project), "-B", str(bdir),
                          f"-DCMAKE_TOOLCHAIN_FILE={toolchain_file(arch)}",
                          "-DCMAKE_BUILD_TYPE=RelWithDebInfo", *(extra or [])]))
        if steps[-1].ok:
            steps.append(run(["cmake", "--build", str(bdir), "-j", str(jobs)], timeout=1800))
    else:
        v = ARCH_TO_V[arch]
        steps.append(run(["make", "-C", str(project), f"-j{jobs}", f"CC=qcc -V{v}", f"CXX=q++ -V{v}_cxx",
                          "AR=ntox86_64-ar" if arch == "x86_64" else "AR=ntoaarch64-ar", *(extra or [])],
                         timeout=1800))
    out = "\n".join(s.stdout + "\n" + s.stderr for s in steps)
    return {"ok": all(s.ok for s in steps), "system": system, "arch": arch,
            "build_dir": str(bdir) if system == "cmake" else str(project),
            "diagnostics": parse_diagnostics(out),
            "steps": [s.as_dict(4000) for s in steps]}


# ---------------------------------------------------------------- QEMU target
@dataclass
class Target:
    host: str = os.environ.get("QNX_TARGET_HOST", "")
    user: str = os.environ.get("QNX_TARGET_USER", "root")
    port: int = int(os.environ.get("QNX_TARGET_PORT", "22"))
    password: str = os.environ.get("QNX_TARGET_PASSWORD", "root")

    def _ssh_base(self, tool: str) -> list[str]:
        base = []
        if self.password and shutil.which("sshpass"):
            base = ["sshpass", "-p", self.password]
        opts = ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=8"]
        port_flag = ["-P", str(self.port)] if tool == "scp" else ["-p", str(self.port)]
        return base + [tool] + opts + port_flag

    def ready(self) -> bool:
        return bool(self.host)

    def exec(self, command: str, timeout: int = 120) -> Result:
        return run(self._ssh_base("ssh") + [f"{self.user}@{self.host}", command], timeout=timeout)

    def push(self, local: Path, remote_dir: str = "/tmp/portcheck") -> Result:
        mk = self.exec(f"mkdir -p {shlex.quote(remote_dir)}")
        if not mk.ok:
            return mk
        return run(self._ssh_base("scp") + ["-r", str(local), f"{self.user}@{self.host}:{remote_dir}/"], timeout=300)


def run_on_target(binary: Path, args: str = "", timeout: int = 120, remote_dir: str = "/tmp/portcheck",
                  extra_files: list[Path] | None = None) -> dict:
    t = Target()
    if not t.ready():
        return {"ok": False, "error": "No QNX target configured. Start one with `qnx-portcheck vm start` "
                                      "or set QNX_TARGET_HOST."}
    for f in [binary, *(extra_files or [])]:
        r = t.push(f, remote_dir)
        if not r.ok:
            return {"ok": False, "error": f"copy failed for {f}", **r.as_dict()}
    cmd = f"cd {shlex.quote(remote_dir)} && chmod +x {shlex.quote(binary.name)} && ./{shlex.quote(binary.name)} {args}"
    r = t.exec(cmd, timeout=timeout)
    uname = t.exec("uname -a", timeout=20)
    return {**r.as_dict(), "target_uname": uname.stdout.strip()}
