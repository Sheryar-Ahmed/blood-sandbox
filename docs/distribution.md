# Install and upgrade Blood Sandbox

The public v0.1.11 installer requires Apple Silicon, macOS 12+ and Command Line Tools. [Support for macOS 12–14 is experimental](macos.md#compatibility). Run as your normal user:

~~~sh
curl -fsSL https://blood-sandbox.olostep.com/cli | sh
~~~

Then try:

~~~sh
blood-sandbox help
blood-sandbox playground
~~~

If your terminal doesn't recognize the command, use `~/.local/bin/blood-sandbox help`. See [command discovery](#command-discovery-on-macos) below.

`blood-sandbox` shows the welcome screen. From v0.1.3, `blood-sandbox help` lists [all commands](cli.md#commands); use `blood-sandbox help run` or `blood-sandbox run --help` for details. Use `NO_COLOR=1` for plain text. VM output is never decorated.

**Upgrading from v0.1.4–v0.1.10?** Stop running VMs and run `blood-sandbox upgrade`, then `blood-sandbox version`. The upgrade keeps installed packs. v0.1.11 supports [resumable crawls and recursive maps](cli.md#web-helpers) of up to 1,000 pages with up to eight tabs. JavaScript runs by default; use `--no-js` to disable page scripts. Run `blood-sandbox install browser` if the pack is missing. Releases before v0.1.7 require macOS 15+.

**Upgrading from v0.1.2 or v0.1.3?** Stop running VMs, then rerun the installer to refresh the launcher, keep installed packs and set up command discovery on macOS. `blood-sandbox upgrade` alone does not run the new bootstrap's PATH setup. Linux administrators should use the verified local script as described below.

## Verify an installer

The bootstrap is executable code. Its embedded public key authenticates the signed catalog, **not the bootstrap itself**. For a pinned install, download the script, verify it through an independent trusted channel and inspect it before running it. The v0.1.11 bootstrap SHA-256 is `ada1f526f4da1bb92fd84166de5e8f71c68aac00f72d00d33d0db0c82e36b125`. After verification, on macOS run `sh /path/to/verified-cli --version v0.1.11`.

The public installer stages the native runtime, agent, notices, installer code and a signed guest recipe. It downloads pinned guest inputs over HTTPS from upstream (Alpine, Debian, GitHub releases, Node.js and the Firecracker kernel store as applicable). It checks SHA-256 before use, also checks Alpine signatures, and builds only the requested disks. The Mac builds the filesystem writer locally. Allow time and free space for the compiler toolchain. A retired upstream asset will fail installation until a reviewed recipe update. Cached generated files are checked against local hashes and reused only for the same agent and recipe. VM startup requires no downloads. This is not an offline installer or a notarized release.

## Command discovery on macOS

The installer keeps the launcher at `~/.local/bin/blood-sandbox`. If `~/.local/bin` isn't on `PATH`, the installer looks for a suitable user-owned directory already on `PATH` (`~/bin`, `/opt/homebrew/bin` or `/usr/local/bin`) and links the launcher there. This works in the current terminal without `sudo`. It won't overwrite another command.

If none is available, the installer configures the current user's shell for future terminals (zsh, Bash, fish, sh or ksh). A piped installer can't change its parent shell. Open a new terminal or use the full command printed by the installer immediately. If the shell is unrecognized or its configuration can't be updated safely, use the full path. To skip both extra links and startup file edits, pass `--no-modify-path` to the new bootstrap, for example `sh /path/to/verified-cli --no-modify-path`.

Only the bootstrap sets this up. Pack installs and upgrades keep using the same launcher. Uninstall removes links that still point to it and undoes the shell configuration only when the installer block is still intact at the end of the file. Later user edits are left alone.

## Try it locally

On the Apple Silicon build host, run `make bootstrap` followed by
`make distribution-test` for a throwaway install in an isolated home. For a
personal local preview, build a new tree and keep it available for adding packs:

```sh
make release-preview
site="$PWD/.build/private-v0.1.0"
sh "$site/cli" --source "$site" --version v0.1.0
blood-sandbox version
blood-sandbox doctor
blood-sandbox run examples/blood/hello.blood
blood-sandbox install python node
blood-sandbox install browser
blood-sandbox run --languages python -- python3 -V
blood-sandbox run --languages none --browser -- sh -c 'blood-browser markdown --html "$(cat /offline.html)" -o -'
blood-sandbox upgrade
blood-sandbox uninstall --yes
```

The release builder needs all packs for both architectures. The installer only
fetches the native host, guest kernel, early boot archive, manager, base libraries,
Blood toolchain and (Linux only) Firecracker launcher assets. Bash, Python, Node
and Blood Browser are optional. `install` adds packs at the installed version;
`upgrade` checks the same source for a newer release and keeps the selected packs.
Starting a VM does neither. The installed tools continue working without the mirror.

The generated tree uses an ephemeral signing key. Each `make release-preview`
needs a new `RELEASE_DIR` and creates an unrelated signer; it cannot upgrade an
earlier preview. Uninstall before switching preview keys. Use the previous
installer to remove an old installation; unmanaged files are never adopted.

## Host boundaries

Both platforms require `/usr/bin/python3` (3.9+), `/usr/bin/openssl`, a POSIX
shell and, for HTTPS, `/usr/bin/curl`. The installed shim passes VM commands
straight to the native Blood CLI. It runs Python for the welcome screen and installation changes.

- **Apple Silicon, macOS 12+**: install as the normal user with Command Line
  Tools. The command in `~/.local/bin` follows `~/.local/share/blood-sandbox/current`.
  The app is ad-hoc signed, not notarized. Keep [the offline archive](macos.md)
  separate from this installation.
- **Linux x86-64-v3**: only a dedicated [KVM test host](../infra/README.md)
  with cgroup v2, prepared KVM access, trusted operator, reserved VMM identities
  and passwordless sudo. Do not mix the managed installer and a source installation on the same host.
  On a disposable Ubuntu host, add the trusted operator to the `kvm` group and reconnect before `doctor`. Check `test -r /dev/kvm && test -w /dev/kvm` as the operator, not as root.
  Install `binutils` and `squashfs-tools` 4.6+ for the public recipe. An administrator verifies and stages the bootstrap in a root-owned location, then runs `sh /root/verified-cli --version v0.1.11` as root. For a disposable local build use `sh /root/preview-cli --source /absolute/path/to/mirror`. Never pipe
  remote code into a root shell. Only the administrator changes packs, upgrades
  or removes the installation. The regular operator runs `blood-sandbox doctor`
  and VM commands. The installer creates `/usr/local/bin/blood-sandbox` and
  `/opt/blood-sandbox` pointing into `/opt/blood-sandbox-releases`; it makes
  no sudoers, user, group, networking or kernel policy changes.

Each update takes a writer lock, verifies the signed catalog, stages the selected
files, checks size and SHA-256 before and after decompression, and reuses verified
unchanged files by hard link. It switches a single activation symlink and removes
the old generation. Stop all VMs first: live VMs hold shared locks, and Linux
also checks for remaining jails. Uninstall leaves the empty store and writer lock
for coordination; it does not remove source builds, mirrors or unrelated files.

## How verification works

The [local builder](../packaging/release.py) packages each file as a digest-addressed gzip object. The [installer](../packaging/manage.py) checks the signed catalog and the size and SHA-256 of each file before and after extraction. It rejects unrecognized files, version mismatches, downgrades and changed files at the same version. A first install without a version pin trusts the freshness of the latest signed catalog.

The public installer uses a recipe to assemble guest disks on your host. Local test mirrors can contain complete guest images and have a different signer. Never switch between mirrors in place. Stop active VMs and uninstall the old channel first. Check [third-party terms](../THIRD-PARTY.md) before redistributing any local build.
