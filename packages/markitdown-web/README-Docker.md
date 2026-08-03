# MarkItDown Web — Docker 部署指南

## 架构

```
                     Docker Compose
    ┌──────────────────────────────────────┐
    │                                       │
    │  frontend (Nginx :80)                 │
    │  ├─ Static SPA (React + Vite)         │
    │  ├─ /api/* → backend:8000             │
    │  └─ /api/v1/ws/* → backend:8000 (WS)  │
    │                                       │
    │  backend (FastAPI :8000)               │
    │  ├─ markitdown SDK [all]              │
    │  ├─ ffmpeg + exiftool                 │
    │  └─ SQLite (volume persisted)         │
    │                                       │
    │  mid-network (bridge)                  │
    │  mid_storage (volume)                  │
    └──────────────────────────────────────┘
```

## 快速开始

```bash
# 1. 复制环境变量
cp .env.example .env

# 2. 构建并启动
cd packages/markitdown-web
docker compose up -d --build

# 3. 验证
curl http://localhost:8080/api/v1/health
# → {"status":"ok","service":"markitdown-web"}

# 4. 打开浏览器
open http://localhost:8080
```

## 环境变量 (.env)

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `PORT` | `8080` | 对外暴露端口 |
| `MAX_FILE_SIZE_MB` | `50` | 最大上传文件大小 |
| `RESULT_TTL_HOURS` | `24` | 转换结果保留小时数 |
| `LLM_ENABLED` | `false` | 是否启用 LLM 图片描述 |
| `EXIFTOOL_PATH` | `/usr/bin/exiftool` | exiftool 路径 |

## 常用命令

```bash
# 查看日志
docker compose logs -f backend

# 重启服务
docker compose restart

# 停止并清理
docker compose down -v

# 仅重建前端
docker compose up -d --build frontend

# 进入容器调试
docker compose exec backend bash
```

## 生产部署 (HTTPS)

```bash
# 使用 Certbot + Nginx 反向代理
# 1. 安装 Certbot
sudo apt install certbot python3-certbot-nginx

# 2. 配置 Nginx 反向代理到 :8080
# /etc/nginx/sites-available/markdown.906100.xyz

# 3. 获取证书
sudo certbot --nginx -d markdown.906100.xyz

# 示例 Nginx 配置:
server {
    listen 443 ssl;
    server_name markdown.906100.xyz;

    ssl_certificate /etc/letsencrypt/live/markdown.906100.xyz/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/markdown.906100.xyz/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;

        # WebSocket support
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

## 健康检查

- Frontend: `docker compose exec frontend wget -qO- http://127.0.0.1/` → HTML
- Backend: `docker compose exec backend python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health')"` → `{"status":"ok"}`

## 转换结果流式下载

`GET /api/v1/convert/{id}/download` 通过 `proxy_buffering off` 实现 **backend → nginx → client 直接流式传输**，大文件（数十 MB）无需在 nginx 缓冲整包，客户端可即时开始接收并支持断点续传（Range 请求透传）。

```nginx
location ~ ^/api/v1/convert/[^/]+/download$ {
    proxy_pass http://backend:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_request_buffering off;
    proxy_http_version 1.1;
    proxy_read_timeout 300s;
    proxy_connect_timeout 10s;
}
```

> 该 location 与 `packages/markitdown-web/nginx/nginx.conf`（宿主机 SSL 反代）中的配置保持一致，两层 nginx 均关闭缓冲，保证全链路流式。

## 安全响应头 (CSP / Security Headers)

前端 Nginx 容器（`frontend/nginx.conf`）已内置一组安全响应头，覆盖所有响应路径（SPA 路由、静态资源、API 反代、WebSocket）：

| 响应头 | 作用 |
|--------|------|
| `Content-Security-Policy` | **核心防护**。限制脚本/样式/图片/连接的合法来源，阻止 XSS 与数据注入 |
| `X-Frame-Options: SAMEORIGIN` | 防止页面被 iframe 嵌套（clickjacking），与 CSP `frame-ancestors` 双重保险 |
| `X-Content-Type-Options: nosniff` | 禁止 MIME 嗅探 |
| `Referrer-Policy: strict-origin-when-cross-origin` | 限制 Referer 泄露 |
| `Permissions-Policy` | 禁用摄像头/麦克风/地理位置/支付等敏感 API |

### 当前 CSP 策略

```
default-src 'self';
script-src 'self';
style-src 'self' 'unsafe-inline';
img-src 'self' data: blob:;
font-src 'self';
connect-src 'self';
frame-ancestors 'none';
form-action 'self';
base-uri 'self';
object-src 'none';
media-src 'self';
worker-src 'self';
upgrade-insecure-requests;
```

**设计依据**（基于前端实际资源审计）：
- `script-src 'self'` —— Vite 构建产物全部同源（`/assets/*.js`），无内联可执行脚本、无 eval、无外部 CDN，可设最严格策略
- `style-src 'unsafe-inline'` —— React 有 12 处内联 `style={{}}`（动画延迟/进度条/图表高度），必须保留 `'unsafe-inline'` 否则 UI 失效
- `connect-src 'self'` —— API 走同源 `/api/*`，WebSocket 走同源 `wss://markdown.906100.xyz/api/v1/ws/`（CSP `'self'` 覆盖同源 wss）
- `frame-ancestors 'none'` —— 比单独的 `X-Frame-Options` 更强，彻底禁止任何站点 iframe 嵌入

### nginx add_header 继承陷阱（已修复）

nginx 的 `add_header` 指令**不会**继承到含有自身 `add_header` 的 location 块。原配置中静态资源 location 有 `add_header Cache-Control`，导致 JS/CSS 响应丢失所有安全头。现已在静态资源 location 内重复声明全部安全头。

### 宿主机 Nginx (SSL 反代) 注意事项

生产环境的请求链路为：`宿主机 Nginx (443 SSL) → frontend 容器 Nginx (80)`。宿主机 Nginx 默认会**透传**上游响应头，因此 frontend 容器设置的安全头会正确到达浏览器。

**不要**在宿主机 Nginx 的 `location /` 块里重复 `add_header Content-Security-Policy ...`——若上游和反代各发一份，浏览器会取两者交集（通常无害但易混乱）。如需在宿主机层统一管理，请移除 frontend 容器内的声明，二选一即可。

### 部署后验证

```bash
# 1. 容器内验证 nginx 语法
docker compose exec frontend nginx -t

# 2. 验证 CSP 头已正确返回（HTML 页面）
curl -sI https://markdown.906100.xyz/ | grep -i content-security-policy

# 3. 验证静态资源也带安全头（原 bug 修复点）
curl -sI https://markdown.906100.xyz/assets/index-B5BPvmav.js | grep -i content-security-policy

# 4. 用 Google CSP Evaluator 复核策略
#    https://csp-evaluator.withgoogle.com/
```

## 注意事项

1. **首次构建较慢** — 需要安装 markitdown[all]（含 mammoth、pdfplumber、pandas 等），约 3-5 分钟
2. **存储持久化** — `mid_storage` volume 保留转换结果，删除容器不会丢失
3. **端口冲突** — 如果 8080 被占用，修改 `.env` 中的 `PORT`
4. **内存** — 建议至少 512MB，PDF 处理可能占用较多内存
