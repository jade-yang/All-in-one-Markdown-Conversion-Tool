# ============================================================
# Stage 1: Build React App
# 升级：node:22-alpine → node:24-alpine (Node 24 Active LTS)
# ============================================================
FROM node:24-alpine AS frontend-builder

WORKDIR /app

# 先拷依赖清单，利用 Docker layer 缓存（依赖不变则跳过 npm ci）
COPY package.json package-lock.json ./
RUN npm ci

# 再拷源码并构建
COPY . .
RUN npm run build

# ============================================================
# Stage 2: Nginx + Static Files
# nginx:alpine = 最新稳定版 alpine（滚动更新）
# ============================================================
FROM nginx:alpine

# 移除默认配置，使用项目自定义 nginx.conf（含 CSP 等安全头）
COPY --from=frontend-builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

# 健康检查：nginx 自带 wget，探测首页
# 用 127.0.0.1 而非 localhost —— 避免 busybox wget 把 localhost 解析为 ::1 (IPv6)，
# 而 nginx `listen 80;` 只绑定 IPv4 (0.0.0.0:80)，导致健康检查 Connection refused。
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
