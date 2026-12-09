# leveldb on QNX 8.0: no source changes

Upstream: https://github.com/google/leveldb (commit `2946558`, with its googletest/benchmark submodules).

## Scan
`qnx-portcheck scan leveldb --exclude 'third_party/*'` → 0 errors, 1 warning:
`util/env_posix.cc:557 [mmap-past-eof]`. **False positive:** `PosixMmapReadableFile` maps exactly the file size, which QNX accepts. The warning asks you to check this; it does not claim a bug.

## Build (qnx_build / CMake toolchain)
The first attempt failed in leveldb's C API and in googletest:
`'strdup' was not declared`, `'close' was not declared`, `no matching function for call to 'stat::stat(...)'`.
leveldb builds with `CMAKE_CXX_EXTENSIONS OFF` (`-std=c++17`), and in strict mode QNX headers hide POSIX declarations.
**Fix:** `-D_QNX_SOURCE`. The bundled toolchain files now set it, and `qnx_build` attaches this hint to such diagnostics.

```sh
source ~/qnx800/qnxsdp-env.sh
cmake -S leveldb -B build-qnx -DCMAKE_TOOLCHAIN_FILE=$(python -c "import qnx_portcheck,os;print(os.path.dirname(qnx_portcheck.__file__))")/cmake/qnx-x86_64.cmake -DLEVELDB_BUILD_BENCHMARKS=OFF
cmake --build build-qnx -j
```

## Results on QNX 8.0 x86_64 (`QNX qnx8 8.0.0 x86pc x86_64`), run through `qnx_run`
| binary | result |
|---|---|
| leveldb_tests | `[  PASSED  ] 211 tests.` |
| c_test | `PASS` (16 groups) |
| env_posix_test | `[  PASSED  ] 7 tests.` |
