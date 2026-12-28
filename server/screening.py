"""Compares names with the invented list in data/test-list.json. It only points a person to
similar spellings: a score says nothing about who somebody is."""
import json
import re
import unicodedata

from rapidfuzz import fuzz

from . import config

ENTRIES = json.loads((config.ROOT / "data" / "test-list.json").read_text("utf-8"))["entries"]
REVIEW_FROM = 80  # similarity, 0 to 100
LEGAL = set("""ltd limited pvt private llc llp inc co company corp corporation gmbh plc the
    लिमिटेड प्राइवेट कंपनी""".split())


def simplify(name: str) -> str:
    name = unicodedata.normalize("NFKD", name.casefold())
    name = "".join(c for c in name if not (unicodedata.combining(c) and c < "\u0900") and c != "\u093c")
    name = re.sub(r"[^\w\u0900-\u097F]+", " ", name.replace("\u0901", "\u0902"))
    return " ".join(w for w in name.split() if w not in LEGAL)


def similarity(a: str, b: str) -> int:
    a, b = simplify(a), simplify(b)
    if not a or not b:
        return 0
    joined = fuzz.ratio(a.replace(" ", ""), b.replace(" ", ""))
    return round(max(joined, fuzz.token_sort_ratio(a, b)))


def screen(names: list[str]) -> list[dict]:
    """Possible matches, best first. An empty list means that no match was found."""
    found = []
    for name in names:
        for entry in ENTRIES:
            alias = max([entry["name"], *entry["aliases"]], key=lambda known: similarity(name, known))
            score = similarity(name, alias)
            if score >= REVIEW_FROM:
                found.append({"said": name, "id": entry["id"], "name": entry["name"], "alias": alias, "score": score})
    return sorted(found, key=lambda match: -match["score"])
