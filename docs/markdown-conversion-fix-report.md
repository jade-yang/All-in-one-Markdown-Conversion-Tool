# Markdown 转换工具可靠性修复报告

分支：`jade-yang/markdown-conversion-fix`（仅本地提交，未 push / PR / 合并 / 部署）

## 一、发现的问题与根因

### P0.1 URL 抓取
- 原下载实现缺少浏览器兼容请求头，部分站点（如 markdownguide.org）拒绝默认 UA；重定向逐跳校验不完整，压缩响应（gzip/deflate）与大响应处理缺失；超时/错误被包装为普通异常，前端拿不到可区分的错误码。
- Windows 下响应关闭顺序问题会触发 `WinError 10038`。
- 根因：抓取层未统一为“逐跳 SSRF 校验 + 超时/大小限制 + 明确错误分类”的实现。

### P0.2 Markdown 完整性
- 原 HTML 转换直接转换整页，导航、页脚、广告、Cookie 提示混入正文；相对链接/图片地址未基于最终 URL 或 `<base href>` 解析；缺少标题时不会补齐 H1；编码依赖默认猜测。
- Wikipedia 页面结构变化时，仅依赖 `mw-content-text` 的专用解析容易失败或漏掉正文。
- 根因：HTML 转换缺少内容主体选择、噪声过滤、URL 解析与编码回退；Wikipedia 转换无通用解析兜底。

### P0.3 统一错误处理
- 后端失败时仅保存一条通用错误信息，没有错误码、失败阶段、HTTP 状态与耗时；worker 子进程错误仅返回非结构化文本；URL 失败时前端只能提示笼统“转换失败”；日志缺少失败 URL、错误阶段与堆栈。
- 根因：核心下载异常、worker 协议、服务层持久化与 API schema 之间没有统一的错误模型。

### P0.4 Wikipedia 检测与实际执行不一致
- 前端按 URL 提示“检测到 Wikipedia”，但后端专用解析失败时没有通用解析回退；检测逻辑（`wikipedia.org` 域名判断）与后端判断不一致。
- 根因：前后端各自判断、转换器缺少 fallback。

### P1 UI
- 顶部账号按钮显示租户/工作区名称（英文 “Word” 易与输出格式混淆），下拉菜单在路由切换后不自动关闭。
- 历史记录状态样式区分弱，缺少输出格式、网页标题/来源域名、失败原因；部分格式显示为 `?`。
- 仪表盘小时柱状图可读性差（时间桶不连续、无刻度/悬停信息）。
- 缺少隐私说明页面；文案存在“本地处理”等不准确描述；语言切换按钮未明确显示将切换到的语言。

### P1 文件上传
- 前端未校验类型/大小/批量上限（仅依赖文件选择器），批量上传中单个失败会中断整批且没有失败明细。
- 后端已有签名校验、50MB 流式限额、24 种扩展名白名单与配额限制；但图片/音频在未安装 exiftool 且无 LLM 时只能返回空内容，前端文案此前声称完整支持，存在能力表述不一致。
- 根因：前后端约束未对齐，文案未区分“元数据提取”格式。

### P2 安全与稳定
- 通过本轮审计确认并保留/强化：内网与保留地址拦截、逐跳重定向校验、DNS 固定、上传类型伪装校验、大小/归档条目限制、临时文件清理、租户隔离、限流与 TTL 清理；本轮补充了失败路径的结构化日志与测试覆盖，未发现需要降低安全策略的冲突。

## 二、修改文件

### markitdown 核心
- `packages/markitdown/src/markitdown/_safe_http.py`
- `packages/markitdown/src/markitdown/converters/_markdownify.py`
- `packages/markitdown/src/markitdown/converters/_html_converter.py`
- `packages/markitdown/src/markitdown/converters/_wikipedia_converter.py`
- `packages/markitdown/tests/_test_vectors.py`（更新 Wikipedia 绝对链接断言，匹配新 URL 解析行为）
- 新增 `packages/markitdown/tests/test_html_wikipedia_conversion.py`

