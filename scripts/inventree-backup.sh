#!/bin/bash
set -euo pipefail

# 把 InvenTree 实例的数据库与上传文件备份到 rclone 目标（docs/superpowers/specs/2026-12-27-product-images-design.md §3.4）。
# 用法：bash scripts/inventree-backup.sh [--force | --keep] <实例目录> <rclone 目标>，如 ~/inventree-dev r2:static/bom-ledger/backup/inventree
# Cloud Agent 不活跃时 VM 休眠，固定时刻的 cron 可能错过，所以由 cron 每小时运行：数据库内容与上次备份时相同就跳过。
# --force 不跳过；--keep 不跳过，另存一份到目标的 keep/，永不自动删除，用于盘点完成等重要时刻。恢复见 docs/deploy.md §4。
# 目标中的文件：InvenTree-db-*（留 30 天，最近 10 份不论多久都留）、media/（只有一份，不删）、keep/、last-backup.sha256（上次备份时内容的哈希与备份的文件名）。
force=0
keep=0
case ${1:-} in
  --force)
    force=1
    shift
    ;;
  --keep)
    force=1
    keep=1
    shift
    ;;
esac
if [[ $# -ne 2 ]]; then
  printf '%s\n' 'usage: bash scripts/inventree-backup.sh [--force | --keep] <instance directory> <rclone destination>' >&2
  exit 2
fi
dest=${2%/}
keep_days=30
keep_min=10

# 数据库内容的哈希。不含没有人操作时也会变的表与 InvenTree 自己写的设置（名称以 _ 开头）；其他表即使多算，也只是多备份一次。
# 行的物理顺序会变，所以排序；导出中的注释、随机标记与序列的当前值不算内容。
content_hash() {
  # shellcheck disable=SC2016 # 变量在容器中展开
  docker compose exec -T inventree-db sh -c 'pg_dump --data-only --username="$POSTGRES_USER" \
    --exclude-table-data="django_q_*" --exclude-table-data=django_session --exclude-table-data=usersessions_usersession \
    --exclude-table-data="exchange_*" --exclude-table-data="common_notification*" --exclude-table-data=error_report_error \
    --exclude-table-data=common_apicallrecord \
    "$POSTGRES_DB" 2>/dev/null' |
    awk '/^COPY public\.common_inventreesetting / { setting = 1 } /^\\\.$/ { setting = 0 }
      /^(--|\\restrict|\\unrestrict|SELECT pg_catalog\.setval)/ { next }
      setting && $2 ~ /^_/ { next }
      { print }' | LC_ALL=C sort | sha256sum | cut -d ' ' -f 1
}

printf '%s\n' "inventree-backup: $(date -u +%Y-%m-%dT%H:%M:%SZ) start"
cd "$1"
# 备份写在数据目录的 backup/ 下；数据目录取自 .env，相对路径相对于实例目录。
volume=$(sed -n 's/^INVENTREE_EXT_VOLUME=//p' .env | tail -n 1)
volume=${volume//\"/}
if [[ -z $volume ]]; then
  printf '%s\n' 'inventree-backup: INVENTREE_EXT_VOLUME not found in .env' >&2
  exit 1
fi
# cron 与手工运行可能重叠：同时备份会选中对方还没写完的文件。后来的等前一个结束；
# 前一个卡死时最多等 30 分钟，每小时一次的 cron 才不会越积越多。
exec 9<.env
if ! flock -w 1800 9; then
  printf '%s\n' 'inventree-backup: 另一个备份 30 分钟还没有结束，放弃这次' >&2
  exit 1
fi
# 在备份之前计算：备份途中的改动留给下一次。算不出来时照常备份，也不记下哈希。
if ! current=$(content_hash); then
  current=''
  printf '%s\n' 'inventree-backup: 读不出数据库内容，照常备份' >&2
fi
read -r last last_name < <(rclone cat "$dest/last-backup.sha256" 2>/dev/null) || true
# 哈希相同但那份备份已不在目标中（如被手工删去）时，仍要备份。
if [[ $force -eq 0 && -n $current && $current == "${last:-}" && -n ${last_name:-} ]] &&
  [[ $(rclone lsf --files-only --include "/${last_name}" "$dest" 2>/dev/null) == "$last_name" ]]; then
  # 图片可能被手工从目标中删去；只比大小，每次约 2 秒。
  rclone copy --size-only "${volume}/media" "$dest/media"
  printf '%s\n' 'inventree-backup: 数据没有变化，跳过'
  exit 0
fi
local_backups() {
  find "${volume}/backup" -name 'InvenTree-db-*.gz' -size +0 -printf '%f\n' | LC_ALL=C sort
}
# 第一次备份时目录还不存在；已有目录却读不出时停下，否则旧文件会被当成新的。
before=''
if [[ -d "${volume}/backup" ]]; then
  before=$(local_backups)
fi
docker compose exec -T inventree-server invoke backup --clean --compress --skip-media
# 只认这次新生成的文件，不取名称最大的：时钟可能回拨，命令也可能没有生成文件却返回成功。
after=$(local_backups)
newest=$(LC_ALL=C comm -13 <(printf '%s\n' "$before") <(printf '%s\n' "$after") | tail -n 1)
if [[ -z $newest ]]; then
  printf '%s\n' "inventree-backup: ${volume}/backup 中没有生成新的数据库备份" >&2
  exit 1
fi
# 先传 .metadata 再传备份本身：看到备份就说明整套都传完了，缺 .metadata 的不会占用保留的名额。
upload_database() {
  rclone copyto "${volume}/backup/${newest}.metadata" "$1/${newest}.metadata"
  rclone copyto "${volume}/backup/${newest}" "$1/${newest}"
}
# 导出数据库之后才复制上传文件，数据库中引用的图片才都在；先传图片再传数据库，中途失败时目标中不会有缺图的数据库备份。
# 只传这次的：以前失败时留在本地的，引用的图片可能已经删去。
rclone copy "${volume}/media" "$dest/media"
upload_database "$dest"
if [[ $keep -eq 1 ]]; then
  upload_database "$dest/keep"
  printf '%s\n' "inventree-backup: 永久保留 keep/${newest}"
fi
# 全部上传成功后才记下，中途失败时下次会再备份。
if [[ -n $current ]]; then
  printf '%s %s\n' "$current" "$newest" | rclone rcat "$dest/last-backup.sha256"
fi
# rclone delete 默认连同子目录，--max-depth 1 才不会删 media/ 与 keep/。
# 先取清单再删：清单取不到时在这里停下，不会因为不知道要留哪些而多删。
backups=$(rclone lsf --files-only --include '/InvenTree-db-*.gz' "$dest" | sort | tail -n "$keep_min")
filters=()
while read -r name; do
  filters+=(--filter "- /${name}*")
done <<<"$backups"
rclone delete --max-depth 1 --min-age "${keep_days}d" "${filters[@]}" --filter '+ /InvenTree-db-*' --filter '- *' "$dest"
rclone lsl --max-depth 1 --include 'InvenTree-db-*.gz' "$dest" | sort -k 4 | tail -n 3
printf '%s\n' 'inventree-backup: complete'
