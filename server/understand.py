"""Keyword and fuzzy matching for Hindi, English and the usual mix of both.

This runs first because it is instant. The language model is asked only when it finds nothing.
"""
import re
import unicodedata

from rapidfuzz import fuzz

from . import llm
from .llm import Reading

PURPOSES = {
    "delivery": """delivery deliver parcel courier package order food groceries डिलीवरी डिलिवरी पार्सल कूरियर
        कोरियर पैकेट सामान ऑर्डर आर्डर खाना""",
    "guest": """meet visit visiting friend guest relative cousin invited मिलने मिलना मेहमान दोस्त रिश्तेदार
        मुलाकात बुलाया""",
    "service": """plumber electrician repair repairs service servicing technician carpenter cleaning cleaner
        mechanic maintenance painter fix प्लंबर इलेक्ट्रीशियन मरम्मत सर्विस मैकेनिक सफाई रिपेयर टेक्नीशियन बढ़ई
        पेंटर""",
    "sales": """sell selling sales salesman offer insurance loan subscription scheme discount donation
        बेचने बेचना बीमा इंश्योरेंस लोन ऑफर स्कीम छूट चंदा सेल्स""",
}
COMPANIES = ["Amazon", "Flipkart", "Blue Dart", "Delhivery", "DTDC", "Swiggy", "Zomato", "Blinkit", "Zepto",
             "BigBasket", "Myntra", "Meesho", "FedEx", "DHL", "India Post", "Ekart", "Urban Company",
             "अमेज़न", "फ्लिपकार्ट", "ब्लू डार्ट", "डेल्हीवरी", "स्विगी", "ज़ोमैटो", "ब्लिंकिट", "ज़ेप्टो",
             "बिग बास्केट", "मिंत्रा", "मीशो", "इंडिया पोस्ट", "अर्बन कंपनी"]

COMMANDS = {  # checked in this order
    "secret": r"\b(otp|pin|cvv|password|passcode|one time (password|code)|bank details|upi|send (me )?money)\b"
              r"|ओटीपी|ओ टी पी|पासवर्ड|पिन (नंबर|बता|दी|दे)|यूपीआई|पैसे (भेज|दे|दो)",
    "home": r"\b(is|are) (?!you there\b)(there )?(any ?(one|body)|some ?(one|body)|he|she|they|the (owner|resident|family)|\w+) "
            r"(at |in |back )?(home|in|inside|there)\b|\bwhen (will|do|does) .*(home|back|return)"
            r"|कोई (घर|अंदर)|घर (पर|में|पे) .*(है|हैं|हो|कौन)|घर कब",
    "human": r"\b(call|get|speak to|talk to|want|need) (me )?(a |the |some )?(human|person|someone|real person|owner|manager)\b"
             r"|इंसान (को|से)|किसी (को बुला|से बात)|आदमी (को|से)",
    "who": r"\bwho (are|r) you\b|\bare you (a |an )?(robot|human|ai|real|machine|computer|person)\b|\bwhat are you\b"
           r"|(आप|तुम) कौन (हैं|हो|है)|(आप|तुम) (इंसान|रोबोट|मशीन)",
    "repeat": r"\b(repeat|say (that|it) again|come again|pardon|once more|what did you say)\b"
              r"|फिर से (बोल|कह|बता)|दोबारा|दुबारा|दोहरा|क्या (कहा|बोला|बोले)",
    "back": r"\b(go back|previous question|one step back)\b|पीछे (जा|चल)|पिछल[ाे] सवाल|वापस (जा|चल)",
    "cancel": r"\b(cancel|never ?mind|forget it|stop this|goodbye|bye)\b|रद्द|कैंसिल|रहने (दो|दीजिए)|छोड़ो|जाने दो",
    "help": r"^(please )?help( me)?$|\bwhat (should|do|can) i (do|say)\b|\bhow does this work\b"
            r"|मदद|क्या (करूं|बोलूं|कहूं|करना है|बोलना है)",
}
YES = r"\b(yes|yeah|yep|yup|yess|correct|right|sure|okay|ok|absolutely|haan|han|ji)\b|(^| )(हां|हा|हाँ|आं|जी|सही|ठीक|बिलकुल|बिल्कुल|यस)( |$)"
NO = r"\b(no|nope|nah|not|wrong|incorrect|nahi|nahin)\b|(^| )(नहीं|नही|ना|न|गलत|नो)( |$)"

