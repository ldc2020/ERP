#!/usr/bin/env bash
# Run as the SSH login user. Credentials stay outside release directories.
set -Eeuo pipefail
umask 077

project="${1:-tencent-erp}"
port="${2:-80}"
public_host="${3:-106.52.18.229}"
# https 启用、http 关闭 HTTPS；不传时沿用上次的设置
https_arg="${4:-}"
# 启用 HTTPS 后 web 容器只在本机这个端口开放，对外由 Caddy 占用 80/443
local_port=8180
[[ "$https_arg" =~ ^(https|http)?$ ]] || { echo 'The fourth argument must be https or http.' >&2; exit 1; }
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

running() {
  "${root[@]}" docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$1"
}
require_free_ports() {
  "${root[@]}" python3 - "$@" <<'PY'
import socket, sys
for port in sys.argv[1:]:
    with socket.socket() as listener:
        try:
            listener.bind(('0.0.0.0', int(port)))
        except OSError as error:
            raise SystemExit(f'Port {port} is unavailable; stop the program using it or choose a different -WebPort: {error}')
PY
}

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
# Read only the known settings; never execute an environment file as shell code.
env_value() { sed -n "s/^$1=//p" "$state_dir/.env" | tail -n 1; }
saved_port="$(env_value ERP_PORT)"
saved_https="$(env_value ERP_HTTPS_HOST)"
current_port="$saved_port"
[[ -z "$saved_https" ]] || current_port=80
[[ "$current_port" == "$port" ]] || {
  echo "Existing deployment uses port $current_port. Pass that port or edit $state_dir/.env explicitly." >&2
  exit 1
}
case "$https_arg" in
  https) https_host="$public_host" ;;
  http) https_host="" ;;
  *) https_host="$saved_https" ;;
esac
if [[ -n "$https_host" ]] && (( port != 80 )); then
  echo 'HTTPS needs public ports 80 and 443; deploy with web port 80.' >&2
  exit 1
fi

# 首次部署或切换 HTTPS 前检查端口：Caddy 需要 80/443，web 改为只在本机端口开放
if [[ -n "$https_host" && -z "$(running edge)" ]]; then
  ports=(443)
  [[ -n "$(running web)" ]] || ports+=(80)
  [[ "$(env_value ERP_PORT)" == "$local_port" ]] || ports+=("$local_port")
  require_free_ports "${ports[@]}"
elif [[ -z "$https_host" && -z "$(running web)" && -z "$(running edge)" ]]; then
  require_free_ports "$port"
fi

# 切换 HTTPS 时改写部署配置中的端口与证书地址。切换途中任何一步失败（含证书没申请到），
# 都恢复切换前的配置并按原方式启动网站，避免网站打不开。
switching=""
restore_previous() {
  [[ -n "$switching" && -f "$state_dir/.env.before-switch" ]] || return 0
  echo 'Switch did not finish; restoring the previous web settings so the site stays reachable.' >&2
  "${root[@]}" docker rm -f $(running edge) >/dev/null 2>&1 || true
  cp -p "$state_dir/.env.before-switch" "$state_dir/.env"
  local files=(-f "$source_dir/compose.yaml" -f "$source_dir/compose.server.yaml") services=(web)
  [[ -z "$saved_https" ]] || { files+=(-f "$source_dir/compose.https.yaml"); services+=(edge); }
  "${root[@]}" docker compose -p "$project" --env-file "$state_dir/.env" "${files[@]}" \
    up -d --wait --wait-timeout 180 "${services[@]}" || true
  rm -f "$state_dir/.env.before-switch"
}
trap 'status=$?; (( status == 0 )) || restore_previous' EXIT
if [[ "$https_host" != "$saved_https" ]]; then
  switching=1
  cp -p "$state_dir/.env" "$state_dir/.env.before-switch"
  # IP 与域名的证书申请方式不同，见 deploy/Caddyfile
  https_kind=domain
  [[ ! "$https_host" =~ ^[0-9.]+$ ]] || https_kind=ip
  python3 - "$state_dir/.env" "$https_host" "$https_kind" "$port" "$local_port" <<'PY'
import os, sys
path, host, kind, port, local_port = sys.argv[1:]
# 值为空的键会从配置中删除（ERP_ACME_PROFILE 是旧版本留下的设置）
wanted = {
    'ERP_HTTPS_HOST': host, 'ERP_HTTPS_KIND': kind if host else '', 'ERP_ACME_PROFILE': '',
    'ERP_BIND_ADDRESS': '127.0.0.1' if host else '0.0.0.0', 'ERP_PORT': local_port if host else port,
}
with open(path, encoding='utf-8') as source:
    lines = [line for line in source.read().splitlines() if line.split('=', 1)[0] not in wanted]
