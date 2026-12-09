#!/bin/sh
# Build LMDB 0.9 for QNX 8.0 with the patch, and (optionally) run its tests on a target.
#   source ~/qnx800/qnxsdp-env.sh
#   ./build_and_test.sh [x86_64|aarch64le] [target-ip]
set -eu
ARCH=${1:-x86_64}; TARGET=${2:-}
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-$HERE/work}
LMDB_REV=a69ce886a57ff75a8e8b88b93780a2228e324ba5   # mdb.RE/0.9 (0.9.36)
[ -d "$WORK/lmdb" ] || { git clone -q -b mdb.RE/0.9 https://github.com/LMDB/lmdb "$WORK/lmdb"; git -C "$WORK/lmdb" checkout -q $LMDB_REV;
                         git -C "$WORK/lmdb" apply "$HERE/0001-lmdb-support-QNX-8.0.patch"; }
case $ARCH in x86_64) V=gcc_ntox86_64; AR=ntox86_64-ar;; aarch64le) V=gcc_ntoaarch64le; AR=ntoaarch64-ar;; *) echo "arch?"; exit 2;; esac
cd "$WORK/lmdb/libraries/liblmdb"
make clean >/dev/null
# LDL= : harmless on 0.9; needed on mdb.master3 (QNX has dlopen() in libc, no libdl)
make -j"$(nproc)" CC="qcc -V$V" AR=$AR LDL= all mtest mtest2 mtest3 mtest4 mtest5
qcc -V$V -I. "$HERE/lmdb_stress.c" liblmdb.a -o lmdb_stress
echo "built for $ARCH: $(ls mdb_stat mdb_dump mdb_load mdb_copy liblmdb.a liblmdb.so | tr '\n' ' ')"
[ -n "$TARGET" ] || exit 0
SSH="ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
SCP="scp -q -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
$SSH root@$TARGET 'mkdir -p /data/lmdb-test'
$SCP mtest mtest2 mtest3 mtest4 mtest5 lmdb_stress mdb_stat root@$TARGET:/data/lmdb-test/
$SSH root@$TARGET 'cd /data/lmdb-test && uname -a && fail=0;
  for t in mtest mtest2 mtest3 mtest4 mtest5; do rm -rf testdb; mkdir testdb;
    if ./$t >/dev/null 2>err; then echo "PASS $t"; else echo "FAIL $t: $(tail -1 err)"; fail=1; fi; done;
  ./lmdb_stress || fail=1; exit $fail'
