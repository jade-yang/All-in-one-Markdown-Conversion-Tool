# markitdown-web 后端 — FastAPI 服务
# 升级：python:3.13-slim-bullseye (Debian 11) → python:3.13-slim-bookworm (Debian 12)
FROM python:3.13-slim-bookworm

# 环境变量：禁用字节码缓存 + 无缓冲输出
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 运行时依赖：ffmpeg（音视频转换）+ exiftool（图片元数据）
# 去掉了 wget（healthcheck 改用 python urllib，无需额外工具）
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    exiftool \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先拷 markitdown 核心库并安装（含全部可选依赖），利用 layer 缓存
# 合并 fastapi/uvicorn 等后端依赖到同一层，减少镜像层数
COPY packages/markitdown /app/markitdown-core
RUN pip install --no-cache-dir \
    "/app/markitdown-core[all]" \
    fastapi \
    "uvicorn[standard]" \
    python-multipart \
    aiosqlite

# 再拷后端应用源码（变更频繁，放最后最大化缓存命中）
COPY packages/markitdown-web/backend/app/ ./app/

# 创建存储目录并设置权限（非 root 用户可写）
RUN mkdir -p /app/storage/uploads /app/storage/results

ENV STORAGE_DIR=/app/storage \
    MAX_FILE_SIZE_MB=50 \
    RESULT_TTL_HOURS=24

EXPOSE 8000

# 健康检查：用 python urllib 探测 /api/v1/health（无需 wget 依赖）
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health')" || exit 1

# --no-date-header：禁用 uvicorn 默认下发的 date 响应头。
# 原因：websockets_sansio 协议栈的 101 升级响应中，websockets 库已自带
# 大写 `Date` 头，uvicorn 又在 default_headers 里追加小写 `date`，导致 nginx
# 上游报 "duplicate header line: date" 警告（见 frontend nginx 日志）。
# 禁用后由 websockets 库单独生成 Date；HTTP 响应经 nginx 反代时 nginx 会
# 自行补齐 Date 头，客户端无感知。
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-date-header"]
