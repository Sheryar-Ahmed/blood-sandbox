# Offline Mac preview

## Compatibility

The [public installer](distribution.md) targets Apple Silicon on macOS 12 Monterey and later. Support for Monterey, Ventura and Sonoma is experimental: the fallback passed on a newer Mac, but we have not tested on those OS versions yet. Intel Macs are not supported. Releases before v0.1.7 require macOS 15+.

The Mac compiler we use to build the CLI (Blood 0.0.23) requires macOS 15. Installed users run a different compiler **inside Linux**. The host needs macOS 12 for the Virtualization.framework APIs that forcibly stop a VM. On macOS 12 through 14.3, the CLI uses dispatch semaphores for thread waits. On 14.4 and later it uses Apple's native address waits.

After `make build`, run `make check macos-compat-test` to check the installer gates and run boot, session and playground tests with the newer wait APIs entirely absent from a separate test binary. The normal build and both packagers check the CLI's deployment target and optional imports.

Before marking an older version verified, test the managed installer on a clean Apple Silicon Mac running that version with Command Line Tools and `/usr/bin/python3` 3.9+. Check `doctor`, a real `run -- uname -sm`, parallel boots, playground compilation and editing, session destruction and expiry, then uninstall. Include a Sonoma version before 14.4 to exercise the fallback.

## Local archive

After `make bootstrap`, run `make macos-preview` for Blood and a shell, or `make macos-preview PACKS=blood,python,browser` for the optional examples below. This builds and exercises an ad-hoc signed archive in `.build/preview/`. Use only a trusted local build. The checksum detects corruption, not publisher identity. Do not distribute the archive or bypass Gatekeeper.

From the repository root, set `ARCHIVE` to the filename printed by the build (without directory). The installer uses built-in macOS tools, requires a private absolute destination, and prints the installed executable path. It does not modify PATH or require sudo, Docker, a host compiler or an account.

~~~sh
(
  set -eu
  cd .build/preview
  shasum -a 256 -c "${ARCHIVE:?set archive filename}.sha256"
  unpack=$(mktemp -d "$PWD/unpack.XXXXXXXX")
  tar -xf "$ARCHIVE" -C "$unpack"
  cli=$("$unpack/blood-sandbox/setup" "$PWD/installed")
  echo "$cli"
  "$cli" doctor
  "$cli" run -- id -u
  # With the optional packs:
  "$cli" run --lang python - <<<'print(42)'
  "$cli" run --browser -- sh -ec 'exec blood-browser markdown --html "$(cat /offline.html)" -o -'
)
~~~

Setup serializes concurrent installs, verifies the manifest, payload, executable signature and VM configuration, then activates the version with a directory rename. Rerunning it verifies the cache without replacing existing files. Keep the printed executable path for reuse. If validation fails, use a fresh private directory and a verified archive. This is not a notarized release or a clean-machine result.

See [Build from source](cli.md#build-from-source) for prerequisites and [Security](../SECURITY.md) for limitations.
