"""Spoken numbers, in digits or in Hindi or English words."""
import re
import unicodedata

EN = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
EN |= {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
EN |= {"oh": 0, "o": 0, "a": 1, "an": 1}
HI_WORDS = """शून्य एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
    बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस
    छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस
    उनचास पचास इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरेसठ चौंसठ पैंसठ
    छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी
    अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे
    पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे""".split()
TIMES = {"hundred": 100, "thousand": 1000, "k": 1000, "lakh": 10**5, "lac": 10**5, "million": 10**6, "crore": 10**7,
         "सौ": 100, "हजार": 1000, "लाख": 10**5, "करोड़": 10**7}


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower()).replace("\u0901", "\u0902").replace("\u093c", "")
    return "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)


HI = {_plain(w): i for i, w in enumerate(HI_WORDS)} | {_plain("छः"): 6, _plain("छे"): 6, _plain("जीरो"): 0}
TIMES = {_plain(w): n for w, n in TIMES.items()}
WORDS = EN | HI
HALVES = {_plain("डेढ़"): 1.5, _plain("ढाई"): 2.5}


def amount(text: str) -> int | None:
    """A whole sum of money, such as "₹12,500", "twelve thousand five hundred" or "ढाई हज़ार"."""
    text = re.sub(r"(?<=\d),(?=\d)", "", _plain(text))
    total, part, seen = 0.0, 0.0, False
    for word in re.findall(r"\d+(?:\.\d+)?|[^\W\d_\u0964]+(?:[\u0900-\u0963]+[^\W\d_]*)*", text):
        if word[0].isdigit():
            part, seen = part + float(word), True
        elif word in TIMES and (seen or part):
            if TIMES[word] == 100:
                part = (part or 1) * 100
            else:
                total, part = total + (part or 1) * TIMES[word], 0.0
        elif word in HALVES:
            part, seen = part + HALVES[word], True
        elif word in WORDS and word not in ("a", "an", "o"):
            part, seen = part + WORDS[word], True
        elif word in ("a", "an"):
            part = part or 1
    total += part
    return int(total) if seen or total >= 100 else None


def phone(text: str) -> str | None:
    """7 to 15 digits, spoken one by one or in groups."""
    digits, repeat = "", 1
    for word in re.findall(r"\d+|[^\W\d_\u0964]+(?:[\u0900-\u0963]+[^\W\d_]*)*", _plain(text)):
        if word in ("double", _plain("डबल")):
            repeat = 2
        elif word in ("triple", _plain("ट्रिपल")):
            repeat = 3
        elif word.isdigit() or (word in WORDS and word not in ("a", "an") and WORDS[word] < 100):
            piece = word if word.isdigit() else str(WORDS[word])
            digits, repeat = digits + piece * repeat, 1
    return digits if 7 <= len(digits) <= 15 else None


def slowly(digits: str) -> str:
    """Digits written so that the voice reads them one by one, in groups."""
    size = 5 if len(digits) == 10 else 3
    return ", ".join(" ".join(digits[i:i + size]) for i in range(0, len(digits), size))
