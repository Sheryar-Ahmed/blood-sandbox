# Sandboxed crawl

On an Apple M5 Pro, **1,000 generated pages took 4.47 seconds without network waits**. This measures traversal, actual Linux VM startup and teardown, Blood Browser 0.1.1, page JavaScript, Markdown extraction, JSON Lines serialization and checks. It is not a live Internet speed or a comparison with another crawler.

| Pages | Added delay per fetch | Tabs | Median time | Pages/s |
| ---: | ---: | ---: | ---: | ---: |
| 100 | None | 3 | 0.492 s | 203 |
| 1,000 | None | 3 | 4.468 s | 224 |
| 100 | 40 ms | 1 | 5.423 s | 18 |
| 100 | 40 ms | 3 | 2.033 s | 49 |
| 100 | 40 ms | 8 | 1.027 s | 97 |

[Measurements](results/mac-crawl.jsonl) from three rounds per row, one process per run. The 40 ms condition simulates waiting for each fetch, not a network stack. Eight tabs processed that 100-page fixture **5.3× faster** than one. A separate single 1,000-page check with 40 ms delay and eight tabs took 9.36 s. The adapter's peak RSS excludes the browser, VM and native runner; it is not total memory usage.

The harness calls the source adapter with an in-memory replacement for HTTPS and `--delay-ms 0`. Normal document pacing is 100 ms. No DNS, TLS, upstream server, process startup for the Python harness or disk output is timed. One shared script changes each heading and adds links to a three-level documentation tree. Verification checks all 32 sections per page, URL order, depth, rendered headings, asset counts and one script fetch. The 1,000-page runs rotated through ten VMs and produced the same 2,613,003 bytes. A separate live CLI check of 15 pages on `docs.olostep.com` took 3.57 s with default pacing and an explicit hostname rule. Site and network conditions vary.

From the repository root on a prepared Mac with the browser pack, run each command three times:

```sh
/usr/bin/python3 -IS bench/crawl.py 100
/usr/bin/python3 -IS bench/crawl.py 1000
for tabs in 1 3 8; do
  /usr/bin/python3 -IS bench/crawl.py 100 --latency-ms 40 --concurrency "$tabs"
done
```

# Reproduce the local Daytona comparison

This test compares two local sandbox interfaces on one idle Linux host. It does not call a hosted service, measure a remote control plane or use a plain `docker run` as a substitute for Daytona. All of the comparison tooling is optional. Neither Docker nor Daytona is a Blood Sandbox runtime dependency.

## Inputs

