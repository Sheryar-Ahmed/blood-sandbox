#!/bin/bash
# Dedicated disposable lab only. Keep Docker and Daytona out of the product.
set -euo pipefail
umask 077
test -f /opt/blood-sandbox/profile
test "$(paste -sd, /opt/blood-sandbox/profile)" = base,blood,python,node,bash,browser
test ! -e /var/run/docker.sock
command -v iptables
sha256sum -c <<'SUMS'
4265d2bb58ad6375b3c4c526ffa2bc2e1d197d94b92b431e532bf827c8f4dfa9  .build/runner-amd64
ea90cfd12e1eeb12aa1c971741adb8bd4ed88e2a574eaac13f5029a1dbc6300d  .build/docker-28.5.2.tgz
SUMS
tar -xzf .build/docker-28.5.2.tgz -C .build
sudo -n install -m 0755 .build/docker/* /usr/local/bin/
sudo -n install -m 0755 .build/runner-amd64 /usr/local/bin/daytona-runner
sudo -n systemd-run --unit=bench-engine --property=RuntimeMaxSec=3600 /usr/local/bin/dockerd
timeout 30 bash -c 'until sudo -n docker info >/dev/null 2>&1; do sleep 1; done'
python3 bench/daytona_image.py | sudo -n docker import --change 'USER sandbox' --change 'WORKDIR /work' \
    --change 'ENV PATH=/bin:/usr/bin:/usr/local/bin' - blood-bench:full
python3 -c 'import secrets; print(secrets.token_hex(32))' > .build/runner-token
printf 'DAYTONA_RUNNER_TOKEN=%s\n' "$(cat .build/runner-token)" > .build/runner.env
sudo -n systemd-run --unit=bench-runner --property=RuntimeMaxSec=3600 \
    --setenv=ENVIRONMENT=development --setenv=API_VERSION=1 --setenv=API_PORT=39876 \
    --setenv=DAYTONA_API_URL=http://127.0.0.1:1 --setenv=RUNNER_DOMAIN=127.0.0.1 \
    --setenv=INITIALIZE_DAEMON_TELEMETRY=false --setenv=DAEMON_START_TIMEOUT_SEC=15 \
    --setenv=SANDBOX_START_TIMEOUT_SEC=30 --setenv=CONTAINER_RUNTIME=runc \
    --property="EnvironmentFile=$PWD/.build/runner.env" /usr/local/bin/daytona-runner
timeout 30 bash -c 'until curl -fsS http://127.0.0.1:39876/ 2>/dev/null; do sleep 1; done'
