# MarkItDown 前端专项安全审计报告

| 项目 | 值 |
|---|---|
| 审计范围 | `packages/markitdown-web/frontend/src`（React 19 + Vite 8 + react-router-dom 7 + @tanstack/react-query 5 + react-helmet-async 3 + i18next） |
| 审计日期 | 2026-07-07 |
| 审计维度 | XSS · 敏感信息泄露 · Token 存储 · API 调用安全 · 前端权限绕过 |
| 审计员 | Security Engineer |

> **技术栈说明**：本项目前端为 **React + Vite**，不涉及 Vue / Angular / Next.js / Webpack。以下审计基于实际技术栈，框架无关的通用前端安全检查项（XSS、存储、API、权限）同样适用。

---

## 一、执行摘要

前端代码整体安全实践**良好**：React 默认转义机制有效防御 XSS，无敏感信息硬编码，无 Token 存储，外部链接有 `rel="noopener noreferrer"`。本轮发现 **0 项 Critical/High**、**2 项 Medium**、**3 项 Low**，主要风险源自前端与后端安全控制的**配合缺口**（CORS 滥用、SSRF 前端无校验、WebSocket IDOR 前端无法防），而非前端代码本身缺陷。

### 风险等级分布

| 等级 | 数量 | 编号 |
|---|---|---|
| 🔴 Critical | 0 | — |
| 🟠 High | 0 | — |
| 🟡 Medium | 2 | F-01, F-02 |
| 🟢 Low | 3 | F-03, F-04, F-05 |
| ✅ 通过项 | 5 维度 | XSS / 敏感信息 / Token / 外部链接 / Sourcemap |

---

## 二、五维度审计结果

### 维度 1：XSS（跨站脚本攻击）— ✅ 未发现漏洞

**检查项与结论**：

| 检查项 | 结果 | 证据 |
|---|---|---|
| `dangerouslySetInnerHTML` | ✅ 无 | 全 src grep 零匹配 |
| `innerHTML` / `outerHTML` / `insertAdjacentHTML` | ✅ 无 | 零匹配 |
| `eval()` / `new Function()` / `document.write` | ✅ 无 | 零匹配 |
| Markdown 转 HTML 渲染库（marked/markdown-it/remark） | ✅ 无 | 未引入任何此类库 |
| 转换结果渲染方式 | ✅ 安全 | `ResultPage.tsx:226-228` 用 `<pre>{markdown_text}</pre>` 纯文本插值，React 自动 HTML 转义 |
| 标题解析渲染 | ✅ 安全 | `TableOfContents.tsx:50` 用 `{item.text}` 纯文本，正则提取后去标记符号 |
| JSON-LD 注入 | ✅ 安全 | `StructuredData.tsx:42` 全硬编码常量 + `JSON.stringify`，无用户输入 |
| 错误信息渲染 | ✅ 安全 | `ResultPage.tsx:156` `{task.error_message}` 纯文本插值（注：错误内容泄露属后端 V-06） |
| 文件名渲染 | ✅ 安全 | `ResultPage.tsx:174` `{task.filename}` 纯文本插值 |

**关键证据**——转换结果（用户上传文件提取的 markdown，可能含 `<script>` 标签）的渲染方式：

```tsx
// ResultPage.tsx:225-229
<div className="max-h-[55vh] overflow-auto">
  <pre className="text-sm ... whitespace-pre-wrap break-words">
    {task.markdown_full || task.markdown_preview || t('result.emptyResult')}
  </pre>
</div>
```

React 对 JSX 中的 `{}` 插值默认做 HTML 实体转义（`<`→`&lt;`、`>`→`&gt;`、`"`→`&quot;`）。即使恶意 PDF/DOCX 转换出的 markdown 含 `<img src=x onerror=alert(1)>`，在 `<pre>` 内也只会显示为纯文本字符串，**不会执行**。

**结论**：前端无 XSS 漏洞。React 的默认转义机制 + 无 dangerouslySetInnerHTML 使用 + 无 markdown-to-HTML 渲染，构成有效的 XSS 防御。

---

### 维度 2：敏感信息泄露 — ✅ 未发现漏洞

**检查项与结论**：

