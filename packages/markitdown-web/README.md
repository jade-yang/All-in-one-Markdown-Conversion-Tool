# MarkItDown Playground

Web frontend for [markitdown](https://github.com/microsoft/markitdown) — convert any file to Markdown in your browser.

## Quick Start

```bash
cd packages/markitdown-web

# Install backend deps (in a venv)
cd backend
pip install -e ../../markitdown[all]
pip install fastapi uvicorn python-multipart aiosqlite
uvicorn app.main:app --reload --port 8000

# Install frontend deps (in another terminal)
cd ../frontend
npm install
npm run dev
```

Open **http://localhost:5173** — the Vite dev server proxies API calls to the FastAPI backend on port 8000.

## Docker

```bash
# Build frontend first
cd frontend && npm run build && cd ..

# Build and start
docker compose up --build
```

Open **http://localhost:8080**.

> `docker-compose.yml` only publishes the frontend nginx on `127.0.0.1:${PORT:-8080}`; do not expose the inner nginx directly to the public internet. Put a trusted reverse proxy in front, have it overwrite `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto`, and keep `TRUSTED_PROXIES=10.89.0.10` unless you have verified real-IP handling end to end. See `README-Docker.md` for the full deployment checklist.

## Supported Formats

| Category | Extensions |
|----------|-----------|
| Documents | `.pdf` `.docx` `.xlsx` `.xls` `.pptx` |
| Images | `.jpg` `.jpeg` `.png` |
| Web | `.html` `.htm` (YouTube, Wikipedia URLs) |
| Audio | `.wav` `.mp3` `.m4a` `.mp4` |
| Data | `.csv` `.json` `.jsonl` `.txt` `.md` |
| Other | `.epub` `.ipynb` `.zip` `.msg` `.rss` |

## Architecture

```
Browser → Nginx (:8080) → FastAPI (:8000) → markitdown SDK
                ↓
        Static files (React SPA)
```

## License

MIT — same as the main markitdown project.
