# markitdown CLI — 官方容器镜像
# 升级：python:3.13-slim-bullseye (Debian 11) → python:3.13-slim-bookworm (Debian 12)
FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

# 环境变量：禁用字节码缓存 + 无缓冲输出（容器日志即时可见）
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=https://pypi.org/simple \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MARKITDOWN_ALLOW_CLOUD_AI=false \
    EXIFTOOL_PATH=/usr/bin/exiftool \
    FFMPEG_PATH=/usr/bin/ffmpeg

# 运行时依赖：ffmpeg（音视频）+ exiftool（图片元数据）
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    exiftool \
    && rm -rf /var/lib/apt/lists/*

# 可选：安装 git（某些插件需要）
ARG INSTALL_GIT=false
RUN if [ "$INSTALL_GIT" = "true" ]; then \
        apt-get update && apt-get install -y --no-install-recommends git \
        && rm -rf /var/lib/apt/lists/*; \
    fi

WORKDIR /app
COPY . /app

# 安装锁定且带哈希校验的运行时依赖，再以 --no-deps 安装本地包。
RUN pip --no-cache-dir install --require-hashes \
    -r /app/packages/markitdown/requirements.lock \
    && pip --no-cache-dir install --no-deps \
    /app/packages/markitdown /app/packages/markitdown-sample-plugin \
    && pip --no-cache-dir install --require-hashes \
    -r /app/packages/markitdown-sample-plugin/requirements.lock

# 以非 root 用户运行（容器安全最佳实践）
ARG USERID=nobody
ARG GROUPID=nogroup
USER $USERID:$GROUPID

ENTRYPOINT [ "markitdown" ]
