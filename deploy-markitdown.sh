#!/usr/bin/env bash
# MarkItDown Web — non-destructive Debian/Ubuntu deployment helper.
#
# This script never resets a git worktree, deletes an existing project directory,
# changes ownership recursively, or pipes remote install scripts through root.
# Docker may be invoked through sudo only when the current user lacks access to
# the daemon; all project files are managed as the invoking user.

set -euo pipefail

GIT_REPO_URL="https://github.com/jade-yang/All-in-one-Markdown-Conversion-Tool.git"
PORT_OVERRIDE="${PORT:-}"
PROJECT_DIR="${PROJECT_DIR:-$HOME/markdown0.1.6}"
PORT="${PORT_OVERRIDE:-9090}"
MAX_FILE_SIZE_MB="${MAX_FILE_SIZE_MB:-50}"
MAX_URL_RESPONSE_MB="${MAX_URL_RESPONSE_MB:-50}"
RESULT_TTL_HOURS="${RESULT_TTL_HOURS:-24}"
CONVERSION_WORKER_TIMEOUT_SECONDS="${CONVERSION_WORKER_TIMEOUT_SECONDS:-330}"
WORKER_MAX_CONCURRENCY="${WORKER_MAX_CONCURRENCY:-2}"
BACKEND_CPUS="${BACKEND_CPUS:-2.0}"
WORKER_CPUS="${WORKER_CPUS:-2.0}"
REGISTRATION_ENABLED="${REGISTRATION_ENABLED:-true}"
AUTH_SESSION_TTL_DAYS="${AUTH_SESSION_TTL_DAYS:-30}"
APP_ENV="${APP_ENV:-production}"
# Production WebSocket allowlist: public origin only. Set APP_ENV=development
# locally (or override WS_ALLOWED_ORIGINS explicitly) to allow dev origins.
WS_ALLOWED_ORIGINS="${WS_ALLOWED_ORIGINS:-https://markdown.906100.xyz}"
CONVERSION_WORKER_SECRET="${CONVERSION_WORKER_SECRET:-$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')}"
LLM_ENABLED="${LLM_ENABLED:-false}"
MARKITDOWN_ALLOW_CLOUD_AI="${MARKITDOWN_ALLOW_CLOUD_AI:-false}"
MARKITDOWN_ENABLE_AUDIO_TRANSCRIPTION="${MARKITDOWN_ENABLE_AUDIO_TRANSCRIPTION:-false}"
EXIFTOOL_PATH="${EXIFTOOL_PATH:-/usr/bin/exiftool}"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; }
ok()    { echo -e "${BLUE}[DONE]${NC}  $*"; }

if [[ -f /etc/debian_version ]] || grep -qiE 'debian|ubuntu' /etc/os-release 2>/dev/null; then
  info "检测到 Debian/Ubuntu 系操作系统"
else
  error "此脚本仅支持 Debian/Ubuntu 系操作系统"
  exit 1
fi

for command_name in git curl docker; do
  if ! command -v "$command_name" &>/dev/null; then
    error "缺少依赖: $command_name。请先手动安装 Docker、Git 和 curl。"
    exit 1
  fi
done

DOCKER_CMD=(docker)
if ! "${DOCKER_CMD[@]}" info &>/dev/null; then
  if command -v sudo &>/dev/null; then
    DOCKER_CMD=(sudo docker)
    warn "当前用户无法直接访问 Docker，将仅对 Docker 命令使用 sudo"
  else
    error "无法访问 Docker 守护进程，请检查用户权限或 Docker 服务状态"
    exit 1
  fi
fi
if ! "${DOCKER_CMD[@]}" info &>/dev/null; then
  error "Docker 守护进程未就绪，请手动检查 Docker 服务"
  exit 1
fi
if ! "${DOCKER_CMD[@]}" compose version &>/dev/null; then
  error "需要 Docker Compose v2 插件，请手动安装后重试"
  exit 1
fi
COMPOSE_CMD=("${DOCKER_CMD[@]}" compose)
ok "Docker 与 Compose 可用"

info "项目目录: $PROJECT_DIR"
if [[ -e "$PROJECT_DIR" && ! -d "$PROJECT_DIR" ]]; then
  error "$PROJECT_DIR 已存在且不是目录；为避免数据丢失，脚本不会删除或覆盖它"
  exit 1
fi

if [[ -d "$PROJECT_DIR/.git" ]]; then
  if [[ -n "$(git -C "$PROJECT_DIR" status --porcelain)" ]]; then
    error "$PROJECT_DIR 存在未提交修改；为避免覆盖本地工作，脚本不会执行 reset 或 pull"
    exit 1
  fi
  info "更新现有 Git 仓库（仅 fast-forward）"
  git -C "$PROJECT_DIR" pull --ff-only
