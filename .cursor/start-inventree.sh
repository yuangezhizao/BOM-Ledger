#!/bin/bash
set -euo pipefail

# Runs before .cursor/start.sh (joined with ';' in environment.json), so a Tailscale failure never takes the test instance down with it.
# Safe to rerun: a forked Agent reruns start while the daemon and containers are still up.
inventree_dir=/home/ubuntu/inventree-dev

# service docker start exits 1 when the daemon is already up.
if ! docker info >/dev/null 2>&1; then
  service docker start
fi
ready=0
for _ in $(seq 60); do
  if docker info >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done
if [[ "$ready" -ne 1 ]]; then
  printf '%s\n' 'docker: daemon was not ready within 60 seconds' >&2
  tail -n 50 /var/log/docker.log >&2 || true
  exit 1
fi
printf '%s\n' "docker: ready $(docker version --format '{{.Server.Version}}')"

cd "$inventree_dir"
docker compose up -d --wait --wait-timeout 300
docker compose ps
printf '%s\n' 'start-inventree: complete'
