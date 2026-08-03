# MarkItDown 源码安全审计报告

| 项目 | 值 |
|---|---|
| 审计范围 | `packages/markitdown`（核心库）、`markitdown-mcp`、`markitdown-ocr`、`markitdown-web/backend`（FastAPI）、`markitdown-web/frontend`（React）、部署配置（nginx/docker） |
| 审计日期 | 2026-07-07 |
| 审计方法 | 静态源码审查 + 依赖版本核查 + 配置审计 + 已修复项独立复核 |
| 审计员 | Security Engineer |

---

## 一、执行摘要

本次审计共发现 **14 项安全问题**，其中 Critical 2 项、High 2 项、Medium 5 项、Low 5 项。最严重的两个问题——**SSRF + file:// 任意文件读取**与**CORS 全开 + 凭证**——均可被未认证的远程攻击者直接触发，建议立即修复。

之前会话已修复的 3 项（CSP 缺失、pdfminer.six pickle RCE、starlette 依赖声明缺陷）经独立复核**均已到位**。

### 风险等级分布

| 等级 | 数量 | 编号 |
|---|---|---|
| 🔴 Critical | 2 | V-01, V-02 |
| 🟠 High | 2 | V-03, V-04 |
| 🟡 Medium | 5 | V-05 ~ V-09 |
| 🟢 Low | 5 | V-10 ~ V-14 |
| ℹ️ Info（已修复复核） | 3 | R-01 ~ R-03 |

### 维度覆盖

| 审计维度 | 发现 |
|---|---|
| 安全漏洞 | V-01 SSRF、V-02 CORS、V-07 XXE |
| 逻辑漏洞 | V-04 WebSocket IDOR、V-13 重复路由 |
| 权限缺陷 | V-04 IDOR、V-08 无 WS 鉴权 |
| 敏感信息泄露 | V-06 错误信息泄露、V-04 任务状态泄露 |
| 不安全编码方式 | V-05 XFF 信任、V-09 无 WS 连接数限制 |
| 配置风险 | V-02 CORS、V-10 依赖无下限、V-12 data URI 无限制 |
| 第三方依赖漏洞 | R-02 pdfminer（已修）、V-10 lxml/requests 约束不严 |

---

## 二、Critical 漏洞

### V-01 SSRF + file:// 任意文件读取

| 项 | 内容 |
|---|---|
| 风险等级 | 🔴 Critical |
| 类型 | 安全漏洞 / SSRF / 任意文件读取 |
| 位置 | 核心库 `packages/markitdown/src/markitdown/_markitdown.py:294,474` + `_uri_utils.py:8-16`；后端 `packages/markitdown-web/backend/app/api/convert.py:79-99` + `services/convert_service.py:102-122` |

**描述**

后端 `/api/v1/convert/url` 端点接收用户任意 URL，直接传给 `MarkItDown.convert_uri(url)`。核心库的 `convert_uri` 用 `requests_session.get(uri, stream=True)` 抓取，**完全无防护**：

- **`file://` 协议被显式接受**：`_uri_utils.py:11` 判断 `scheme == "file"` 后用 `os.path.abspath(url2pathname(path))` 转本地路径并读取，无白名单。`file:///etc/passwd`、`file:///c:/windows/win.ini`、`file:///app/storage/db/markitdown.db` 均可读。
- **内网 IP 未校验**：`http://127.0.0.1:8000/api/v1/health`、`http://169.254.169.254/latest/meta-data/`（云元数据端点）、`http://10.0.0.1/` 均可达。
- **端口未限制**：22（SSH）、3306（MySQL）、6379（Redis）等均可探测。
- **重定向未限制**：requests 默认跟随 30 次重定向，攻击者可借 30x 跳转绕过任何黑名单。
- **无 URL 端点速率限制**（见 V-03），可高频探测。

**影响**

攻击者可：(1) 读取服务器任意文件（配置、密钥、数据库、源码）；(2) 扫描内网端口与服务；(3) 访问云元数据端点窃取 IAM 凭证；(4) 以服务器为跳板攻击内网。这是无需认证即可远程触发的最严重漏洞。

**修复方案**

在核心库 `convert_uri` 入口与后端 `/url` 端点**双层**加防护：