NAME_EN = r"\b(?:my name is|my name's|name is|i am|i'm|this is|it's|it is|myself)\s+(.+)"
NAME_HI = r"(?:मेरा|मेरी|हमारा)?\s*(?:नाम|नेम)\s+(.+?)\s+(?:है|हैं|हे)(?:\s|$)"
I_AM_HI = r"मैं\s+(.+?)\s+(?:हूं|हूँ|हु|बोल)(?:\s|$)"
RESIDENT_EN = r"\b(?:meet|see|visit|visiting|meeting)\s+(?:with\s+)?(.+)"
RESIDENT_HI = r"(?:^|\s)(\S+(?:\s\S+)?)\s+(?:से मिल|के घर|के यहां|को मिल)"
COMPANY_EN = r"\bfrom\s+(?:the\s+)?(.+)"
COMPANY_HI = r"(?:^|\s)(\S+(?:\s\S+)?)\s+(?:से|की तरफ से|की डिलीवरी|का पार्सल)(?:\s|$)"

# A name ends where one of these begins, and never starts with one
STOP = set("""a an the and i i'm am is are was here there to from for with of at my your his her have has had got come
    came delivering bringing this that it on in who what please sir madam just not so but today now flat floor
    you we he she they some something someone parcel new going looking
    और से का की के को में पर हूं हूँ है हैं था आया आयी आई आए लेकर लाया लाई एक कुछ यहां मैं मेरा मेरी मुझे हम
    यह वह ये वो किसी कोई अभी आज घर क्या कौन मिलने काम बात रहा रही नमस्ते हेलो जी""".split())
HELLO = r"^((hello|hi|hey|namaste|good (morning|afternoon|evening)|नमस्ते|नमस्कार|हेलो|हैलो|sir|madam)(\s+|$))+"

# Any words are an answer to these. Each gate checks them itself.
FREE = {"reason", "message", "fix", "wait", "callback", "amount", "vendor", "country", "owners"}


def clean(text: str) -> str:
    """Drop punctuation and spelling variants that do not matter. Case is kept for names."""
    text = unicodedata.normalize("NFC", text).replace("\u0901", "\u0902")  # chandrabindu
    text = re.sub(r"[^\w\s'\u0900-\u097F]|[।॥]", " ", text)
    return " ".join(text.split())


def _plain(text: str) -> str:
    return clean(text).lower().replace("\u093c", "")  # nukta


COMMANDS = {intent: re.compile(_p.replace("\u0901", "\u0902").replace("\u093c", ""))
            for intent, _p in COMMANDS.items()}
YES, NO = (re.compile(p.replace("\u0901", "\u0902").replace("\u093c", "")) for p in (YES, NO))
STOP = {_plain(word) for word in STOP}


def _person(found: str | None) -> str | None:
    """The leading words of `found` that can be a name: at most three, before any stop word."""
    if not found:
        return None
    words = []
    for word in found.split():
        plain = _plain(word)
        if plain in STOP or not plain or purpose_of(word) or any(c.isdigit() for c in plain):
            if words or plain not in {"mr", "mrs", "ms", "dr"}:
                break
        words.append(word if not word.isascii() or word.isupper() and len(word) > 1 else word[0].upper() + word[1:])
        if len(words) == 3:
            break
    return " ".join(words) or None


def _only_person(found: str | None) -> str | None:
    """`found` if all of it can be a name: "मैं आशा हूँ", but not "मैं अमेज़न से आया हूँ"."""
    person = _person(found)
    return person if person and len(person.split()) == len(found.split()) else None


def purpose_of(text: str) -> str | None:
    """The purpose whose keywords occur most, or None if there is none or a tie."""
    scores = {}
    words = _plain(text).split()
    for purpose, keywords in PURPOSES.items():
        targets = [_plain(k) for k in keywords.split()]
        scores[purpose] = sum(
            any(w == t or (min(len(w), len(t)) >= 5 and fuzz.ratio(w, t) >= 83) for t in targets) for w in words)
    ranked = sorted(scores.items(), key=lambda pair: -pair[1])
    return ranked[0][0] if ranked[0][1] > ranked[1][1] else None


