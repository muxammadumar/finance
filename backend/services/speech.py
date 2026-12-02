"""Speech-to-text for voice messages, with faster-whisper on the CPU.

The model loads on the first voice message and then stays in memory. It runs
in a worker thread (transcription is CPU-bound and would otherwise freeze the
bot) with a capped thread count, one message at a time, because the server
also hosts other apps.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from typing import Any

logger = logging.getLogger(__name__)

MODEL_SIZE = os.getenv("WHISPER_MODEL", "small")
# Where downloaded model files are kept; empty uses the Hugging Face default.
MODEL_CACHE = os.getenv("WHISPER_CACHE") or None
CPU_THREADS = int(os.getenv("WHISPER_CPU_THREADS", "2"))
MAX_VOICE_SECONDS = 60

_model = None  # type: Any
_model_lock = threading.Lock()
# One transcription at a time: each one already uses CPU_THREADS cores.
_transcribe_lock = threading.Lock()


class SpeechError(Exception):
    """The voice message couldn't be turned into text; message is user-facing."""


def is_acceptable_length(seconds: int) -> bool:
    return 0 < seconds <= MAX_VOICE_SECONDS


def _get_model():
    global _model
    with _model_lock:
        if _model is None:
            # Imported here so tests and the rest of the app don't need it.
            from faster_whisper import WhisperModel

            logger.info("Loading Whisper model %r (%d threads)", MODEL_SIZE, CPU_THREADS)
            _model = WhisperModel(
                MODEL_SIZE,
                device="cpu",
                compute_type="int8",
                cpu_threads=CPU_THREADS,
                download_root=MODEL_CACHE,
            )
    return _model


def _transcribe_sync(path: str) -> str:
    with _transcribe_lock:
        # beam_size=1: greedy decoding, much faster on CPU and good enough
        # for short money notes. vad_filter drops silence before decoding.
        segments, info = _get_model().transcribe(path, beam_size=1, vad_filter=True)
        text = " ".join(segment.text.strip() for segment in segments).strip()
    logger.info("[voice] transcribed %d chars (language %s)", len(text), getattr(info, "language", "?"))
    return text


async def transcribe(path: str) -> str:
    """Return the text spoken in the audio file at *path*."""
    try:
        text = await asyncio.to_thread(_transcribe_sync, path)
    except Exception:
        logger.exception("Transcription failed for %s", path)
        raise SpeechError("Couldn't process the voice message, try again or type it.")
    if not text:
        raise SpeechError("Couldn't hear anything in that voice message.")
    return text
