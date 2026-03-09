from __future__ import annotations

import logging
import time

from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)

_model: WhisperModel | None = None


def _get_model() -> WhisperModel:
    global _model
    if _model is None:
        logger.info("正在加载 whisper large-v3 模型...")
        _model = WhisperModel("large-v3", device="cpu", compute_type="int8")
        logger.info("whisper 模型加载完成")
    return _model


def preload() -> None:
    """预加载模型，供 main.py startup 阶段调用。"""
    _get_model()


def transcribe(audio_path: str) -> str:
    """将音频文件转写为文字，返回拼接后的完整文本。"""
    model = _get_model()
    start = time.time()
    segments, info = model.transcribe(audio_path, language="zh")
    logger.info("识别语言: %s", info.language)
    text = ""
    for seg in segments:
        logger.debug("[%.2fs -> %.2fs] %s", seg.start, seg.end, seg.text)
        text += seg.text
    text = text.strip()
    cost_ms = (time.time() - start) * 1000
    logger.info("转写完成: %s %.0fms -> %s", audio_path, cost_ms, text[:100])
    return text
