# ============================================================
# Stage 1: Build React App
# 升级：node:22-alpine → node:24-alpine (Node 24 Active LTS)
# ============================================================
FROM node:24-alpine@sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54 AS frontend-builder

WORKDIR /app

# 先拷依赖清单，利用 Docker layer 缓存（依赖不变则跳过 npm ci）
COPY package.json package-lock.json ./
RUN npm ci --registry=https://registry.npmjs.org/

# 再拷源码并构建
COPY . .
RUN npm run build

# ============================================================
# Stage 2: Nginx + Static Files
# nginx:alpine = 最新稳定版 alpine（滚动更新）
# ============================================================
FROM nginx:alpine@sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae

# 移除默认配置，使用项目自定义 nginx.conf（含 CSP 等安全头）
COPY --from=frontend-builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

# 健康检查：nginx 自带 wget，探测首页
# 用 127.0.0.1 而非 localhost —— 避免 busybox wget 把 localhost 解析为 ::1 (IPv6)，
# 而 nginx `listen 80;` 只绑定 IPv4 (0.0.0.0:80)，导致健康检查 Connection refused。
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1/ || exit 1

# 绕过镜像入口脚本，避免只读根文件系统下尝试改写配置。
ENTRYPOINT ["nginx"]
CMD ["-g", "daemon off;"]
