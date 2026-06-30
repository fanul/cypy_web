# CYPY Web

Manga panel translator with **web UI** and **real-time progress monitoring**.

## Architecture

```mermaid
graph TB
    User[Web Browser] -->|HTTP| API[FastAPI Server :8000]
    API -->|File Upload| Upload[uploads/]
    API -->|Queue Job| Worker[cypy Translation Engine]
    Worker -->|YOLO| YOLO[Panel Detector]
    Worker -->|LLM| LLM[Gemini/OpenAI/OpenRouter]
    Worker -->|Output| Output[outputs/]
    API -->|Progress Poll| Jobs[.jobs.json]
    Upload --> Worker
    Output --> User
```

## Quick Start

### Docker
```bash
cp .env.example .env
# Edit .env with your API keys
docker compose up --build
# Visit http://localhost:8000
```

### Local
```bash
pip install .
python -m cypy_web
```

## Features

- **Drag & drop** upload (PDF, PNG, JPG, WEBP)
- **Real-time progress** monitoring with page-by-page tracking
- **Multi-provider** LLM: Gemini, OpenAI, OpenRouter
- **Language selector**: Indonesian, English, Japanese, Mandarin, Spanish, Portuguese, Javanese
- **Job history** with download links for completed translations
- **Configurable** via web UI or `.env` file

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Web UI |
| GET | `/api/settings` | Get current settings |
| POST | `/api/settings` | Update settings |
| POST | `/api/upload` | Upload manga file |
| POST | `/api/translate` | Start translation |
| GET | `/api/jobs` | List all jobs |
| GET | `/api/job/{id}` | Get job status |
| GET | `/api/output/{id}` | Download output |
| DELETE | `/api/job/{id}` | Delete job |
| GET | `/health` | Health check |

## Project Structure

```
cypy-web/
├── cypy/                  # Original indravoyager/cypy (preserved)
│   ├── app.py
│   ├── core/
│   │   ├── config.py
│   │   ├── providers/
│   │   ├── translator.py
│   │   ├── utils.py
│   └── __init__.py
├── cypy_web/
│   └── api.py             # FastAPI routes
├── app/                   # Entry point
├── static/
│   └── index.html         # Web UI
├── uploads/               # Uploaded files
├── outputs/               # Translated outputs
├── cypy_cache/            # Font/model cache
├── .jobs.json             # Job state persistence
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
└── .env.example
```
