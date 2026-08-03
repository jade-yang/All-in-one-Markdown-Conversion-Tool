#!/usr/bin/env bash
# ============================================================
#  MarkItDown Web — Debian 一键部署脚本
#
#  功能:
#    1. 检查依赖 (git, curl, docker, docker compose)，缺失时自动安装
#    2. 拉取项目 https://github.com/jade-yang/All-in-one-Markdown-Conversion-Tool.git
#       （首次 clone，已存在则 git pull 更新）
#    3. 进入项目目录
#    4. 生成 .env 配置文件
#    5. docker compose 构建并启动
#    6. 健康检查并输出访问地址
#
#  用法（在 Debian 上执行）:
#    bash deploy-markitdown.sh
#
#  可选环境变量:
#    PROJECT_DIR   项目部署目录      (默认: /root/markdown0.1.6)
#    PORT          对外访问端口      (默认: 9090)
#    MAX_FILE_SIZE_MB  最大上传 MB   (默认: 50)
#    RESULT_TTL_HOURS  结果保留小时  (默认: 24)
#    LLM_ENABLED       是否启用 LLM  (默认: false)
#
#  需要 root 权限（或可用的 sudo）来安装依赖
# ============================================================

set -euo pipefail

GIT_REPO_URL="https://github.com/jade-yang/All-in-one-Markdown-Conversion-Tool.git"
PROJECT_DIR="${PROJECT_DIR:-/root/markdown0.1.6}"
PORT="${PORT:-9090}"
MAX_FILE_SIZE_MB="${MAX_FILE_SIZE_MB:-50}"
RESULT_TTL_HOURS="${RESULT_TTL_HOURS:-24}"
LLM_ENABLED="${LLM_ENABLED:-false}"
EXIFTOOL_PATH="/usr/bin/exiftool"

# ---------- 颜色输出 ----------
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*"; }
ok()    { echo -e "${BLUE}[DONE]${NC}  $*"; }

# ---------- 清理函数 ----------
cleanup() {
  local code=$?
  if [[ $code -ne 0 ]]; then
    error "脚本执行失败，退出码: $code"
  fi
  exit "$code"
}
trap cleanup EXIT

# ---------- 检测 root / sudo ----------
if [[ $EUID -eq 0 ]]; then
  SUDO=""
else
  if command -v sudo &>/dev/null; then
    SUDO="sudo"
    warn "非 root 用户，安装依赖时将使用 sudo (可能需要输入密码)"
  else
    error "请以 root 运行，或安装 sudo:  apt-get install -y sudo"
    exit 1
  fi
fi

# ---------- 检查操作系统 (Debian 系) ----------
if [[ -f /etc/debian_version ]] || grep -qiE 'debian|ubuntu' /etc/os-release 2>/dev/null; then
  info "检测到 Debian/Ubuntu 系操作系统"
else
  error "此脚本仅支持 Debian/Ubuntu 系操作系统"
  exit 1
fi

