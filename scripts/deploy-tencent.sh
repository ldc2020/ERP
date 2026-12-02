#!/usr/bin/env bash
# 在 macOS / Linux 上把当前提交（HEAD）打包上传到服务器，并在服务器上执行 scripts/deploy-server.sh。
# 服务器端会先备份数据库，再构建镜像、执行 python main.py init、重启并自检。
#
# 用法：scripts/deploy-tencent.sh [SSH目标] [网页端口] [项目名] [公网地址] [https|http]
# 例如：scripts/deploy-tencent.sh erp-server
#       （erp-server 为 ~/.ssh/config 中配置了密钥登录的主机别名）
#       scripts/deploy-tencent.sh erp-server 80 tencent-erp www.wtfisgoingon.icu https   # 用域名启用 HTTPS，之后的部署沿用
#       （公网地址也可以是服务器 IP；换地址时再传一次 https）
#       最后一个参数传 http 关闭 HTTPS；不传时沿用服务器上次的设置
set -Eeuo pipefail

ssh_target="${1:-ubuntu@106.52.18.229}"
port="${2:-80}"
project="${3:-tencent-erp}"
public_host="${4:-106.52.18.229}"
protocol="${5:-}"

[[ "$ssh_target" =~ ^([a-z_][a-z0-9_-]*@)?[a-zA-Z0-9.-]+$ ]] || { echo "无效的 SSH 目标：$ssh_target" >&2; exit 1; }
[[ "$port" =~ ^[0-9]{1,5}$ ]] && ((10#$port >= 1 && 10#$port <= 65535)) || { echo "无效的端口：$port" >&2; exit 1; }
port=$((10#$port))
[[ "$project" =~ ^[a-z][a-z0-9-]{0,39}$ ]] || { echo "无效的项目名：$project" >&2; exit 1; }
[[ "$public_host" =~ ^[a-zA-Z0-9.-]+$ ]] || { echo "无效的公网地址：$public_host" >&2; exit 1; }
[[ "$protocol" =~ ^(https|http)?$ ]] || { echo "最后一个参数只能是 https 或 http：$protocol" >&2; exit 1; }

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

paths=(backend web scripts deploy compose.yaml compose.server.yaml compose.https.yaml .env.example README.md LICENSE)
for required in compose.yaml compose.server.yaml compose.https.yaml deploy/Caddyfile scripts/deploy-server.sh scripts/verify-deployment.py backend/Dockerfile web/Dockerfile; do
  git cat-file -e "HEAD:$required" 2>/dev/null || { echo "当前提交缺少部署文件：$required" >&2; exit 1; }
done

commit="$(git rev-parse --short HEAD)"
if [[ -n "$(git status --porcelain -- "${paths[@]}")" ]]; then
  echo "注意：只部署已提交的 $commit，工作区中未提交的改动不会上传。" >&2
fi

release="erp-$(date -u +%Y%m%dT%H%M%SZ)-$commit"
mkdir -p .deploy/uploads
archive=".deploy/uploads/$release.tar.gz"
git archive --format=tar.gz -o "$archive" HEAD "${paths[@]}"
echo "源码包：$archive（提交 $commit）"

ssh_opts=(-o ConnectTimeout=15 -o ServerAliveInterval=30 -o ServerAliveCountMax=20)
scp "${ssh_opts[@]}" "$archive" "$ssh_target:$release.tar.gz"

# 远程命令中拼接的参数均已在上面校验或由本机生成。
remote="umask 077 && mkdir -p 'erp-releases/$release' && tar -xzf '$release.tar.gz' -C 'erp-releases/$release' && rm -- '$release.tar.gz' && bash 'erp-releases/$release/scripts/deploy-server.sh' '$project' '$port' '$public_host' '$protocol'"
ssh "${ssh_opts[@]}" "$ssh_target" "$remote"

# 分别检查 http 与 https，只把 200 当作正常（跳转等其他状态都算访问不到）
status_of() { curl -sS -m 15 -o /dev/null -w '%{http_code} %{redirect_url}' "$1/api/system/auth/config" 2>/dev/null || true; }
read -r code location <<<"$(status_of "http://$public_host:$port")"
if [[ "$code" == 200 ]]; then
  echo "公网访问正常：http://$public_host:$port"
elif [[ "$location" == *webblock* ]]; then
  echo "http://$public_host 被腾讯云按未备案域名拦截（跳转到拦截页），只影响 http://；完成 ICP 备案后解除。" >&2
else
  echo "服务器自检已通过，但本机访问不到 http://$public_host:$port（状态 ${code:-无响应}）。请在安全组中放行 TCP $port 后重试。" >&2
fi
if [[ "$protocol" != http ]]; then
  read -r code location <<<"$(status_of "https://$public_host")"
  if [[ "$code" == 200 ]]; then
    echo "HTTPS 访问正常：https://$public_host"
  elif [[ "$protocol" == https ]]; then
    echo "本机访问不到 https://$public_host（状态 ${code:-无响应}）。请在安全组中放行入站 TCP 443；" >&2
    echo "本机开着代理时结果可能不准，可以用手机流量打开该网址确认。" >&2
  fi
fi
