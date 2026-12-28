"""Text to speech, one sentence at a time. One person speaks Hindi and English.

Supertonic is the voice that people hear. Piper only tells when each sound happens, for the lips.
"""
import asyncio
import hashlib
import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from piper_tts import PiperVoice

from . import config
from .supertonic import STEPS, Supertonic, match

# Mouth shapes for each sound (IPA), named after the usual animation chart.
SHAPES = {
    "PP": "pbmɓ", "FF": "fvʋɱ", "TH": "θð", "DD": "tdnlʈɖɳɭɾɽɫɗ", "KK": "kgɡŋxɣhɦqʔ",
    "CH": "ʃʒʂɕʑcɟɲ", "SS": "sz", "RR": "ɹrɻ", "AA": "aɑɒæʌɐ", "EH": "eɛɜ", "AX": "əɚɝɘ",
    "EE": "iɪjyɨ", "OH": "oɔɵ", "OO": "uʊwɯ",
}
SHAPE_OF = {sound: shape for shape, sounds in SHAPES.items() for sound in sounds}

Cue = tuple[int, str, int]  # start in ms, mouth shape, 1 if the sound is stressed
Speech = tuple[bytes, list[Cue], int]  # 16-bit mono PCM, the mouth shapes that go with it, and the sample rate

# How fast each mood speaks. 1 is the voice's own speed, which is hurried for a guard.
# ponytail: pace only; the voice picks its own melody from the words and punctuation
MOODS = {"neutral": 0.8, "warm": 0.83, "concerned": 0.75, "refusing": 0.76}

# Voices that give the timing of each sound
TIMING = {"en": "en_GB-northern_english_male-medium", "hi": "hi_IN-rohan-medium"}

# Words that the voice says better when they are spelled another way
SPELL = {"एआई": "ए आई", "कृपया": "क्रिपया", "Dehleez": "दहलीज़"}

# The voice stumbles over digits in Hindi, so they are written out
HINDI = """शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस
चालीस इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ
साठ इकसठ बासठ तिरेसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी
अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे""".split()

log = logging.getLogger("uvicorn.error")
_worker = ThreadPoolExecutor(1, "tts")
_voice: Supertonic | None = None
_timing: dict[str, PiperVoice] = {}
closing = threading.Event()  # set when the server stops
_ready_made: dict[tuple[str, str, str], Speech] = {}  # scripted sentences only, never visitors' words


def ready() -> bool:
    return _voice is not None


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?।])\s+", text.strip()) if s]


