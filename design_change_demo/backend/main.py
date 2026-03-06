from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from models import ApiResponse, MessageRecord, SendMessageRequest
from store import store
from analyzer import analyze_message

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

app = FastAPI(title="设计图片生成判断 Demo")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


# ── API routes ──────────────────────────────────────────────


@app.post("/api/chat/send")
async def send_message(req: SendMessageRequest):
    record = MessageRecord(content=req.message)
    store.add_message(req.session_id, record)

    loop = asyncio.get_running_loop()
    loop.run_in_executor(None, analyze_message, record)

    return ApiResponse(data={
        "message_id": record.message_id,
        "content": record.content,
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
    return ApiResponse(data=data)


@app.get("/api/chat/history")
async def get_history(session_id: str):
    messages = store.get_history(session_id)
    return ApiResponse(data={
        "messages": [
            {
                "message_id": m.message_id,
                "content": m.content,
                "timestamp": m.timestamp,
                "status": m.status.value,
                "analysis": m.analysis.model_dump() if m.analysis else None,
            }
            for m in messages
        ]
    })


@app.get("/api/health")
async def health():
    return ApiResponse(data={"status": "healthy"})


# ── Serve frontend ──────────────────────────────────────────


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def index():
    return FileResponse(FRONTEND_DIR / "index.html")
