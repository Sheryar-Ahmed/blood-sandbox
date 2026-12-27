# Local Apple Silicon benchmarks

## Blood edits

How long does it take to compile and run changed code? We added flat shipping, a free-shipping threshold, a volume discount and sales tax to a small Blood subtotal calculator. Each of the five versions ran against three baskets. We checked all 180 totals across six rounds and two modes.

| Median wall time | One VM for the task | Fresh VM per version |
| --- | ---: | ---: |
| Five versions, including startup and teardown | 1.518 s | 6.097 s |
| One changed version after the first build | 79 ms | 1,214 ms |

The **4.02×** speedup compares complete batches. The **79 ms** figure is the median of the 24 edits after the initial build across six sessions. It includes CLI launch, source transfer, compilation, execution and output capture in a running VM. The first compile and run in that VM took a median 971 ms after startup. No build used unchanged source within a session.

Apple M5 Pro, 48 GiB, macOS 27.2.1, 27 December 2026. The native CLI matched the v0.1.6 macOS release digest. Each round alternated which mode ran first. Both modes used the same installed Blood 0.0.23 toolchain. `create` → five `exec --lang blood -` calls → `destroy` shared one VM and compiler cache; five `run --lang blood -` calls each started clean. No editor, typing, model or network time. This measures a small program, not an arbitrary project or the interactive playground UI.

[Driver and source revisions](../bench/mac_edits.py) · [Raw timings and hashes](../bench/results/mac-edits.json)

```sh
python3 -B bench/mac_edits.py --report < bench/results/mac-edits.json
# New measurement on an idle Apple Silicon Mac with the Blood pack built:
python3 -B bench/mac_edits.py .build/new-edits.json
```

## Agent tasks

Ten files, processed sequentially. How much time does a disposable workspace add, and how much does it save to keep one open for the task?

| Complete batch, median | Direct on macOS | One Linux VM | Ten Linux VMs | Ten VMs / one VM |
| --- | ---: | ---: | ---: | ---: |
| Sum `qty × cents` for each of ten 500-row CSVs | 154 ms | 675 ms | 3,155 ms | 4.67× |
| Extract Markdown from ten HTML reports | 41 ms | 428 ms | 3,082 ms | 7.21× |
| Render ten 1280×720 PNGs | 80 ms | 439 ms | 3,096 ms | 7.05× |

The direct path was fastest. The screenshot batch took about 0.36 seconds longer with a separate Linux kernel and a workspace that disappears on exit. The ratios compare two uses of **Blood Sandbox**, not the VM against native execution. Reuse shares state: start a new VM for unrelated users or trust boundaries.

**Method.** Apple M5 Pro, 48 GiB, macOS 27.2.1, 27 December 2026. The local binary matched the v0.1.5 macOS release digest. Each of six rounds used a different ordering of the three modes. Each cell is the median of six complete wall times, averaging the middle pair. Ratios use unrounded medians. No failed or discarded rounds. Software and packs were installed, with warm host caches.

- The [driver](../bench/mac_tasks.py) generates ten deterministic CSVs and ten small, self-contained HTML reports with distinct order totals. No website, model or network is involved. The HTML is already generated before the browser tasks start.
- Each VM batch uses `agent` with Python or Browser only. Each file gets a `write` followed by a Python `exec` or `browser` request. The driver sends the JSON Lines together; the guest processes them serially. One VM handles all ten files, or ten separate agents handle one file each. Timers include CLI startup, VM creation, writes, tool launches, result transfer, shutdown and JSON/base64 decoding.
- Direct execution uses a temporary macOS directory and starts a new process per file, including writes, output capture and directory cleanup. Browser was 0.1.1 on both platforms. Python was 3.9.6 on macOS and 3.13.5 in Linux. Differences include the OS, runtime versions and agent protocol, not just virtualization.
- Across 540 results we checked CSV totals and Markdown against expected values, and PNG signatures, dimensions, endings and repeatable per-platform hashes. Guest screenshots matched across both VM modes. Mac and Linux pixels differ. The harness checked for leftover sessions and VM processes. [Raw timings, environment and hashes](../bench/results/mac-tasks.json)

Summarize the saved run without booting a VM:

```sh
python3 -B bench/mac_tasks.py --report < bench/results/mac-tasks.json
```

