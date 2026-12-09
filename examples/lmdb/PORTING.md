# LMDB 0.9.36 on QNX 8.0: porting log

Upstream: https://github.com/LMDB/lmdb (branch `mdb.RE/0.9`, commit `a69ce88`).
Patch: [`0001-lmdb-support-QNX-8.0.patch`](0001-lmdb-support-QNX-8.0.patch). It changes `mdb.c` (+44/−2). Every change is either under `#if defined(__QNX__)` or a no-op on platforms that have a unified buffer cache.

Targets: QNX SDP 8.0 with qcc 12.2.0. x86_64 was built and tested on a QEMU/KVM target (`QNX qnx8 8.0.0 x86pc x86_64`). aarch64le was built only.

## 1. Static scan, before the target taught us anything

With the v0.1 rules (documentation only), the scan of LMDB looked clean on the stable branch:

| finding | where | outcome |
|---|---|---|
| `statfs`, `madvise` | mdb.c | **false positives**: guarded by `BROKEN_FDATASYNC`, which is defined only under `#if defined(__linux)`, and by `#ifdef MADV_RANDOM`. The scanner now follows macros defined under OS guards, and it treats `#ifdef FEATURE` as a feature test. |
| `link-rt-dl` | Makefile `LDL = -ldl` (the `mdb.master3` dev branch only) | **real**: `ld: cannot find -ldl`, because QNX has `dlopen()` in libc. It was fixed with `LDL=`. The 0.9 branch does not link libdl. |

The 0.9 branch built cleanly for QNX on the first try. **Then it failed at runtime on the target**: `mdb_env_open: No such device or address`.

## 2. What the target showed: three QNX 8.0 behaviours

Each one was isolated with a probe program, [`probe_mmap_eof.c`](probe_mmap_eof.c) and [`probe_ubc_mutex.c`](probe_ubc_mutex.c), and run on Linux and on QNX:

| behaviour | Linux | QNX 8.0 |
|---|---|---|
| `mmap(MAP_SHARED)` of 1 MB on an empty or 4 KB file | ok | **ENXIO** |
| `pwrite()` then read through an existing `MAP_SHARED` map | visible | **not visible** until `msync(MS_INVALIDATE)`; `fsync()` does not help |
| `pthread_mutex_init()` on a process-shared mutex left in a file by an exited process | ok | **EEXIST**, even after `memset(0)`; `pthread_mutex_destroy()` first fixes it |
| …and if the dead process *held* that mutex | ok | destroy fails, init gives **EEXIST** |

## 3. Fixes in the patch

1. **mmap past EOF** (`mdb_env_map`): grow the data file to the map size before mapping (only grow, never shrink). Linux does the same thing in `MDB_WRITEMAP` mode. A read-only environment maps only the bytes that exist.
2. **No unified buffer cache**: enable LMDB's existing OpenBSD code path (`MDB_Invalidate` → `msync(MS_INVALIDATE)`) for QNX. Also invalidate after `mdb_env_init_meta()`, which writes the first meta pages after the file is mapped; upstream never needed that on OpenBSD. This was the cause of `Assertion 'root > 1' failed`.
3. **Stale shared mutexes**: `pthread_mutex_destroy()` before re-initialising the lock-file mutexes. If the dead owner still held one, accept `EEXIST`/`EBUSY`; the robust mutex then returns `EOWNERDEAD`, and `mdb_mutex_failed()` already recovers from that.

## 4. Results

On the QNX 8.0 x86_64 target:

```
PASS mtest
PASS mtest2
PASS mtest3
PASS mtest4
PASS mtest5
4 concurrent writer processes x 500 commits: PASS, entries=2000 (expect 2000)
writer killed -9 holding write lock, then new writer: PASS, entries=2010 (expect 2010)
```

This was repeated three times back to back. On Linux, the patched tree passes `make test` and `lmdb_stress` unchanged.

## 5. Feeding it back into the tool

All three behaviours are now scanner rules: `mmap-past-eof`, `no-unified-buffer-cache` and `pshared-mutex-reinit`. Scanning stock LMDB 0.9 again now points at the lines the patch changes, before anyone builds it:

```
mdb.c:4165: warning: [mmap-past-eof] file mmap(): QNX fails with ENXIO if the range extends past EOF
mdb.c:5037: warning: [pshared-mutex-reinit] process-shared mutex in a file or shm: re-init after a crash fails on QNX
mdb.c:3897: info: [no-unified-buffer-cache] write() to a file you also mmap(MAP_SHARED)?   <- mdb_env_init_meta
```

## Reproduce

```sh
source ~/qnx800/qnxsdp-env.sh
./build_and_test.sh x86_64 <qnx-target-ip>
```
