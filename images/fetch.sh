#!/bin/sh
set -eu
umask 077
mkdir -p .build
cd .build
alpine=https://dl-cdn.alpinelinux.org/alpine/v3.23/main/aarch64
while read -r sha file; do
    if [ ! -f "$file" ]; then
        case "$file" in
            pack-tools.tgz) gh release download 4.7.5 -R plougher/squashfs-tools -p squashfs-tools-4.7.5.tar.gz -O "$file" ;;
            blood-*) gh release download v0.0.23 -R anomalyco/blood -p "$file" ;;
            *)
                case "$file" in
                    zig-*) base=https://ziglang.org/download/0.15.2 ;;
                    *.apk) base=$alpine ;;
                    *.pub) base=https://alpinelinux.org/keys ;;
                    *) exit 1 ;;
                esac
                curl --proto '=https' --proto-redir '=https' -fsSL --retry 2 -o "$file.part" "$base/$file"
                mv "$file.part" "$file" ;;
        esac
    fi
done < ../images/assets.sha256
shasum -a 256 -c ../images/assets.sha256
tar -xf blood-0.0.23-macos-arm64.tar.gz
tar -xf zig-aarch64-macos-0.15.2.tar.xz
./blood --version
tar -xf pack-tools.tgz
make -s -j4 -C squashfs-tools-4.7.5/squashfs-tools CPPFLAGS=-Dst_atim=st_atimespec \
    XZ_SUPPORT=0 LZO_SUPPORT=0 LZ4_SUPPORT=0 ZSTD_SUPPORT=0 XATTR_SUPPORT=0 XATTR_OS_SUPPORT=0 mksquashfs
