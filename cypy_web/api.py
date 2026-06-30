"""
cypy-web API - FastAPI wrapper for CYPY manga translation.
Handles uploads, job queue, progress tracking, and downloads.
"""
import os
import uuid
import json
import asyncio
import shutil
import time
from pathlib import Path
from typing import Optional
from contextlib import asynccontextmanager

import aiofiles
from fastapi import FastAPI, File, UploadFile, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

# ── Paths ──────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"
CACHE_DIR = BASE_DIR / "cypy_cache"
JOBS_FILE = BASE_DIR / ".jobs.json"

for d in [UPLOAD_DIR, OUTPUT_DIR, CACHE_DIR]:
    d.mkdir(parents=True, exist_ok=True)

load_dotenv(BASE_DIR / ".env")

# ── Job State ──────────────────────────────────────────────────
# In-memory job registry (persistent to disk on every mutation)
_jobs: dict = {}


def _save_jobs():
    """Persist job state to disk."""
    async def _write():
        async with aiofiles.open(JOBS_FILE, "w") as f:
            await f.write(json.dumps(_jobs, indent=2))
    asyncio.run(_write())


def _load_jobs():
    """Load persisted job state."""
    if JOBS_FILE.exists():
        global _jobs
        with open(JOBS_FILE) as f:
            _jobs = json.load(f)


# ── Pydantic Models ───────────────────────────────────────────
class JobStatus(BaseModel):
    job_id: str
    status: str  # queued | running | completed | failed
    progress: float  # 0.0 – 1.0
    file_name: str
    pages_processed: int
    total_pages: int
    output_path: Optional[str] = None
    error: Optional[str] = None
    created_at: float = 0.0
    started_at: float = 0.0
    completed_at: float = 0.0


class SettingsUpdate(BaseModel):
    llm_provider: Optional[str] = None
    gemini_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_model: Optional[str] = None
    openrouter_api_key: Optional[str] = None
    openrouter_model: Optional[str] = None
    target_language: Optional[str] = None


# ── App Lifespan ───────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    _load_jobs()
    yield


# ── FastAPI App ────────────────────────────────────────────────
app = FastAPI(
    title="CYPY Web",
    description="Manga Translator with Web UI & Progress Monitoring",
    version="0.2504",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Helpers ────────────────────────────────────────────────────
def _get_provider_config():
    """Read provider config from environment."""
    from cypy.core.config import (
        LLM_PROVIDER, GEMINI_API_KEY, MODEL_GEMINI,
        OPENAI_API_KEY, MODEL_OPENAI,
        OPENROUTER_API_KEY, MODEL_OPENROUTER,
    )
    return {
        "llm_provider": LLM_PROVIDER,
        "gemini_api_key": bool(GEMINI_API_KEY),
        "gemini_model": MODEL_GEMINI,
        "openai_api_key": bool(OPENAI_API_KEY),
        "openai_model": MODEL_OPENAI,
        "openrouter_api_key": bool(OPENROUTER_API_KEY),
        "openrouter_model": MODEL_OPENROUTER,
    }


def _run_translation(job_id: str, file_path: str, target_language: str):
    """Run the actual cypy translation in a background thread."""
    import sys
    sys.path.insert(0, str(BASE_DIR))

    from cypy.app import main
    from cypy.core.providers import create_provider
    from cypy.core.config import (
        LLM_PROVIDER, MODEL_GEMINI, GEMINI_API_KEY,
        MODEL_OPENAI, OPENAI_API_KEY,
        MODEL_OPENROUTER, OPENROUTER_API_KEY,
    )

    try:
        # Update provider config from env
        provider = create_provider(LLM_PROVIDER, _get_current_api_key(LLM_PROVIDER), _get_current_model(LLM_PROVIDER))

        from cypy.core.translator import Translator
        from cypy.core.config import MODEL_YOLO, FONT_MANGA

        translator = Translator(
            yolo_model_path=str(MODEL_YOLO),
            provider=provider,
            target_language=target_language,
        )

        # Update progress via shared state
        def _on_progress(progress, page, total):
            _jobs[job_id]["progress"] = progress
            _jobs[job_id]["pages_processed"] = page
            _jobs[job_id]["total_pages"] = total
            _save_jobs()

        translator.on_progress = _on_progress

        # Process the file
        output = translator.process_file(file_path)

        _jobs[job_id]["status"] = "completed"
        _jobs[job_id]["progress"] = 1.0
        _jobs[job_id]["output_path"] = output
        _jobs[job_id]["completed_at"] = time.time()
        _save_jobs()

    except Exception as e:
        _jobs[job_id]["status"] = "failed"
        _jobs[job_id]["error"] = str(e)
        _jobs[job_id]["completed_at"] = time.time()
        _save_jobs()


def _get_current_api_key(provider: str) -> str:
    from cypy.core.config import GEMINI_API_KEY, OPENAI_API_KEY, OPENROUTER_API_KEY
    if provider == "gemini":
        return GEMINI_API_KEY
    elif provider == "openai":
        return OPENAI_API_KEY
    elif provider == "openrouter":
        return OPENROUTER_API_KEY
    return ""


def _get_current_model(provider: str) -> str:
    from cypy.core.config import MODEL_GEMINI, MODEL_OPENAI, MODEL_OPENROUTER
    if provider == "gemini":
        return MODEL_GEMINI
    elif provider == "openai":
        return MODEL_OPENAI
    elif provider == "openrouter":
        return MODEL_OPENROUTER
    return ""


# ── Routes ─────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index():
    """Serve the web UI."""
    async with aiofiles.open(BASE_DIR / "static" / "index.html") as f:
        return await f.read()


@app.get("/api/settings", response_model=dict)
async def get_settings():
    """Get current cypy configuration."""
    return _get_provider_config()


@app.post("/api/settings", response_model=dict)
async def update_settings(settings: SettingsUpdate):
    """Update cypy configuration (writes to .env)."""
    env_path = BASE_DIR / ".env"
    env_lines = []
    if env_path.exists():
        with open(env_path) as f:
            env_lines = f.readlines()

    keys_to_update = {}
    if settings.llm_provider is not None:
        keys_to_update["LLM_PROVIDER"] = settings.llm_provider
    if settings.gemini_api_key is not None:
        keys_to_update["GEMINI_API_KEY"] = settings.gemini_api_key
    if settings.gemini_model is not None:
        keys_to_update["MODEL_GEMINI"] = settings.gemini_model
    if settings.openai_api_key is not None:
        keys_to_update["OPENAI_API_KEY"] = settings.openai_api_key
    if settings.openai_model is not None:
        keys_to_update["MODEL_OPENAI"] = settings.openai_model
    if settings.openrouter_api_key is not None:
        keys_to_update["OPENROUTER_API_KEY"] = settings.openrouter_api_key
    if settings.openrouter_model is not None:
        keys_to_update["MODEL_OPENROUTER"] = settings.openrouter_model

    new_lines = []
    for line in env_lines:
        updated = False
        for key, val in keys_to_update.items():
            prefix = key + "="
            if line.startswith(prefix):
                new_lines.append(f"{key}=\"{val}\"\n")
                updated = True
                break
        if not updated:
            new_lines.append(line)

    for key, val in keys_to_update.items():
        if not any(l.startswith(key + "=") for l in new_lines):
            new_lines.append(f'{key}="{val}"\n')

    with open(env_path, "w") as f:
        f.writelines(new_lines)

    return _get_provider_config()


@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...)):
    """Upload a manga file (PDF, PNG, JPG, WEBP)."""
    allowed_ext = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
    ext = Path(file.filename).suffix.lower()
    if ext not in allowed_ext:
        raise HTTPException(400, f"Unsupported file type: {ext}")

    job_id = str(uuid.uuid4())[:8]
    dest = UPLOAD_DIR / f"{job_id}{ext}"
    content = await file.read()
    with open(dest, "wb") as f:
        f.write(content)

    _jobs[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "progress": 0.0,
        "file_name": file.filename,
        "file_path": str(dest),
        "pages_processed": 0,
        "total_pages": 0,
        "created_at": time.time(),
    }
    _save_jobs()

    return {"job_id": job_id, "file_name": file.filename, "status": "queued"}