def hindi_number(digits: str) -> str:
    """20000 as बीस हज़ार. Very long numbers, and those that start with 0, are read digit by digit."""
    if len(digits) > 9 or digits[0] == "0":
        return ", ".join(HINDI[int(d)] for d in digits)
    left, words = int(digits), []
    for size, name in ((10_000_000, "करोड़"), (100_000, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        if left >= size:
            words += [HINDI[left // size], name]
            left %= size
    return " ".join(words + [HINDI[left]] if left else words)


def load():
    global _voice
    folder = config.MODEL_DIR / "supertonic-3"
    timing = {lang: config.MODEL_DIR / "piper" / f"{name}.onnx" for lang, name in TIMING.items()}
    missing = [path for path in (folder / "voice_styles" / f"{config.VOICE}.json", *timing.values()) if not path.exists()]
    if missing:
        log.warning("No voice at %s. Run setup.sh. Captions still work.", missing[0])
        return
    for lang, path in timing.items():
        _timing[lang] = PiperVoice.load(path, include_alignments=True)
    _voice = Supertonic(folder, config.VOICE)
    log.info("Voice ready: Supertonic %s", config.VOICE)


def prepare(lines: list[dict[str, str]]):
    """Make fixed lines ahead of time so that they start at once. The first run takes a few minutes."""
    closing.clear()
    for line in lines:
        for lang, text in line.items():
            if ready() and "{" not in text:
                for sentence in sentences(text):
                    if closing.is_set():
                        return
                    # One at a time on the worker, so that a waiting visitor is served in between
                    _ready_made[lang, sentence, "neutral"] = _worker.submit(_fixed, sentence, lang).result()


def _fixed(sentence: str, lang: str, mood: str = "neutral") -> Speech:
    """A scripted sentence, kept on disk for the next start. Never use this for a visitor's words."""
    name = hashlib.sha256(json.dumps([sentence, SPELL, lang, MOODS[mood], config.VOICE, STEPS]).encode()).hexdigest()[:20]
    sound, mouth = (config.MODEL_DIR / "supertonic-3" / "lines" / (name + end) for end in (".pcm", ".json"))
    if mouth.exists():
        return sound.read_bytes(), json.loads(mouth.read_text()), _voice.rate
    pcm, cues, rate = _run(sentence, lang, mood)
    sound.parent.mkdir(exist_ok=True)
    sound.write_bytes(pcm)
    mouth.write_text(json.dumps(cues))  # last, so that a half-written pair is never used
    return pcm, cues, rate


def mouth_cues(sounds: list[tuple[str, float]]) -> list[Cue]:
    """Turn (IPA symbol, length in ms) pairs into mouth shapes with start times."""
    cues: list[Cue] = []
    at, stressed, onset, before = 0, 0, None, ""
    for symbol, length in sounds:
        if symbol in "ˈˌ":  # belongs to the vowel that follows
            stressed = int(symbol == "ˈ")
            onset = at
        elif before + symbol == "r.":  # espeak-ng writes ड़ this way, and it is no pause
            pass
        elif symbol in "^$.,?!;:।—…":
            cues.append((round(at), "sil", 0))
        else:
            known = [SHAPE_OF[c] for c in symbol if c in SHAPE_OF]
            begins = at if onset is None else onset
            for i, shape in enumerate(known):  # a diphthong such as "aɪ" has two
                share = 0.55 * i / max(1, len(known) - 1)
                cues.append((round(begins + (at + length - begins) * share), shape, stressed))
            if known:
                stressed, onset = 0, None
            # Anything else (length marks, nasalisation, spaces) holds the shape before it.
        at += length
        before = symbol
    cues.append((round(at), "sil", 0))
    return cues


def _trim(speech: np.ndarray, rate: int) -> np.ndarray:
    """Cut the silence around the speech and bring every sentence to the same loudness."""
    size = rate // 100
    level = np.sqrt((speech[: len(speech) // size * size].reshape(-1, size) ** 2).mean(1))
    heard = np.flatnonzero(level > 0.03 * level.max())
    speech = speech[max(0, heard[0] - 6) * size:(heard[-1] + 13) * size]
    gain = min(0.13 / np.sqrt((level[level > 0.2 * level.max()] ** 2).mean()), 0.95 / np.abs(speech).max())
    fade = np.minimum(1, np.minimum(np.arange(len(speech)), np.arange(len(speech))[::-1]) / size)
    return speech * gain * fade


def _run(sentence: str, lang: str, mood: str = "neutral") -> Speech:
    text = re.sub(r"(\d) (?=\d)", r"\1, ", sentence)  # a telephone number, one digit at a time
    if lang == "hi":
        text = re.sub(r"[0-9]+", lambda digits: hindi_number(digits[0]), text)
    text = text.replace("[[", " ").replace("]]", " ")  # raw sounds for Piper must never come from a visitor's words
    rate = _voice.rate
    spelled = text  # for the voice only: Piper, which times the lips, reads the plain words
    for word, spelling in SPELL.items():
        spelled = spelled.replace(word, spelling)
    speech = _trim(_voice.say(spelled, lang, MOODS[mood]), rate)

    known, sounds = b"", []
    for chunk in _timing[lang].synthesize(text, include_alignments=True):
        known += chunk.audio_int16_bytes
        sounds += [(a.phoneme, a.num_samples) for a in chunk.phoneme_alignments or []]
    known_rate = _timing[lang].config.sample_rate
    times = match(np.frombuffer(known, np.int16) / 32768, known_rate, speech, rate)
    ends = np.cumsum([samples for _, samples in sounds]) * 1000 / known_rate
    ends = np.interp(ends, np.arange(len(times)) * 10, times)
    ends[-1] = len(speech) * 1000 / rate
    lengths = np.diff(ends, prepend=0)
    cues = mouth_cues([(symbol, length) for (symbol, _), length in zip(sounds, lengths)])
    return (speech * 32767).astype("<i2").tobytes(), cues, rate


async def speak(sentence: str, lang: str, mood: str = "neutral") -> Speech:
    done = _ready_made.get((lang, sentence, mood))
    if done is None:
        fixed = (lang, sentence, "neutral") in _ready_made  # a fixed line in a new mood
        make = _fixed if fixed else _run
        done = await asyncio.get_running_loop().run_in_executor(_worker, make, sentence, lang, mood)
        if fixed:
            _ready_made[lang, sentence, mood] = done
    return done
