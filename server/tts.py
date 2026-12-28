"""Text to speech with Piper, one sentence at a time. One person speaks Hindi and English."""
import asyncio
import logging
import re
from concurrent.futures import ThreadPoolExecutor

from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig

from . import config, english

# Mouth shapes for each sound (IPA), named after the usual animation chart.
SHAPES = {
    "PP": "pbmɓ", "FF": "fvʋɱ", "TH": "θð", "DD": "tdnlʈɖɳɭɾɽɫɗ", "KK": "kgɡŋxɣhɦqʔ",
    "CH": "ʃʒʂɕʑcɟɲ", "SS": "sz", "RR": "ɹrɻ", "AA": "aɑɒæʌɐ", "EH": "eɛɜ", "AX": "əɚɝɘ",
    "EE": "iɪjyɨ", "OH": "oɔɵ", "OO": "uʊwɯ",
}
SHAPE_OF = {sound: shape for shape, sounds in SHAPES.items() for sound in sounds}

Cue = tuple[int, str, int]  # start in ms, mouth shape, 1 if the sound is stressed
Speech = tuple[bytes, list[Cue], int]  # 16-bit mono PCM, the mouth shapes that go with it, and the sample rate

# How each mood sounds: pitch, then pace. Above 1 is higher and slower.
# ponytail: one setting for a whole sentence; Piper cannot stress a chosen word or laugh
MOODS = {"neutral": (1.08, 1.0), "warm": (1.13, 1.0), "concerned": (1.05, 1.08), "refusing": (1.02, 1.05)}

log = logging.getLogger("uvicorn.error")
_worker = ThreadPoolExecutor(1, "tts")
_voice: PiperVoice | None = None
_ready_made: dict[tuple[str, str, str], Speech] = {}  # scripted sentences only, never visitors' words


def ready() -> bool:
    return _voice is not None


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?।])\s+", text.strip()) if s]


def load():
    global _voice
    path = config.MODEL_DIR / "piper" / f"{config.VOICE}.onnx"
    if not path.exists():
        log.warning("No voice at %s. Run setup.sh. Captions still work.", path)
        return
    _voice = PiperVoice.load(path, include_alignments=True)
    _run("1", "en")  # warm up
    log.info("Voice ready: %s", config.VOICE)


def prepare(lines: list[dict[str, str]]):
    """Synthesise fixed lines ahead of time so that they start at once."""
    for line in lines:
        for lang, text in line.items():
            if ready() and "{" not in text:
                for sentence in sentences(text):
                    _ready_made[lang, sentence, "neutral"] = _run(sentence, lang)


def mouth_cues(sounds: list[tuple[str, float]], offset: float = 0) -> list[Cue]:
    """Turn (IPA symbol, length in ms) pairs into mouth shapes with start times."""
    cues: list[Cue] = []
    at, stressed, onset = offset, 0, None
    for symbol, length in sounds:
        if symbol in "ˈˌ":  # belongs to the vowel that follows
            stressed = int(symbol == "ˈ")
            onset = at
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
    cues.append((round(at), "sil", 0))
    return cues


def _run(sentence: str, lang: str, mood: str = "neutral") -> Speech:
    # [[ ]] marks raw sounds for Piper, so it must never come from a visitor's words
    text = sentence.replace("[[", " ").replace("]]", " ")
    if lang == "en":
        text = f"[[{english.sounds(text)}]]"
    lift, slow = MOODS[mood]
    # The voice is made slower by the same amount, so a higher rate raises the pitch and not the speed
    rate = round(_voice.config.sample_rate * lift)
    pcm, cues = b"", []
    for chunk in _voice.synthesize(text, SynthesisConfig(length_scale=lift * slow * config.PACE[lang]),
                                   include_alignments=True):
        if chunk.phoneme_alignments:
            sounds = [(a.phoneme, a.num_samples * 1000 / rate) for a in chunk.phoneme_alignments]
            cues += mouth_cues(sounds, len(pcm) / 2 * 1000 / rate)
        pcm += chunk.audio_int16_bytes
    return pcm, cues, rate


async def speak(sentence: str, lang: str, mood: str = "neutral") -> Speech:
    done = _ready_made.get((lang, sentence, mood))
    if done is None:
        done = await asyncio.get_running_loop().run_in_executor(_worker, _run, sentence, lang, mood)
        if (lang, sentence, "neutral") in _ready_made:  # a fixed line in a new mood
            _ready_made[lang, sentence, mood] = done
    return done
