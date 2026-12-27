#!/bin/sh
set -eu
umask 077
mkdir -p .build/linux
cd .build
[ -f vmlinux-6.18.65 ] || curl -fsSLO https://s3.amazonaws.com/spec.ccfc.min/firecracker-ci/20261223-b7cee793f541-0/x86_64/vmlinux-6.18.65
[ -f busybox-x86_64.apk ] || curl -fsSLo busybox-x86_64.apk https://dl-cdn.alpinelinux.org/alpine/v3.23/main/x86_64/busybox-static-1.37.0-r34.apk
key=alpine-devel@lists.alpinelinux.org-6165ee59.rsa.pub
[ -f "$key" ] || curl -fsSLO "https://alpinelinux.org/keys/$key"
[ -f firecracker-v1.19.0-x86_64.tgz ] || gh release download v1.19.0 -R firecracker-microvm/firecracker -p firecracker-v1.19.0-x86_64.tgz
shasum -a 256 -c ../images/x86.sha256
for tool in jailer firecracker; do
    tar -xOf firecracker-v1.19.0-x86_64.tgz "release-v1.19.0-x86_64/$tool-v1.19.0-x86_64" > "linux/$tool"
    chmod 755 "linux/$tool"
done
