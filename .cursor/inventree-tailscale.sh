#!/bin/bash
set -euo pipefail

# 让 tailnet 内的设备经 MagicDNS 全名、Tailscale IP 与短名打开一次性 InvenTree
# （docs/superpowers/specs/2026-12-21-lcsc-order-fields-design.md §2.9、§3.6）。
# 用法：
#   bash .cursor/inventree-tailscale.sh --static   # start-inventree.sh 在 compose up 之前调用：只放行 MagicDNS 全名，不需要 Tailscale
#   bash .cursor/inventree-tailscale.sh            # start.sh 在 tailscale up 之后调用：再加上本机的 IP 与短名，并重建 server
# 两种用法都写 docker-compose.override.yml，compose 会自动加载；CI 与 README「开发」不运行本脚本，仍只用 localhost。
inventree_dir=/home/ubuntu/inventree-dev
override="$inventree_dir/docker-compose.override.yml"

# Caddy 只响应 INVENTREE_SITE_URL 中的主机名，代理改为 "http://"（80 端口的任意主机名），与 docs/deploy.md §1 相同。
# 主机名与 SITE_URL 不同时 InvenTree 的网页返回 INVE-E7，除非可信来源多于一项且其中有它；通配只匹配子域名。
# 1.8.0 起新实例还要在允许的主机名中列出它，否则返回 400；这里覆盖 .env 中的，前三个与 scripts/inventree-dev.sh 相同，.ts.net 匹配全部子域名
# （docs/superpowers/specs/2026-12-29-inventree-1.8.0-upgrade-design.md §3.3）。
write_override() {
  printf '%s\n' \
    'services:' \
    '  inventree-proxy:' \
    '    environment:' \
    '      INVENTREE_SITE_URL: "http://"' \
    '  inventree-server:' \
    '    environment:' \
    "      INVENTREE_TRUSTED_ORIGINS: \"$1\"" \
    "      INVENTREE_ALLOWED_HOSTS: \"$2\"" \
    > "$override.part"
  chown ubuntu:ubuntu "$override.part"
  mv "$override.part" "$override"
}

origins='http://localhost,http://*.ts.net'
hosts='localhost,127.0.0.1,inventree-server,.ts.net'
if [[ "${1-}" == "--static" ]]; then
  write_override "$origins" "$hosts"
  printf '%s\n' "inventree-tailscale: override written (${origins})"
  exit 0
fi

ts_ipv4="$(tailscale ip -4)"
# 短名取 MagicDNS 名的第一段，与浏览器发出的主机名一致；HostName 是 tailscale up 时给的原文，可能含大写。
ts_dns="$(tailscale status --json | jq -r '.Self.DNSName // empty')"
ts_short="${ts_dns%%.*}"
if [[ -z "$ts_ipv4" || -z "$ts_short" ]]; then
  printf '%s\n' 'inventree-tailscale: Tailscale IP or MagicDNS name is empty' >&2
  exit 1
fi
origins="${origins},http://${ts_ipv4},http://${ts_short}"
hosts="${hosts},${ts_ipv4},${ts_short}"
write_override "$origins" "$hosts"
cd "$inventree_dir"
docker compose up -d --wait --wait-timeout 300 inventree-server
printf '%s\n' "inventree-tailscale: complete (${origins})"
