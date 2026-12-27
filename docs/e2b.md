# Blood Sandbox vs. self-hosted E2B Embed

E2B returned the first shell result faster in all 20 pairs. Blood Sandbox
finished 25 sequential commands including teardown faster in all 20. This is
a local shell latency test, **not** a comparison with hosted E2B, the all-pack
Daytona test, or a benchmark of code compilation.

## Results

Milliseconds, nearest-rank p50 / p95. [Raw measurements](../bench/results/embed-shell.jsonl)
include an excluded warm-up pair. Run `python3 bench/embed.py --report < bench/results/embed-shell.jsonl`
to regenerate the figures without any cloud access.

| Stage | Blood Sandbox | E2B Embed | Blood faster |
| --- | ---: | ---: | ---: |
| Create returned | 119.18 / 126.82 | 56.61 / 67.55 | 0/20 |
| Start to first result | 121.27 / 128.37 | 66.83 / 79.41 | 0/20 |
| Per-session mean of calls 2–25 | 1.30 / 1.41 | 7.74 / 7.99 | 20/20 |
| Start through result 25 | 153.55 / 161.83 | 252.81 / 268.76 | 20/20 |
| Destroy returned | 23.84 / 40.25 | 6.85 / 9.95 | 0/20 |
| Start through destroy | 179.56 / 196.92 | 260.34 / 275.65 | 20/20 |

On December 26, 2026 both stacks ran serially on one disposable `m8i.xlarge`
with nested KVM, Ubuntu 24.04, Linux 7.0.0-1021-aws and warm host caches.
Each pair alternated the first provider. Each trial created a new sandbox,
checked `printf 42` 25 times and requested destruction. Setup and image
building were outside the timer. Destroy measures acknowledgement, not when
the host physically reclaimed every page. We checked for remaining sandboxes
separately after the run.

- Blood Sandbox v0.1.1 used the installed CLI with `--languages none`, a new
  Firecracker boot, kernel 6.18.65+, one guest CPU and 492,968 KiB visible
  memory. The CLI ran a new process per request against a persistent lease.
- [E2B Embed](https://github.com/e2b-dev/runtime/tree/40221b08bcd18c5ad28c4cf42623e90c1920a0f7/embed)
  used the stock `base` snapshot, v0.32.0 orchestrator, local Python SDK
  2.46.0 and `allow_internet_access=False`. The guest reported kernel
  6.1.177+, two CPUs and 484,420 KiB visible memory. Both ran as UID 1000.

The snapshot avoids a full guest boot. Blood's connected vsock and E2B's
local SDK/proxy use different command paths. These differences and unequal
CPU counts prevent attributing the result to one component or language.
No E2B template was customized to include Blood, Python or Blood Browser.

## Reproduce on a dedicated host

Use a [disposable KVM host](../infra/README.md). E2B installs privileged services and reserves huge pages. Review [the setup script](../bench/e2b-lab.sh) before use. Run it as the test operator on a fresh Ubuntu host with outbound access only for dependency downloads. Keep its services on loopback. Remove outbound access before running measurements.

Install the matching Linux default Blood Sandbox packs using a [verified local mirror](distribution.md#try-it-locally) and make the CLI available as `.build/blood-sandbox` in the test directory. Copy `bench/embed.py` and `bench/paired.py` there under `bench/`. From the test directory:

~~~sh
.build/blood-sandbox doctor
.build/blood-sandbox run --languages none -- uname -sm
~/e2b/.venv/bin/python bench/embed.py > embed.jsonl
python3 bench/embed.py --report < embed.jsonl
~~~

The test uses the local stack’s SDK settings. Do not transfer credentials or use a hosted endpoint. Check both providers for surviving sandboxes and [retire the host](../infra/README.md#always-tear-down) even if a step fails.
