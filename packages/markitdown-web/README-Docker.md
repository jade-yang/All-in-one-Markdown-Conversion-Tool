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
     │  ├─ Auth / tenant authorization       │
     │  ├─ SSRF-safe downloads + SQLite     │
     │  └─ job orchestration                 │
     │             │                         │
     │             │ internal HTTP           │
     │             ▼                         │
     │  conversion-worker (:8001, no public) │
     │  ├─ markitdown parser subprocesses   │
     │  ├─ read-only uploads / results only  │
     │  └─ internal-only network, no egress  │
     │                                       │
     │  mid-network / sandbox-network        │
     │  mid_storage (volume)                  │
     └──────────────────────────────────────┘
```

## 快速开始

```bash
# 1. 复制环境变量并生成 worker 共享密钥
cp .env.example .env
sed -i "s/^CONVERSION_WORKER_SECRET=.*/CONVERSION_WORKER_SECRET=$(openssl rand -hex 32)/" .env

# 2. 构建并启动
cd packages/markitdown-web
docker compose up -d --build

# 3. 验证
curl http://localhost:8080/api/v1/health
# → {"status":"ok","service":"markitdown-web"}

# 4. 打开浏览器
open http://localhost:8080
```

> 安全边界：`docker-compose.yml` 将 frontend 端口绑定到 `127.0.0.1:${PORT:-8080}`，内层 nginx **不可公网直连**。对外服务请通过本机可信外层反向代理（宿主机 OpenResty/Nginx）访问，并由外层覆盖 `X-Real-IP` / `X-Forwarded-For` / `X-Forwarded-Proto` 后转发到本机端口。

## 环境变量 (.env)

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `PORT` | `8080` | 对外暴露端口 |
| `MAX_FILE_SIZE_MB` | `50` | 最大上传文件大小 |
| `MAX_URL_RESPONSE_MB` | `50` | URL 下载响应大小上限 |
| `UPLOAD_CHUNK_SIZE` | `1048576` | 上传落盘分块大小（字节） |
| `CONVERSION_TIMEOUT_SECONDS` | `300` | 单个转换进程硬超时 |
| `CONVERSION_OUTPUT_MAX_MB` | `100` | 单个转换结果上限 |
| `CONVERSION_WORKER_URL` | `http://conversion-worker:8001` | 后端访问沙箱 worker 的内部地址 |
| `CONVERSION_WORKER_SECRET` | 空（必填） | worker 共享密钥，至少 32 字符；用 `openssl rand -hex 32` 生成 |
| `CONVERSION_WORKER_TIMEOUT_SECONDS` | `330` | 后端等待 worker 的 HTTP 超时，应大于解析硬超时 |
| `WORKER_MAX_CONCURRENCY` | `2` | worker 同时执行的解析任务数 |
| `BACKEND_CPUS` / `WORKER_CPUS` | `2.0` / `2.0` | 后端与 worker 的 CPU 上限；单核服务器设为 `1.0` |
| `RESULT_TTL_HOURS` | `24` | 转换结果保留小时数 |
| `CLEANUP_INTERVAL_SECONDS` | `3600` | TTL 清理执行间隔 |
| `RESULT_SLICE_MAX_CHARS` | `1000000` | 单次内容分片最大字符数 |
| `CONVERT_SUBMIT_PER_MINUTE` / `CONVERT_SUBMIT_PER_HOUR` | `30` / `120` | 每租户转换提交滑动窗口限速，统计 `/file` 与 `/url` 的所有尝试（含校验失败、必然失败、成功及 429 前尝试），独立于 30/5h 与 90/日配额。前端单批最多 20 个文件且逐个串行提交，因此每分钟默认值保留 30 以覆盖整批并留余量，**不要低于 20**；小时限额 120 同样需覆盖整批。调高分钟或小时提交限速不会放宽 30/5h 与 90/日的成功转换配额。进程内实现，多 worker/多实例需集中式存储 |
| `CONVERT_SUBMIT_MAX_TRACKED_TENANTS` | `10000` | 进程内提交限速窗口的租户键上限（有界 LRU） |
| `CORS_ALLOWED_ORIGINS` / `WS_ALLOWED_ORIGINS` | CORS 空 / WS 本地与生产源 | 逗号分隔的精确来源白名单；CORS 默认关闭跨域 |
| `DOCS_ENABLED` | `false` | 显式开启后才暴露 `/docs`、`/redoc` 和 `/openapi.json` |
| `REGISTRATION_ENABLED` | `true` | 是否允许通过 `/api/v1/auth/register` 创建个人账户与工作区 |
| `AUTH_SESSION_TTL_DAYS` | `30` | HttpOnly 会话 Cookie 与数据库会话的有效期 |
| `AUTH_HASH_MAX_CONCURRENCY` / `AUTH_HASH_MAX_QUEUE` / `AUTH_HASH_WAIT_TIMEOUT_SECONDS` / `AUTH_HASH_RETRY_AFTER_SECONDS` | `2` / `8` / `5.0` / `2.0` | 异步密码哈希闸门并发、排队上限、等待超时与饱和 `Retry-After` |
| `AUTH_MAX_FAILED_LOGINS` / `AUTH_FAILURE_WINDOW_SECONDS` / `AUTH_LOCKOUT_BASE_SECONDS` / `AUTH_LOCKOUT_MAX_SECONDS` | `5` / `900` / `60` / `900` | 账号失败锁定阈值、统计窗口与可逆指数退避锁定上限 |
| `AUTH_IP_WINDOW_SECONDS` / `AUTH_LOGIN_IP_LIMIT` / `AUTH_REGISTER_IP_LIMIT` / `AUTH_MAX_TRACKED_KEYS` | `900` / `30` / `10` / `10000` | 认证 IP 滑窗限速与进程内键数量上限 |
| `TRUSTED_PROXIES` | `10.89.0.10` | 后端信任的直接代理地址（Compose 中为 frontend 容器）；不要加入未经 real-IP 验证的 Cloudflare 网段 |
| `WS_MAX_CONNECTIONS_PER_OWNER` | `5` | 每个会话最大 WebSocket 连接数 |
| `WS_MAX_CONNECTIONS_PER_IP` | `20` | 每个 IP 最大 WebSocket 连接数 |
| `WS_MAX_MESSAGE_BYTES` | `4096` | WebSocket 消息上限 |
| `WS_IDLE_TIMEOUT_SECONDS` | `90` | WebSocket 心跳空闲超时 |
| `LLM_ENABLED` | `false` | 是否启用 LLM 图片描述 |
| `MARKITDOWN_ALLOW_CLOUD_AI` | `false` | OCR 插件发送文档图片到外部 AI 服务前的显式同意 |
| `MARKITDOWN_ENABLE_AUDIO_TRANSCRIPTION` | `false` | 明确 opt-in 后才调用 Google 音频转录 |
| `MARKITDOWN_MAX_INPUT_MB` / `MARKITDOWN_MAX_OUTPUT_MB` | `100` | 解析输入与输出总上限 |
| `MARKITDOWN_MAX_HTML_MB` / `MARKITDOWN_MAX_XML_MB` / `MARKITDOWN_MAX_JSON_MB` / `MARKITDOWN_MAX_CSV_MB` | `20` | 对应解析器输入上限 |
| `MARKITDOWN_MAX_CSV_ROWS` / `MARKITDOWN_MAX_CSV_COLUMNS` | `100000` / `1000` | CSV 行列上限 |
| `MARKITDOWN_MAX_PDF_PAGES` | `5000` | PDF 页数上限 |
| `MARKITDOWN_MAX_FEED_ENTRIES` / `MARKITDOWN_MAX_NOTEBOOK_CELLS` | `100000` | RSS/Atom 与 Notebook 条目上限 |
| `MARKITDOWN_MAX_ARCHIVE_ENTRIES` | `5000` | 单个转换任务允许的归档条目总数 |
| `MARKITDOWN_MAX_ARCHIVE_UNCOMPRESSED_MB` | `256` | 归档解压总大小上限（MB） |
| `MARKITDOWN_MAX_ARCHIVE_ENTRY_MB` | `64` | 归档单个条目解压大小上限（MB） |
| `MARKITDOWN_MAX_ARCHIVE_COMPRESSION_RATIO` | `200` | 归档压缩比上限 |
| `MARKITDOWN_MAX_ARCHIVE_DEPTH` | `5` | 嵌套归档深度上限 |
| `EXIFTOOL_PATH` | `/usr/bin/exiftool` | exiftool 路径 |

