---
name: qnx-port
description: Port a Linux C/C++ library or program to QNX 8.0 (SDP 8.0 / QNX Everywhere) and prove it runs on a QNX target. Use when the user asks to port, build or test code for QNX, or mentions qcc, mkqnximage or QNX Neutrino.
---

# Porting Linux C/C++ to QNX 8.0

You have the `qnx-port` MCP tools. Work in this loop and keep a log in `PORTING.md`.

1. **Baseline.** Build and run the project's own tests on Linux first, so you know what "passing" means.
2. **Scan.** `portcheck_scan <repo>`. Group findings by rule. Errors block the build; warnings change behaviour.
3. **Plan the smallest patch.** For each rule, `qnx_lookup` it. Prefer, in order:
   - the POSIX call QNX already provides;
   - a build-system switch (`if(CMAKE_SYSTEM_NAME STREQUAL "QNX")`);
   - a guarded code path: `#if defined(__QNX__) ... #else <original> #endif`. Never delete the Linux path.
4. **Build.** `qnx_sdp_status`, then `qnx_build <repo>`. Fix diagnostics one at a time, rebuilding after each.
   Common link fixes on QNX: networking lives in `-lsocket`; there is no separate `-lrt`/`-ldl`/`-lpthread` to add.
5. **Run on QNX.** `qnx_run <test-binary>` for every test target. Record the `target_uname` line as evidence.
6. **Report honestly.** List tests passed, failed and skipped on QNX, and why. Do not claim success without a
   `qnx_run` result from the target.
7. **Package.** Put QNX build glue in `qnx/` (toolchain usage, build script, a short README), and the patch as a
   series of small commits whose messages explain each QNX difference.
