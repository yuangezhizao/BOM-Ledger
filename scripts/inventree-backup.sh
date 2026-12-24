#!/bin/bash
set -euo pipefail

# 把 InvenTree 实例的数据库与上传文件备份到 rclone 目标（docs/superpowers/specs/2026-12-22-stocktake-locations-design.md §3.6）。
# 用法：bash scripts/inventree-backup.sh [--force] <实例目录> <rclone 目标>，如 ~/inventree-dev r2:static/bom-ledger/backup/inventree
# Cloud Agent 不活跃时 VM 休眠，固定时刻的 cron 可能错过，所以由 cron 每小时运行：目标中 6 小时内已有备份文件时跳过，
# --force 不跳过，盘完一批后手动运行。目标中 30 天以前的文件删去。恢复见 docs/deploy.md §4。
force=0
if [[ ${1:-} == --force ]]; then
  force=1
  shift
fi
if [[ $# -ne 2 ]]; then
  printf '%s\n' 'usage: bash scripts/inventree-backup.sh [--force] <instance directory> <rclone destination>' >&2
  exit 2
fi
dest=$2
skip_hours=6
keep_days=30

printf '%s\n' "inventree-backup: $(date -u +%Y-%m-%dT%H:%M:%SZ) start"
# 目标还不存在时 lsf 报错，按没有备份处理。
if [[ $force -eq 0 ]] && [[ -n $(rclone lsf --files-only --max-age "${skip_hours}h" "$dest" 2>/dev/null | head -n 1) ]]; then
  printf '%s\n' "inventree-backup: ${skip_hours} 小时内已有备份，跳过"
  exit 0
fi
cd "$1"
docker compose exec -T inventree-server invoke backup --clean --compress
# 备份写在数据目录的 backup/ 下；数据目录取自 .env，相对路径相对于实例目录。
volume=$(sed -n 's/^INVENTREE_EXT_VOLUME=//p' .env | tail -n 1)
volume=${volume//\"/}
if [[ -z $volume ]]; then
  printf '%s\n' 'inventree-backup: INVENTREE_EXT_VOLUME not found in .env' >&2
  exit 1
fi
rclone copy "${volume}/backup" "$dest"
rclone delete --min-age "${keep_days}d" "$dest"
rclone lsl "$dest" | tail -n 4
printf '%s\n' 'inventree-backup: complete'