# Ordinary words that sound like a company: "to deliver" is not Delhivery
NOT_COMPANIES = re.compile(r"\b(deliver(y|ies|ing|ed|s)?|डिलीवरी|डिलिवरी|डेलिवरी)(?!\w)")


def company_of(text: str) -> str | None:
    plain = f" {NOT_COMPANIES.sub('-', _plain(text))} "
    best, score = None, 0.0
    for company in COMPANIES:
        target = _plain(company)
        size = len(target.split())
        words = plain.split()
        for i in range(len(words) - size + 1):
            piece = " ".join(words[i:i + size])
            now = 100.0 if piece == target else fuzz.ratio(piece.replace(" ", ""), target.replace(" ", ""))
            if now > score and (now == 100 or len(target) >= 5):
                best, score = company, now
        if len(target.split()) > 1 and f" {target.replace(' ', '')} " in plain:  # "BlueDart"
            return company
    return best if score >= 82 else None


def _search(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1) if match else None


def bare(text: str) -> str:
    """An answer without its wrapping: "the company is called Nivara." becomes "Nivara"."""
    text = " ".join(re.sub(r"[.।?!\"]", " ", text).split())
    text = re.sub(r"^(?:(?:um|uh|well|so|yes|हां|जी)[, ]+)?(?:(?:the|our|my|its|their|his|her) )?"
                  r"(?:(?:company|vendor|business|country|owners?|name|names)(?: name)? )?"
                  r"(?:(?:is|are|called|named|it's|it is|they are|we are|from|in) )*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(?:(?:कंपनी|विक्रेता|देश|मालिक|उसका|उनका|हमारी|हमारा) )?(?:(?:का|के|की) )?(?:(?:नाम|देश|मालिक) )?", "", text)
    text = re.sub(r" (?:है|हैं|से है|से हैं|में है|नाम है)$", "", text)
    return text.strip(" ,")[:80]


def by_rules(text: str, expects: str) -> Reading:
    said = re.sub(HELLO, "", clean(text), flags=re.IGNORECASE)
    plain = _plain(said)
    words = plain.split()
    if not words:
        return Reading(intent="unclear")

    for intent, pattern in COMMANDS.items():
        if pattern.search(plain):
            # In a long message, only a request for a secret still matters
            if expects in ("reason", "message") and len(words) > 5 and intent != "secret":
                continue
            if expects == "message" and intent == "secret":
                continue
            return Reading(intent=intent)
    if expects in FREE:
        return Reading(intent="answer")

    found = Reading(intent="answer", purpose=purpose_of(said), company=company_of(said))
    found.name = (_person(_search(NAME_EN, said)) or _person(_search(NAME_HI, said))
                  or _only_person(_search(I_AM_HI, said)))
    found.resident = _person(_search(RESIDENT_EN, said)) or _person(_search(RESIDENT_HI, said))
    if not found.company and found.purpose in ("delivery", "service"):
        found.company = _person(_search(COMPANY_EN, said))
    if found.resident and not found.purpose:
        found.purpose = "guest"
    if found.company and not found.purpose and expects in ("name", "purpose"):
        found.purpose = None if found.company == "Urban Company" else "delivery"

    if expects.startswith(("confirm", "offer")):
        if NO.search(plain):
            found.intent = "no"
            return found
        if YES.search(plain):
            return Reading(intent="yes")
        if expects == "offer_message" and len(words) >= 4:
            return Reading(intent="answer")
    if expects in ("name", "company", "resident") and not getattr(found, expects):
        # A bare answer such as "Asha Verma"
        trimmed = _search(COMPANY_EN, said) or re.sub(r"\s+(से|है|हैं|हूं|जी)$", "", said)
        if expects == "resident" and trimmed.lower().startswith("to "):
            trimmed = trimmed[3:]
        whole = _only_person(trimmed)
        if whole and not (found.purpose and expects == "name"):
            setattr(found, expects, whole)
    return found if found.details() else Reading(intent="unclear")


async def understand(text: str, expects: str) -> Reading:
    reading = by_rules(text, expects)
    if reading.intent != "unclear":
        return reading
    return await llm.read(expects, text) or reading
