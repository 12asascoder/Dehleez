"""The Supertonic 3 voice, run directly with ONNX Runtime, and mouth timing for it.

Supertonic does not say when each sound happens. A Piper voice does, so the same sentence is
made with Piper as well (never heard), and matched to the real speech frame by frame.
"""
import json
import re
import zlib
from pathlib import Path
from unicodedata import normalize

import numpy as np
import onnxruntime as ort

STEPS = 8  # more steps are cleaner and slower


class Supertonic:
    def __init__(self, folder: Path, speaker: str):
        def net(name):
            return ort.InferenceSession(folder / "onnx" / f"{name}.onnx", providers=["CPUExecutionProvider"])
        self.length, self.encode, self.estimate, self.vocode = map(
            net, ("duration_predictor", "text_encoder", "vector_estimator", "vocoder"))
        self.letters = json.loads((folder / "onnx" / "unicode_indexer.json").read_text())
        setup = json.loads((folder / "onnx" / "tts.json").read_text())
        self.rate = setup["ae"]["sample_rate"]
        self.block = setup["ae"]["base_chunk_size"] * setup["ttl"]["chunk_compress_factor"]
        self.width = setup["ttl"]["latent_dim"] * setup["ttl"]["chunk_compress_factor"]
        style = json.loads((folder / "voice_styles" / f"{speaker}.json").read_text())
        self.style, self.tempo = (np.array(style[key]["data"], np.float32).reshape(style[key]["dims"])
                                  for key in ("style_ttl", "style_dp"))

    def say(self, text: str, lang: str, speed: float = 1.0) -> np.ndarray:
        """Speech as floats from -1 to 1. The same words always give the same speech."""
        text = re.sub(r"[<>\[\]|/#_@\\]", " ", text)  # < > mark the language and sounds such as laughter
        text = normalize("NFKD", re.sub(r"\s+", " ", text).strip())
        ids = [self.letters[ord(c)] if ord(c) < len(self.letters) else -1 for c in f"<{lang}>{text}</{lang}>"]
        ids = np.array([[i for i in ids if i >= 0]], np.int64)  # drops letters it does not know
        words = {"text_ids": ids, "text_mask": np.ones((1, 1, ids.shape[1]), np.float32)}
        seconds = self.length.run(None, words | {"style_dp": self.tempo})[0] / speed
        meaning = self.encode.run(None, words | {"style_ttl": self.style})[0]
        samples = int(seconds[0] * self.rate)
        blocks = -(-samples // self.block)
        speech = np.random.default_rng(zlib.crc32(text.encode())).standard_normal((1, self.width, blocks), np.float32)
        for step in range(STEPS):
            speech = self.estimate.run(None, {
                "noisy_latent": speech, "text_emb": meaning, "style_ttl": self.style, "text_mask": words["text_mask"],
                "latent_mask": np.ones((1, 1, blocks), np.float32), "current_step": np.array([step], np.float32),
                "total_step": np.array([STEPS], np.float32)})[0]
        return self.vocode.run(None, {"latent": speech})[0].reshape(-1)[:samples]


# ---------- matching two recordings of the same words ----------

RATE, HOP, SIZE = 16000, 160, 512  # frames of 10 ms


def _mel() -> np.ndarray:
    top, bottom = (2595 * np.log10(1 + hz / 700) for hz in (7600, 80))
    edges = np.floor((SIZE + 1) * 700 * (10 ** (np.linspace(bottom, top, 42) / 2595) - 1) / RATE).astype(int)
    bank = np.zeros((SIZE // 2 + 1, 40))
    for i, (low, peak, high) in enumerate(zip(edges, edges[1:], edges[2:])):
        bank[low:peak + 1, i] = np.linspace(0, 1, peak - low + 1)
        bank[peak:high + 1, i] = np.linspace(1, 0, high - peak + 1)
    return bank


MEL = _mel()
DCT = np.cos(np.pi / 40 * (np.arange(40) + 0.5)[:, None] * np.arange(1, 14))


def _features(wave: np.ndarray, rate: int) -> np.ndarray:
    """What each 10 ms sounds like, with the speaker's own colour taken out."""
    wave = np.interp(np.arange(0, len(wave), rate / RATE), np.arange(len(wave)), wave)
    wave = wave / (np.abs(wave).max() + 1e-6)
    wave = np.pad(np.append(wave[0], wave[1:] - 0.97 * wave[:-1]), SIZE // 2)
    frames = np.lib.stride_tricks.sliding_window_view(wave, SIZE)[::HOP] * np.hanning(SIZE)
    mel = np.log(np.abs(np.fft.rfft(frames)) ** 2 @ MEL + 1e-3)
    loud = mel.mean(1) - np.log(1e-3)
    loud /= np.percentile(loud, 95) + 1e-6
    speech = loud > 0.3
    tone = mel @ DCT
    tone = (tone - tone[speech].mean(0)) / (tone[speech].std(0) + 1e-6) * speech[:, None]
    return np.hstack([tone, 2 * np.gradient(tone, axis=0), 8 * loud[:, None]])


def match(known: np.ndarray, known_rate: int, speech: np.ndarray, rate: int) -> np.ndarray:
    """For every 10 ms of the known recording, the ms at which the speech says the same thing."""
    a, b = _features(known, known_rate), _features(speech, rate)
    gap = np.sqrt(np.maximum(0, (a ** 2).sum(1)[:, None] + (b ** 2).sum(1) - 2 * a @ b.T))
    n, m = gap.shape
    cost = np.full((n + 1, m + 1), np.inf)
    cost[0, 0] = 0
    for total in range(2, n + m + 1):  # one diagonal at a time, which numpy can do in one go
        i = np.arange(max(1, total - m), min(n, total - 1) + 1)
        j, here = total - i, gap[i - 1, total - i - 1]
        cost[i, j] = np.minimum(cost[i - 1, j - 1] + 1.4 * here, np.minimum(cost[i - 1, j], cost[i, j - 1]) + here)
    pairs, i, j = [[] for _ in range(n)], n, m
    while i and j:
        pairs[i - 1].append(j - 1)
        here = gap[i - 1, j - 1]
        step = np.argmin([cost[i - 1, j - 1] + 1.4 * here, cost[i - 1, j] + here, cost[i, j - 1] + here])
        i, j = i - (step != 2), j - (step != 1)
    return np.array([np.mean(p) if p else 0 for p in pairs]) * 1000 * HOP / RATE