lines += [f'{key}={value}' for key, value in wanted.items() if value]
temporary = path + '.tmp'
with open(temporary, 'w', encoding='utf-8') as output:
    os.chmod(temporary, 0o600)
    output.write('\n'.join(lines) + '\n')
os.replace(temporary, path)
PY
fi

compose_files=(-f "$source_dir/compose.yaml" -f "$source_dir/compose.server.yaml")
[[ -z "$https_host" ]] || compose_files+=(-f "$source_dir/compose.https.yaml")
dc=("${root[@]}" docker compose -p "$project" --env-file "$state_dir/.env" "${compose_files[@]}")
"${dc[@]}" config --quiet
"${dc[@]}" build
if [[ -n "$https_host" ]]; then
  # 在占用端口之前先确认 Caddy 镜像可用、配置有效
  "${dc[@]}" pull edge
  "${dc[@]}" run --rm --no-deps -T edge caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
fi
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
if [[ -z "$https_host" && -n "$(running edge)" ]]; then
  # 关闭 HTTPS：先移除占用 80/443 端口的入口，web 再改回对外端口
  "${root[@]}" docker rm -f $(running edge) >/dev/null
fi
"${dc[@]}" up -d --wait --wait-timeout 180 db redis backend web

# Verify the actual proxied frontend and API; authenticate on the first deployment.
python3 "$source_dir/scripts/verify-deployment.py" "http://127.0.0.1:$(env_value ERP_PORT)" "$state_dir"
touch "$state_dir/initialized"
printf '%s\n' "$source_dir" >"$state_dir/current-release"

if [[ -n "$https_host" ]]; then
  "${dc[@]}" up -d --wait --wait-timeout 120 edge
  # 经本机 443 端口访问，并按公网地址校验证书；首次申请证书通常需要几十秒
  if ! python3 - "$https_host" <<'PY'
import socket, ssl, sys, time
host = sys.argv[1]
context = ssl.create_default_context()
deadline, last = time.time() + 240, 'no response'
while time.time() < deadline:
    try:
        with socket.create_connection(('127.0.0.1', 443), timeout=10) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                tls.sendall(f'GET /api/system/auth/config HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n'.encode())
                data = b''
                while chunk := tls.recv(65536):
                    data += chunk
        if data.startswith(b'HTTP/1.1 200'):
            print('HTTPS certificate and proxied API checks passed.')
            raise SystemExit(0)
        last = data.split(b'\r\n', 1)[0].decode(errors='replace')
    except (OSError, ssl.SSLError) as error:
        last = str(error)
    time.sleep(5)
raise SystemExit(f'HTTPS check failed: {last}')
PY
  then
    "${dc[@]}" logs --tail 80 edge >&2 || true
    echo 'Certificate check failed. Make sure the cloud security group allows inbound TCP 80 and 443' >&2
    echo 'and that the domain (if any) resolves to this server.' >&2
    exit 1
  fi
  # 证书可能经 80 端口验证通过，但外网仍连不上 443（安全组没放行）；此时 http:// 照常可用
  if "${dc[@]}" logs edge 2>&1 | grep -q 'Timeout during connect'; then
    echo 'Warning: Let'"'"'s Encrypt could not connect to port 443 from the internet.' >&2
    echo 'Allow inbound TCP 443 in the cloud security group; until then only http:// is reachable.' >&2
  fi
fi
switching=""
rm -f "$state_dir/.env.before-switch"
"${dc[@]}" ps
if [[ -n "$https_host" ]]; then
  printf '\nServer checks passed. Public URLs (cloud firewall must allow TCP 80 and 443):\n'
  printf 'https://%s\nhttp://%s\n' "$https_host" "$https_host"
else
  printf '\nServer checks passed. Public URL (cloud firewall still needs to allow TCP %s):\n' "$port"
  printf 'http://%s:%s\n' "$public_host" "$port"
fi
printf 'Account: admin (existing passwords are preserved on updates).\n'
printf 'Read the initial password on this server with: cat %q\n' "$state_dir/admin-password"
printf 'Release: %s\nConfiguration: %s\nDatabase backup: %s\n' "$source_dir" "$state_dir" "$backup"