### 后端
- `packages/markitdown-web/backend/app/errors.py`
- `packages/markitdown-web/backend/app/services/conversion_worker.py`
- `packages/markitdown-web/backend/app/services/conversion_worker_server.py`
- `packages/markitdown-web/backend/app/services/convert_service.py`
- `packages/markitdown-web/backend/app/db/database.py`
- `packages/markitdown-web/backend/app/models/schemas.py`
- `packages/markitdown-web/backend/app/api/convert.py`
- 新增 `packages/markitdown-web/backend/tests/test_conversion_reliability.py`
- 新增 `packages/markitdown-web/backend/tests/test_upload_conversion_formats.py`

### 前端
- 页面：`App.tsx`、`pages/HomePage.tsx`、`pages/HistoryPage.tsx`、`pages/ResultPage.tsx`、`pages/DashboardPage.tsx`
- 新增 `pages/PrivacyPage.tsx`
- 组件：`components/UserMenu.tsx`、`FileDropZone.tsx`、`UrlInput.tsx`、`LanguageToggle.tsx`、`Layout.tsx`、`HelpDrawer.tsx`、`FAQAccordion.tsx`
- 其他：`api/client.ts`、`types/index.ts`、`utils/url.ts`、`i18n/locales/zh.json`、`i18n/locales/en.json`

## 三、各项修复

### P0.1 抓取
- `SafeHttpDownloader`：浏览器兼容 UA、gzip/deflate 流式解压、响应大小上限、重定向逐跳校验、DNS 固定、延迟关闭修复 Windows `WinError 10038`。
- 明确错误分类与阶段（validate/dns/fetch/redirect）。

### P0.2 Markdown 完整性
- HTML 转换：选择 `main` / 最大 `article` / `body` 正文主体；移除 nav/footer/aside/form/广告/Cookie/分享等噪声；解析 `<base href>` 与最终 URL，把相对链接/图片转为绝对 URL；自动检测编码；无 H1 时用页面标题补 `# 标题`；保留原有 H1 不重复插入；递归深度异常回退。
- Wikipedia 转换：严格校验 `wikipedia.org` 主机名；清理编辑链接、导航框等；优先 `mw-content-text`，缺失或为空时自动回退通用正文提取，再回退 `body`。
- Markdownify：支持 `base_url`，链接与图片地址解析为绝对 URL。
- 同步更新前端检测规则（`utils/url.ts`），与后端一致；检测提示说明“专用解析失败时自动回退通用网页解析”。

### P0.3 错误处理
- 新错误码：`INVALID_URL`、`URL_BLOCKED`、`DNS_FAILED`、`FETCH_TIMEOUT`、`FETCH_FAILED`、`HTTP_401`、`HTTP_403`、`HTTP_404`、`HTTP_429`、`HTTP_ERROR`、`UNSUPPORTED_ENCODING`、`RESPONSE_TOO_LARGE`、`EMPTY_CONTENT`、`CONVERT_FAILED`、`UNSUPPORTED_TYPE`、`RESOURCE_LIMIT`、`ARCHIVE_LIMIT`、`CONVERSION_TIMEOUT`、`WORKER_BUSY`。
- 统一结构：`error`（用户安全文案）、`error_code`、`error_stage`、`http_status`、`retryable`。
- worker 子进程返回结构化错误详情与 traceback；worker server 以 422 结构化 detail 返回；客户端还原为 `ConversionError`。
- 服务层记录：任务 ID、来源类型、失败 URL/文件名、错误码、失败阶段、HTTP 状态、耗时、异常类型与完整堆栈（`exc_info=True`），不向用户暴露路径、堆栈或内部异常文本。
- 数据库与 API 持久化/返回 `error_code`、`error_stage`、`http_status`、`duration_ms`、`page_title`；兼容旧表自动迁移。
- 前端结果页/历史页展示错误码、失败阶段、HTTP 状态、耗时、重试建议，以及加载失败重试卡片。

