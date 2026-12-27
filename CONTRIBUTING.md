# Contributing to Blood Sandbox

Start with the [quickstart](README.md#quickstart) and [architecture](docs/design.md). Keep lifecycle policy in the Blood runtime, wire validation in the protocol package and platform calls inside the native adapters. Add a regression test for a behavior change. Keep the SDK on the same CLI contract.

## Checks

See [tested platforms and limits](docs/verification.md) for what has been verified on hardware.

- `make check`: Blood type/ownership, protocol tests, dependency rules and offline installer and network policy checks.
- `python3 -B packaging/candidate.py` after `make bootstrap` on Apple Silicon: build both targets and audit a disposable installer. It reads the current public version, uses a throwaway key and uploads nothing.
- `make acceptance`: build the default Blood image and run 100 real boots, recording local JSONL in `.build/`. Run exclusively; the test checks for unexpected files and processes.
- `make browser-test`: rebuild with the browser and verify offline Markdown and repeatable PNG.
- `make test` after bootstrap: run the macOS CLI hardware suites and leave the full image selected.
- `make distribution-test`: build both platforms, then exercise a locally signed install, upgrade, offline VMs and removal in a disposable Mac home.
- `make macos-preview`: check the offline Mac archive, concurrent setup and cache validation.
- `npm ci --ignore-scripts && npm test` in `sdk/typescript`: build the SDK and run live guest tests with Node 22 and the full image.

Run hardware suites one at a time on an idle, dedicated machine. Use only reviewed revisions for privileged tests. [Linux hardware testing](infra/README.md) is optional and requires a disposable KVM host. Do not run it on a shared or production host.

## Before submitting

Run `make check` and the suites affected by your change. Include the host architecture, image profile, commands and results. Say which backend you could not test. Keep generated artifacts, private inputs, credentials and raw logs out of Git. Report security concerns [privately](SECURITY.md).
