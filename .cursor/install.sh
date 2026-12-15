#!/bin/bash
set -euo pipefail

# Grill skill for the Agent user. sudo -n -E keeps HOME=/home/ubuntu; curl still runs as root.
# --create-dirs makes missing parents 750 root:root, so chown the skills tree (not just grilling/) or ubuntu cannot traverse.
curl --fail --location --max-redirs 3 --proto "=https" --tlsv1.2 --retry 3 --retry-max-time 120 --connect-timeout 15 --max-time 90 --create-dirs --output "$HOME/.cursor/skills/grilling/SKILL.md" "https://raw.githubusercontent.com/mattpocock/skills/85f83d3fde1d3a90d5c9a657f6998c79a6c37308/skills/productivity/grilling/SKILL.md"
chown -R ubuntu:ubuntu "$HOME/.cursor/skills"
export DEBIAN_FRONTEND=noninteractive
apt-get update
# --force-confold: the luckfox FROM image ships a modified sshd_config; upgrading openssh-server otherwise prompts on stdin. DEBIAN_FRONTEND alone is not enough.
apt-get install -y -o Dpkg::Options::=--force-confold openssh-server
rm -rf /var/lib/apt/lists/*

# Rotate host keys once per Build snapshot; the stamp keeps a later install on the same snapshot from changing fingerprints.
hostkey_stamp=/etc/ssh/.cursor-hostkeys-generated
if [[ ! -e "$hostkey_stamp" ]]; then
  rm -f /etc/ssh/ssh_host_*
  ssh-keygen -A
  : > "$hostkey_stamp"
  chmod 0644 "$hostkey_stamp"
fi

# Same .venv as README「开发」, owned by ubuntu. The platform runs install from the repository root.
runuser -u ubuntu -- bash -c '[[ -x .venv/bin/python ]] || python3 -m venv .venv'
runuser -u ubuntu -- .venv/bin/pip install --disable-pip-version-check --quiet -e ".[dev]"

# One-off InvenTree for integration tests, prepared as in README「开发」 (keep the two in sync).
# Images and the initialised database land in the Build snapshot; .cursor/start-inventree.sh brings it up on every Agent start.
inventree_dir=/home/ubuntu/inventree-dev
inventree_tag=1.7.6
# service docker start exits 1 when the daemon is already up, so start it only when needed, and stop it at the end only if this script started it: rerunning on a VM whose test instance is serving must not take it down.
started_docker=0
if ! docker info >/dev/null 2>&1; then
  service docker start
  started_docker=1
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
install -d -o ubuntu -g ubuntu "$inventree_dir"
cd "$inventree_dir"
# Re-download when a file is missing or the tag changed: an incremental Build reruns install on the previous snapshot, where .env already exists.
if [[ ! -e .env || ! -e docker-compose.yml || ! -e Caddyfile ]] || ! grep -Fqx "INVENTREE_TAG=${inventree_tag}" .env; then
  # Download to .part files first so an interrupted run leaves no half-prepared instance behind.
  for f in docker-compose.yml .env Caddyfile; do
    curl --fail --location --proto "=https" --tlsv1.2 --retry 3 --connect-timeout 15 --max-time 90 --output "$f.part" "https://raw.githubusercontent.com/inventree/InvenTree/${inventree_tag}/contrib/container/$f"
  done
  sed -i "s/^INVENTREE_TAG=.*/INVENTREE_TAG=${inventree_tag}/" .env.part
  if ! grep -Fqx "INVENTREE_TAG=${inventree_tag}" .env.part; then
    printf '%s\n' "install: INVENTREE_TAG line not found in the downloaded .env" >&2
    exit 1
  fi
  printf '%s\n' 'INVENTREE_ADMIN_USER=admin' 'INVENTREE_ADMIN_PASSWORD=dev-admin-pass' 'INVENTREE_ADMIN_EMAIL=admin@example.com' >> .env.part
  for f in docker-compose.yml Caddyfile .env; do
    chown ubuntu:ubuntu "$f.part"
    mv "$f.part" "$f"
  done
fi
docker compose pull --quiet
docker compose run --rm inventree-server invoke update
if [[ "$started_docker" -eq 1 ]]; then
  # Stop cleanly so Postgres is flushed before the snapshot; processes never survive it anyway.
  docker compose down
  service docker stop
fi
