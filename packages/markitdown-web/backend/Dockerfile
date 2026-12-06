# markitdown-web 后端 — FastAPI 服务
# 升级：python:3.13-slim-bullseye (Debian 11) → python:3.13-slim-bookworm (Debian 12)
FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

# 环境变量：禁用字节码缓存 + 无缓冲输出
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=https://pypi.org/simple \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# 运行时依赖：ffmpeg（音视频转换）+ exiftool（图片元数据）
# 去掉了 wget（healthcheck 改用 python urllib，无需额外工具）
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    exiftool \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先拷 markitdown 核心库并安装锁定依赖，利用 layer 缓存。
COPY packages/markitdown /app/markitdown-core
RUN pip install --no-cache-dir --require-hashes \
    -r /app/markitdown-core/requirements.lock \
    && pip install --no-cache-dir --no-deps /app/markitdown-core

# 后端依赖同样使用哈希锁定安装。
COPY packages/markitdown-web/backend/requirements.lock /app/backend-requirements.lock
RUN pip install --no-cache-dir --require-hashes -r /app/backend-requirements.lock

# 再拷后端应用源码（变更频繁，放最后最大化缓存命中）
COPY packages/markitdown-web/backend/app/ ./app/

# 创建非 root 运行用户与可写存储目录
RUN groupadd --gid 10001 markitdown \
    && useradd --uid 10001 --gid markitdown --no-create-home --home-dir /app markitdown \
    && mkdir -p /app/storage/uploads /app/storage/results \
    && chown -R markitdown:markitdown /app/storage

ENV STORAGE_DIR=/app/storage \
    MAX_FILE_SIZE_MB=50 \
    MAX_URL_RESPONSE_MB=50 \
    RESULT_TTL_HOURS=24 \
    MARKITDOWN_ALLOW_CLOUD_AI=false \
    MARKITDOWN_ENABLE_AUDIO_TRANSCRIPTION=false

EXPOSE 8000

# 健康检查：用 python urllib 探测 /api/v1/health（无需 wget 依赖）
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health')" || exit 1

USER markitdown

# --no-date-header：禁用 uvicorn 默认下发的 date 响应头。
# 原因：websockets_sansio 协议栈的 101 升级响应中，websockets 库已自带
# 大写 `Date` 头，uvicorn 又在 default_headers 里追加小写 `date`，导致 nginx
# 上游报 "duplicate header line: date" 警告（见 frontend nginx 日志）。
# 禁用后由 websockets 库单独生成 Date；HTTP 响应经 nginx 反代时 nginx 会
# 自行补齐 Date 头，客户端无感知。
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-date-header", "--ws-max-size", "4096"]
