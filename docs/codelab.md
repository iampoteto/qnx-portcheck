# Codelab: port a Linux C library to QNX 8.0 and prove it runs on QNX

**Time:** about 60 minutes. **You need:** an x86_64 Ubuntu 22.04/24.04 host with KVM, and a free [QNX Everywhere](https://www.qnx.com/products/everywhere/) account.
**You will:** install QNX SDP 8.0 headless, boot a QNX 8.0 VM, scan a library for Linux-isms, cross-compile it with `qcc`, debug a failure that only happens at runtime on QNX, and hand the whole loop to a coding agent over MCP.

Every command below was run on 2026-12-09 against QNX SDP 8.0 (qcc 12.2.0) and a QNX 8.0 x86_64 target.

---

## 1. Install QNX SDP 8.0 without a GUI (10 min)

1. On qnx.com, request the free non-commercial license. Then, in the myQNX License Manager, click **Accept**, then **Deploy** to your own email.
2. Download "QNX Software Center … Linux Hosts" (`qnx-setup-*-linux.run`) from <https://www.qnx.com/download/group.html?programid=29178>.
3. Install it and the SDP. Keep your password out of shell history and the QSC log by putting it in an options file:

```sh
./qnx-setup-*-linux.run force-override disable-auto-start agree-to-license-terms ~/qnxinstall
umask 077; printf -- '-myqnx.user=%s\n-myqnx.password=%s\n' you@example.com 'YOUR_PASSWORD' > ~/.qnx-opts
cd ~/qnxinstall/qnxsoftwarecenter
./qnxsoftwarecenter_clt @$HOME/.qnx-opts -syncLicenseKeys -activateAll -listLicenseKeys
./qnxsoftwarecenter_clt @$HOME/.qnx-opts -mirror
./qnxsoftwarecenter_clt @$HOME/.qnx-opts -cleanInstall -destination ~/qnx800 -installBaseline com.qnx.qnx800
source ~/qnx800/qnxsdp-env.sh && qcc -V        # lists gcc_ntox86_64, gcc_ntoaarch64le
```

The install is about 3.6 GB.

## 2. Boot a QNX 8.0 VM (5 min)

```sh
sudo apt install qemu-system-x86 libvirt-daemon-system bridge-utils net-tools sshpass
sudo virsh net-start default; echo "allow virbr0" | sudo tee -a /etc/qemu/bridge.conf
sudo chmod u+s /usr/lib/qemu/qemu-bridge-helper
mkdir ~/qnxvm && cd ~/qnxvm
mkqnximage --type=qemu --arch=x86_64 --hostname=qnx8 --data-size=512 \
           --ssh-ident=$HOME/.ssh/id_ed25519.pub --build
mkqnximage --run=-h &          # headless
mkqnximage --getip             # e.g. 192.168.122.229
ssh root@$(mkqnximage --getip) uname -a
# QNX qnx8 8.0.0 ... x86pc x86_64
```

> **Pitfall:** without `--data-size`, `/data` is only 63 MB. Crash dumps (`/data/var/dumper`) fill it quickly, and you then get confusing `ENOSPC` errors that look like bugs in your port.

## 3. Install qnx-portcheck and scan (5 min)

```sh
git clone https://github.com/iampoteto/qnx-portcheck && cd qnx-portcheck
pip install -e .[mcp]
git clone -b mdb.RE/0.9 https://github.com/LMDB/lmdb ~/lmdb
qnx-portcheck scan ~/lmdb
```

Read the output top-down:

- **error**: the API does not exist on QNX 8.0 (epoll, eventfd, `sched_setaffinity`, `statfs`, …). Each finding names the replacement and links to the QNX doc page.
- **warning**: it exists but behaves differently (`/proc/self/exe`, `inotify` needs `-lfsnotify` and `fsevmgr`, file `mmap`, process-shared mutexes …).
- **info**: the code is behind a feature test such as `HAVE_X` or `#ifdef MADV_X`. Check that your build system detects the feature as absent on QNX.
- Files named for another OS (`linux.c`, `kqueue.c`, `win32.h`) are listed separately. They tell you whether the project needs a new `qnx.c` backend or already has one.

Use `-f sarif -o qnx.sarif` to show the findings in GitHub code scanning, and `--fail-on warning` to make the scan a CI gate.

## 4. Cross-compile with qcc (5 min)

```sh
source ~/qnx800/qnxsdp-env.sh
cd ~/lmdb/libraries/liblmdb
make CC="qcc -Vgcc_ntox86_64" AR=ntox86_64-ar mtest mdb_stat
```

Things to know about qcc:

- Use `-Vgcc_ntox86_64` or `-Vgcc_ntoaarch64le` (C++: `q++ -V…_cxx`).
- `-pthread` is ignored, because pthreads, librt and libdl are all in libc. Remove `-ldl`, `-lrt` and `-lpthread`.
- Add `-lsocket` for networking.
- For CMake, use the toolchain files in `qnx_portcheck/cmake/`.

## 5. Run it on QNX, and watch it fail (10 min)

```sh
T=root@$(cd ~/qnxvm && mkqnximage --getip)
scp mtest $T:/data/ && ssh $T 'cd /data && mkdir -p testdb && ./mtest'
# mtest.c:50: mdb_env_open(...): No such device or address
```

The build was clean, so this is a runtime difference. Isolate it with a probe program that you run on both systems:

```sh
cd ~/qnx-portcheck/examples/lmdb
gcc probe_mmap_eof.c -o p && ./p
qcc -Vgcc_ntox86_64 probe_mmap_eof.c -o pq && scp pq $T:/data/ && ssh $T /data/pq
```

| | Linux | QNX 8.0 |
|---|---|---|
| `mmap(MAP_SHARED)` 1 MB of an empty file | ok | **ENXIO** |
| `pwrite()` then read through the map | visible | **not visible** until `msync(MS_INVALIDATE)` |
| `pthread_mutex_init()` on a shared mutex left by an exited process | ok | **EEXIST** (call `pthread_mutex_destroy()` first) |

(`probe_ubc_mutex.c` checks the last two rows.)

**Exercise:** before you look at the patch, write the fix for row 1 in `mdb_env_map()`. Hint: in `MDB_WRITEMAP` mode, LMDB already calls `ftruncate()` before `mmap`.

## 6. Apply the fix and prove it (5 min)

```sh
./build_and_test.sh x86_64 ${T#root@}
# PASS mtest … PASS mtest5
# 4 concurrent writer processes x 500 commits: PASS
# writer killed -9 holding write lock, then new writer: PASS
```

Read [`PORTING.md`](../examples/lmdb/PORTING.md) to see why each change in the patch is needed, and why the `kill -9` case needs special handling.

## 7. Let an agent drive the loop (10 min)

```sh
export QNX_TARGET_HOST=${T#root@}
claude mcp add qnx-port -- qnx-port-mcp      # or any MCP client
```

Then ask the agent: *"Port ~/some-lib to QNX 8.0 following skills/qnx-port/SKILL.md."* It will:

1. `portcheck_scan` to find the problems.
2. `qnx_lookup` on each API.
3. Patch the code under `#if defined(__QNX__)`.
4. `qnx_build` to get parsed compiler and linker errors with hints, for example `linker cannot find -ldl` → "QNX has dlopen() in libc".
5. `qnx_run` to execute on the target. The result includes the target's `uname` as proof.

Run `python demo/mcp_client_demo.py <patched-dir>` to see the exact tool calls without an agent.

## 8. Feed it back

When the target teaches you something new, add it to `qnx_portcheck/rules.json`: a regex, a severity, the QNX guidance and a link. The three rows of the table in step 5 became `mmap-past-eof`, `no-unified-buffer-cache` and `pshared-mutex-reinit`. Rescanning stock LMDB now points at the exact lines that needed patching, before anyone compiles anything.