```python
# 后端 convert.py — /url 端点加 URL 校验
import ipaddress, socket
from urllib.parse import urlparse

BLOCKED_SCHEMES = {"file", "ftp", "gopher", "dict", "ldap"}
BLOCKED_PORTS = {22, 25, 3306, 6379, 27017, 9200}

def _validate_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(400, "仅支持 http/https 协议")
    if not parsed.hostname:
        raise HTTPException(400, "无效的 URL")
    # 解析真实 IP（防 DNS rebinding）
    try:
        ips = socket.getaddrinfo(parsed.hostname, None)
        ip = ips[0][4][0]
        ip_obj = ipaddress.ip_address(ip)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local:
            raise HTTPException(400, "禁止访问内网地址")
    except socket.gaierror:
        raise HTTPException(400, "域名解析失败")
    if parsed.port in BLOCKED_PORTS:
        raise HTTPException(400, "端口被禁止")
    return url

# 在 convert_url_endpoint 里调用：
req.url = _validate_url(req.url)
```

核心库层面，`convert_uri` 应对 `file://` 默认拒绝（除非显式启用本地访问标志），并对 `requests.get` 设置 `allow_redirects=False` 后手动校验每个重定向目标。

**修复验证**

```bash
# 1. file:// 应被拒绝
curl -s -X POST http://localhost:8000/api/v1/convert/url \
  -H "Content-Type: application/json" -d '{"url":"file:///etc/passwd"}'
# 期望：HTTP 400，"仅支持 http/https 协议"

# 2. 内网 IP 应被拒绝
curl -s -X POST http://localhost:8000/api/v1/convert/url \
  -H "Content-Type: application/json" -d '{"url":"http://127.0.0.1:8000/api/v1/health"}'
# 期望：HTTP 400，"禁止访问内网地址"

# 3. 云元数据端点应被拒绝
curl -s -X POST http://localhost:8000/api/v1/convert/url \
  -H "Content-Type: application/json" -d '{"url":"http://169.254.169.254/latest/meta-data/"}'
# 期望：HTTP 400，"禁止访问内网地址"

# 4. 合法公网 URL 应正常工作
curl -s -X POST http://localhost:8000/api/v1/convert/url \
  -H "Content-Type: application/json" -d '{"url":"https://example.com"}'
# 期望：HTTP 202，返回 task_id
```

---

### V-02 CORS 完全开放 + 允许凭证

| 项 | 内容 |
|---|---|
| 风险等级 | 🔴 Critical |
| 类型 | 配置风险 / 权限缺陷 |
| 位置 | `packages/markitdown-web/backend/app/main.py:24-30` |