| 检查项 | 结果 | 证据 |
|---|---|---|
| `console.log/error/warn/debug` | ✅ 无 | 全 src grep 零匹配（生产构建无调试日志泄露） |
| 硬编码 API_KEY / secret / token / password | ✅ 无 | grep `(API_KEY\|secret\|bearer\|authorization\|password=)` 零匹配 |
| Source Map（暴露源码） | ✅ 安全 | `vite.config.ts` 无 `build.sourcemap` 配置，Vite 默认 `false`，生产不生成 sourcemap |
| 外部链接 `rel="noopener"` | ✅ 安全 | `HelpDrawer.tsx:257` `rel="noopener noreferrer"`（防 reverse tabnabbing + 防 Referrer 泄露） |
| `SEOHead.tsx` 动态 meta 注入 | ✅ 安全 | `url` 来自硬编码 `SITE_URL`，非用户输入；react-helmet-async 安全渲染 |
| OG/Twitter 图片 URL | ✅ 安全 | 指向同源 `https://markdown.906100.xyz/og-image.svg` |
| `.env` 敏感变量暴露 | ✅ 无 | 前端无 `.env` 文件，`vite.config.ts` 无 `define` 注入敏感常量 |

**结论**：前端无敏感信息泄露。无调试日志、无硬编码凭证、无 sourcemap、外部链接有 noopener 保护。

---

### 维度 3：Token 存储 — ✅ 未发现漏洞（无 Token）

**检查项与结论**：

| 检查项 | 结果 | 证据 |
|---|---|---|
| localStorage 存 Token/JWT/凭证 | ✅ 无 | localStorage 仅存用户偏好 |
| sessionStorage 存敏感数据 | ✅ 无 | 全 src 无 sessionStorage 使用 |
| `document.cookie` 读写 | ✅ 无 | 零匹配 |
| IndexedDB 存敏感数据 | ✅ 无 | 零匹配 |
| `crypto.subtle` 自实现加密 | ✅ 无 | 零匹配（无客户端加密需求） |

**localStorage 实际用途**（全部为非敏感用户偏好）：

| 文件 | 键 | 内容 | 敏感? |
|---|---|---|---|
| `HelpButton.tsx:14,22` | `help_seen` | `'true'` 引导标记 | 否 |
| `HelpChecklist.tsx:19,27` | `help_checklist` | JSON 数组，已勾选项 | 否 |
| `Onboarding.tsx:14,61,66` | `STORAGE_KEY` | `'1'` 新手引导完成 | 否 |
| `ThemeProvider.tsx:16,32` | `STORAGE_KEY` | `'light'`/`'dark'`/`'system'` 主题 | 否 |
| `i18n/index.ts:15-16` | i18next 缓存 | 语言偏好 `zh`/`en` | 否 |

**结论**：应用无认证机制，客户端不存储任何 Token/JWT/凭证。localStorage 仅用于用户偏好（主题、语言、引导状态），符合安全实践。

---

### 维度 4：API 调用安全 — ⚠️ 2 项 Medium

**检查项与结论**：

| 检查项 | 结果 | 证据 |
|---|---|---|
| fetch 同源调用 | ✅ 安全 | `api/client.ts:3` `const BASE = '/api/v1'`，所有请求同源 |
| fetch credentials 配置 | ✅ 合理 | 未显式设 `credentials`，默认 `same-origin`，同源才带 Cookie |
| CSRF 防护 | ⚠️ 不适用 | 当前无认证/Cookie，无需 CSRF token；但**未来加认证后必须补**（见 F-01） |
| 客户端 URL 校验（/url 端点） | ⚠️ 无 | `UrlInput.tsx` 仅用 `<input type="url">`（校验极宽松），无协议白名单、无内网 IP 拦截，file:// 可提交（见 F-02） |
| 错误处理 | ⚠️ 静默吞错 | `ResultPage.tsx:32` `catch { /* handle silently */ }` 可能掩盖故障 |
| 请求重试放大 | 🟢 低风险 | `App.tsx:18` `retry: 2`，失败重试 2 次可能放大请求 |
| WebSocket 连接 | ⚠️ 关联后端 | `useWebSocket.ts:39` 同源 wss，但后端 WS IDOR（V-04）使前端无法防 |

#### F-01 CORS 滥用导致前端 API 可被任意站点调用（Medium）

| 项 | 内容 |
|---|---|
| 风险等级 | 🟡 Medium |
| 类型 | API 调用安全 / CSRF 前置条件 |
| 位置 | 前端无责，根因在 `backend/app/main.py:24-30`（V-02） |

**描述**：前端所有 API 调用虽为同源，但后端 CORS `allow_origins=["*"]` + `allow_credentials=True`（V-02）使得任意恶意网站都能跨域带凭证调用本前端依赖的全部 API。前端本身无法防御此问题——CORS 是后端响应头控制。

**影响**：任意网站可跨域触发文件上传、URL 转换（SSRF V-01）、读取历史记录（IDOR V-04）。前端用户在访问恶意网站时，其浏览器会自动带上同源 Cookie（若未来加认证）调用本应用 API。

**修复方案**：修复后端 V-02（CORS 收紧为白名单源）。前端无需改动。

