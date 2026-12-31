#!/bin/bash
set -euo pipefail

# Prepares the one-off InvenTree used for development and integration tests; shared by README「开发」, .cursor/install.sh and the CI test job.
# Usage: bash scripts/inventree-dev.sh <instance directory>
# Needs a running Docker daemon. Starting or stopping the daemon, `docker compose up` and file ownership are left to the caller, as each caller differs
# (docs/superpowers/specs/2026-12-16-bom-ledger-github-actions-ci-design.md §3.4).
# Safe to rerun: on an initialised instance `invoke update` only runs empty migrations, and a running instance keeps serving.
if [[ $# -ne 1 ]]; then
  printf '%s\n' 'usage: bash scripts/inventree-dev.sh <instance directory>' >&2
  exit 2
fi
inventree_dir=$1
inventree_tag=1.8.0

mkdir -p "$inventree_dir"
cd "$inventree_dir"
# Re-download when a file is missing or the tag changed: an incremental Build reruns install on the previous snapshot, where .env already exists.
if [[ ! -e .env || ! -e docker-compose.yml || ! -e Caddyfile ]] || ! grep -Fqx "INVENTREE_TAG=${inventree_tag}" .env; then
  # Download to .part files first so an interrupted run leaves no half-prepared instance behind.
  for f in docker-compose.yml .env Caddyfile; do
    curl --fail --location --proto "=https" --tlsv1.2 --retry 3 --connect-timeout 15 --max-time 90 --output "$f.part" "https://raw.githubusercontent.com/inventree/InvenTree/${inventree_tag}/contrib/container/$f"
  done
  sed -i "s/^INVENTREE_TAG=.*/INVENTREE_TAG=${inventree_tag}/" .env.part
  if ! grep -Fqx "INVENTREE_TAG=${inventree_tag}" .env.part; then
    printf '%s\n' "inventree-dev: INVENTREE_TAG line not found in the downloaded .env" >&2
    exit 1
  fi
  # Since 1.8.0 a new instance only accepts the host of INVENTREE_SITE_URL. Also allow the proxy's own health check (127.0.0.1) and
  # the runtime image, which reaches the server directly (inventree-server). .cursor/inventree-tailscale.sh overrides this list on Cloud Agents.
  printf '%s\n' 'INVENTREE_ALLOWED_HOSTS=localhost,127.0.0.1,inventree-server' >> .env.part
  # Development-only admin, created on start; production uses `invoke superuser` (docs/deploy.md §1).
  printf '%s\n' 'INVENTREE_ADMIN_USER=admin' 'INVENTREE_ADMIN_PASSWORD=dev-admin-pass' 'INVENTREE_ADMIN_EMAIL=admin@example.com' >> .env.part
  for f in docker-compose.yml Caddyfile .env; do
    mv "$f.part" "$f"
  done
fi
# InvenTree stamps stocktake and other dates in its own time zone, UTC by default: before 08:00 in China that is still the previous day.
# Also added to an instance prepared by an older version of this script; `docker compose up` then recreates the containers.
if ! grep -q '^INVENTREE_TIMEZONE=' .env; then
  printf '%s\n' 'INVENTREE_TIMEZONE=Asia/Shanghai' >> .env
fi

# Annotations show up on the run summary page of GitHub Actions; elsewhere the message only goes to stderr.
report() {
  local level=$1 message=$2
  if [[ -n ${GITHUB_ACTIONS:-} ]]; then
    printf '%s\n' "::${level} title=拉取 InvenTree 镜像::${message}"
  else
    printf '%s\n' "inventree-dev: ${level}: ${message}" >&2
  fi
}

# Docker Hub limits anonymous pulls per egress IP, and Cloud Agents may share one. Keep pulling so that the floating tags (postgres:17, caddy:alpine, ...) stay current,
# and fall back to the local images only when every attempt failed (docs/superpowers/specs/2026-12-25-ci-and-in-transit-design.md §3.4).
pull_images() {
  local delays=(30 60 120 240) attempt=1 images image missing=''
  until docker compose pull --quiet; do
    if [[ $attempt -gt ${#delays[@]} ]]; then
      if ! images=$(docker compose config --images | sort -u) || [[ -z $images ]]; then
        report error "${attempt} 次都失败，也读不出需要哪些镜像；原因见日志中 docker compose 的报错"
        return 1
      fi
      for image in $images; do
        docker image inspect "$image" >/dev/null 2>&1 || missing+=" $image"
      done
      if [[ -n $missing ]]; then
        report error "${attempt} 次都失败，本机没有这些镜像：${missing# }；原因见日志中 docker compose pull 的报错"
        return 1
      fi
      report warning "${attempt} 次都失败，改用本机已有的镜像，浮动标签这次没有更新；原因见日志中 docker compose pull 的报错"
      return 0
    fi
    printf '%s\n' "inventree-dev: docker compose pull failed (attempt ${attempt}), retrying in ${delays[attempt-1]}s" >&2
    sleep "${delays[attempt-1]}"
    attempt=$((attempt + 1))
  done
  if [[ $attempt -gt 1 ]]; then
    report warning "第 ${attempt} 次才成功；前几次的原因见日志中 docker compose pull 的报错"
  fi
}

pull_images
docker compose run --rm inventree-server invoke update