- The full x86-64 guest, Firecracker and jailer from `make comparator` (includes `linux-full`).
- The unmodified [Daytona v0.190.0 runner](https://github.com/daytonaio/daytona/releases/tag/v0.190.0), [revision 01c502b](https://github.com/daytonaio/daytona/tree/01c502bb1f1ff8f2885d0cd490e043736083dca8/apps/runner), as a separate process with the synchronous v1 runner API. Docker Engine 28.5.2, runc, overlay2. The compiler, linker, Python, shell, browser and HTML all come from the same pinned inputs and install recipe. The VM gets all six read-only disks. The same files are assembled into a separate `comparator.gz` for Docker.
- [daytona_image.py](daytona_image.py) converts the verified full guest archive to a Docker import, omitting VM boot components and adding a Unix account for the daemon. `USER sandbox` sets UID 1000. The benchmark checks the UID inside every sandbox. Setting the runner's `osUser` field alone returned UID 0 in setup testing; that trial was rejected.
- Record `cat /sys/kernel/mm/transparent_hugepage/enabled` on the lab host. The current dedicated lab enables `always` for both sides. The initial split-disk control used Ubuntu's `madvise` policy. Keep the policy fixed across each complete run.
- Each side gets 2 CPUs and 3 GiB of RAM. These are not equivalent isolation policies. Firecracker boots a separate kernel with tmpfs scratch. Docker shares the host kernel, uses an overlay filesystem and needs an internal bridge for the runner. The request sets `networkBlockAll`; the lab has no general Internet egress.

## Run

Use a **new, dedicated, disposable** [KVM lab](../infra/README.md) that you control. Never run the setup on a workstation, a shared host or a host with existing Docker workloads. It installs privileged software, starts system services and changes host network rules. The lab security group must permit only operator SSH. Do not expose the runner port. Review upstream artifacts and the checksums in [daytona-lab.sh](daytona-lab.sh) before use.

From the development Mac, fetch the comparator binaries before provisioning. Build the full guest and stage it on the new host using the source test setup. Do not replace the full profile afterwards.

```sh
make bootstrap comparator
gh release download v0.190.0 -R daytonaio/daytona -p runner-amd64 -D .build
curl -fsSL https://download.docker.com/linux/static/stable/x86_64/docker-28.5.2.tgz -o .build/docker-28.5.2.tgz
# Use a verified SSH alias for the dedicated host, with the setup in ~/lab.
: "${LAB:?set the SSH alias of the disposable test host}"
mkdir -p .build/lab
COPYFILE_DISABLE=1 tar -cf - bench/paired.py bench/session.py bench/footprint.py bench/boot_control.py \
  .build/linux/comparator.gz .build/linux/comparator.sha256 \
  bench/daytona_image.py bench/daytona-lab.sh .build/docker-28.5.2.tgz .build/runner-amd64 |
  ssh "$LAB" 'cd lab && umask 077 && tar -xf - && bash bench/daytona-lab.sh'
ssh "$LAB" 'cd lab && python3 bench/paired.py -n 20' > .build/lab/paired.jsonl
python3 bench/report.py < .build/lab/paired.jsonl
```

The supplemental session test starts a fresh sandbox and measures cumulative time to 1, 10, 25, 50 and 100 sequential `id -u` results. Only `total` includes teardown. It alternates ten pairs after pair zero. This measures dispatch overhead, not the mixed workload above.

Measure resource use separately, so Docker inspection and host accounting do not enter the latency samples. The optional boot control temporarily switches the dedicated lab's initrd between gzip and its exact decompressed bytes. The historical minimal control applies only to the pre-disk revision (baa16bb). It requires no other clients or running sessions, restores the original in `finally` and checks its digest. Never use it on a persistent host.

```sh
ssh "$LAB" 'cd lab && python3 bench/session.py' > .build/lab/session.jsonl
python3 bench/report.py --sessions < .build/lab/session.jsonl
ssh "$LAB" 'cd lab && python3 bench/footprint.py' > .build/lab/footprint.jsonl
ssh "$LAB" 'cd lab && python3 bench/boot_control.py' > .build/lab/boot-control.jsonl
```

Check `.build/blood-sandbox ls`, `sudo docker ps -aq`, jail directories and VM cgroups on the host. **Always retire the host**, including on any setup or measurement failure. Follow the [teardown checks](../infra/README.md#always-tear-down). Never commit lab credentials, machine-specific configuration, or third-party binaries.

## Managed installation and compiler controls

The managed samples use the [local installer](../docs/distribution.md) on a new dedicated lab instead of the source test setup. Install all packs and point `.build/blood-sandbox` at `/usr/local/bin/blood-sandbox` to include shim cost on every call. Copy only the test scripts, example, comparator inputs and matching guest manifest. Check the installed guest hashes against that manifest before timing. Start Docker and the runner only after the installer tests.

For the disk control run `python3 bench/compiler.py` before starting Docker, once per full, separately packaged Linux build. Change only the amd64 Blood block size in `images/disks.py`. The control checks boot IDs and measures the first build directly, with Linux block counters taken outside the timed region. Discard index zero; report nearest-rank p50 on the remaining ten. These runs were sequential, not alternating. Their first build follows only identity and I/O checks, unlike the mixed workload. Never infer cross-product speed from this control.

## Interpret the samples

The driver uses a monotonic clock on the test host. Blood uses a fresh CLI process per request. Daytona uses a new loopback HTTP connection to its already-running runner and the Toolbox process endpoint for each command. This includes client and transport overhead on both sides. Both run the same shell command text. The test checks exit codes and expected output, ignoring surrounding whitespace. Pair zero warms both host caches; measured pairs alternate order. The report rejects missing, duplicate or failed samples.

Each fresh sandbox runs `id -u` twice, Python arithmetic, offline browser Markdown, a first Blood build and execution, then the identical build and execution again. Both builds stage the same project via shell commands and reuse only that sandbox's cache. The repeat is not a changed-source rebuild. `fresh-id` includes creation and the first command. `total` spans creation through destruction; do not add `fresh-id` again. Excludes initial downloads, image preparation, runner and Docker service startup, and SSH. This is a serial latency test, not a throughput or security comparison.