### P0.4 Wikipedia
- 前后端使用一致的严格域名检测；后端专用解析失败自动回退通用解析；本地 fixture 测试覆盖正文提取与回退路径。

### P1 UI
- 顶部账号按钮显示用户显示名/邮箱，不再显示 “Word” 租户名；下拉菜单随路由变化自动关闭。
- 历史页区分成功/失败/处理中徽标，显示来源格式、输出格式（Markdown）、网页标题或域名、失败原因/错误码/阶段。
- 仪表盘小时图改为连续 24 个小时桶，增加网格线、悬停提示、峰值/总量、选择性横轴刻度与最小柱高。
- 新增 `/privacy` 隐私页，说明服务端隔离转换、登录与工作区隔离、上传约 1 小时/结果与历史 24 小时/超时任务 6 小时清理、安全校验与用户安全错误提示。
- 语言切换按钮明确显示“切换到 English / 切换到中文”；修复 Ctrl+L 实际切换行为；更新文案去除“本地处理”等不准确描述。
- 更新图片/音频能力文案为“仅提取元数据”，与后端实际能力一致。

### P1 文件上传
- 前端：扩展名白名单 24 种、单文件 50MB、去重、单批最多 20 个校验与提示；批量上传逐文件捕获错误并展示失败明细。
- 后端：保留 24 种扩展名校验、50MB 流式限额、签名/容器结构校验、配额限制、临时文件原子替换与清理。
- 实际转换验证：PDF、DOCX、XLSX、XLS、PPTX、EPUB、HTML、CSV、JSON、IPYNB、MSG、RSS、中文 TXT/MD 均可正常输出 Markdown；中文 Markdown 结构（标题、加粗、链接、列表、表格）保留。
- 图片（JPG/PNG）与音频（MP3/WAV/M4A）在当前未安装 exiftool、未配置 LLM 的环境中返回结构化 `EMPTY_CONTENT`（parse），文案已如实说明仅提取元数据；损坏 DOCX 返回 `CONVERT_FAILED`（parse，不可重试）。

### P2 安全与稳定
- 审计确认：SSRF 内网/保留地址拦截与逐跳重定向校验、DNS 固定、上传签名与扩展名匹配校验、Office/EPUB/ZIP 容器校验与条目上限、大小限制、临时与过期文件清理、租户数据隔离、历史与下载鉴权、限流与日志脱敏均可用；登录、导航、暗色模式、语言切换、历史、下载流程保留。

## 四、测试命令与结果

1. 后端全量测试（工作目录 `packages/markitdown-web/backend`）：
   `./.venv/Scripts/python.exe -m pytest tests -q`
   结果：`99 passed, 1 skipped`（含新增可靠性测试 9 项、上传格式集成测试 14 项）。
2. markitdown 核心模块与新增测试：
   `../markitdown-web/backend/.venv/Scripts/python.exe -m pytest tests/test_module_vectors.py tests/test_html_wikipedia_conversion.py tests/test_module_misc.py -q`
   结果：`134 passed, 2 skipped, 1 failed`；唯一失败为 `test_file_uris`，属 Windows 路径格式与上游 POSIX 断言差异（与本轮改动无关，预存在）。
3. markitdown 核心全量测试：
   `../markitdown-web/backend/.venv/Scripts/python.exe -m pytest tests -q`
   结果：`308 passed, 4 skipped, 53 failed`。失败构成为：50 项 `test_cli_vectors.py` + 2 项 `test_cli_misc.py`，原因为这些上游测试硬编码子进程调用 `python -m markitdown`，本机 PATH 解析到未安装 markitdown 的基础解释器；1 项 `test_file_uris` 为上述 Windows 路径断言差异。均如实标记为环境/上游测试限制，非本轮功能回归。
4. 前端：`npm run lint` 通过；`npm run build` 构建成功（仅 Vite 包体积提示）。
5. 新增核心测试：`tests/test_html_wikipedia_conversion.py` 14 项通过；新增后端可靠性测试 9 项通过；新增上传格式集成测试 14 项通过。