后端与 worker 容器均以 UID/GID `10001:10001` 的非 root 用户运行。Compose 默认启用只读根文件系统、`tmpfs`、能力裁剪、`no-new-privileges`、PID/CPU/内存上限和日志轮转。后端直接信任的 peer 是 frontend 容器的固定地址 `10.89.0.10`（`TRUSTED_PROXIES` 默认值）；frontend 将外层传入的 `X-Real-IP` / `X-Forwarded-For` / `X-Forwarded-Proto` 透传给后端。**内层 nginx 不可公网直连**：`docker-compose.yml` 仅绑定 `127.0.0.1:${PORT:-8080}`；若改用其他拓扑，必须限制只有可信外层代理能访问内层 nginx，并由外层用真实客户端地址覆盖转发头。不要随意把宿主机或 Cloudflare 网段加入 `TRUSTED_PROXIES`；生产使用 Cloudflare 时，宿主机 OpenResty 必须先配置 `real_ip_header CF-Connecting-IP` 与 `set_real_ip_from` 并验证，未完成前保持 `TRUSTED_PROXIES=10.89.0.10`（否则登录/注册限速与 WS 每 IP 连接限制会按 Cloudflare POP 分桶）。

账户使用 scrypt 密码哈希和 HttpOnly 随机会话 Cookie；数据库只保存会话令牌的 SHA-256 摘要。所有受保护 API 与 WebSocket 都由统一认证中间件绑定到当前用户的有效租户，转换历史、结果下载和仪表盘查询均按 `tenant_id` 隔离。`X-Tenant-ID` 只能切换到当前用户已加入的工作区，不能跨租户访问。

