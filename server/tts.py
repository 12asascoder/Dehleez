"""Text to speech, one sentence at a time: Kokoro for English and Piper for Hindi."""
import asyncio
import logging
import re
from concurrent.futures import ThreadPoolExecutor

from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig

from . import config, kokoro

# Mouth shapes for each sound (IPA), named after the usual animation chart.
SHAPES = {
    "PP": "pbmɓ", "FF": "fvʋɱ", "TH": "θð", "DD": "tdnlʈɖɳɭɾɽɫɗ", "KK": "kgɡŋxɣhɦqʔ",
    "CH": "ʃʒʂɕʑcɟɲ", "SS": "sz", "RR": "ɹrɻ", "AA": "aɑɒæʌɐ", "EH": "eɛɜ", "AX": "əɚɝɘ",
    "EE": "iɪjyɨ", "OH": "oɔɵ", "OO": "uʊwɯ",
}
SHAPE_OF = {sound: shape for shape, sounds in SHAPES.items() for sound in sounds}

Cue = tuple[int, str, int]  # start in ms, mouth shape, 1 if the sound is stressed
Speech = tuple[bytes, list[Cue]]  # 16-bit mono PCM and the mouth shapes that go with it

log = logging.getLogger("uvicorn.error")
_worker = ThreadPoolExecutor(1, "tts")
_voices: dict[str, PiperVoice | kokoro.Kokoro] = {}
_ready_made: dict[tuple[str, str], "Speech"] = {}  # scripted sentences only, never visitors' words


def ready(lang: str) -> bool:
    return lang in _voices


def rate(lang: str) -> int:
    if lang == "en":
        return kokoro.RATE
    # The voice is made slower by the same amount, so this raises the pitch and not the speed
    return round(_voices[lang].config.sample_rate * config.LIFT_HI)


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?।])\s+", text.strip()) if s]


def load():
    for lang, name in config.VOICES.items():
        path = config.MODEL_DIR / ("piper" if lang == "hi" else "kokoro") / f"{name}.{'onnx' if lang == 'hi' else 'bin'}"
        if not path.exists():
            log.warning("No voice at %s. Run setup.sh. Captions still work.", path)
            continue
        _voices[lang] = (PiperVoice.load(path, include_alignments=True) if lang == "hi"
                         else kokoro.Kokoro(path.parent, name, config.SPEED_EN, config.STT_THREADS))
        _run("1", lang)  # warm up
        log.info("Voice ready: %s", name)


def prepare(lines: list[dict[str, str]]):
    """Synthesise fixed lines ahead of time so that they start at once."""
    for line in lines:
        for lang, text in line.items():
            if ready(lang) and "{" not in text:
                for sentence in sentences(text):
                    _ready_made[lang, sentence] = _run(sentence, lang)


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


def _run(sentence: str, lang: str) -> Speech:
    if lang == "en":
        samples, sounds = _voices[lang].say(sentence)
        return samples.tobytes(), mouth_cues(sounds)
    # [[ ]] would be read by Piper as raw phonemes
    text = sentence.replace("[[", " ").replace("]]", " ")
    pcm, cues, hz = b"", [], rate(lang)
    how = SynthesisConfig(length_scale=config.LIFT_HI)
    for chunk in _voices[lang].synthesize(text, how, include_alignments=True):
        if chunk.phoneme_alignments:
            sounds = [(a.phoneme, a.num_samples * 1000 / hz)
                      for a in chunk.phoneme_alignments]
            cues += mouth_cues(sounds, len(pcm) / 2 * 1000 / hz)
        pcm += chunk.audio_int16_bytes
    return pcm, cues


async def speak(sentence: str, lang: str) -> Speech:
    done = _ready_made.get((lang, sentence))
    if done is not None:
        return done
    return await asyncio.get_running_loop().run_in_executor(_worker, _run, sentence, lang)
