# Blood Sandbox vs. Daytona v0.190.0

**Daytona started faster and won the mixed workload. Blood Sandbox finished the 100-command session faster.** With all packs selected, the median time to a first result was 140 ms vs. 137 ms. In a separate test of repeated small commands, Blood Sandbox was ahead in eight of ten pairs at 25 commands and all ten at 50. This compares the archived runner on one local machine, not today's hosted Daytona service.

## What we measured

On 26 December 2026 we tested [Daytona v0.190.0](https://github.com/daytonaio/daytona/releases/tag/v0.190.0) and Blood Sandbox (managed installer preview, 512 KiB compiler blocks) on one dedicated Ubuntu 24.04 `m8i.xlarge` (4 vCPU, 16 GiB, Linux 7.0.0-1021-aws). Each sandbox received 2 CPUs and 3 GiB. Both used the same pinned amd64 userland, UID 1000, offline fixture and compiler inputs. Both had warm host caches. Each measured pair used fresh sandboxes and alternated which went first. No VM snapshot, pool or previous user workspace was reused.

Blood used its installed CLI (including the shell shim for every call), Firecracker and jailer 1.19.0 with nested KVM and Linux 6.18.65+. Daytona used the stock runner's synchronous loopback API, Toolbox and Docker 28.5.2 with runc. The VM boots a separate kernel; Docker shares the host kernel. Neither path includes downloads, image preparation, service startup, cloud calls or SSH in the timer. Both ran under the dedicated host's transparent huge page policy (`always`). See below for the standard Ubuntu policy.

## Mixed workload

Milliseconds, **p50 / p95**, nearest rank. [20 pairs](../bench/results/managed-paired.jsonl) after one excluded warm-up pair. All commands returned the expected output and status. The first command was `id -u`. The last row measures the whole sequence once; do not add fresh-to-first-result a second time.

| Operation | Blood Sandbox | Daytona | Lower Blood latency |
| --- | ---: | ---: | ---: |
| Create to ready | 137.72 / 142.32 | 127.63 / 143.23 | 2/20 |
| First command after ready | 1.82 / 2.91 | 6.59 / 14.57 | 20/20 |
| Fresh to first result | 139.71 / 144.14 | 136.56 / 150.60 | 7/20 |
| Repeat `id -u` | 1.49 / 2.51 | 2.82 / 4.58 | 20/20 |
| Python arithmetic | 25.14 / 31.41 | 17.29 / 21.39 | 1/20 |
| Offline browser Markdown | 20.81 / 26.66 | 17.31 / 24.77 | 6/20 |
| Blood first build and run | 1009.76 / 1031.42 | 725.62 / 752.71 | 0/20 |
| Blood unchanged repeat | 6.28 / 6.44 | 6.73 / 7.03 | 19/20 |
| Destroy | 40.23 / 40.75 | 175.38 / 197.63 | 20/20 |
| **Entire sequence** | 1241.83 / 1266.53 | 1080.17 / 1134.71 | 0/20 |

Across pairs, Blood Sandbox averaged 153 ms more for this sequence. Creation cost 9 ms more and the first build cost 278 ms more, while teardown saved 140 ms. The first build, not VM startup, is now the largest gap. The repeat build uses unchanged source; it is not a changed-source rebuild.

## Interactive session

[Ten additional pairs](../bench/results/managed-session.jsonl) after one warm-up. These are cumulative milliseconds, **p50 / p95**, from before creation, not individual request latencies. Each call runs a new `id -u` process and checks its result. Only the final row includes teardown.

| Checkpoint | Blood Sandbox | Daytona | Lower Blood latency |
| --- | ---: | ---: | ---: |
| First result | 140.71 / 157.79 | 128.46 / 182.74 | 2/10 |
| 10 results | 153.32 / 169.88 | 154.38 / 211.50 | 4/10 |
| 25 results | 173.02 / 189.80 | 185.83 / 236.98 | 8/10 |
| 50 results | 204.83 / 222.80 | 230.26 / 278.80 | 10/10 |
| 100 results | 268.40 / 286.79 | 314.17 / 362.84 | 10/10 |
| Through destruction | 303.84 / 326.79 | 462.81 / 539.54 | 10/10 |

This isolates command dispatch. The [prior direct CLI](../bench/results/pages-session.jsonl) finished 100 commands including teardown in 273 ms. The managed path took 304 ms. Each installed call adds a shell exec; these were separate runs and do not isolate that cost. It does not predict the crossover for compilation or browser work. With the [original host setting](../bench/results/disks-session.jsonl) Blood took 536 ms vs. Daytona's 503 ms through teardown. In a separate [Blood-only default run](../bench/results/pages-default.jsonl), without optional packs, median create was 139 ms over ten runs on the tuned host. This is not a matched Daytona comparison.

## Why startup changed

The old VM expanded a 337,588,374-byte compressed archive at every boot. The current x86 boot archive is **1,231,378 bytes**. It uses stored gzip blocks on Linux to avoid inflating compressed data on every boot. We pre-create mount points, link the selected tools in a single call and defer some Python imports until after the jailer starts. The compiler and other tools stay on separate SquashFS disks, attached read-only and paged in on access. Data blocks are uncompressed; distribution archives are compressed. Firecracker starts from a fixed JSON configuration inside the jail, without waiting for a sequence of API calls. These changes do not reuse VMs or skip the guest readiness check.

On the same new host, we first ran 20 pairs with Ubuntu's default transparent huge page policy (`madvise`), then repeated with `always` for **both** products. The dedicated lab template now sets the latter at provisioning. The CLI does not change host memory policy. The original comparison was a separate lab run of the same instance type, not interleaved with the new tests.

The large-page result is consistent with lower first-touch overhead in nested virtualization. In a diagnostic VM, the host reported zero anonymous huge-page backing under the original policy and 130 MiB at readiness in a separate large-page sample. This does not isolate the exact breakdown of page faults, translation costs and I/O. The setting is host-wide; do not assume equivalent results on other machines.

Moving tools out of the boot archive defers work. One diagnostic run went from 31 to 69,072 completed reads on the compiler disk between readiness and the first Blood build. Docker can use the host's cached filesystem pages directly. A new VM has its own page cache, so the first compiler, browser and Python invocations now pay for reads. The unchanged second build can use the VM's existing cache. Repeated commands use a connected vsock; Daytona uses loopback HTTP and Toolbox. This is a comparison of the two stacks, not a language speed test.

An [initrd control](../bench/results/disks-boot.jsonl) under `always` gave 152.67 ms median create with gzip versus 146.38 ms raw (five observations each). That revision kept the smaller gzip archive. The managed build instead compresses for transport, then stores the larger early archive locally. Three serial trials each with asynchronous block I/O or read-only virtio-pmem did not improve first-build time, so neither is enabled. Historical controls: [monolithic gzip vs raw](../bench/results/boot-control.jsonl) and [minimal guest without tools](../bench/results/minimal-control.jsonl).

| Configuration | Blood create p50 | Blood mixed total p50 | Daytona mixed total p50 |
| --- | ---: | ---: | ---: |
| [Previous monolithic guest](../bench/results/paired.jsonl) | 6,460 ms | 7,290 ms | 1,090 ms |
| [All disks, madvise](../bench/results/disks-paired.jsonl) | 387 ms | 2,998 ms | 1,094 ms |
| [All disks, always](../bench/results/pages-paired.jsonl) | 150 ms | 1,284 ms | 1,055 ms |
| [Managed, always](../bench/results/managed-paired.jsonl) | 138 ms | 1,242 ms | 1,080 ms |

## Compiler disk control

We varied only the Blood SquashFS block size on the new Linux host. The [control](../bench/compiler.py) checks fresh boot IDs and samples the guest compiler disk before and after the first build. Each row is the nearest-rank median of ten new VMs after a discarded warm-up. The groups ran sequentially, not interleaved. The mixed workload above runs other commands before compilation.

| Block size | First build + run | Completed reads | Bytes read |
| --- | ---: | ---: | ---: |
| [16 KiB](../bench/results/compiler-16k.jsonl) | 1,824 ms | 79,111 | 274,994,176 |
| [128 KiB](../bench/results/compiler-128k.jsonl) | 1,042 ms | 69,118 | 276,486,144 |
| [512 KiB](../bench/results/compiler-512k.jsonl) | 995 ms | 73,606 | 299,669,504 |
| [1 MiB](../bench/results/compiler-1024k.jsonl) | 1,005 ms | 77,940 | 318,231,552 |

We chose 512 KiB for the Linux compiler only. It cut median build latency by about 4.5% versus 128 KiB despite reading about 8% more bytes. This is consistent with less per-block work, not fewer device reads. The small difference versus 1 MiB may be noise. No compiler preload, user workspace or cache was carried between VMs.

## CPU and memory

Five [separate pairs](../bench/results/managed-footprint.jsonl), medians. These are host cgroup v2 charges for the jailed VMM or container, **not whole-system usage**. The VMM includes the kernel and guest RAM. The container excludes the shared host kernel, Docker engine and runner. Page cache accounting differs. CPU accumulates across cores and is not elapsed time.

| Per-sandbox measurement | Blood Sandbox | Daytona |
| --- | ---: | ---: |
| CPU through first id | 154 ms | 102 ms |
| CPU during first Blood build and run | 1,174 ms | 710 ms |
| Memory after first id | 132 MiB | 25 MiB |
| Peak through repeated build | 645 MiB | 240 MiB |

For each trial, first-build CPU is the difference between the readings after the build and after the browser command. [Original host policy](../bench/results/disks-footprint.jsonl) and [old monolithic measurements](../bench/results/footprint.jsonl) are retained. The current VM still uses more CPU and memory than the container.

## Reproduction

See the [lab instructions and measurement boundaries](../bench/README.md). Regenerate the latency tables without cloud access:

~~~sh
python3 bench/report.py < bench/results/managed-paired.jsonl
python3 bench/report.py --sessions < bench/results/managed-session.jsonl
~~~
