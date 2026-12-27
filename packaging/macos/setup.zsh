#!/bin/zsh -f
# Local, ad-hoc development build. Verify the outer archive before extracting it.
emulate -L zsh
set -eu
umask 077
export PATH=/usr/bin:/bin
fail() { print -ru2 -- "setup: $*"; exit 1 }
[[ $# == 1 && $1 == /* ]] || fail 'pass an absolute, private installation directory'
[[ $(uname -sm) == 'Darwin arm64' ]] || fail 'requires native Apple Silicon macOS'
(( $(sw_vers -productVersion | cut -d. -f1) >= 12 )) || fail 'requires macOS 12 or later'

src=${0:A:h}
root=$1
version='@MANIFEST_SHA256@'
dest=$root/$version
files=(@FILES@ SHA256SUMS)
print -ru2 -- 'Local Linux VMs use Apple Virtualization.framework. No sudo, network, or folder sharing.'
mkdir -p "$root"
[[ -d $root && ! -L $root && -O $root && $(stat -f %Lp "$root") == 700 ]] ||
    fail 'expected an owner-only directory (mode 0700)'

# The kernel releases the lock on exit, including crashes. Never update an active tree.
zmodload zsh/system
[[ ! -L $root/.lock ]] || fail 'invalid lock'
touch "$root/.lock"
zsystem flock -t 60 -f lockfd "$root/.lock" || fail 'another installation is busy'

verify() (
    cd "$1" || exit 1
    for item in "${files[@]}"; do
        [[ -f $item && ! -L $item ]] || exit 1
    done
    print -r -- "$version  SHA256SUMS" | shasum -a 256 -c - >/dev/null || exit 1
    shasum -a 256 -c SHA256SUMS >/dev/null || exit 1
    codesign --verify --strict ./blood-sandbox || exit 1
    ./blood-sandbox doctor --languages none >&2
)

[[ ! -L $dest ]] || fail 'invalid destination'
if [[ -e $dest ]]; then
    verify "$dest" || fail 'cached build failed validation; refusing to overwrite it'
else
    stage=$(mktemp -d "$root/.setup.XXXXXXXX")
    trap '[[ ! -d $stage ]] || rm -rf -- "$stage"' EXIT
    for item in "${files[@]}"; do
        [[ -f $src/$item && ! -L $src/$item ]] || fail "invalid asset: $item"
        cp "$src/$item" "$stage/$item"
    done
    verify "$stage" || fail 'build failed validation'
    mv "$stage" "$dest"
fi
print -r -- "$dest/blood-sandbox"