API 文档路径默认关闭；需要调试时仅在受控环境设置 `DOCS_ENABLED=true`。未捕获异常返回统一的 `500 {"detail":"内部服务器错误"}`，转换失败只返回分类后的安全提示，日志记录任务 ID 和异常类型，不记录文件名、URL、反馈正文或转换内容。旧 `rate_limit.db` / `rate_log` 已不再使用，生产残留文件需在备份确认后人工清理；当前配额以 `conversions` 软删除台账为唯一来源，并另有每租户提交滑动窗口限速（`CONVERT_SUBMIT_PER_MINUTE` / `CONVERT_SUBMIT_PER_HOUR`）限制失败/无效提交。

上传文件在入队前会校验扩展名对应的文件头、ZIP/Office/EPUB 容器结构和文本编码，空文件、伪装扩展名和无效容器会被拒绝。SQLite 主库、WAL/SHM 文件及数据库目录在 POSIX 上分别限制为 `0600` 和 `0700`，并启用 `trusted_schema=OFF`、`secure_delete=ON` 等保护。

## 沙箱解析 Worker

后端只负责上传校验、SSRF 安全下载和任务编排；所有文档解析都在独立的 `conversion-worker` 容器中执行。worker 通过 `internal: true` 网络只接受后端访问，不暴露宿主机端口，也不具备外网出口。上传目录以只读方式挂载，结果目录可写，SQLite 数据库不挂载给 worker。每个任务仍会启动独立解析子进程，并受硬超时、输出大小、PID、CPU 和内存限制；共享密钥不会传递给解析子进程。

URL 转换由后端先下载到任务目录，再交给 worker 解析，避免把网络访问能力授予文档解析器。worker 使用共享密钥校验内部请求，并拒绝任务 ID 或路径不匹配的请求。

## 持续 CVE 扫描与 SBOM

