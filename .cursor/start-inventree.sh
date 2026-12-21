#!/bin/bash
set -euo pipefail

# 在 .cursor/start.sh 之前运行（environment.json 中以 ; 连接），Tailscale 失败不会连带一次性实例起不来。
# 可以重复运行：fork 出的 Agent 会在守护进程与容器仍在运行时重跑 start。
inventree_dir=/home/ubuntu/inventree-dev

# 守护进程已在运行时 service docker start 返回 1，所以只在需要时启动。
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

# 在 compose up 之前写入覆盖，start.sh 失败时 MagicDNS 全名仍可用；IP 与短名由 start.sh 随后追加。
bash "$(dirname "$0")/inventree-tailscale.sh" --static
cd "$inventree_dir"
docker compose up -d --wait --wait-timeout 300
docker compose ps
printf '%s\n' 'start-inventree: complete'
