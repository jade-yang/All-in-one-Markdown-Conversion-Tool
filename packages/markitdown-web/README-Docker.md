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

- Frontend: `docker compose exec frontend wget -qO- http://localhost/` → HTML
- Backend: `docker compose exec backend python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health')"` → `{"status":"ok"}`

## 注意事项

1. **首次构建较慢** — 需要安装 markitdown[all]（含 mammoth、pdfplumber、pandas 等），约 3-5 分钟
2. **存储持久化** — `mid_storage` volume 保留转换结果，删除容器不会丢失
3. **端口冲突** — 如果 8080 被占用，修改 `.env` 中的 `PORT`
4. **内存** — 建议至少 512MB，PDF 处理可能占用较多内存
