"""English for the Hindi voice, so that one person speaks both languages.

espeak-ng turns English into sounds, and these tables swap each for the nearest one that the
Hindi speaker was trained on, which is also how English sounds in India.
"""
import re

from piper_tts.phonemize_espeak import ESPEAK_LOCK, EspeakPhonemizer

# Names and words that espeak-ng guesses wrong, in the sounds of the voice
SAY = {
    "dehleez": "dˌəhəlˈiːz", "asha": "ˈaːʃaː", "meera": "mˈiːɾaː", "rohan": "ɾˈoːhən", "dev": "dˈeːʋ", "rao": "ɾˈaːʋ",
    "verma": "ʋˈʌɾmaː", "sharma": "ʃˈʌɾmaː", "nivaro": "nɪʋˈaːɾoː", "nivara": "nɪʋˈaːɾaː", "nivaara": "nɪʋˈaːɾaː",
    "rivan": "ɾɪʋˈaːn", "daroo": "dˈaːɾuː", "daro": "dˈaːɾoː", "rupee": "ɾuːpˈiː", "rupees": "ɾuːpˈiːz",
    "delhivery": "dɛːlˈɪʋəɾiː", "india": "ˈɪɳɖɪjaː", "welcome": "ʋˈeːlkəm", "goodbye": "ɡˌʊɖbˈaːɪ",
    "here": "hˈiːjəɾ", "approve": "ˌəpɾˈuːʋ", "approved": "ˌəpɾˈuːʋɖ",
}
NAMES = re.compile(r"\b(" + "|".join(SAY) + r")\b", re.IGNORECASE)

# In order: the American flap in "city" first, before r takes that symbol
SWAP = [(re.compile(old), new) for old, new in [
    ("ɾ|ʔ", "ʈ"), ("tʃ", "c"), ("dʒ|ʒ", "ɟ"), ("θ", "tʰ"), ("t(?!ʰ)", "ʈ"), ("d", "ɖ"), ("ð", "d"), ("[wv]", "ʋ"),
    ("ɚ", "əɹ"), ("ɜːɹ?", "əɹ"), ("əɹɹ", "əɹ"), ("[ɹr]", "ɾ"),
    ("aɪ", "aːɪ"), ("aʊ", "aːʊ"), ("eɪ", "eː"), ("oʊ|oː", "oː"), ("ɔɪ", "ɔːɪ"),
    ("ɑː(?=ɾ)", "aː"), ("ɑː?", "ɔ"), ("æ", "ɛː"), ("ᵻ", "ɪ"), ("ɐ", "ə"), ("ɫ", "l"), ("g", "ɡ"), ("ʲ", ""),
    ("ŋ(?![kɡ])", "ŋɡ"), ("(?<=ˈ)ə", "ʌ"),
]]
espeak = EspeakPhonemizer()


def sounds(text: str) -> str:
    text = re.sub(r"(\d) (?=\d)", r"\1, ", text)  # a telephone number, one digit at a time
    spoken = ""
    for i, part in enumerate(NAMES.split(text)):
        if i % 2:
            spoken += SAY[part.lower()]
            continue
        if not re.search(r"\w", part):
            spoken += part
            continue
        with ESPEAK_LOCK:
            found = " ".join("".join(sentence) for sentence in espeak.phonemize("en-us", part)).strip()
        if not re.search(r"[.!?]\s*$", part):  # espeak-ng ends every piece with a full stop
            found = found.rstrip(".")
        for old, new in SWAP:
            found = old.sub(new, found)
        # It also drops whatever comes before the first word, such as a comma
        spoken += re.match(r"\W*", part)[0] + found + " " * part[-1].isspace()
    return re.sub(r"\s+", " ", spoken).strip()
