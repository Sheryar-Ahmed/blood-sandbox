# Testing on a dedicated Linux host

Use an isolated, disposable x86-64-v3 host with hardware virtualization or nested KVM. The test setup assumes a trusted operator with passwordless sudo. It installs privileged software and changes group membership. **Do not use a workstation, shared server or production host.** Use one installation method per host: the [managed installer](../docs/distribution.md#host-boundaries) or the source test setup below.

## Source test setup

1. On Apple Silicon, run `make bootstrap linux` for the default guest or `make bootstrap linux-full` for all packs. For the [Daytona comparison](../bench/README.md), build `make bootstrap comparator` instead. Do not send your entire checkout or build directory to the host.
2. In a clean directory on the Linux host, stage the matching files under `.build/linux/`: `blood-sandbox`, `firecracker`, `jailer`, `guest.sha256` and the files listed in that manifest. Preserve relative paths. Copy `pkg/firecracker/launch.py`, `infra/install-lab.sh`, `tests/kvm_preflight.py` and the examples and tests you intend to run. Verify provenance before installing. The manifest checks guest data, not the host binaries.
3. Review [install-lab.sh](install-lab.sh) first. It assumes an Intel Ubuntu test host, an operator named `ubuntu`, cgroup v2 with CPU, memory and PID controllers and a fresh `/opt/blood-sandbox`. Reserve the launcher’s VMM identities for its exclusive use. Run `sh infra/install-lab.sh` as the operator. Reconnect for the KVM group change to take effect.
4. From that directory, validate access and boot a VM:

~~~sh
PATH=/opt/blood-sandbox:$PATH python3 tests/kvm_preflight.py
.build/blood-sandbox doctor
.build/blood-sandbox run -- uname -sm
.build/blood-sandbox ls
~~~

The preflight opens and closes an empty VM. Only the `run` command boots a guest. A successful boot does not establish hostile-code containment. See the [security model](../SECURITY.md#host-requirements).

## Always tear down

Stop active sessions. Check for surviving VM processes, jails under `/opt/blood-sandbox/jails/firecracker` and cgroups under `/sys/fs/cgroup/blood-sandbox`. Retire the disposable machine even if a test fails. For rented hosts, verify that associated storage, network resources and charges have stopped.