`.github/workflows/security.yml` 在 PR、main 推送和每周定时运行：使用 `pip-audit` 检查所有 Python lockfile，使用 `npm audit --audit-level=high` 检查前端依赖，并生成 CycloneDX 1.6 JSON SBOM。Python 与前端 SBOM、CVE 报告作为 CI 产物保留 30 天；高风险 CVE 会令安全检查失败。

## 常用命令

```bash
# 查看日志
docker compose logs -f backend conversion-worker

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

# 2. 配置 Nginx 反向代理到 127.0.0.1:8080（内层端口仅监听本机）
# /etc/nginx/sites-available/markdown.906100.xyz

# 3. 获取证书
sudo certbot --nginx -d markdown.906100.xyz

# 示例 Nginx 配置（可信外层；必须覆盖而不是追加客户端自带的转发头）:
server {
    listen 443 ssl;
    server_name markdown.906100.xyz;

    ssl_certificate /etc/letsencrypt/live/markdown.906100.xyz/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/markdown.906100.xyz/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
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
- Conversion worker: `docker compose exec conversion-worker python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/internal/health')"` → `{"status":"ok","service":"markitdown-conversion-worker"}`

## 转换结果流式下载

`GET /api/v1/convert/{id}/download` 通过 `proxy_buffering off` 实现 **backend → nginx → client 直接流式传输**，大文件（数十 MB）无需在 nginx 缓冲整包，客户端可即时开始接收并支持断点续传（Range 请求透传）。

```nginx
location ~ ^/api/v1/convert/[^/]+/download$ {
    proxy_pass http://backend:8000;
    proxy_set_header Host $host;
    # 仅最外层可信代理覆盖这些头；内层 frontend 只透传，不追加网关地址
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_request_buffering off;
    proxy_http_version 1.1;
    proxy_read_timeout 300s;
    proxy_connect_timeout 10s;
}
```

> 该 location 的缓冲与流式设置与 `packages/markitdown-web/nginx/nginx.conf`（宿主机 SSL 反代模板）保持一致，两层 nginx 均关闭缓冲，保证全链路流式。`packages/markitdown-web/nginx/nginx.conf` 使用 `map` 透传外层可信 `X-Real-IP` / `X-Forwarded-For` / `X-Forwarded-Proto`；不要恢复追加容器网关地址的旧写法。如果外层前面还有 Cloudflare，请先按部署前置清单配置 `real_ip_header CF-Connecting-IP` + `set_real_ip_from` 并验证后再调整 `TRUSTED_PROXIES`。

## 安全响应头 (CSP / Security Headers)

前端 Nginx 容器（`frontend/nginx.conf`）已内置一组安全响应头，覆盖所有响应路径（SPA 路由、静态资源、API 反代、WebSocket）；其中 HSTS 仅由外层反向代理（宿主 OpenResty 或 `packages/markitdown-web/nginx/nginx.conf` 模板）单层返回，前端容器不再重复添加：

| 响应头 | 作用 |
|--------|------|
| `Content-Security-Policy` | **核心防护**。限制脚本/样式/图片/连接的合法来源，阻止 XSS 与数据注入 |
| `X-Frame-Options: SAMEORIGIN` | 防止页面被 iframe 嵌套（clickjacking），与 CSP `frame-ancestors` 双重保险 |
| `X-Content-Type-Options: nosniff` | 禁止 MIME 嗅探 |
| `Referrer-Policy: strict-origin-when-cross-origin` | 限制 Referer 泄露 |
| `Permissions-Policy` | 禁用摄像头/麦克风/地理位置/支付等敏感 API |
| `Strict-Transport-Security` | 仅在 HTTPS 请求（含可信代理转发）下由外层反代返回一次 `max-age=31536000; includeSubDomains`；前端 nginx 不重复添加 |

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
5. **旧存储卷升级** — 如果 `mid_storage` 之前由 root 创建，升级为非 root 镜像后需先备份并手动修正该卷属主为 `10001:10001`，或备份后重建卷；部署脚本不会递归改权限或删除数据