## 五、三个关键 URL 实测结果（最终代码，网络实测）

| URL | 结果 | 详情 |
| --- | --- | --- |
| `https://example.com` | 成功 | 最终 URL 同，`text/html; charset=utf-8`，577 字节，约 0.92s；Markdown 174 字符，标题 `Example Domain`，首行 `# Example Domain`，正文完整 |
| `https://www.markdownguide.org` | 成功 | 最终 URL 同，`text/html`（无 charset），7848 字节，约 0.78s；Markdown 1102 字符，标题 `Markdown Guide`，首行 `# Markdown Guide`，含 5 个链接、1 张图片（绝对 URL）、5 个标题 |
| `https://en.wikipedia.org/wiki/Markdown` | 未能实测（环境 DNS 限制） | 本机 DNS 将 `en.wikipedia.org` 解析为 `199.59.148.229` 与保留地址 `2001::1`，SSRF 守卫按安全策略返回 `URL_BLOCKED`（stage=`validate`）。未绕过安全策略，改用本地 Wikipedia fixture 测试验证：标题、正文、绝对链接、表格/代码/列表、噪声移除、专用解析失败回退均通过 |

## 六、上传测试结果

- 通过隔离 worker 真实调用 MarkItDown 转换仓库 fixture：PDF、DOCX、XLSX、XLS、PPTX、EPUB、HTML、CSV、JSON、IPYNB、MSG、RSS 均成功，断言关键字通过。
- 中文 TXT/MD：输出保留中文标题、加粗、绝对链接、列表与 Markdown 表格。
- 坏文件：损坏 DOCX 返回 `CONVERT_FAILED`，stage=`parse`，`retryable=false`，错误信息不含 traceback；随机二进制返回 `UNSUPPORTED_TYPE`（stage=`detect`）。
- 类型/大小/批量：后端签名与容器校验测试通过；前端 24 种扩展名、50MB、单批 20 个限制已实现并构建通过。
- 已知能力边界：JPG/PNG、MP3/WAV/M4A 在当前无 exiftool/LLM 环境下返回 `EMPTY_CONTENT`，前端文案已标为仅提取元数据。

## 七、回归检查清单

- [x] 登录/会话与权限（后端既有测试通过）
- [x] 路由导航与页脚隐私入口（构建通过）
- [x] 暗色模式样式（组件与构建保留）
- [x] 中英文切换与 Ctrl+L（实现并构建通过）
- [x] URL 输入、安全校验与检测提示
- [x] 文件拖拽/选择、批量 20、50MB、24 扩展名校验
- [x] 转换结果页展示、复制/下载路径保留
- [x] 历史记录状态、来源、输出格式与失败原因
- [x] 仪表盘统计与小时图
- [x] 隐私页与文案准确性
- [x] SSRF/内网拦截、重定向与 DNS 安全（既有安全测试 + 新增测试通过）
- [x] 上传类型伪装/大小/归档限制、临时文件清理、租户隔离（既有测试通过）

## 八、未解决/受限事项

1. 本机 DNS 对 `en.wikipedia.org` 返回保留地址导致无法完成 Wikipedia 在线实测；需在正常 DNS 环境复测。当前通过本地 fixture 自动化测试验证其解析逻辑。
2. 图片与音频在当前部署未安装 exiftool 且未启用 LLM/语音转写，无法提取正文内容，仅能返回 `EMPTY_CONTENT`；本次未新增依赖。
3. markitdown 上游 CLI 测试在 Windows 本机因 `python` PATH 指向基础解释器而失败，以及 `test_file_uris` 的 POSIX 路径断言不适用于 Windows；属环境/上游测试限制。
4. 前端没有自动化单元/E2E 测试框架，本轮通过 `npm run lint`、`npm run build` 与后端集成测试验证；未进行真实浏览器点击回归。