@app.post("/api/translate")
async def start_translation(
    job_id: str,
    target_language: str = "Indonesian",
    background: BackgroundTasks = BackgroundTasks(),
):
    """Start translation for an uploaded file."""
    if job_id not in _jobs:
        raise HTTPException(404, "Job not found")
    if _jobs[job_id]["status"] != "queued":
        raise HTTPException(400, "Job already processing or completed")

    file_path = _jobs[job_id]["file_path"]
    _jobs[job_id]["status"] = "running"
    _jobs[job_id]["started_at"] = time.time()
    _jobs[job_id]["target_language"] = target_language
    _save_jobs()

    background.add_task(_run_translation, job_id, file_path, target_language)
    return {"job_id": job_id, "status": "running"}


@app.get("/api/jobs")
async def list_jobs():
    """List all translation jobs."""
    result = []
    for jid, j in _jobs.items():
        result.append({
            "job_id": j["job_id"],
            "status": j["status"],
            "progress": j["progress"],
            "file_name": j["file_name"],
            "pages_processed": j.get("pages_processed", 0),
            "total_pages": j.get("total_pages", 0),
            "created_at": j.get("created_at", 0),
        })
    return result


@app.get("/api/job/{job_id}")
async def get_job(job_id: str):
    """Get status of a specific job."""
    if job_id not in _jobs:
        raise HTTPException(404, "Job not found")
    j = _jobs[job_id]
    return {
        "job_id": j["job_id"],
        "status": j["status"],
        "progress": j["progress"],
        "file_name": j["file_name"],
        "pages_processed": j.get("pages_processed", 0),
        "total_pages": j.get("total_pages", 0),
        "output_path": j.get("output_path"),
        "error": j.get("error"),
        "created_at": j.get("created_at", 0),
        "started_at": j.get("started_at", 0),
        "completed_at": j.get("completed_at", 0),
    }


@app.get("/api/output/{job_id}")
async def download_output(job_id: str):
    """Download the translated output file."""
    if job_id not in _jobs:
        raise HTTPException(404, "Job not found")
    j = _jobs[job_id]
    output_path = j.get("output_path")
    if not output_path or not Path(output_path).exists():
        raise HTTPException(404, "Output not ready")
    return FileResponse(
        output_path,
        filename=Path(output_path).name,
        media_type="application/octet-stream",
    )


@app.delete("/api/job/{job_id}")
async def delete_job(job_id: str):
    """Delete a job and its files."""
    if job_id not in _jobs:
        raise HTTPException(404, "Job not found")
    j = _jobs[job_id]
    # Clean up files
    for key in ["file_path", "output_path"]:
        fp = j.get(key)
        if fp and Path(fp).exists():
            Path(fp).unlink()
    del _jobs[job_id]
    _save_jobs()
    return {"status": "deleted"}


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "ok", "jobs": len(_jobs)}


def main():
    """CLI entry point."""
    import os
    import uvicorn
    host = os.getenv("CYPY_HOST", "0.0.0.0")
    port = int(os.getenv("CYPY_PORT", "8000"))
    uvicorn.run("cypy_web.api:app", host=host, port=port, log_level="info")