**修复验证**：见后端 V-02 验证步骤。

#### F-02 URL 输入无客户端安全校验（Medium）

| 项 | 内容 |
|---|---|
| 风险等级 | 🟡 Medium |
| 类型 | API 调用安全 / 纵深防御缺失 |
| 位置 | `UrlInput.tsx:46-53` |

**描述**：

```tsx
<input type="url" placeholder={...} value={url}
  onChange={(e) => onUrlChange(e.target.value)} />
```

前端 URL 输入框仅用 HTML5 `type="url"`（校验极宽松，只要求有 scheme），**无协议白名单提示、无内网地址拦截**。用户可输入 `file:///etc/passwd`、`http://127.0.0.1`、`http://169.254.169.254` 并提交。虽然真正的防护必须在后端（V-01），但前端缺少纵深防御意味着用户误输入 `file://` 本地路径时无即时反馈，且若后端防护被绕过前端无任何拦截。

**影响**：与后端 V-01 SSRF 叠加，形成完整攻击链。前端无校验 = 用户/攻击者可直接提交任意协议 URL。

**修复方案**：前端加客户端 URL 校验作为纵深防御（不能替代后端校验）：

```tsx
// UrlInput.tsx — 提交前校验
function isSafeUrl(url: string): boolean {
  try {
    const u = new URL(url);
    return u.protocol === 'http:' || u.protocol === 'https:';
  } catch { return false; }
}

// 在提交按钮禁用条件加：
disabled={!isSafeUrl(url)}
// 并在输入框下方提示：
{url && !isSafeUrl(url) && <span className="text-red-500">仅支持 http/https 协议</span>}
```

**修复验证**：输入 `file:///etc/passwd` 时提交按钮禁用且显示提示。

---

### 维度 5：前端权限绕过 — ⚠️ 不适用（无前端权限体系）+ 1 项 Low

**检查项与结论**：

| 检查项 | 结果 | 证据 |
|---|---|---|
| 路由守卫（ProtectedRoute/useAuth） | ✅ 无（不适用） | `App.tsx:52-57` 4 个路由全公开，无守卫 |
| 客户端角色检查（role/permission） | ✅ 无（不适用） | 应用无用户系统 |
| 前端隐藏敏感路由 | ✅ 无敏感路由 | 所有页面（首页/Dashboard/Result/History）均为公开功能 |
| 权限由后端 IP 隔离承担 | ⚠️ 后端有缺陷 | 后端 V-04 WebSocket IDOR 破坏了 IP 隔离，前端无法补救 |
| 客户端鉴权可绕过 | ✅ 无客户端鉴权 | 无可绕过的前端权限检查（权限全在后端） |

**结论**：应用无前端认证/授权体系，所有路由公开访问。"前端权限绕过"不适用——权限控制完全由后端 IP 隔离 + 限流承担。前端无敏感操作需保护。

**注意**：后端 V-04（WebSocket IDOR）破坏了 IP 隔离设计，使得前端 `/result/:taskId` 页面配合 WS 可被构造访问他人任务。这是后端问题，前端无法修复。

---

## 三、Low 级别发现

### F-03 HelpChecklist localStorage JSON.parse 无异常保护（Low）— ⚠️ 误报纠正

| 项 | 内容 |
|---|---|
| 风险等级 | ℹ️ 误报（实际已有防护） |
| 类型 | 健壮性 |
| 位置 | `HelpChecklist.tsx:17-24` |

**纠正说明**：初版报告基于 grep 第 19 行 `JSON.parse(localStorage.getItem(CHECKLIST_KEY) || '[]')` 判定无 try-catch。修复时完整阅读文件发现**第 18-24 行已包裹 try-catch**：

```tsx
const [checked, setChecked] = useState<Set<string>>(() => {
  try {
    const saved = JSON.parse(localStorage.getItem(CHECKLIST_KEY) || '[]');
    return new Set(saved);
  } catch {
    return new Set();
  }
});
```

localStorage 被污染为非法 JSON 时，catch 分支返回空 Set，组件不会崩溃。**F-03 无需修复，结论纠正为：已有防护，非漏洞。**

---

### F-04 未知路由无 404 处理（Low）

| 项 | 内容 |
|---|---|
| 风险等级 | 🟢 Low |
| 类型 | 逻辑缺陷 / UX |
| 位置 | `App.tsx:52-57` |

**描述**：`<Routes>` 无 `<Route path="*" element={<NotFound/>} />`，访问未知路径（如 `/admin`）会渲染空白 main 区域。虽非直接安全漏洞，但空白页可能让攻击者误以为隐藏功能存在，且不利于 SEO。

**修复方案**：添加 catch-all 404 路由。

