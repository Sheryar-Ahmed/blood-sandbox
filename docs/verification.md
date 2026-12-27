# What has been tested

Blood Sandbox is a developer preview. Functional tests cover boot, execution, isolation settings and cleanup. They are **not** an independent security assessment. See the [security policy](../SECURITY.md) for the trust model.

| Target | Evidence | Limits |
| --- | --- | --- |
| Apple Silicon | v0.1.11 pinned install, fresh install and upgrade from v0.1.10 on macOS 27.2.1. The upgrade kept Blood Browser. | Temporary user homes on a development Mac, not a clean machine. The binary is ad-hoc signed, not notarized. [macOS 12–14](macos.md#compatibility) remains experimental. |
| Linux x86-64-v3 | Earlier builds booted Firecracker guests on a dedicated Ubuntu 24.04 nested KVM host. The v0.1.11 CLI was cross-built and its signed catalog verified. | No v0.1.11 hardware run on Linux. Not a shared-host or multi-tenant deployment. |
| Browser and crawler | The v0.1.11 Mac install crawled 11 distinct live documentation pages and replayed identical output from checkpoints without booting another VM. [1,000-page tests](../bench/README.md#sandboxed-crawl) used real VMs with local generated content. | Network, page complexity and pacing affect live results. The fixture is not a live Internet throughput test. |

## Reproduce checks

- [Contributor checks](../CONTRIBUTING.md) cover the runtime, network policy, real VMs and local installer. Run hardware suites separately.
- [Linux test setup](../infra/README.md) describes the host requirements and teardown checks.
- [Mac measurements](mac-benchmarks.md), [Daytona](daytona.md) and [E2B Embed](e2b.md) include methods and results. Performance comparisons are workload-specific.
