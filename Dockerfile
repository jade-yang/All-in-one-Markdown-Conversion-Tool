# markitdown CLI — 官方容器镜像
# 升级：python:3.13-slim-bullseye (Debian 11) → python:3.13-slim-bookworm (Debian 12)
FROM python:3.13-slim-bookworm

# 环境变量：禁用字节码缓存 + 无缓冲输出（容器日志即时可见）
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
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

# 安装核心库（含全部可选依赖）+ 示例插件
RUN pip --no-cache-dir install \
    "/app/packages/markitdown[all]" \
    /app/packages/markitdown-sample-plugin

# 以非 root 用户运行（容器安全最佳实践）
ARG USERID=nobody
ARG GROUPID=nogroup
USER $USERID:$GROUPID

ENTRYPOINT [ "markitdown" ]
