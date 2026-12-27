#!/bin/bash
# Only on a new disposable Ubuntu 24.04 amd64 lab with --fetch-e2b.
set -euo pipefail
umask 077
test "$(uname -m)" = x86_64
test ! -e /var/run/docker.sock
sudo -n modprobe kvm_intel
test -c /dev/kvm && test -c /dev/net/tun
sudo -n usermod -aG kvm ubuntu
mkdir e2b
cd e2b
ref=40221b08bcd18c5ad28c4cf42623e90c1920a0f7
for file in compose.yaml .env; do
    curl -fsS --retry 2 --max-time 60 "https://raw.githubusercontent.com/e2b-dev/runtime/$ref/embed/compose/$file" -o "$file"
done
sha256sum -c <<'SUMS'
370d08088c2bf137260261bcf804bf4506f2105a58769453e7a6909132aac70a  compose.yaml
a0cd6cd456b2ab869dde16a6ccbda8f7212e5ce2d0268654310fa8442ec1c940  .env
SUMS
printf '\nE2B_USAGE_REPORT=off\n' >> .env
# Use the distro's signed repositories over TLS, without changing host sources.
sudo -n tee /etc/apt/lab.list >/dev/null <<'LIST'
deb https://archive.ubuntu.com/ubuntu noble main universe
deb https://archive.ubuntu.com/ubuntu noble-updates main universe
deb https://archive.ubuntu.com/ubuntu noble-security main universe
LIST
apt=(sudo -n env DEBIAN_FRONTEND=noninteractive apt-get -o Dir::Etc::sourcelist=lab.list
     -o Dir::Etc::sourceparts=- -o Acquire::Retries=2 -o Acquire::Languages=none)
"${apt[@]}" -qq update
"${apt[@]}" -qy --no-install-recommends install docker.io docker-compose-v2 python3-venv rsync
python3 -m venv .venv
.venv/bin/pip -q install e2b==2.46.0
sudo -n docker compose version
timeout 600 sudo -n docker compose --progress quiet up -d --wait --wait-timeout 480
sudo -n docker compose ps --services --status running
