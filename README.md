# All-in-one Markdown Conversion Tool

基于 [Microsoft MarkItDown](https://github.com/microsoft/markitdown) 的一站式多格式文档转 Markdown 工具，提供 Python 核心库与开箱即用的 Web 应用。

## 功能

- **核心库** `markitdown`：PDF / Word / Excel / PowerPoint / 图片 / 音视频 / HTML / EPUB / CSV / JSON / XML / ZIP 等转 Markdown
- **Web 应用** `markitdown-web`：浏览器上传转换、WebSocket 实时进度、历史记录、中英文界面
- **扩展包**：OCR 增强（`markitdown-ocr`）、MCP 服务（`markitdown-mcp`）、示例插件（`markitdown-sample-plugin`）

## 快速开始（Docker）

```bash
docker compose up -d --build
# 前端 http://localhost:9090
```

## 命令行

```bash
pip install -e './packages/markitdown[all]'
markitdown path-to-file.pdf -o output.md
```

## 部署脚本（Debian）

```bash
bash deploy-markitdown.sh
```

## License

MIT

