from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from models import AnalysisStatus, ApiResponse, MessageRecord, SendMessageRequest
from store import store
from analyzer import analyze_message, process_voice_message

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

app = FastAPI(title="设计图片生成判断 Demo")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


def _image_url(image_path: str | None) -> str | None:
    """Convert filesystem path like outputs/abc123/img_1.png to URL."""
    if not image_path:
        return None
    parts = Path(image_path).parts
    if len(parts) >= 3 and parts[0] == "outputs":
        session_id = parts[1]
        filename = parts[2]
        return f"/api/images/{session_id}/{filename}"
    return None


def _audio_url(audio_path: str | None) -> str | None:
    if not audio_path:
        return None
    parts = Path(audio_path).parts
    if len(parts) >= 3 and parts[0] == "outputs":
        session_id = parts[1]
        filename = parts[2]
        return f"/api/audio/{session_id}/{filename}"
    return None


def _build_message_data(m: MessageRecord) -> dict:
    data: dict = {
        "message_id": m.message_id,
        "content": m.content,
        "timestamp": m.timestamp,
        "status": m.status.value,
        "analysis": m.analysis.model_dump() if m.analysis else None,
        "image_path": _image_url(m.image_path),
        "image_label": m.image_label,
        "gen_mode": m.gen_mode,
        "image_error": m.image_error,
        "msg_type": m.msg_type,
        "audio_url": _audio_url(m.audio_path) if m.msg_type == "voice" else None,
        "transcript": m.transcript,
    }
    return data


# ── Startup ──────────────────────────────────────────────────


@app.on_event("startup")
async def preload_whisper():
    from transcriber import preload
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, preload)


# ── API routes ──────────────────────────────────────────────


@app.post("/api/chat/send")
async def send_message(req: SendMessageRequest):
    record = MessageRecord(content=req.message)
    store.add_message(req.session_id, record)

    loop = asyncio.get_running_loop()
    loop.run_in_executor(None, analyze_message, record, req.session_id)

    return ApiResponse(data={
        "message_id": record.message_id,
        "content": record.content,
        "timestamp": record.timestamp,
    })


@app.post("/api/chat/send_voice")
async def send_voice(session_id: str = Form(...), file: UploadFile = File(...)):
    record = MessageRecord(
        content="",
        msg_type="voice",
        status=AnalysisStatus.TRANSCRIBING,
    )

    voice_dir = Path("outputs") / session_id
    voice_dir.mkdir(parents=True, exist_ok=True)
    audio_filename = f"voice_{record.message_id}.webm"
    audio_path = voice_dir / audio_filename
    audio_bytes = await file.read()
    audio_path.write_bytes(audio_bytes)
    record.audio_path = str(audio_path)

    store.add_message(session_id, record)

    loop = asyncio.get_running_loop()
    loop.run_in_executor(None, process_voice_message, record, session_id)

    return ApiResponse(data={
        "message_id": record.message_id,
        "msg_type": "voice",
        "audio_url": f"/api/audio/{session_id}/{audio_filename}",
        "timestamp": record.timestamp,
    })


@app.get("/api/chat/analysis/{message_id}")
async def get_analysis(message_id: str):
    record = store.get_message(message_id)
    if record is None:
        raise HTTPException(status_code=404, detail="消息不存在")

    data: dict = {"status": record.status.value}
    if record.analysis is not None:
        data["analysis"] = record.analysis.model_dump()
    if record.image_path:
        data["image_path"] = _image_url(record.image_path)
        data["image_label"] = record.image_label
        data["gen_mode"] = record.gen_mode
    if record.image_error:
        data["image_error"] = record.image_error
    if record.msg_type == "voice":
        data["msg_type"] = "voice"
        data["audio_url"] = _audio_url(record.audio_path)
        data["transcript"] = record.transcript
    return ApiResponse(data=data)


@app.get("/api/chat/history")
async def get_history(session_id: str):
    messages = store.get_history(session_id)
    return ApiResponse(data={
        "messages": [_build_message_data(m) for m in messages]
    })


@app.get("/api/images/{session_id}/{filename}")
async def serve_image(session_id: str, filename: str):
    file_path = Path("outputs") / session_id / filename
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="图片不存在")
    return FileResponse(str(file_path), media_type="image/png")


@app.get("/api/audio/{session_id}/{filename}")
async def serve_audio(session_id: str, filename: str):
    file_path = Path("outputs") / session_id / filename
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="音频不存在")
    return FileResponse(str(file_path), media_type="audio/webm")


@app.get("/api/health")
async def health():
    return ApiResponse(data={"status": "healthy"})


# ── Serve frontend ──────────────────────────────────────────


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def index():
    return FileResponse(FRONTEND_DIR / "index.html")
