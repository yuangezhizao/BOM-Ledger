#!/bin/bash
set -euo pipefail

# 把 inventree_plugins/ 中的插件（条码、库存历史）装进 InvenTree 实例（docs/superpowers/specs/2026-12-22-stocktake-locations-design.md §3.3、2026-12-30-inventree-settings-design.md §3.5）。
# 用法：bash scripts/inventree-plugin.sh <实例目录>，实例目录即官方 docker-compose.yml 与 .env 所在的目录。
# 借 inventree-server 的镜像复制：数据目录属于容器中的 root，这样不需要宿主机的 sudo，也不拉别的镜像。
# 可以重复运行；实例正在运行时重启 server 与 worker 加载新文件（定时任务在 worker 中运行），启用由 bom-ledger setup 完成。
if [[ $# -ne 1 ]]; then
  printf '%s\n' 'usage: bash scripts/inventree-plugin.sh <instance directory>' >&2
  exit 2
fi
plugin_dir=$(cd "$(dirname "$0")/../inventree_plugins" && pwd)
cd "$1"

# INVENTREE_PLUGIN_DIR 是容器中的路径，在容器里展开。
# shellcheck disable=SC2016
docker compose run --rm --no-deps --entrypoint sh --volume "${plugin_dir}:/tmp/bom-ledger-plugins:ro" inventree-server \
  -c 'mkdir -p "$INVENTREE_PLUGIN_DIR" && cp /tmp/bom-ledger-plugins/bom_ledger_*.py "$INVENTREE_PLUGIN_DIR/" && ls -l "$INVENTREE_PLUGIN_DIR"/bom_ledger_*.py'

if docker compose ps --status running --services | grep -qx inventree-server; then
  docker compose restart inventree-server inventree-worker
  docker compose up -d --wait --wait-timeout 300 inventree-server inventree-worker
fi
printf '%s\n' 'inventree-plugin: complete'