**描述**

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,   # 危险组合
    allow_methods=["*"],
    allow_headers=["*"],
)
```

`allow_origins=["*"]` 配合 `allow_credentials=True` 是 CORS 最危险的配置。FastAPI 的 CORSMiddleware 在此组合下会把 `Access-Control-Allow-Origin` 反射为请求的 `Origin` 值（而非返回 `*`），并设置 `Access-Control-Allow-Credentials: true`。实际效果：**任意网站都能携带凭证（Cookie/Authorization）跨域调用本 API**，等同完全绕过浏览器同源策略。

虽然当前应用尚无 Cookie 认证，但一旦未来加入会话/CSRF token，任意恶意网站即可冒充已登录用户调用所有 API（上传文件、读取历史、触发 SSRF）。

**影响**

任意网站可跨域带凭证调用全部 API，绕过同源策略。结合 V-01 的 SSRF 与 V-04 的 IDOR，攻击面成倍放大。

**修复方案**

```python
app.add_middleware(
    CORSMiddleware,
    # 生产环境只允许已知前端源；本地开发可加 http://localhost:5173
    allow_origins=[
        "https://markdown.906100.xyz",
        "http://localhost:5173",  # 开发
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
```

若无需跨域（前后端同源部署于 nginx），可直接移除 CORS 中间件。

**修复验证**

```bash
# 1. 非法源应被拒绝
curl -s -i -H "Origin: https://evil.com" http://localhost:8000/api/v1/health
# 期望：响应不含 Access-Control-Allow-Origin: https://evil.com

# 2. 合法源应放行
curl -s -i -H "Origin: https://markdown.906100.xyz" http://localhost:8000/api/v1/health
# 期望：Access-Control-Allow-Origin: https://markdown.906100.xyz
```

---

## 三、High 漏洞

### V-03 /url 端点无速率限制

| 项 | 内容 |
|---|---|
| 风险等级 | 🟠 High |
| 类型 | 逻辑漏洞 / 资源耗尽 / SSRF 放大 |
| 位置 | `packages/markitdown-web/backend/app/api/convert.py:79-99` |

**描述**

`/api/v1/convert/file`（文件上传）调用了 `check_rate_limit(ip)` 与 `record_conversion(ip)`，但 `/api/v1/convert/url`（URL 转换）**两者都没有**。攻击者可无限次调用 URL 转换，每次都让服务器去抓取任意外部 URL，造成：(1) SSRF 放大攻击；(2) 服务器出站带宽耗尽；(3) markitdown 转换线程池（`run_in_executor`）占满；(4) 存储被结果文件撑爆。

**修复方案**

在 `/url` 端点加与 `/file` 相同的限流：

```python
@router.post("/url", status_code=202)
async def convert_url_endpoint(request, req, background_tasks):
    ip = _get_client_ip(request)
    allowed, reason = check_rate_limit(ip)        # 新增
    if not allowed:
        raise HTTPException(status_code=429, detail=reason)
    record_conversion(ip)                          # 新增
    # ... 其余不变
```

**修复验证**

```bash
# 连续发 35 次 URL 转换（超过 5 小时限 30）
for i in $(seq 1 35); do
  curl -s -o /dev/null -w "%{http_code} " -X POST http://localhost:8000/api/v1/convert/url \
    -H "Content-Type: application/json" -d '{"url":"https://example.com"}'
done
# 期望：前 30 次返回 202，之后返回 429
```

---

### V-04 WebSocket IDOR + 任务状态泄露

| 项 | 内容 |
|---|---|
| 风险等级 | 🟠 High |
| 类型 | 权限缺陷 / IDOR / 敏感信息泄露 |
| 位置 | `packages/markitdown-web/backend/app/main.py:50-89` |

**描述**

HTTP API 的 `get_conversion_status`（convert.py:111）正确地用 `get_task(task_id, client_ip=ip)` 做了 IP 隔离——只能查自己 IP 的任务。但 WebSocket 端点 `websocket_endpoint`（main.py:55）调用 `get_task(task_id)` **未传 client_ip**：

```python
@app.websocket("/api/v1/ws/{task_id}")
async def websocket_endpoint(ws, task_id):
    await ws_manager.connect(task_id, ws)
    task = get_task(task_id)          # ← 无 IP 校验！
    if task:
        if task["status"] == "completed":
            await ws.send_text(...)   # 泄露任务长度
        elif task["status"] == "failed":
            await ws.send_text(json.dumps({
                "error": task.get("error_message", ...),  # 泄露内部错误
            }))
```

任意攻击者只要知道（或猜测/遍历）task_id，连上 WebSocket 即可读取**任意用户**任务的状态、转换长度、内部错误信息（含路径/库细节，见 V-06）。虽然 task_id 是 UUID，但：日志/ Referer 泄露、分享链接、可预测的 UUID v4 熵不足时均可被利用。

**影响**

跨用户读取任务状态与内部错误信息，破坏 IP 隔离设计。

**修复方案**

WebSocket 连接时校验客户端 IP 与任务归属：

```python
@app.websocket("/api/v1/ws/{task_id}")
async def websocket_endpoint(ws: WebSocket, task_id: str):
    # 从 query 参数或 header 取 IP（WS 不能用 request.client 直接校验时）
    ip = ws.query_params.get("ip") or ws.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if not ip:
        await ws.close(code=4400); return
    task = get_task(task_id, client_ip=ip)   # 加 IP 校验
    if not task:
        await ws.close(code=4404); return    # 不属于该 IP，拒绝
    await ws_manager.connect(task_id, ws)
    # ... 其余逻辑
```

注意：WS 的 IP 校验需结合前端改造（前端连接时带上标识），或改用一次性 WS token。更稳妥的方案是 WS 连接前先通过 HTTP `/convert/{task_id}` 验证归属并换取短期 token。

**修复验证**

```bash
# 用 IP-A 创建任务，用 IP-B 连 WS 应被拒
TASK_ID=$(curl -s -X POST http://localhost:8000/api/v1/convert/url \
  -H "Content-Type: application/json" -d '{"url":"https://example.com"}' | jq -r .task_id)
# 从另一台机器/B 不同 IP 连：
wscat -c "ws://localhost:8000/api/v1/ws/$TASK_ID"
# 期望：连接被关闭（4404），无法读取任务状态
```

---

## 四、Medium 漏洞

### V-05 X-Forwarded-For 信任导致限流绕过

| 项 | 内容 |
|---|---|
| 风险等级 | 🟡 Medium |
| 类型 | 不安全编码方式 / 认证绕过 |
| 位置 | `convert.py:19-23`、`history.py:13-17`（两处 `_get_client_ip`/`_get_ip`） |

**描述**

```python
def _get_client_ip(request):
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()   # 客户端可伪造
    return request.client.host
```

直接信任 `X-Forwarded-For` 第一个值。客户端可在请求头里任意伪造该字段，使每次请求都呈现不同 IP，从而**完全绕过基于 IP 的速率限制**（V-03/V-04 的限流形同虚设）。同理，IP 隔离的历史记录也可被伪造 IP 访问他人数据（若配合 task_id）。

**修复方案**

只有当请求确实经过可信代理时才信任 XFF。配置可信代理链，取最右侧不可信的 IP：

```python
TRUSTED_PROXY_COUNT = int(os.getenv("TRUSTED_PROXY_COUNT", "1"))  # nginx 一层

def _get_client_ip(request):
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        parts = [p.strip() for p in forwarded.split(",")]
        # 从右往左跳过可信代理层数，剩下的最右即是真实客户端
        client_idx = max(0, len(parts) - TRUSTED_PROXY_COUNT - 1)
        return parts[client_idx]
    return request.client.host if request.client else "unknown"
```

或直接用 `request.client.host`（uvicorn 直连）并在 nginx 层 `proxy_set_header X-Real-IP $remote_addr` 取 X-Real-IP。

**修复验证**

```bash
# 伪造不同 XFF 绕过限流
for i in $(seq 1 35); do
  curl -s -o /dev/null -w "%{http_code} " \
    -H "X-Forwarded-For: 1.2.3.$i" \
    -X POST http://localhost:8000/api/v1/convert/file -F "file=@test.txt"
done
# 期望（修复后）：仍触发 429，伪造 XFF 不再生效
```

---

### V-06 错误信息泄露内部细节

| 项 | 内容 |
|---|---|
| 风险等级 | 🟡 Medium |
| 类型 | 敏感信息泄露 |
| 位置 | `services/convert_service.py:82,95,149` |

**描述**

转换失败时，`error_message=str(e)` 把完整异常字符串存入数据库并经 API/WS 返回客户端。异常可能包含：服务器内部文件路径、第三方库版本与内部状态、部分文件内容片段、堆栈细节。这些信息利于攻击者侦察（识别库版本找 CVE、推断目录结构）。

```python
except Exception as e:
    update_task_result(..., error_message=str(e))  # 完整异常泄露
    await ws_manager.send(task_id, "failed", {"error": str(e), ...})
```

**修复方案**

对外返回通用错误，内部日志保留详情：

```python
except Exception as e:
    import logging, traceback
    logging.exception("Conversion failed for task %s", task_id)  # 服务端留全量日志
    safe_msg = "转换失败，请检查文件是否损坏或格式不支持"
    update_task_result(..., error_message=safe_msg)
    await ws_manager.send(task_id, "failed", {"message": safe_msg})
```

对已知异常类型（FileConversionException/UnsupportedFormatException）可返回更具体但仍脱敏的提示。

**修复验证**

```bash
# 上传损坏文件，检查返回的错误信息不含路径/堆栈
echo "garbage" > bad.pdf
curl -s -X POST http://localhost:8000/api/v1/convert/file -F "file=@bad.pdf" | jq .task_id
# 查询任务状态，error_message 应为通用提示，不含 "/app/storage/..." 等路径
```

---

### V-07 docx 转换 XXE / XML 实体扩展 DoS

| 项 | 内容 |
|---|---|
| 风险等级 | 🟡 Medium |
| 类型 | 安全漏洞 / XXE / DoS |
| 位置 | `packages/markitdown/src/markitdown/converter_utils/docx/pre_process.py:4,44,110` |

**描述**

- 第 4 行 `from xml.etree import ElementTree as ET`（**非 defusedxml**），第 44 行 `ET.fromstring()` 解析来自用户 docx 的 oMath 片段。stdlib ET 虽不解析外部实体，但**不防御 billion laughs 实体扩展**，可造成内存耗尽 DoS。
- 第 110 行 `BeautifulSoup(content.decode(), features="xml")` 走 lxml XML parser，lxml 默认 `resolve_entities=True`，存在 XXE 与 DoS 风险。
- 同项目 `omml.py:9` 已用 `defusedxml`，此处遗漏，不一致。

**修复方案**

```python
# pre_process.py
# 替换：from xml.etree import ElementTree as ET
# 改为：
from defusedxml import ElementTree as ET   # 防御实体扩展与 XXE

# BeautifulSoup 的 lxml 解析禁用实体：
from lxml import etree
parser = etree.XMLParser(resolve_entities=False, no_network=True, dtd_validation=False)
# 或改用 features="html.parser"（若语义允许）
```

**修复验证**

```bash
# 构造含 billion laughs 的 docx，上传转换不应导致内存暴涨/崩溃
python -c "
import zipfile, io
# 构造恶意 XML 片段（billion laughs 简化版）
evil = b'<?xml version=\"1.0\"?><!DOCTYPE d [<!ENTITY a \"xxxx...\">]><r>&a;</r>'
# ... 打包成 docx 上传测试
"
```

---

### V-08 WebSocket 无 Origin 校验（CSWSH）

| 项 | 内容 |
|---|---|
| 风险等级 | 🟡 Medium |
| 类型 | 权限缺陷 / Cross-Site WebSocket Hijacking |
| 位置 | `packages/markitdown-web/backend/app/main.py:50-52`、`ws/manager.py:13-17` |

**描述**

WebSocket 端点 `ws.accept()` 前未校验 `Origin` 头。浏览器允许任意页面的 JS 发起 WebSocket 连接（不受同源策略限制 WS 握手）。恶意网站可让受害者浏览器连上本服务 WS，读取任务进度（结合 V-04 的 IDOR 进一步放大）。

**修复方案**

```python
ALLOWED_WS_ORIGINS = {"https://markdown.906100.xyz", "http://localhost:5173"}

@app.websocket("/api/v1/ws/{task_id}")
async def websocket_endpoint(ws: WebSocket, task_id: str):
    origin = ws.headers.get("origin", "")
    if origin not in ALLOWED_WS_ORIGINS:
        await ws.close(code=4403)  # 禁止跨源
        return
    await ws_manager.connect(task_id, ws)
    # ...
```

**修复验证**

```bash
# 伪造非法 Origin 连接应被拒
curl -s -i -N \
  -H "Connection: Upgrade" -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGVzdA==" \
  -H "Origin: https://evil.com" \
  http://localhost:8000/api/v1/ws/some-task-id
# 期望：HTTP 4403 或连接关闭
```

---

### V-09 WebSocket 无连接数限制（DoS）

| 项 | 内容 |
|---|---|
| 风险等级 | 🟡 Medium |
| 类型 | 不安全编码方式 / DoS |
| 位置 | `ws/manager.py:13-17` |

**描述**

`WSManager.connections` 是 `dict[str, list[WebSocket]]`，`connect` 无限制地往 list 里 append。攻击者可对单个 task_id 发起海量 WS 连接，耗尽服务器内存与文件描述符。`send` 时还会遍历所有连接广播，进一步放大开销。

**修复方案**

```python
MAX_CONN_PER_TASK = 5
MAX_TOTAL_CONN = 1000

class WSManager:
    async def connect(self, task_id, ws):
        total = sum(len(v) for v in self.connections.values())
        if total >= MAX_TOTAL_CONN:
            await ws.close(code=1013); return False
        cur = self.connections.get(task_id, [])
        if len(cur) >= MAX_CONN_PER_TASK:
            await ws.close(code=1013); return False
        await ws.accept()
        self.connections.setdefault(task_id, []).append(ws)
        return True
```

并在 main.py 调用处判断返回值，拒绝连接时直接 return。

**修复验证**

```bash
# 对同一 task_id 连 10 次，超过 5 应被拒
for i in $(seq 1 10); do
  wscat -c "ws://localhost:8000/api/v1/ws/$TASK_ID" &
done
# 期望：仅前 5 个连上，其余被 1013 关闭
```

---

## 五、Low 漏洞

### V-10 依赖版本约束不严

| 项 | 内容 |
|---|---|
| 风险等级 | 🟢 Low |
| 类型 | 配置风险 / 第三方依赖 |
| 位置 | `packages/markitdown/pyproject.toml:28,42`（`requests`、`lxml` 无版本下限） |

**描述**

`requests` 与 `lxml` 声明时未设下限，理论上可装到有已知 CVE 的旧版。`lxml` 历史上有多个 XXE/解析相关 CVE。虽 pip 默认装最新（实际安全），但约束不严属配置风险，且在锁文件/离线场景可能装到旧版。

**修复方案**

```toml
"requests>=2.32.0",      # 2.32 修复了若干安全问题
"lxml>=5.3.0",           # 5.3 修复 XXE 相关
```

**修复验证**

```bash
pip show requests lxml | grep Version
# 期望：requests >= 2.32.0，lxml >= 5.3.0
```

---

### V-11 feedback 端点无限流 + 日志注入

| 项 | 内容 |
|---|---|
| 风险等级 | 🟢 Low |
| 类型 | 逻辑漏洞 / 日志注入 |
| 位置 | `packages/markitdown-web/backend/app/api/feedback.py:13-17` |

**描述**

`/api/v1/feedback` 无速率限制，可被高频刷日志。`print(f"[FEEDBACK] page={req.page} message={req.message[:100]}")` 直接拼接用户输入到日志，攻击者可注入换行符伪造日志条目，干扰审计。

**修复方案**

加基础限流；日志输出转义换行；使用 logging 而非 print。

**修复验证**

注入 `\n` 的 page 字段不应在日志产生新行。

---

### V-12 Zip Bomb DoS

| 项 | 内容 |
|---|---|
| 风险等级 | 🟢 Low |
| 类型 | 安全漏洞 / DoS |
| 位置 | `_epub_converter.py:59`、`_zip_converter.py:96`、`converter_utils/docx/pre_process.py:139` |

**描述**

`zipObj.read(name)` 无解压大小上限。恶意高压缩比 zip（如 42.zip）解压可膨胀至 GB 级，耗尽内存。虽然文件上传有 50MB 大小限制（缓解），但仍可构造高压缩比。

**修复方案**

读取前检查 `zipinfo.file_size`，超过阈值（如 100MB）跳过；或用流式读取+累计字节数限制。

**修复验证**

上传高压缩比 zip 转换不应导致内存暴涨。

---

### V-13 重复 `/limits` 路由定义

| 项 | 内容 |
|---|---|
| 风险等级 | 🟢 Low |
| 类型 | 逻辑漏洞 / Bug |
| 位置 | `convert.py:102` 与 `convert.py:152` |

**描述**

`@router.get("/limits")` 定义了两次（102 行与 152 行），第二个会覆盖第一个。虽然功能相同，但属代码缺陷，可能掩盖未来改动不一致。

**修复方案**

删除第 152-155 行的重复定义。

**修复验证**

```bash
grep -n '@router.get("/limits")' convert.py
# 期望：仅 1 行匹配
```

---

### V-14 data: URI 无大小限制

| 项 | 内容 |
|---|---|
| 风险等级 | 🟢 Low |
| 类型 | 配置风险 / DoS |
| 位置 | `packages/markitdown/src/markitdown/_uri_utils.py:50` |

**描述**

`parse_data_uri` 对 `base64.b64decode(data)` 无大小限制，攻击者可传入超大 data URI 耗尽内存。结合 V-01 的 SSRF（convert_uri 接受 data:），可远程触发。

**修复方案**

解码前校验 `len(data)` 上限（如 10MB）。

**修复验证**

超长 data URI 应被拒绝并返回 413。

---

## 六、已修复项独立复核

### R-01 CSP 缺失（已修复 ✅）

- 原问题：Aikido 风险评分 91，`https://markdown.906100.xyz` 无 Content-Security-Policy 头。
- 复核：`frontend/nginx.conf:36` 与 `:77`（静态资源 location）均已声明完整 CSP，且修复了 nginx `add_header` 不继承陷阱。策略合理（`script-src 'self'`，`style-src 'self' 'unsafe-inline'` 配合 React 内联样式）。
- 结论：**已修复，复核通过**。

### R-02 pdfminer.six pickle RCE（已修复 ✅）

- 原问题：`CMapDB._load_data()` 用 `pickle.loads()` 反序列化，恶意 PDF 可加载任意 pickle 导致 RCE。修复版为 20251107。
- 复核：3 处依赖声明均为 `pdfminer.six>=20251230`（> 修复版 20251107）。本地运行环境实际安装 **20260107**（pip 解析最新版），含修复。
- 结论：**已修复，复核通过**。

### R-03 starlette 依赖声明缺陷（已修复 ✅）

- 原问题：`markitdown-mcp` 直接 `import starlette` 但未声明依赖，仅靠 mcp 间接引入。
- 复核：`markitdown-mcp/pyproject.toml:28` 已显式声明 `starlette>=1.0.1`，与 `mcp~=1.8.0`（约束 `starlette>=0.27` 无上限）兼容。实际解析到 1.3.1。
- 结论：**已修复，复核通过**。

---

## 七、未发现的漏洞类型（明示）

经系统扫描，以下类型**未发现可利用问题**：

| 类型 | 结论 |
|---|---|
| 命令注入 | `_exiftool.py` 的 `subprocess.run` 用列表参数 + stdin 传内容，无 `shell=True`，安全 |
| SQL 注入 | 所有 `conn.execute` 均用 `?` 参数化占位符，无字符串拼接 |
| 反序列化 | 无 `pickle.loads`/`yaml.load`/`eval`/`exec`（pdfminer 内部 pickle 已由 R-02 修复） |
| Zip Slip | epub/zip/docx 均用 `BytesIO` 内存处理，无 `extractall` 写盘 |
| 临时文件竞态 | 全仓未用 `tempfile`，中间数据走 `io.BytesIO` |
| 硬编码密钥/Token | grep 未发现 `password=`/`api_key=`/`secret=` 等硬编码凭证 |

---

## 八、修复优先级路线图

| 优先级 | 漏洞 | 建议时限 |
|---|---|---|
| P0 立即 | V-01 SSRF + file:// 任意文件读取 | 24 小时内 |
| P0 立即 | V-02 CORS 全开 + 凭证 | 24 小时内 |
| P1 本周 | V-03 /url 无限流 | 3 天内 |
| P1 本周 | V-04 WebSocket IDOR | 3 天内 |
| P2 本迭代 | V-05 XFF 信任、V-06 错误泄露、V-07 XXE | 1 周内 |
| P2 本迭代 | V-08 WS Origin、V-09 WS 连接数 | 1 周内 |
| P3 后续 | V-10 ~ V-14 | 下个迭代 |

---

## 九、总体验证清单

修复完成后，依次执行以下验证（全部通过即视为本轮审计闭环）：

- [ ] V-01：`file:///etc/passwd`、`http://127.0.0.1`、`http://169.254.169.254` 均返回 400
- [ ] V-02：非法 Origin 不再获得 `Access-Control-Allow-Origin` 反射
- [ ] V-03：连续 35 次 `/url` 触发 429
- [ ] V-04：跨 IP 连 WS 被关闭
- [ ] V-05：伪造 XFF 不再绕过限流
- [ ] V-06：损坏文件转换的错误信息不含内部路径
- [ ] V-07：billion laughs docx 不导致内存暴涨
- [ ] V-08：非法 Origin WS 连接被拒
- [ ] V-09：单 task WS 连接数受限
- [ ] V-10：`pip show requests lxml` 版本达标
- [ ] V-13：`grep "/limits" convert.py` 仅 1 处
- [ ] R-01/R-02/R-03：已修复项保持有效（回归验证）

---

## 十、附录：审计方法说明

1. **静态扫描**：用 ripgrep 全项目扫描危险函数（eval/exec/subprocess/pickle/yaml.load/shell=True）、硬编码密钥、URL 请求、SQL 拼接、路径遍历等模式，排除 node_modules。
2. **深度代码审查**：逐文件审查后端 FastAPI 应用（convert/history/dashboard/feedback/ws/database/rate_limiter/config/main）、核心库转换器（PDF/HTML/URL/exiftool/zip/epub）。
3. **依赖核查**：读取所有 pyproject.toml 的依赖声明，对照 PyPI 版本与已知 CVE。
4. **配置审计**：审查 nginx.conf、Dockerfile、docker-compose.yml、.env.example。
5. **已修复项复核**：独立验证 CSP/pdfminer/starlette 三项历史修复是否仍有效。

本报告基于静态审查，未做动态渗透测试。V-01/V-02 的修复验证命令可在本地运行环境直接执行。