For a new run, [build the Python and Browser packs](cli.md#build-from-source) and [prepare the verified native Browser](#reproduce). On an idle Mac run `python3 -B bench/mac_tasks.py .build/new-tasks.json` with a new output path. Only run this direct control with the reviewed built-in fixtures.

## Earlier measurements

On one M5 Pro, running 100 short Python scripts took **22.18 s in 100 fresh Linux VMs** or **2.35 s reusing one VM**, including setup and teardown. Reuse shares state. It is appropriate for related steps in one trusted job, not as a substitute for isolating independent users.

Development Mac, 48 GiB RAM, macOS 27.2.1, Python 3.9.6 driver, December 27, 2026. The native `.build/blood-sandbox` and images were already built. The script, memory and paired browser files record checkout `e7c8570` and artifact hashes; the hash of the executable identifies what actually ran. No managed wrapper, hosted service, network workload or installation time. These are local observations, not throughput, peak capacity or cost estimates.

## Agent round trips

With the new CLI on the same Mac, a running JSON Lines agent returned a checked `id -u` in **6.11 ms median**, compared to **68.36 ms** launching the JSON adapter for each call. The difference is mainly process and interpreter startup; these results do not measure language execution or model latency.

| 30 calls per path | p50 | p95 |
| --- | ---: | ---: |
| Native `exec`, raw output | 4.82 ms | 5.52 ms |
| `--json exec`, new adapter each time | 68.36 ms | 71.37 ms |
| `agent`, one process and one VM | 6.11 ms | 6.76 ms |

Two running shell-only VMs: one for the persistent agent, one shared by both exec paths. Rotate invocation order by one each round. The caller waits for and checks each result (including JSON parsing) before sending the next request. One priming call per path is excluded. Agent launch to first result was 251 ms; close to process exit was 18 ms (one sample each). The JSON Lines path still runs one native exec client per command. [Raw samples](../bench/results/mac-agent.json) record the new binary separately from the baseline workloads below.

Reproduce from the repository root with `python3 -B bench/agent_loop.py .build/agent-roundtrips.json` (choose an unused output path), or summarize offline with `python3 -B bench/agent_loop.py --report < bench/results/mac-agent.json`.

## 100 Python scripts

| Invocation | Checked results | p50 | p95 | Sum of command times |
| --- | ---: | ---: | ---: | ---: |
| `run` in a new VM | 100/100 | 217.465 ms | 245.109 ms | 22.184277 s |
| `exec` in one VM | 100/100 | 15.960 ms | 40.620 ms | 2.138113 s |

The warm session added 209.225 ms to create and 7.075 ms to destroy, for 2.354413 s total. All 100 fresh Linux boot IDs were distinct. Every warm script returned the same, different boot ID.

The [AI-authored corpus](../bench/mac_scripts.py) generates 100 distinct, self-contained stdin programs: ten tasks with ten inputs each, including CSV, regular expressions, JSON and sorting. This is a synthetic mix, not 100 unrelated algorithms, production jobs or time spent generating code. Both passes used the Python pack, a new CLI and Python process per invocation and the same order, fresh pass first. The driver checks the answer, boot ID, exit code and stderr on every call. No discarded scripts. [Raw measurements](../bench/results/mac-scripts.json)

## How many lightweight guests fit?

Four named shell-only VMs ran simultaneously. A fifth creation returned 125 during the initial sweep: the [lease code](../pkg/cli/lease.blood) caps named sessions at four. **This was a session limit, not a RAM exhaustion test.**

| Live guests | Configured guest RAM | macOS physical footprint | macOS RSS |
| ---: | ---: | ---: | ---: |
| 1 | 512 MiB | 111.970 MiB | 154.297 MiB |
| 2 | 1,024 MiB | 224.174 MiB | 308.859 MiB |
| 3 | 1,536 MiB | 335.706 MiB | 462.766 MiB |
| 4 | 2,048 MiB | 447.129 MiB | 616.516 MiB |

At four guests the observed ratios were **9.16 guests/GiB of process footprint**, **6.64/GiB of RSS**, and **2/GiB of configured RAM**. These are divisions of the measured totals, not evidence that six or nine VMs can run on a 1 GiB Mac. All four ran on a 48 GiB Mac. Each averaged 111.78 MiB of footprint and 154.13 MiB of RSS while idle. Memory can grow as the guest touches pages.

The driver adds one `--languages none` guest at a time. Each gets [one vCPU and 512 MiB](../pkg/apple/bridge.m); Linux reported `MemTotal` of 477,752 KiB after reservations. Concurrent probes check UID 1000 and stable, unique boot IDs before and after sampling. After a one-second settle, take the median of five sums, 200 ms apart, counting one `blood-sandbox` owner and one `com.apple.Virtualization.VirtualMachine` helper per live guest. `proc_pid_rusage` physical footprint is Darwin's accounting charge; `ps` RSS counts resident mappings and may count shared pages more than once. Neither is a whole-system delta. Do not add them together. [Raw counters](../bench/results/mac-memory.json)

## Blood Browser 0.1.1 screenshots

| 20 screenshots per path | p50 | p95 | Sum |
| --- | ---: | ---: | ---: |
| Native macOS, HTML already in memory | 8.323 ms | 9.787 ms | 171.221 ms |
| Native macOS, shell reads fixture | 15.006 ms | 16.606 ms | 303.432 ms |
| Linux, new VM per screenshot | 216.992 ms | 223.108 ms | 4,309.600 ms |
| Linux, one running VM | 8.477 ms | 9.084 ms | 171.339 ms |

The warm guest and direct native calls took almost the same total time. Adding the warm VM's 192.644 ms creation and 6.356 ms destruction gives **370.339 ms** for the measured calls plus lifecycle. The shell-based native path includes macOS shell and `cat` startup; it should not be used to claim faster rendering in a VM.

Every call launches a new Browser process and captures a 760×300 PNG on the host. “Cold” means a fresh VM through teardown, not flushed host caches. “Warm” reuses only the VM, not a running browser. The two guest paths use ordinary `run --languages none --browser -- sh …` and `exec … -- sh …`. The same shell command runs natively; the three paths rotate order after one excluded priming round. A separate direct-native control skips shell and file I/O, also excluding one prime. Totals exclude primes, preflight checks and result validation.

Both builds reported 0.1.1. The driver compares `/offline.html` to the [trusted local fixture](../examples/browser/offline.html), checks PNG structure, checksums and dimensions, and requires deterministic output per platform. The direct and shell native images matched (19,474 bytes); fresh and warm Linux images matched the repository reference (19,336 bytes). **The platforms did not produce identical PNGs.** [Paired samples and hashes](../bench/results/mac-browser.json) · [Direct control](../bench/results/mac-direct.json)

## Reproduce

From the repository root, regenerate the summary without starting any VM:

```sh
python3 -B bench/mac_report.py
```

For new measurements use an Apple Silicon Mac with a local native build, Python and Browser packs and no other sessions, VZ clients, downloads or builds during timing. The benchmarks use monotonic wall time around each subprocess through output capture and exit, nearest-rank percentiles, and sums of measured intervals, not elapsed time for the entire driver. They require empty session and VM-process lists before and after each suite. Named sessions use unique names, explicit destruction and a two-minute fallback TTL.

Prepare the native executable once, outside timing. Review the [upstream release](https://github.com/context-dot-dev/blood-browser/releases/tag/v0.1.1); compare its asset digest to the pinned SHA-256 before extraction. Use a fresh scratch directory:

```sh
(
  set -eu
  d=.build/mac-bench-upstream
  asset=blood-browser-macos-arm64.gz
  gh release view v0.1.1 -R context-dot-dev/blood-browser --json assets \
    --jq '.assets[] | select(.name=="blood-browser-macos-arm64.gz") | .digest'
  gh release download v0.1.1 -R context-dot-dev/blood-browser -p "$asset" -D "$d"
  cd "$d"
  printf '%s  %s\n' 2d508b1d5e221196461ce174948debb32d02461e9aff038a359c37355ff5b34b "$asset" | shasum -a 256 -c -
  gzip -dk "$asset"
  chmod 700 blood-browser-macos-arm64
)
```

Run with a new output directory. Only the setup above needs GitHub access.

```sh
(
  set -eu
  d=$(mktemp -d .build/mac-bench-results.XXXXXX)
  echo "$d"
  python3 -B bench/mac_scripts.py "$d/mac-scripts.json"
  python3 -B bench/mac_browser.py "$d/mac-browser.json"
  python3 -B bench/mac_memory.py "$d/mac-memory.json"
  python3 -B bench/mac_browser.py --direct "$d/mac-direct.json"
  python3 -B bench/mac_report.py "$d"
  .build/blood-sandbox ls
)
```

## Docker Desktop: not measured

This Mac had a Docker CLI with only the default context, no `desktop-linux` context, no Desktop app in either Applications directory, no Desktop process and no default Docker socket. Nothing was installed or started. Colima is not Docker Desktop. There is **no Docker memory result or relative savings claim**.

Optional procedure for a separate, quiet Mac **already running Docker Desktop** with no containers or other VMs. The sampler only reads Desktop's local Unix-socket context, verifies the engine identity and checks the running container list before and after. The example below creates four temporary idle containers only when run manually. Supply an already cached, trusted ARM64 BusyBox image by immutable image ID; no pull. Record Desktop version, VMM, resource-saver state, VM RAM limit and image ID with the results.

```sh
(
  set -eu
  : "${BUSYBOX_ID:?Set to the local trusted BusyBox sha256 image ID}"
  d=$(mktemp -d .build/mac-bench-desktop.XXXXXX)
  echo "$d"
  desktop() { docker --context desktop-linux "$@"; }
  python3 -B bench/mac_memory.py --desktop 0 > "$d/idle.json"
  : > "$d/ids"
  cleanup() { while IFS= read -r id; do desktop rm -f "$id"; done < "$d/ids"; }
  trap cleanup EXIT
  for i in 1 2 3 4; do
    desktop run --rm -d --pull=never --network none --cpus=1 --memory=512m \
      --user 1000:1000 "$BUSYBOX_ID" sleep 120 >> "$d/ids"
  done
  python3 -B bench/mac_memory.py --desktop 4 > "$d/four.json"
)
```

Report both the total at four and the change from idle, separately for footprint and RSS. The sampler includes processes inside `Docker.app`, `com.docker.*` and at most one VZ helper; check the raw names and reject ambiguous or inaccessible counters. The Desktop baseline includes a shared Linux VM and background services. Container limits are not dedicated guest RAM; `docker stats` alone misses host costs. The live Desktop procedure remains unverified here.