**修复验证**：访问 `/nonexistent` 应显示 404 页面。

---

### F-05 QueryClient 请求重试可能放大负载（Low）

| 项 | 内容 |
|---|---|
| 风险等级 | 🟢 Low |
| 类型 | 不安全配置 / DoS 放大 |
| 位置 | `App.tsx:18` |

**描述**：`retry: 2` 使每个失败查询重试 2 次。结合后端 V-03（/url 无限流），恶意客户端可触发查询失败→重试→额外请求，放大对后端的压力。

**修复方案**：对非幂等或易失败的查询设 `retry: 0` 或 `retry: 1`；或用 `retry: (count, error) => error.status >= 500 && count < 1`。

**修复验证**：后端返回 500 时，前端不应连续发 3 次相同请求。

---

## 四、与后端风险的关联说明

前端本身无 Critical/High 漏洞，但以下后端问题**直接影响前端安全态势**，前端无法独立修复：

| 后端漏洞 | 对前端的影响 | 前端能否修复 |
|---|---|---|
| V-01 SSRF + file:// 任意文件读取 | 前端 UrlInput 提交的 URL 被后端无防护抓取 | 否（需后端 URL 校验）+ 前端可加 F-02 纵深防御 |
| V-02 CORS 全开 + 凭证 | 前端 API 可被任意网站跨域调用 | 否（需后端 CORS 收紧） |
| V-04 WebSocket IDOR | 前端 /result/:taskId 配合 WS 可读他人任务 | 否（需后端 WS 鉴权） |
| V-06 错误信息泄露 | 前端 ResultPage 显示后端返回的完整错误（含路径/库细节） | 否（需后端脱敏） |

**建议**：前端安全加固应与后端 V-01/V-02/V-04/V-06 修复同步进行。

---

## 五、未发现漏洞的类型（明示）

| 类型 | 结论 |
|---|---|
| 反射型/存储型 XSS | ✅ 未发现。React 默认转义 + 无 dangerouslySetInnerHTML + 无 markdown-to-HTML 渲染 |
| DOM 型 XSS | ✅ 未发现。无 innerHTML/eval/document.write，无 `location.hash` 直接注入 DOM |
| 敏感信息硬编码 | ✅ 未发现。无 API_KEY/secret/token/password 硬编码 |
| Source Map 泄露 | ✅ 未发现。Vite 默认不生成 sourcemap |
| Token 存储不安全 | ✅ 不适用。无 Token 存储 |
| CSRF | ✅ 暂不适用。无 Cookie 认证（但未来加认证后必须补） |
| 客户端权限绕过 | ✅ 不适用。无客户端权限体系 |
| Reverse Tabnabbing | ✅ 未发现。外部链接有 `rel="noopener noreferrer"` |
| 开放重定向 | ✅ 未发现。无客户端重定向逻辑 |

---

## 六、验证清单

- [ ] F-01：后端 CORS 收紧后，跨域调用前端 API 被拒（依赖后端 V-02 修复）
- [ ] F-02：前端输入 `file:///etc/passwd` 时提交按钮禁用 + 显示提示
- [ ] F-03：localStorage `help_checklist` 改为非法 JSON 后，HelpChecklist 组件不崩溃
- [ ] F-04：访问 `/nonexistent` 显示 404 页面
- [ ] F-05：后端 500 时前端不连续重试 3 次
- [ ] 回归：转换结果含 `<script>` 标签时，ResultPage 显示为纯文本不执行（XSS 回归）

---

## 七、附录：审计方法

1. **源文件结构枚举**：`find src -type f` 列出全部 27 个源文件。
2. **危险模式 grep**：针对 XSS（dangerouslySetInnerHTML/innerHTML/eval/document.write）、存储（localStorage/sessionStorage/cookie）、敏感信息（console.log/API_KEY/secret/token）、权限（useAuth/ProtectedRoute/role）逐项扫描。
3. **关键文件深度审查**：ResultPage.tsx（渲染转换结果）、TableOfContents.tsx（markdown 解析）、StructuredData.tsx（JSON-LD 注入）、UrlInput.tsx（URL 输入）、App.tsx（路由）、api/client.ts（API 调用）、useWebSocket.ts（WS 连接）、SEOHead.tsx（动态 meta）。
4. **配置审计**：vite.config.ts（sourcemap）、package.json（依赖库）、index.html（meta 标签）。
5. **关联后端风险**：交叉对照后端 SECURITY_AUDIT_REPORT.md 的 V-01/V-02/V-04/V-06，确认前端无法独立修复的关联项。

本报告基于静态审查，未做动态浏览器渗透测试。F-02 的修复验证可在浏览器 DevTools 直接执行。
