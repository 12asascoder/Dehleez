"""Speech to text with faster-whisper. Audio is held in memory only and never written."""
import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import ctranslate2
import numpy as np
from faster_whisper import WhisperModel

from . import config

log = logging.getLogger("uvicorn.error")

# ponytail: one transcription at a time; add workers if one box must serve many talkers at once
_worker = ThreadPoolExecutor(1, "stt")
_waiting = 0
MAX_WAITING = 4
_model: WhisperModel | None = None
last_seconds = 0.5  # how long the latest transcription took


class Overloaded(Exception):
    pass


def ready() -> bool:
    return _model is not None


def load():
    global _model
    folder = config.MODEL_DIR / config.STT_MODEL
    if not (folder / "model.bin").exists():
        log.warning("No speech-to-text model in %s. Run setup.sh. Dehleez cannot listen.", folder)
        return
    device = config.STT_DEVICE
    if device == "auto":
        device = ("cuda" if ctranslate2.get_cuda_device_count()
                  else "mps" if ctranslate2.get_mps_device_count() else "cpu")
    model = WhisperModel(
        str(folder),
        device=device,
        compute_type={"cuda": "int8_float16", "mps": "float16"}.get(device, "int8"),
        cpu_threads=config.STT_THREADS,
    )
    _run(model, np.zeros(16000, dtype=np.int16), "en")  # warm up
    _model = model
    log.info("Speech to text ready on %s", device)


def _run(model: WhisperModel, audio: np.ndarray, lang: str, hint: str | None = None) -> str:
    global last_seconds
    begun = time.perf_counter()
    segments, _ = model.transcribe(
        audio.astype(np.float32) / 32768,
        language=lang,
        beam_size=1,
        temperature=0.0,
        condition_on_previous_text=False,
        without_timestamps=True,
        max_new_tokens=128,
        hotwords=hint,
    )
    # Whisper invents words for noise: drop what it is itself unsure about. The limit is
    # loose because one-word answers such as "हाँ" score near -1 even when right.
    text = " ".join(
        s.text.strip() for s in segments
        if s.no_speech_prob < 0.6 and s.avg_logprob > -1.4 and s.compression_ratio < 2.4
    )
    last_seconds = time.perf_counter() - begun
    return text.strip()


async def transcribe(audio: np.ndarray, lang: str, hint: str | None = None) -> str:
    """`hint` lists words that are likely as an answer, which helps most with one-word replies.
    Raises Overloaded when too many visitors are waiting, TimeoutError when too slow."""
    global _waiting
    if _waiting >= MAX_WAITING:
        raise Overloaded
    _waiting += 1
    try:
        job = asyncio.get_running_loop().run_in_executor(_worker, _run, _model, audio, lang, hint)
        return await asyncio.wait_for(job, config.STT_TIMEOUT)
    finally:
        _waiting -= 1