# ---------- 阶段 1: 检查 / 安装 git 与 curl ----------
info "阶段 1/5: 检查基础依赖 (git, curl)"
NEED_INSTALL=()
command -v git  &>/dev/null || NEED_INSTALL+=("git")
command -v curl &>/dev/null || NEED_INSTALL+=("curl")
if [[ ${#NEED_INSTALL[@]} -gt 0 ]]; then
  $SUDO apt-get update -y
  $SUDO apt-get install -y "${NEED_INSTALL[@]}"
  ok "已安装: ${NEED_INSTALL[*]}"
else
  ok "git / curl 已存在"
fi

# ---------- 阶段 2: 检查 / 安装 docker ----------
info "阶段 2/5: 检查 Docker"
if ! command -v docker &>/dev/null; then
  warn "未检测到 Docker，正在通过官方脚本安装 (docker-ce + compose 插件)..."
  export DEBIAN_FRONTEND=noninteractive
  $SUDO env DEBIAN_FRONTEND=$DEBIAN_FRONTEND curl -fsSL https://get.docker.com | $SUDO sh
  ok "Docker 安装完成"
fi

# ---------- 阶段 3: 检查 docker compose ----------
info "阶段 3/5: 检查 Docker Compose"
COMPOSE_CMD=""
if docker compose version &>/dev/null; then
  COMPOSE_CMD="$SUDO docker compose"
  ok "Docker Compose v2 (插件) 可用"
elif command -v docker-compose &>/dev/null; then
  COMPOSE_CMD="$SUDO docker-compose"
  warn "使用旧版 docker-compose v1 (建议安装 docker compose v2)"
else
  warn "未找到 docker compose，尝试安装插件..."
  $SUDO apt-get update -y
  $SUDO apt-get install -y docker-compose-v2 || $SUDO apt-get install -y docker-compose
  if docker compose version &>/dev/null; then
    COMPOSE_CMD="$SUDO docker compose"
  elif command -v docker-compose &>/dev/null; then
    COMPOSE_CMD="$SUDO docker-compose"
  else
    error "无法安装 docker compose，请手动安装后重试"
    exit 1
  fi
fi
# ---------- 确保 Docker 服务启动 ----------
info "启动 Docker 服务..."
if command -v systemctl &>/dev/null; then
  $SUDO systemctl unmask docker 2>/dev/null || true
  $SUDO systemctl enable --now docker 2>/dev/null || true
  $SUDO systemctl start docker 2>/dev/null || true
fi
if ! $SUDO docker info &>/dev/null; then
  i=0
  while ! $SUDO docker info &>/dev/null && [[ $i -lt 30 ]]; do
    sleep 2; i=$((i+1))
  done
  if ! $SUDO docker info &>/dev/null; then
    error "Docker 守护进程未就绪，请手动检查:  systemctl status docker"
    exit 1
  fi
fi
ok "Docker 守护进程运行中"

# ---------- 阶段 4: 拉取项目 ----------
info "阶段 4/5: 拉取项目 ${GIT_REPO_URL}"
mkdir -p "$PROJECT_DIR"

if [[ -d "$PROJECT_DIR/.git" ]]; then
  info "检测到目录已有文件($PROJECT_DIR)，正在拉取覆盖更新 (git pull)..."
  $SUDO git -C "$PROJECT_DIR" fetch --all
  $SUDO git -C "$PROJECT_DIR" reset --hard HEAD
  $SUDO git -C "$PROJECT_DIR" pull --rebase
  ok "项目已拉取覆盖"
elif [[ -n "$($SUDO ls -A "$PROJECT_DIR" 2>/dev/null)" ]]; then
  info "检测到目录已有文件($PROJECT_DIR)但非 git 仓库，删除后重新拉取覆盖..."
  $SUDO rm -rf "$PROJECT_DIR"
  $SUDO git clone "$GIT_REPO_URL" "$PROJECT_DIR"
  ok "项目已重新拉取覆盖"
else
  $SUDO git clone "$GIT_REPO_URL" "$PROJECT_DIR"
  ok "项目下载完成"
fi

# 若使用 sudo，将项目目录归属调整为当前用户，便于后续读写
if [[ -n "$SUDO" ]]; then
  $SUDO chown -R "$(id -u):$(id -g)" "$PROJECT_DIR"
fi

# ---------- 进入项目目录 ----------
info "进入项目目录: $PROJECT_DIR"
cd "$PROJECT_DIR"

# ---------- 阶段 5: 生成 .env ----------
info "阶段 5/5: 配置 .env"
if [[ ! -f ".env" ]]; then
  if [[ -f "packages/markitdown-web/.env.example" ]]; then
    cp packages/markitdown-web/.env.example .env
    ok "已从 .env.example 生成 .env"
  else
    warn "未找到 .env.example，手动生成默认配置"
    cat > .env <<EOF
PORT=${PORT}
MAX_FILE_SIZE_MB=${MAX_FILE_SIZE_MB}
RESULT_TTL_HOURS=${RESULT_TTL_HOURS}
LLM_ENABLED=${LLM_ENABLED}
EXIFTOOL_PATH=${EXIFTOOL_PATH}
EOF
  fi
fi
# 若通过环境变量显式指定了端口，则覆盖 .env 中的 PORT
sed -i "s/^PORT=.*/PORT=${PORT}/" .env
info "当前 .env 配置:"
grep -E '^(PORT|MAX_FILE_SIZE_MB|RESULT_TTL_HOURS|LLM_ENABLED|EXIFTOOL_PATH)=' .env || true
# ---------- 运行 docker 部署命令 ----------
info "构建并启动容器: 先 docker compose build --no-cache 强制重建镜像(不使用缓存)，再 docker compose up -d --force-recreate 强制重建容器..."
$COMPOSE_CMD build --no-cache
$COMPOSE_CMD up -d --force-recreate

ok "容器已启动，当前状态:"
$COMPOSE_CMD ps

# ---------- 健康检查 ----------
info "等待后端健康检查..."
HEALTH_URL="http://127.0.0.1:${PORT}/api/v1/health"
HEALTH_OK=0
i=0
while [[ $i -lt 60 ]]; do
  if curl -fsS "$HEALTH_URL" 2>/dev/null; then
    echo ""
    HEALTH_OK=1
    break
  fi
  sleep 3; i=$((i+1))
done

# ---------- 输出结果 ----------
HOST_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
if [[ -z "$HOST_IP" || "$HOST_IP" == *" "* ]]; then
  HOST_IP="$(hostname -i 2>/dev/null | awk '{print $1}')"
fi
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
  echo "  健康检查:   ${YELLOW}未通过，请查看日志: $COMPOSE_CMD logs -f${NC}"
fi
echo "=============================================================="
echo "  常用命令 (在 ${PROJECT_DIR} 目录下):"
echo "    启动:      $COMPOSE_CMD up -d"
echo "    停止:      $COMPOSE_CMD down"
echo "    日志:      $COMPOSE_CMD logs -f backend"
echo "    重启:      $COMPOSE_CMD restart"
echo "=============================================================="
echo "    日志:      $COMPOSE_CMD logs -f backend"
echo "    重启:      $COMPOSE_CMD restart"
echo "=============================================================="
