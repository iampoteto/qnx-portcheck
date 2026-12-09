import json
import textwrap
from pathlib import Path

from qnx_portcheck.report import sarif
from qnx_portcheck.scanner import load_rules, scan

RULES = load_rules()
BY_ID = {r.id: r for r in RULES}


def write(tmp: Path, name: str, body: str) -> None:
    p = tmp / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(body))


def ids(findings):
    return sorted({f.rule for f in findings})


def test_flags_linux_only_apis(tmp_path):
    write(tmp_path, "a.c", """
        #include <sys/epoll.h>
        #include <sys/eventfd.h>
        int f(void) { return epoll_create1(0) + eventfd(0, 0); }
    """)
    assert {"epoll", "eventfd"} <= set(ids(scan(tmp_path, RULES)))


def test_ignores_comments_and_guarded_code(tmp_path):
    write(tmp_path, "a.c", """
        // epoll_wait(fd, 0, 0, 0);
        /* sendfile(a, b, 0, 1); */
        #ifdef __linux__
        int g(void) { return epoll_create1(0); }
        #endif
        #if defined(__linux__) && defined(MADV_HUGEPAGE)
        #endif
    """)
    assert scan(tmp_path, RULES) == []


def test_else_branch_of_qnx_guard_is_skipped(tmp_path):
    write(tmp_path, "a.c", """
        #if defined(__QNX__)
        int h(void) { return 0; }
        #else
        int h(void) { return epoll_create1(0); }
        #endif
    """)
    assert scan(tmp_path, RULES) == []


def test_platform_files_are_reported_not_scanned(tmp_path):
    from qnx_portcheck.scanner import PLATFORM_FILES
    write(tmp_path, "src/unix/linux.c", "int x(void){ return epoll_create1(0); }\n")
    write(tmp_path, "src/unix/core.c", "int y(void){ return 0; }\n")
    assert scan(tmp_path, RULES) == []
    assert PLATFORM_FILES == {"linux": ["src/unix/linux.c"]}
    assert ids(scan(tmp_path, RULES, include_platform_files=True)) == ["epoll"]


def test_build_file_rules(tmp_path):
    write(tmp_path, "CMakeLists.txt", "target_link_libraries(app PRIVATE rt dl pthread)\n")
    assert ids(scan(tmp_path, RULES)) == ["link-rt-dl"]


def test_line_numbers_survive_comment_stripping(tmp_path):
    write(tmp_path, "a.c", "/* one\n two\n three */\nint z(void){ return memfd_create(\"x\", 0); }\n")
    (f,) = scan(tmp_path, RULES)
    assert (f.rule, f.line) == ("memfd", 4)


def test_sarif_is_valid_shape(tmp_path):
    write(tmp_path, "a.c", "int q(void){ return dup3(1, 2, 0); }\n")
    doc = json.loads(sarif(scan(tmp_path, RULES), BY_ID, str(tmp_path)))
    run = doc["runs"][0]
    assert doc["version"] == "2.1.0"
    assert run["results"][0]["ruleId"] == "dup3"
    assert run["tool"]["driver"]["rules"][0]["id"] == "dup3"


def test_every_rule_compiles_and_has_guidance():
    for r in RULES:
        assert r.rx.pattern and r.qnx and r.severity in {"error", "warning", "info"}


def test_macro_defined_under_linux_guard_is_os_guard(tmp_path):
    write(tmp_path, "a.c", """
        #if defined(__linux) && !defined(WORKS)
        #define BROKEN_SYNC
        #endif
        #ifdef BROKEN_SYNC
        #include <sys/vfs.h>
        int f(int fd){ struct statfs st; return fstatfs(fd, &st); }
        #endif
    """)
    assert scan(tmp_path, RULES) == []


def test_ifdef_feature_constant_downgrades_to_info(tmp_path):
    write(tmp_path, "a.c", """
        #ifdef MADV_RANDOM
        void f(void *p){ madvise(p, 4096, MADV_RANDOM); }
        #endif
    """)
    assert {f.severity for f in scan(tmp_path, RULES)} == {"info"}


def test_else_of_linux_guard_is_what_qnx_compiles(tmp_path):
    write(tmp_path, "a.c", """
        #ifdef __linux__
        int a(void){ return 0; }
        #else
        int b(void){ return sendfile(1, 2, 0, 3); }
        #endif
    """)
    assert ids(scan(tmp_path, RULES)) == ["sendfile"]


def test_not_defined_linux_branch_is_scanned(tmp_path):
    write(tmp_path, "a.c", """
        #if !defined(__linux__)
        int b(void){ return sendfile(1, 2, 0, 3); }
        #endif
    """)
    assert ids(scan(tmp_path, RULES)) == ["sendfile"]
