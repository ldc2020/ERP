#!/usr/bin/env bash
# Run as the SSH login user. Credentials stay outside release directories.
set -Eeuo pipefail
umask 077

project="${1:-tencent-erp}"
port="${2:-80}"
public_host="${3:-106.52.18.229}"
[[ "$project" =~ ^[a-z][a-z0-9-]{0,39}$ ]] || { echo 'Invalid project name.' >&2; exit 1; }
[[ "$port" =~ ^[0-9]{1,5}$ ]] && ((10#$port >= 1 && 10#$port <= 65535)) || exit 1
port=$((10#$port))
[[ "$public_host" =~ ^[a-zA-Z0-9.-]+$ ]] || exit 1
source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
state_dir="$HOME/.config/erp/$project"
mkdir -p "$state_dir"
chmod 700 "$state_dir"
exec 9>"$state_dir/deploy.lock"
flock -n 9 || { echo 'Another deployment is running.' >&2; exit 1; }
trap 'echo "Deployment stopped at line $LINENO. Existing data volumes were not deleted." >&2' ERR

if (( EUID == 0 )); then
  root=()
else
  sudo -n true
  root=(sudo)
fi
. /etc/os-release
[[ "$ID" == ubuntu ]] || { echo 'This installer supports Ubuntu.' >&2; exit 1; }

if ! command -v docker >/dev/null; then
  # Refuse to remove or replace an existing container runtime automatically.
  for package in docker.io docker-compose docker-compose-v2 podman-docker containerd runc; do
    if dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -q 'install ok installed'; then
      echo "Existing package $package requires manual Docker setup." >&2
      exit 1
    fi
  done
  "${root[@]}" apt-get update
  "${root[@]}" apt-get install -y ca-certificates curl
  "${root[@]}" install -m 0755 -d /etc/apt/keyrings
  "${root[@]}" curl --fail --show-error --location --retry 3 --connect-timeout 15 --max-time 120 \
    https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  "${root[@]}" chmod a+r /etc/apt/keyrings/docker.asc
  "${root[@]}" tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
  "${root[@]}" apt-get update
  "${root[@]}" apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
if ! command -v python3 >/dev/null; then
  "${root[@]}" apt-get update
  "${root[@]}" apt-get install -y python3
fi
"${root[@]}" systemctl enable --now docker
"${root[@]}" docker compose version
"${root[@]}" docker info >/dev/null

if [[ -z "$("${root[@]}" docker ps -q --filter "label=com.docker.compose.project=$project" --filter 'label=com.docker.compose.service=web')" ]]; then
  "${root[@]}" python3 - "$port" <<'PY'
import socket, sys
with socket.socket() as listener:
    try:
        listener.bind(('0.0.0.0', int(sys.argv[1])))
    except OSError as error:
        raise SystemExit(f'Web port is unavailable; choose a different -WebPort: {error}')
PY
fi

if [[ ! -f "$state_dir/.env" ]]; then
  if "${root[@]}" docker volume inspect "${project}_postgres-data" >/dev/null 2>&1; then
    echo 'Database volume exists but its configuration is missing. Restore the original .env first.' >&2
    exit 1
  fi
  python3 - "$state_dir/.env" "$port" <<'PY'
import os, secrets, sys
path, port = sys.argv[1:]
with open(path, 'x', encoding='utf-8') as output:
    os.chmod(path, 0o600)
    output.write(f'ERP_BIND_ADDRESS=0.0.0.0\nERP_PORT={port}\n')
    output.write(f'ERP_DB_PASSWORD={secrets.token_hex(32)}\n')
    output.write(f'ERP_SECRET_KEY={secrets.token_hex(32)}\nCAPTCHA_ENABLE=false\n')
PY
fi
# Read only the known port setting; never execute an environment file as shell code.
saved_port="$(sed -n 's/^ERP_PORT=//p' "$state_dir/.env")"
[[ "$saved_port" == "$port" ]] || {
  echo "Existing deployment uses port $saved_port. Pass that port or edit $state_dir/.env explicitly." >&2
  exit 1
}

dc=("${root[@]}" docker compose -p "$project" --env-file "$state_dir/.env"
  -f "$source_dir/compose.yaml" -f "$source_dir/compose.server.yaml")
"${dc[@]}" config --quiet
"${dc[@]}" build
"${dc[@]}" up -d --wait --wait-timeout 180 db redis

# Always take a database backup before initialization, including retry runs.
mkdir -p "$state_dir/backups"
backup="$state_dir/backups/$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
"${dc[@]}" exec -T db pg_dump -U erp -d erp -Fc >"$backup.partial"
test -s "$backup.partial"
mv -- "$backup.partial" "$backup"

if [[ ! -f "$state_dir/initialized" ]]; then
  if [[ ! -f "$state_dir/admin-password" ]]; then
    python3 - "$state_dir/admin-password" <<'PY'
import os, secrets, sys
with open(sys.argv[1], 'x', encoding='utf-8') as output:
    os.chmod(sys.argv[1], 0o600)
    output.write(secrets.token_urlsafe(24) + '\n')
PY
  fi
  # Send the password over stdin, never in command-line arguments or shell history.
  "${dc[@]}" run --rm -T backend sh -c \
    'IFS= read -r ADMIN_PASSWORD; export ADMIN_PASSWORD ADMIN_USERNAME=admin; exec python main.py init' \
    <"$state_dir/admin-password"
else
  "${dc[@]}" run --rm -T backend python main.py init
fi
"${dc[@]}" up -d --wait --wait-timeout 180

# Verify the actual proxied frontend and API; authenticate on the first deployment.
python3 "$source_dir/scripts/verify-deployment.py" "http://127.0.0.1:$port" "$state_dir"
touch "$state_dir/initialized"
printf '%s\n' "$source_dir" >"$state_dir/current-release"
"${dc[@]}" ps
printf '\nServer checks passed. Public URL (cloud firewall still needs to allow TCP %s):\n' "$port"
printf 'http://%s:%s\n' "$public_host" "$port"
printf 'Account: admin (existing passwords are preserved on updates).\n'
printf 'Read the initial password on this server with: cat %q\n' "$state_dir/admin-password"
printf 'Release: %s\nConfiguration: %s\nDatabase backup: %s\n' "$source_dir" "$state_dir" "$backup"