elif [[ -d "$PROJECT_DIR" && -n "$(ls -A "$PROJECT_DIR")" ]]; then
  error "$PROJECT_DIR 是非空目录但不是 Git 仓库；脚本不会删除它，请手动处理"
  exit 1
else
  mkdir -p "$PROJECT_DIR"
  info "克隆项目"
  git clone "$GIT_REPO_URL" "$PROJECT_DIR"
fi

cd "$PROJECT_DIR"

# .env contains CONVERSION_WORKER_SECRET; create and edit it with owner-only
# permissions and restore the caller's umask afterwards.
ENV_UMASK="$(umask)"
umask 077
if [[ -f .env ]]; then
  chmod 600 .env
fi

if [[ ! -f .env ]]; then
  info "生成 .env"
  cat > .env <<EOF
PORT=${PORT}
MAX_FILE_SIZE_MB=${MAX_FILE_SIZE_MB}
MAX_URL_RESPONSE_MB=${MAX_URL_RESPONSE_MB}
RESULT_TTL_HOURS=${RESULT_TTL_HOURS}
CONVERSION_WORKER_TIMEOUT_SECONDS=${CONVERSION_WORKER_TIMEOUT_SECONDS}
WORKER_MAX_CONCURRENCY=${WORKER_MAX_CONCURRENCY}
BACKEND_CPUS=${BACKEND_CPUS}
WORKER_CPUS=${WORKER_CPUS}
REGISTRATION_ENABLED=${REGISTRATION_ENABLED}
AUTH_SESSION_TTL_DAYS=${AUTH_SESSION_TTL_DAYS}
APP_ENV=${APP_ENV}
WS_ALLOWED_ORIGINS=${WS_ALLOWED_ORIGINS}
CONVERSION_WORKER_SECRET=${CONVERSION_WORKER_SECRET}
LLM_ENABLED=${LLM_ENABLED}
MARKITDOWN_ALLOW_CLOUD_AI=${MARKITDOWN_ALLOW_CLOUD_AI}
MARKITDOWN_ENABLE_AUDIO_TRANSCRIPTION=${MARKITDOWN_ENABLE_AUDIO_TRANSCRIPTION}
EXIFTOOL_PATH=${EXIFTOOL_PATH}
EOF
else
  info "保留现有 .env"
fi

if grep -qE '^WS_ALLOWED_ORIGINS=.*(localhost|127\.0\.0\.1)' .env; then
  warn "检测到 .env 中 WS_ALLOWED_ORIGINS 包含本地开发地址；生产环境请仅保留公网域名"
fi

if ! grep -qE '^CONVERSION_WORKER_SECRET=.+$' .env; then
  info "补齐 worker 共享密钥"
  if grep -q '^CONVERSION_WORKER_SECRET=' .env; then
    sed -i "s/^CONVERSION_WORKER_SECRET=.*/CONVERSION_WORKER_SECRET=${CONVERSION_WORKER_SECRET}/" .env
  else
    printf '\nCONVERSION_WORKER_SECRET=%s\n' "${CONVERSION_WORKER_SECRET}" >> .env
  fi
fi

if [[ -n "$PORT_OVERRIDE" ]]; then
  sed -i "s/^PORT=.*/PORT=${PORT_OVERRIDE}/" .env
fi

umask "$ENV_UMASK"
chmod 600 .env
ENV_PERM="$(stat -c '%a' .env)"
if [[ "$ENV_PERM" != "600" ]]; then
  error ".env 权限为 ${ENV_PERM}，存在泄露 worker 密钥风险；应为 600"
  exit 1
fi
info ".env 权限已校验为 ${ENV_PERM}"

info "构建并启动容器"
"${COMPOSE_CMD[@]}" build --no-cache
"${COMPOSE_CMD[@]}" up -d --force-recreate
"${COMPOSE_CMD[@]}" ps

HEALTH_URL="http://127.0.0.1:${PORT}/api/v1/health"
HEALTH_OK=0
for ((i=0; i<60; i++)); do
  if curl -fsS "$HEALTH_URL" 2>/dev/null; then
    echo ""
    HEALTH_OK=1
    break
  fi
  sleep 3
done

HOST_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
HOST_IP="${HOST_IP:-<服务器IP>}"
echo ""
echo "=============================================================="
echo "  MarkItDown Web 部署完成"
echo "  本地访问:   http://localhost:${PORT}"
echo "  远程访问:   http://${HOST_IP}:${PORT}"
echo "  项目目录:   ${PROJECT_DIR}"
if [[ $HEALTH_OK -eq 1 ]]; then
  echo "  健康检查:   ${GREEN}通过 (服务运行正常)${NC}"
else
  echo "  健康检查:   ${YELLOW}未通过，请查看日志: ${COMPOSE_CMD[*]} logs -f backend${NC}"
fi
echo "  常用命令:   ${COMPOSE_CMD[*]} ps | logs -f backend conversion-worker | restart"
echo "=============================================================="
