"""Who may do what. The resident password only starts a pairing; the paired phone then holds a
session cookie. A caller link opens one gate and nothing else. Only hashes are stored."""
import hashlib
import hmac
import secrets
import time
from collections import deque

from . import config, db

PAIR_SECONDS = 120
LINK_SECONDS = 24 * 3600
DEVICE_SECONDS = 30 * 24 * 3600

_pairs: dict[str, dict] = {}  # by kiosk secret; in memory, gone after two minutes
_attempts: deque[float] = deque()


class Denied(Exception):
    """The reason is one of the codes that the page can explain."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _live(pairs=_pairs):
    now = time.time()
    for key in [k for k, p in pairs.items() if p["expires"] < now]:
        del pairs[key]
    return pairs


def start_pairing(password: str) -> tuple[str, str]:
    """On the kiosk. Returns its secret and the token that goes into the QR code."""
    if len(config.RESIDENT_PASSWORD) < 8:
        raise Denied("no_password")
    now = time.time()
    while _attempts and _attempts[0] < now - 60:
        _attempts.popleft()
    if len(_attempts) >= 5:  # for everyone together, so that changing address does not help
        raise Denied("slow_down")
    if not hmac.compare_digest(password.encode(), config.RESIDENT_PASSWORD.encode()):
        _attempts.append(now)
        raise Denied("wrong_password")
    _live().clear()  # one pairing at a time
    kiosk, token = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    _pairs[kiosk] = {"token": _hash(token), "phone": None, "code": None, "ok": False, "expires": now + PAIR_SECONDS}
    return kiosk, token


def claim(token: str) -> tuple[str, str]:
    """On the phone, once per QR code. Returns the phone's secret and the code to compare."""
    for pair in _live().values():
        if pair["token"] and hmac.compare_digest(pair["token"], _hash(token)):
            phone, pair["token"] = secrets.token_urlsafe(24), None
            pair["phone"], pair["code"] = _hash(phone), f"{secrets.randbelow(10000):04}"
            return phone, pair["code"]
    raise Denied("pair_expired")


def pairing(kiosk: str) -> dict:
    pair = _live().get(kiosk)
    if not pair:
        raise Denied("pair_expired")
    return pair


def confirm(kiosk: str, code: str):
    """On the kiosk: the person there saw the same code on the phone."""
    pair = pairing(kiosk)
    if not pair["code"] or not hmac.compare_digest(pair["code"], code):
        raise Denied("pair_expired")
    pair["ok"] = True


def finish(phone: str) -> str | None:
    """On the phone: its session token, once the kiosk has confirmed. Works a single time."""
    for kiosk, pair in _live().items():
        if pair["phone"] and hmac.compare_digest(pair["phone"], _hash(phone)):
            if not pair["ok"]:
                return None
            del _pairs[kiosk]
            return _issue("device", DEVICE_SECONDS)
    raise Denied("pair_expired")


# ---------- tokens kept in the database ----------

def _issue(kind: str, seconds: float) -> str:
    token = secrets.token_urlsafe(32)
    db.connect().execute("INSERT INTO tokens VALUES (?, ?, ?)", (_hash(token), kind, time.time() + seconds))
    return token


def _valid(kind: str, token: str | None) -> bool:
    return bool(token) and db.connect().execute(
        "SELECT 1 FROM tokens WHERE hash = ? AND kind = ? AND expires > ?",
        (_hash(token), kind, time.time())).fetchone() is not None


def new_caller_link() -> str:
    return _issue("caller", LINK_SECONDS)


def is_caller(token: str | None) -> bool:
    return _valid("caller", token)


def is_resident(token: str | None) -> bool:
    return _valid("device", token)


def forget(token: str):
    db.connect().execute("DELETE FROM tokens WHERE hash = ?", (_hash(token),))
