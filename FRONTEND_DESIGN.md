# MarkItDown 前端适配方案

> 为开源项目 `markitdown-0.1.6` 设计的 Web 前端扩展 | v1.1 | 2026-06-03

---

## 目录

- [一、项目背景与定位](#一项目背景与定位)
- [二、整体架构设计](#二整体架构设计)
- [三、技术选型](#三技术选型)
- [四、Backend API 设计（FastAPI）](#四backend-api-设计fastapi)
- [五、前端页面与组件树](#五前端页面与组件树)
- [六、UX 设计规范](#六ux-设计规范)
- [七、核心功能流程](#七核心功能流程)
- [八、部署架构](#八部署架构)
- [九、分阶段实施计划](#九分阶段实施计划)

---

## 一、项目背景与定位

### 1.1 markitdown 是什么

Microsoft AutoGen 团队开发的轻量级 Python 工具库，将 **PDF / DOCX / XLSX / PPTX / 图片 / 音频 / HTML / EPUB / CSV / ZIP / YouTube / 维基百科** 等 20+ 种格式转换为 **Markdown**，供 LLM 和文本分析管道消费。

### 1.2 前端定位

将 markitdown 从「命令行工具 + Python SDK + MCP 服务」扩展为 **一个可直接在浏览器中使用的 Web 应用**，作为微软 AutoGen 生态的入口级工具。

| 用户类型 | 核心需求 | 典型场景 |
|----------|----------|----------|
| 终端用户 | 拖拽文件 / 粘贴 URL 即时获取 Markdown | 把 PDF 论文转成 MD 喂给 ChatGPT |
| 开发者 | API 调用、批量转换、格式预览、自部署 | CI/CD 流水线集成 |
| 社区贡献者 | 作为 monorepo 新包参与开发 | 贡献新的 Converter 插件 → 前端自动适配 |

### 1.3 产品名称 & 定位

**MarkItDown Playground** — 作为 markitdown monorepo 的第 5 个包 (`packages/markitdown-web/`)

| 维度 | 说明 |
|------|------|
| 包名 | `markitdown-web` |
| npm/PyPI | 不单独发 npm，作为独立目录随 monorepo 发布 |
| 许可证 | MIT（与主项目一致） |
| 上游依赖 | `markitdown>=0.1.6`（核心库）、`markitdown-mcp`（MCP 服务可选集成） |

### 1.4 与现有架构的集成点

```
packages/
├── markitdown/              ← 核心转换库 (Python SDK)
│   └── src/markitdown/
│       ├── _markitdown.py   ← MarkItDown 类 (前端后端直接 import)
│       ├── _base_converter.py ← DocumentConverter 基类
│       └── ...
├── markitdown-mcp/          ← MCP 服务 (已有 HTTP 模式)
│   └── src/markitdown_mcp/
│       └── __main__.py      ← markitdown-mcp --http → :3001
├── markitdown-ocr/          ← OCR 插件
├── markitdown-sample-plugin/ ← 示例插件
└── markitdown-web/           ← 🆕 本方案 (React + FastAPI)
    ├── frontend/             ← Vite + React SPA
    ├── backend/              ← FastAPI, import markitdown SDK
    └── README.md
```

两个后端方案（可共存）：
- **独立 FastAPI**：直接 `from markitdown import MarkItDown`，完整 Web 功能
- **复用 MCP**：前端可选对接已有 `markitdown-mcp --http` 的 `/mcp` 端点，适合已有 MCP 部署的用户

---

## 二、整体架构设计

```
┌─────────────────────────────────────────────────┐
│                    Frontend                      │
│         React 19 + Vite + Tailwind CSS 4        │
│              (SPA, 部署于 Nginx)                  │
└────────────────────┬────────────────────────────┘
                     │ REST API (JSON)
                     │ WebSocket (进度推送)
┌────────────────────▼────────────────────────────┐
│                   Backend                        │
│              FastAPI (Python 3.13)               │
│  ┌──────────────────────────────────────────┐   │
│  │         MarkItDownConvertService          │   │
│  │  (封装 markitdown SDK + 文件管理 + 缓存)   │   │
│  └──────────────────────────────────────────┘   │
│  ┌──────────┐ ┌──────────┐ ┌───────────────┐   │
│  │ 文件存储  │ │ 转换队列  │ │  历史记录 DB   │   │
│  │ (本地FS) │ │ (内存队列)│ │  (SQLite)     │   │
│  └──────────┘ └──────────┘ └───────────────┘   │
└─────────────────────────────────────────────────┘
```

### 2.1 关键架构决策

| 决策项 | 选择 | 理由 |
|--------|------|------|
| **前后端通信** | REST + WebSocket | REST 用于 CRUD，WebSocket 推送转换进度 |
| **文件传输** | multipart/form-data 直传 | 简单直接，无需分片上传（文件通常 < 50MB） |
| **URL 转换** | 后端 fetch 后转换 | 避免前端 CORS 问题，统一错误处理 |
| **结果缓存** | 文件系统 + 临时目录 | 转换结果保留 24h，避免重复计算 |
| **认证** | Phase 1 无认证，Phase 2 可选 API Key | MVP 快速上线，后续按需添加 |

---

## 三、技术选型

### 3.1 Frontend

| 技术 | 版本 | 用途 |
|------|------|------|
| **React** | 19.x | UI 框架 |
| **Vite** | 6.x | 构建工具 |
| **Tailwind CSS** | 4.x | 样式方案 |
| **React Router** | 7.x | 客户端路由 |
| **Zustand** | 5.x | 轻量状态管理 |
| **React Query (TanStack)** | 5.x | 服务端状态 + 缓存 |
| **CodeMirror 6** | — | Markdown 编辑器/预览 |
| **react-dropzone** | — | 拖拽上传 |
| **react-hot-toast** | — | 非侵入式通知 |
| **Lucide React** | — | 图标库 |
| **i18next** | — | 国际化（中/英） |

### 3.2 Backend

| 技术 | 版本 | 用途 |
|------|------|------|
| **FastAPI** | 0.115+ | Web 框架 |
| **markitdown** | 0.1.6 | 核心转换引擎 |
| **uvicorn** | — | ASGI 服务器 |
| **SQLite + aiosqlite** | — | 转换记录持久化 |
| **python-multipart** | — | 文件上传解析 |
| **websockets** | — | WebSocket 支持 |

---

## 四、Backend API 设计（FastAPI）

### 4.1 API 路由表

```
POST   /api/v1/convert/file        # 上传文件转换
POST   /api/v1/convert/url         # URL 转换
GET    /api/v1/convert/{task_id}   # 查询转换状态/结果
GET    /api/v1/convert/{task_id}/download  # 下载 Markdown 文件
WS     /api/v1/ws/{task_id}        # WebSocket 进度推送
GET    /api/v1/history             # 转换历史（分页）
DELETE /api/v1/history/{task_id}   # 删除历史记录
GET    /api/v1/formats             # 支持的格式列表
GET    /api/v1/health              # 健康检查
```

### 4.2 核心接口详设

#### 4.2.1 上传文件转换

```
POST /api/v1/convert/file
Content-Type: multipart/form-data

Body:
  file: (binary)           # 必需，最大 50MB
  output_type: "raw"       # 可选，"raw" | "download"
  llm_enabled: false       # 可选，是否启用 LLM 图片描述
  llm_model: "gpt-4o"      # 可选，LLM 模型名

Response 202:
{
  "task_id": "uuid",
  "status": "processing",
  "filename": "report.pdf",
  "file_size": 1048576,
  "detected_format": "pdf"
}
```

#### 4.2.2 URL 转换

```
POST /api/v1/convert/url
Content-Type: application/json

Body:
{
  "url": "https://example.com/doc.pdf",
  "output_type": "raw",
  "llm_enabled": false
}

Response 202:
{
  "task_id": "uuid",
  "status": "processing",
  "source_url": "https://example.com/doc.pdf"
}
```

#### 4.2.3 查询转换状态

```
GET /api/v1/convert/{task_id}

Response 200:
{
  "task_id": "uuid",
  "status": "completed",        // "processing" | "completed" | "failed"
  "filename": "report.pdf",
  "file_size": 1048576,
  "detected_format": "pdf",
  "markdown_preview": "# Report\n...",  // 前 5000 字符预览
  "markdown_length": 25000,
  "created_at": "2026-06-03T12:00:00Z",
  "completed_at": "2026-06-03T12:00:02Z",
  "error_message": null
}
```

#### 4.2.4 WebSocket 进度推送

```
WS /api/v1/ws/{task_id}

Server → Client 消息:
{"event": "started",      "message": "开始转换..."}
{"event": "detecting",    "message": "检测文件类型: PDF"}
{"event": "converting",   "message": "正在提取文本..."}
{"event": "progress",     "percent": 60, "message": "处理第 3/5 页"}
{"event": "completed",    "task_id": "uuid", "length": 25000}
{"event": "failed",       "error": "不支持的文件格式"}
```

#### 4.2.5 获取支持的格式

```
GET /api/v1/formats

Response 200:
{
  "formats": [
    {
      "category": "文档",
      "extensions": [".pdf", ".docx", ".xlsx", ".xls", ".pptx"],
      "description": "Office 文档 & PDF",
      "icon": "file-text"
    },
    {
      "category": "图片",
      "extensions": [".jpg", ".jpeg", ".png"],
      "description": "图片 (含 EXIF + LLM 描述)",
      "icon": "image"
    },
    {
      "category": "网页",
      "extensions": [".html", ".htm"],
      "urls": ["YouTube", "Wikipedia", "Bing Search"],
      "icon": "globe"
    },
    {
      "category": "其他",
      "extensions": [".csv", ".json", ".epub", ".ipynb", ".zip", ".msg", ".rss"],
      "description": "电子书 / 数据 / 邮件 / 归档",
      "icon": "file"
    }
  ],
  "total_count": 20,
  "max_file_size_mb": 50
}
```

### 4.3 Backend 项目结构

```
packages/markitdown-web/
├── frontend/                        # Vite + React SPA
│   ├── src/
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── pages/                  # 路由页面
│   │   ├── components/             # 可复用组件
│   │   ├── hooks/                  # 自定义 Hooks
│   │   ├── stores/                 # Zustand stores
│   │   ├── api/                    # API 调用层
│   │   └── i18n/                   # 国际化资源
│   ├── vite.config.ts
│   ├── tailwind.config.ts
│   └── package.json
├── backend/                         # FastAPI 后端
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                 # FastAPI 应用入口
│   │   ├── config.py               # 配置管理
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── convert.py          # 转换相关路由
│   │   │   ├── history.py          # 历史记录路由
│   │   │   └── formats.py          # 格式列表路由
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   └── convert_service.py  # from markitdown import MarkItDown
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── task.py             # 转换任务数据模型
│   │   │   └── schemas.py          # Pydantic 请求/响应模型
│   │   ├── db/
│   │   │   ├── __init__.py
│   │   │   └── database.py         # SQLite 初始化 + CRUD
│   │   └── ws/
│   │       ├── __init__.py
│   │       └── manager.py          # WebSocket 连接管理
│   ├── storage/                     # 上传文件 + 转换结果
│   │   ├── uploads/                # 原始文件 (24h TTL)
│   │   └── results/                # Markdown 结果 (24h TTL)
│   ├── pyproject.toml              # Hatchling build（对齐主项目）
│   └── Dockerfile
├── nginx/
│   └── nginx.conf                   # 反向代理配置
├── docker-compose.yml               # 一键部署
└── README.md                        # 对齐 monorepo README 风格
```

### 4.4 核心服务伪代码

```python
# convert_service.py
from markitdown import MarkItDown
import asyncio

class ConvertService:
    def __init__(self):
        self.md = MarkItDown()  # 单例，内置转换器已注册
        self.tasks: dict[str, Task] = {}

    async def convert_file(self, file_path: str, task_id: str) -> Task:
        task = self.tasks[task_id]
        task.status = "processing"

        # 可选：异步执行，避免阻塞
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self.md.convert_local(file_path)
        )

        task.status = "completed"
        task.markdown = result.text_content
        task.title = result.title
        return task

    async def convert_url(self, url: str, task_id: str) -> Task:
        task = self.tasks[task_id]
        task.status = "processing"

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self.md.convert_uri(url)
        )

        task.status = "completed"
        task.markdown = result.text_content
        return task
```

---

## 五、前端页面与组件树

### 5.1 路由结构

```
/                       → 首页 (转换入口)
/history                → 转换历史
/result/:taskId         → 转换结果详情
/help                   → 帮助中心 (侧边抽屉，全局可用)
```

### 5.2 组件树

```
<App>
├── <Layout>
│   ├── <Header>                           # 顶部导航栏
│   │   ├── <Logo />                       # MID Web 标志
│   │   ├── <NavMenu />                    # 导航链接
│   │   ├── <ThemeToggle />                # 亮/暗模式切换
│   │   └── <HelpButton />                 # 帮助中心入口
│   │
│   ├── <main>                             # 路由内容区
│   │   ├── <HomePage>                     # 首页 (Route: /)
│   │   │   ├── <HeroSection>              # 标题 + 描述
│   │   │   ├── <ConversionPanel>          # 核心转换面板
│   │   │   │   ├── <TabBar>               # 上传文件 / 粘贴URL
│   │   │   │   ├── <FileDropZone>         # 拖拽上传区
│   │   │   │   │   ├── <FormatBadges />   # 支持的格式图标
│   │   │   │   │   ├── <DropIndicator />  # 拖拽高亮
│   │   │   │   │   └── <FilePreview />    # 已选文件信息
│   │   │   │   ├── <UrlInput>             # URL 输入区
│   │   │   │   │   └── <UrlValidator />   # URL 格式校验
│   │   │   │   ├── <OptionsPanel>         # 高级选项 (可折叠)
│   │   │   │   │   ├── <LLMToggle />      # LLM 图片描述开关
│   │   │   │   │   └── <ModelSelect />    # LLM 模型选择
│   │   │   │   └── <ConvertButton />      # 开始转换按钮
│   │   │   ├── <FormatShowcase>           # 支持格式展示区
│   │   │   │   └── <FormatCard /> × N     # 格式卡片
│   │   │   └── <RecentConversions>        # 最近转换(首页快捷入口)
│   │   │
│   │   ├── <HistoryPage>                  # 历史页 (Route: /history)
│   │   │   ├── <HistoryFilters />         # 格式/状态筛选
│   │   │   ├── <HistoryList />            # 转换记录列表
│   │   │   │   └── <HistoryItem /> × N    # 单条记录
│   │   │   └── <Pagination />             # 分页
│   │   │
│   │   └── <ResultPage>                   # 结果页 (Route: /result/:taskId)
│   │       ├── <ResultHeader />           # 文件名 + 元信息
│   │       ├── <ResultToolbar />          # 复制/下载/分享
│   │       ├── <ResultViewer>             # 双栏布局
│   │       │   ├── <MarkdownPreview />    # 渲染后的 MD 预览
│   │       │   └── <MarkdownSource />     # 原始 MD 源码
│   │       └── <ConversionInfo />         # 转换详情 (格式/耗时/大小)
│   │
│   ├── <Footer />                         # 页脚
│   │
│   └── <HelpDrawer>                       # 全局侧边抽屉
│       ├── <HelpSearch />                 # 帮助搜索
│       ├── <HelpNav />                    # 帮助目录
│       └── <HelpContent />                # 帮助内容
│
├── <ToastContainer />                     # 全局通知 (react-hot-toast)
└── <SkeletonLoader />                     # 骨架屏 (全局可用)
```

### 5.3 关键组件状态设计

#### FileDropZone 状态机

```
idle → dragging → validating → ready → uploading → processing → done / error
                                       │
                                       └── invalid (文件类型/大小不符)
```

#### ConversionPanel 状态

```
empty (无文件/无URL)
  → ready (文件已选/URL已填)
    → submitting (点击转换，等待 202)
      → processing (WebSocket 进度推送)
        → completed (跳转 ResultPage)
        → failed (显示错误信息)
```

---

## 六、UX 设计规范

### 6.1 设计原则

| 原则 | 实施 |
|------|------|
| **非侵入式** | 无弹窗引导、无模态对话框；提示用 toast + 侧边抽屉 |
| **即时反馈** | 拖拽高亮、上传进度条、骨架屏替代空白 loading |
| **安全优先** | 覆盖确认用危险色 + 二次确认；删除操作默认为否 |
| **渐进式复杂** | 默认隐藏高级选项，折叠在可展开面板中 |
| **移动端友好** | 响应式设计，移动端 Tab → 全屏步骤流 |

### 6.2 骨架屏 (Skeleton Screen)

所有异步加载区域使用骨架屏而非 spinner：

```tsx
// 转换过程中，ResultPage 的骨架屏
<SkeletonLoader>
  <SkeletonLine width="60%" height="32px" />       // 标题
  <SkeletonLine width="40%" height="16px" />       // 元信息
  <SkeletonBlock height="400px" className="mt-4" /> // Markdown 预览区
</SkeletonLoader>
```

### 6.3 非侵入式交互规范

| 场景 | 方案 | 禁止 |
|------|------|------|
| 首次使用引导 | Footer 固定提示条 + 「了解更多」链接到 HelpDrawer | ❌ 全屏弹窗、遮罩引导 |
| 功能更新通知 | Header 下方 banner，可关闭 | ❌ 首次访问弹窗 |
| 错误提示 | Toast 右上角 + 页面内 inline error | ❌ alert() / confirm() |
| 帮助入口 | Header 右侧 `?` 图标 → 右侧滑出抽屉 | ❌ 独立 /help 页面 |
| 删除确认 | 按钮变红 + 内联确认文字「确定删除？」+ 确认按钮 | ❌ window.confirm() |
| 反馈收集 | Footer 固定链接 → 外部表单 | ❌ 页面内嵌反馈弹窗 |

### 6.4 覆盖确认规范

```tsx
// HistoryItem 删除操作 — 安全优先模式
const [confirmDelete, setConfirmDelete] = useState(false);

<button
  className={confirmDelete
    ? "bg-red-600 hover:bg-red-700 text-white"  // 危险色
    : "text-gray-500 hover:text-red-600"         // 默认弱化
  }
  onClick={() => {
    if (!confirmDelete) {
      setConfirmDelete(true);    // 第一次点击：进入确认态
      setTimeout(() => setConfirmDelete(false), 5000); // 5s 自动取消
    } else {
      handleDelete();            // 第二次点击：执行删除
    }
  }}
>
  {confirmDelete ? "⚠️ 确认删除？" : "删除"}
</button>
```

### 6.5 色彩系统

| Token | Light | Dark | 用途 |
|-------|-------|------|------|
| `--color-primary` | `#2563EB` | `#60A5FA` | 主操作按钮、链接 |
| `--color-success` | `#16A34A` | `#4ADE80` | 转换成功、完成态 |
| `--color-warning` | `#D97706` | `#FBBF24` | 大文件警告、格式提醒 |
| `--color-danger` | `#DC2626` | `#F87171` | 删除确认、错误态 |
| `--color-surface` | `#FFFFFF` | `#1E1E2E` | 卡片背景 |
| `--color-bg` | `#F8FAFC` | `#11111B` | 页面背景 |

### 6.6 响应式断点

| Breakpoint | 宽度 | 布局变化 |
|------------|------|----------|
| Mobile | < 640px | 单列，全宽卡片，Tab 变步骤流 |
| Tablet | 640-1024px | 双列 format showcase |
| Desktop | > 1024px | 结果页双栏并排 (预览 + 源码) |

---

## 七、核心功能流程

### 7.1 文件上传转换流程

```
用户操作                    前端                        后端
─────────                  ──────                      ──────
拖拽/点击选择文件
    │
    ├──→ 文件类型校验 ←── /api/v1/formats 缓存
    │    (扩展名 + MIME)
    │
    ├──→ 文件大小校验
    │    (>50MB 拒绝)
    │
    ├──→ 显示 FilePreview
    │    (文件名/大小/类型图标)
    │
    ├──→ 点击「转换」
    │       │
    │       ├──→ POST /api/v1/convert/file ──→ 接收文件
    │       │    (multipart)                  存储到 storage/uploads/
    │       │                                 创建 task 记录
    │       │                                 返回 202 + task_id
    │       │                                       │
    │       ├──→ WebSocket 连接 ──────────────→ WS 连接建立
    │       │    /api/v1/ws/{task_id}          推送 "started"
    │       │                                       │
    │       ├── 骨架屏渲染                           ├── Magika 检测文件类型
    │       │                                       │   推送 "detecting"
    │       │                                       │
    │       │                                       ├── 选择对应 Converter
    │       │                                       │   推送 "converting"
    │       │                                       │
    │       ├── 进度条更新 ←── "progress" ─────────┤
    │       │                                       │
    │       │                                       ├── 转换完成
    │       │                                       │   清理临时文件
    │       │                                       │   存储结果 Markdown
    │       │                                       │
    │       ├── 跳转 ResultPage ←── "completed" ───┤
    │       │    /result/{task_id}
    │       │
    │       └── Markdown 预览渲染
    │           双栏 (预览 + 源码)
```

### 7.2 URL 转换流程

```
用户操作                    前端                        后端
─────────                  ──────                      ──────
粘贴 URL
    │
    ├──→ URL 格式校验
    │    (http/https/data/file)
    │
    ├──→ 智能识别
    │    (youtube.com? → 显示 YouTube 图标)
    │    (wikipedia.org? → 显示 Wiki 图标)
    │
    ├──→ 点击「转换」
    │       │
    │       ├──→ POST /api/v1/convert/url ──→ requests.get(url)
    │       │    {url, llm_enabled}           检测 Content-Type
    │       │                                 下载 + 转换
    │       │                                 返回 202 + task_id
    │       │
    │       └──→ [同上 WebSocket 流程]
```

### 7.3 转换历史流程

```
/history
    │
    ├──→ GET /api/v1/history?page=1&limit=20&format=pdf
    │
    ├── 渲染 HistoryList
    │   └── HistoryItem 显示:
    │       - 格式图标 + 文件名
    │       - 转换时间 (相对时间 + 绝对时间 tooltip)
    │       - 文件大小 / Markdown 长度
    │       - 状态标签 (completed/failed)
    │       - 操作: 查看 / 下载 / 删除
    │
    ├── 点击「查看」→ 跳转 /result/{task_id}
    │
    ├── 点击「下载」→ GET /api/v1/convert/{task_id}/download
    │                 触发浏览器下载 .md 文件
    │
    └── 点击「删除」→ 二次确认 (危险色) → DELETE
```

---

## 八、部署架构

### 8.1 生产部署

```
┌──────────────────────────────────┐
│         Nginx (反向代理)          │
│  /api/* → fastapi:8000           │
│  /ws/*  → fastapi:8000           │
│  /*     → /usr/share/nginx/html  │  ← Vite build 产物
└────────────┬─────────────────────┘
             │
    ┌────────▼────────┐
    │  FastAPI :8000   │
    │  (Docker)        │
    │  ├─ uvicorn      │
    │  ├─ markitdown   │
    │  └─ storage/     │
    └─────────────────┘
```

### 8.2 docker-compose.yml

```yaml
version: "3.9"
services:
  nginx:
    image: nginx:alpine
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx/nginx.conf:/etc/nginx/nginx.conf
      - ./frontend/dist:/usr/share/nginx/html
    depends_on:
      - backend

  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    environment:
      - STORAGE_DIR=/app/storage
      - MAX_FILE_SIZE_MB=50
      - RESULT_TTL_HOURS=24
      - EXIFTOOL_PATH=/usr/bin/exiftool
    volumes:
      - mid_storage:/app/storage

volumes:
  mid_storage:
```

### 8.3 Nginx 配置要点

```nginx
server {
    listen 80;
    server_name mid.example.com;

    # 文件上传大小限制
    client_max_body_size 55M;

    # API 代理
    location /api/ {
        proxy_pass http://backend:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    # WebSocket 代理
    location /api/v1/ws/ {
        proxy_pass http://backend:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }

    # 静态前端
    location / {
        root /usr/share/nginx/html;
        try_files $uri $uri/ /index.html;
    }
}
```

---

## 九、分阶段实施计划

### Phase 1 — 核心 MVP（2-3 天）

```
目标：能上传文件/粘贴URL，看到 Markdown 结果
```

| # | 任务 | 产出 |
|---|------|------|
| 1 | FastAPI 项目骨架搭建 | `backend/app/main.py` 可启动 |
| 2 | `ConvertService` 封装 markitdown | 单文件转换跑通 |
| 3 | `POST /api/v1/convert/file` | 上传 PDF → Markdown |
| 4 | `POST /api/v1/convert/url` | URL → Markdown |
| 5 | `GET /api/v1/convert/{task_id}` | 查询结果 |
| 6 | Vite + React + Tailwind 项目初始化 | 前端骨架 |
| 7 | `FileDropZone` + `UrlInput` 组件 | 首页可交互 |
| 8 | `ResultPage` 单栏 Markdown 预览 | 看到结果 |
| 9 | Docker Compose 一键部署 | 本地跑通全链路 |

### Phase 2 — UX 打磨（2-3 天）

```
目标：体验达到可公开展示水平
```

| # | 任务 | 产出 |
|---|------|------|
| 1 | 骨架屏 (Skeleton) 替换 spinner | 转换中不再空白 |
| 2 | WebSocket 实时进度推送 | 进度条 + 状态文字 |
| 3 | ResultPage 双栏布局 (预览+源码) | CodeMirror 集成 |
| 4 | 暗色模式 (Tailwind dark:) | 完整 dark mode |
| 5 | 响应式适配 | 手机可用 |
| 6 | `HistoryPage` + 本地历史记录 | 转换记录可查 |
| 7 | 复制/下载 Markdown | 结果可带走 |
| 8 | Toast 通知系统 | 非侵入式反馈 |

### Phase 3 — 增强功能（2-3 天）

```
目标：功能完整，覆盖边缘场景
```

| # | 任务 | 产出 |
|---|------|------|
| 1 | LLM 图片描述集成 | PPTX/图片转换更智能 |
| 2 | 批量文件转换 | 一次上传多个文件 |
| 3 | ZIP 内文件预览 (转换前) | 选择 ZIP 内具体文件 |
| 4 | 历史搜索 + 筛选 | 快速找回之前的转换 |
| 5 | HelpDrawer 帮助中心 | 非侵入式文档 |
| 6 | 转换结果对比 (diff) | 对比原始 vs 转换后差异 |
| 7 | 格式支持列表页 `/formats` | 展示所有支持格式 |
| 8 | i18n 国际化 (中/英) | 双语切换 |

### Phase 4 — 部署与运营（1-2 天）

```
目标：生产可用
```

| # | 任务 | 产出 |
|---|------|------|
| 1 | Nginx 反向代理配置 | 生产级 nginx.conf |
| 2 | docker-compose 生产配置 | 一键部署 |
| 3 | 域名 + HTTPS (Let's Encrypt) | 安全访问 |
| 4 | 健康检查 + 日志 | 可观测性 |
| 5 | 速率限制 | 防止滥用 |
| 6 | SEO meta + OG tags | 搜索引擎友好 |
| 7 | 部署文档 (README-Deploy.md) | 运维手册 |

---

## 附录 A：monorepo 集成规范

### A.1 遵循现有项目 Conventions

| 项目规范 | 本方案对应实现 |
|----------|--------------|
| **包管理** | Hatcheling (`hatchling.build`) 用于 backend，Vite 用于 frontend |
| **Python 版本** | `>=3.10`（与核心库一致） |
| **许可证** | MIT，SPDX 文件头 |
| **可选依赖分组** | `markitdown-web[full]` 包含全部后端依赖 |
| **Docker 支持** | 沿用项目根 `Dockerfile` 的 `python:3.13-slim-bullseye` 基础镜像 + ffmpeg + exiftool |
| **测试框架** | pytest（backend）、Vitest（frontend） |
| **README 风格** | 对齐 `packages/markitdown-mcp/README.md` 的格式 |

### A.2 上游 API 稳定性保障

前端后端直接 import markitdown SDK，需要关注的核心 API（均为稳定公开接口）：

```python
from markitdown import MarkItDown           # 核心类
from markitdown import DocumentConverterResult  # 转换结果
from markitdown import UnsupportedFormatException  # 错误处理
from markitdown import FileConversionException
```

### A.3 贡献指南

- 新增 Converter 在核心库注册后，前端 `GET /api/v1/formats` 通过反射自动发现
- UI 新增格式卡片只需在 `formatRegistry.ts` 中添加一条配置
- 所有 PR 需附带前端测试（Vitest）+ 后端测试（pytest） |

---

## 附录 B：前端项目初始化命令参考

```bash
# === 在 packages/markitdown-web/ 目录下 ===

# 1. 创建 Vite + React + TypeScript 前端
cd packages/markitdown-web
npm create vite@latest frontend -- --template react-ts
cd frontend

# 安装核心依赖
npm install react-router-dom zustand @tanstack/react-query
npm install react-dropzone react-hot-toast lucide-react
npm install @codemirror/view @codemirror/state @codemirror/lang-markdown
npm install @uiw/react-codemirror @uiw/react-markdown-preview

# 安装 Tailwind CSS v4
npm install tailwindcss @tailwindcss/vite

# 安装 i18n
npm install i18next react-i18next

# 开发依赖
npm install -D @types/react @types/react-dom
npm install -D vitest @testing-library/react  # 测试

# 2. 创建 FastAPI 后端（从 monorepo 根目录用 pip install -e）
cd ../backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# 安装核心库（本地开发模式）
pip install -e ../../markitdown[all]

# 安装 Web 后端依赖
pip install fastapi uvicorn[standard] python-multipart aiosqlite websockets
pip install pytest httpx  # 测试
```

---

> **文档版本**: v1.0 | **作者**: WorkBuddy | **最后更新**: 2026-06-03
