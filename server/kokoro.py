"""The English voice: Kokoro, a small open model, run with ONNX Runtime."""
import json
import re
from pathlib import Path

import numpy as np
import onnxruntime
from piper_tts.phonemize_espeak import ESPEAK_LOCK, EspeakPhonemizer

RATE = 24000
FRAME = 600  # samples in one unit of the lengths that the model gives

# espeak-ng guesses names by English rules ("a-SHA", "DAY-leez"), so these are spelled out.
SAY = {
    "dehleez": "dɛhlˈiːz", "asha": "ˈɑːʃə", "meera": "mˈiːɹə", "rohan": "ɹˈoʊhən", "dev": "dˈeɪv", "rao": "ɹˈaʊ",
    "verma": "vˈɜːmə", "sharma": "ʃˈɑːɹmə", "nivaro": "nɪvˈɑːɹoʊ", "nivara": "nɪvˈɑːɹə", "nivaara": "nɪvˈɑːɹə",
    "rivan": "ɹɪvˈɑːn", "daroo": "dəɹˈuː", "daro": "dˈɑːɹoʊ", "rupee": "ɹuːpˈiː", "rupees": "ɹuːpˈiːz",
    "delhivery": "dɛlˈɪvəɹi",
}
NAMES = re.compile(r"\b(" + "|".join(SAY) + r")\b", re.IGNORECASE)

# Kokoro writes some sounds with one symbol of its own. The first list is for both accents.
SPELL = [
    ("ɚɹ", "əɹ"), ("ʔn", "tᵊn"), ("əl", "ᵊl"), ("aɪ", "I"), ("aʊ", "W"), ("dʒ", "ʤ"), ("eɪ", "A"), ("tʃ", "ʧ"),
    ("ɔɪ", "Y"), ("ʲ", ""), ("ɚ", "əɹ"), ("r", "ɹ"), ("x", "k"), ("ç", "k"), ("ɐ", "ə"), ("ɬ", "l"), ("g", "ɡ"),
]
AMERICAN = [("oʊ", "O"), ("ɜːɹ", "ɜɹ"), ("ɜː", "ɜɹ"), ("ɪə", "iə"), ("ː", ""), ("ɾ", "T"), ("ʔ", "t"), ("o", "ɔ"), ("e", "A")]
BRITISH = [("oʊ", "Q"), ("əʊ", "Q"), ("eə", "ɛː"), ("iə", "ɪə"), ("ɾ", "t"), ("ʔ", "t"), ("e", "A")]
# The same symbols as ordinary sounds, for the mouth
SOUNDS = {"I": "aɪ", "W": "aʊ", "ʤ": "dʒ", "A": "eɪ", "ʧ": "tʃ", "Y": "ɔɪ", "O": "oʊ", "Q": "əʊ", "ᵊ": "ə", "T": "ɾ"}


class Kokoro:
    def __init__(self, folder: Path, voice: str, speed: float = 1.0, threads: int = 4):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        self.model = onnxruntime.InferenceSession(folder / "model.onnx", options, providers=["CPUExecutionProvider"])
        self.symbols = json.loads((folder / "tokenizer.json").read_text("utf-8"))["model"]["vocab"]
        self.voice = np.fromfile(folder / f"{voice}.bin", np.float32).reshape(-1, 1, 256)
        self.speed = np.array([speed], np.float32)
        self.british = voice.startswith("b")
        self.espeak = EspeakPhonemizer()

    def spell(self, text: str) -> str:
        """English words as Kokoro's symbols."""
        spoken = ""
        for i, part in enumerate(NAMES.split(text)):
            if i % 2:
                spoken += SAY[part.lower()]
            elif re.search(r"\w", part):
                with ESPEAK_LOCK:
                    found = "".join("".join(s) + " " for s in self.espeak.phonemize("en-gb-x-rp" if self.british else "en-us", part)).strip()
                # espeak-ng ends every piece with a full stop, also in the middle of a sentence
                if not re.search(r"[.!?]\s*$", part):
                    found = found.rstrip(".")
                # It also drops whatever comes before the first word, such as a comma
                spoken += re.match(r"\W*", part)[0] + found + " " * part[-1].isspace()
            else:
                spoken += part
        for old, new in SPELL + (BRITISH if self.british else AMERICAN):
            spoken = spoken.replace(old, new)
        # Without a stress it swallows the word "I", and espeak-ng joins "I am" into one word
        spoken = re.sub(r"(?<!\S)I(?=ˈæm|\s)", "ˌI", spoken.replace("Iˈæm", "I æm"))
        return re.sub(r"\s+", " ", spoken).strip()

    def say(self, text: str) -> tuple[np.ndarray, list[tuple[str, float]]]:
        """16-bit samples, and each sound with its length in ms."""
        symbols = [s for s in self.spell(text) if s in self.symbols][:len(self.voice) - 1]
        ids = np.array([[0, *(self.symbols[s] for s in symbols), 0]], np.int64)
        wave, lengths = self.model.run(None, {"input_ids": ids, "style": self.voice[len(symbols)], "speed": self.speed})
        pcm = (np.clip(wave.reshape(-1), -1, 1) * 32767).astype("<i2")
        # It reports fractions but speaks whole units, and at least one for each sound
        ms = np.maximum(1, np.round(lengths.reshape(-1))) * FRAME * 1000 / RATE
        # It starts with up to half a second of silence, which would only make the reply late
        loud = np.flatnonzero(np.abs(pcm) > 300)
        early = max(0, int(loud[0]) - RATE // 25) if len(loud) else 0
        pcm, ms[0] = pcm[early:], ms[0] - early * 1000 / RATE
        return pcm, [(SOUNDS.get(s, s), float(n)) for s, n in zip(["^", *symbols, "$"], ms)]
