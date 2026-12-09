# qnx-portcheck

Port Linux C/C++ code to **QNX SDP 8.0** with a coding agent, and prove each port runs on a real QNX target.

It has three parts:

1. **`qnx-portcheck scan`**: a static scanner with 47 rules. Each rule maps a Linux-only API, header, `/proc` path or link flag to its QNX 8.0 equivalent and cites the QNX documentation.
2. **`qnx-port-mcp`**: an MCP server. It gives an agent (Claude Code or any MCP client) a closed loop: *scan → look up the QNX API → patch → build with `qcc` → run on a QNX target → read the output*.
3. **`skills/qnx-port`**: the porting workflow the agent follows. It guards changes with `#if defined(__QNX__)`, never deletes the Linux path, records `uname` from the target, and writes a PORTING.md log.

## Quick start

```sh
pip install -e .[mcp]
qnx-portcheck scan path/to/project              # text report
qnx-portcheck scan path/to/project -f md        # Markdown table
qnx-portcheck scan path/to/project -f sarif -o qnx.sarif   # GitHub code scanning
qnx-portcheck rules                             # list rules
```

Exit code: 1 if there are error-level findings (change this with `--fail-on warning|never`). That makes the scanner usable as a CI gate.

### What it gets right

- **Comments are ignored**, and line numbers stay exact.
- **Code already inside a `__QNX__`, `__linux__` or `__GLIBC__` branch is skipped**, including the `#else` branch of a QNX guard.
- **Code behind feature macros** (`HAVE_GETAUXVAL`, `defined(MADV_DODUMP)`) is downgraded to *info*. There, the build system decides; you only need to check that it detects the API as absent on QNX.
- **Per-OS backend files** (`linux.c`, `ae_kqueue.c`, `win32.h` …) are not scanned. The report lists them and tells you whether a QNX backend is needed or already exists.

These rules were tuned against real projects. On libuv, the noise fell from 117 errors to 27, and the scanner points at the existing `src/unix/qnx.c`. On nlohmann/json there are 0 false errors. On libsodium, 0 errors: every Linux API is behind a feature test.

**New to QNX? Start with the [codelab](docs/codelab.md):** install SDP 8.0 headless, boot a QNX VM, port LMDB, and hand the loop to an agent, in about 60 minutes.

## Worked example: LMDB on QNX 8.0

[`examples/lmdb`](examples/lmdb) ports LMDB 0.9.36. It **built unchanged**, then **failed at runtime on the target**. Running on a real QNX 8.0 VM turned up three runtime behaviours that differ from Linux:

- `mmap()` past EOF returns **ENXIO**.
- There is **no unified buffer cache**: `pwrite()` is not visible through a `MAP_SHARED` map until `msync(MS_INVALIDATE)`.
- Process-shared mutexes **survive their owner**, so re-init returns `EEXIST`.

A 44-line patch fixes all three. LMDB's tests, a 4-process concurrent-writer test and a `kill -9` crash-recovery test all pass on QNX, and Linux is unchanged. All three behaviours are now scanner rules, so the next project gets them flagged before it is ever built. See [PORTING.md](examples/lmdb/PORTING.md).

### Second example: leveldb, no source changes
[`examples/leveldb`](examples/leveldb): `qnx_build` hit `'strdup' was not declared` under strict `-std=c++17`. The QNX fix is `-D_QNX_SOURCE`, which the toolchain files now set. After that, all 211 `leveldb_tests`, `c_test` and the 7 `env_posix_test` tests pass on QNX 8.0.

## The agent loop (MCP)

```sh
source ~/qnx800/qnxsdp-env.sh                  # QNX_HOST / QNX_TARGET, qcc on PATH
export QNX_TARGET_HOST=192.168.122.50          # QEMU image from mkqnximage, or a Raspberry Pi 4
claude mcp add qnx-port -- qnx-port-mcp
```

| tool | what it does |
|---|---|
| `portcheck_scan(path)` | findings as JSON |
| `qnx_lookup(api)` | QNX 8.0 replacement and a doc link for a Linux API |
| `qnx_sdp_status()` | checks the SDP environment and `qcc` |
| `qnx_build(path, arch)` | CMake (bundled QNX toolchain files) or make with `qcc -Vgcc_ntox86_64` / `gcc_ntoaarch64le`; returns parsed compiler diagnostics |
| `qnx_run(binary, args)` | copies the binary to the target over scp and runs it; returns stdout, stderr, exit code and the target's `uname -a` |
| `qnx_target_exec(cmd)` | runs a shell command on the target |

## Toolchain

- QNX SDP 8.0 (QNX Everywhere non-commercial license) with `qcc`/`q++`.
- Targets: x86_64 (QEMU via `mkqnximage --type=qemu`) and aarch64le.
- CMake toolchain files are in `qnx_portcheck/cmake/`.

## Tests

```sh
pip install pytest && pytest -q
```

## License

Apache-2.0
