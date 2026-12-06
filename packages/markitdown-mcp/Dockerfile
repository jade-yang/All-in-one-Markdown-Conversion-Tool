FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_INDEX_URL=https://pypi.org/simple \
    PIP_DISABLE_PIP_VERSION_CHECK=1
ENV EXIFTOOL_PATH=/usr/bin/exiftool
ENV FFMPEG_PATH=/usr/bin/ffmpeg
ENV MARKITDOWN_ENABLE_PLUGINS=True
ENV MARKITDOWN_ALLOW_CLOUD_AI=false

# Runtime dependency
# NOTE: Add any additional MarkItDown plugins here
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    exiftool

# Cleanup
RUN rm -rf /var/lib/apt/lists/*

# 从仓库根构建：docker build -f packages/markitdown-mcp/Dockerfile .
COPY packages/markitdown /app/markitdown-core
COPY packages/markitdown-mcp /app/markitdown-mcp
RUN pip install --no-cache-dir --require-hashes \
    -r /app/markitdown-core/requirements.lock \
    && pip install --no-cache-dir --no-deps /app/markitdown-core /app/markitdown-mcp \
    && pip install --no-cache-dir --require-hashes \
    -r /app/markitdown-mcp/requirements.lock

WORKDIR /workdir

# Default USERID and GROUPID
ARG USERID=nobody
ARG GROUPID=nogroup

USER $USERID:$GROUPID

ENTRYPOINT [ "markitdown-mcp" ]
