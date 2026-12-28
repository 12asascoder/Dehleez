"""Pairing a phone with the kiosk, and the phone's live connection."""
import time
from typing import Annotated, Literal

import segno
from fastapi import APIRouter, Cookie, Header, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from . import approvals, auth, config, db, hub

router = APIRouter()
COOKIE = "dehleez_resident"
MAX_PHONES = 10


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Password(Body):
    password: str = Field(max_length=200)


class Secret(Body):
    secret: str = Field(max_length=100)


class Code(Secret):
    code: str = Field(pattern=r"^\d{4}$")


def check_origin(origin: Annotated[str | None, Header()] = None) -> str:
    if origin not in config.ALLOWED_ORIGINS:
        raise auth.Denied("bad_origin")
    return origin


def qr(text: str) -> list[str]:
    """The QR code as rows of 0 and 1. The page draws it, so no image has to be allowed in."""
    return ["".join("1" if cell else "0" for cell in row) for row in segno.make(text, micro=False).matrix]


# ---------- pairing ----------

@router.post("/pair/start")
async def start(body: Password, origin: Annotated[str | None, Header()] = None):
    base = check_origin(origin)
    kiosk, token = auth.start_pairing(body.password)
    url = f"{base}/#pair={token}"  # after the #, so it never reaches a server log
    return {"secret": kiosk, "url": url, "qr": qr(url), "seconds": auth.PAIR_SECONDS}


@router.post("/pair/claim")
async def claim(body: Secret, origin: Annotated[str | None, Header()] = None):
    check_origin(origin)
    phone, code = auth.claim(body.secret)
    return {"secret": phone, "code": code}


@router.post("/pair/look")
async def look(body: Secret, origin: Annotated[str | None, Header()] = None):
    """The kiosk asks whether a phone has scanned the code."""
    check_origin(origin)
    return {"code": auth.pairing(body.secret)["code"]}


@router.post("/pair/confirm")
async def confirm(body: Code, origin: Annotated[str | None, Header()] = None):
    check_origin(origin)
    auth.confirm(body.secret, body.code)
    return {"ok": True}


@router.post("/pair/finish")
async def finish(body: Secret, request: Request, response: Response,
                 origin: Annotated[str | None, Header()] = None):
    """The phone asks whether the kiosk has confirmed, and then gets its cookie."""
    check_origin(origin)
    token = auth.finish(body.secret)
    if token:
        response.set_cookie(COOKIE, token, max_age=auth.DEVICE_SECONDS, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
    return {"ok": bool(token)}


@router.get("/resident/me")
async def me(dehleez_resident: Annotated[str | None, Cookie()] = None):
    return {"paired": auth.is_resident(dehleez_resident)}


@router.post("/resident/unpair")
async def unpair(response: Response, dehleez_resident: Annotated[str | None, Cookie()] = None,
                 origin: Annotated[str | None, Header()] = None):
    check_origin(origin)
    if dehleez_resident:
        auth.forget(dehleez_resident)
    response.delete_cookie(COOKIE)
    return {"ok": True}


# ---------- the live connection ----------

class Got(Body):
    type: Literal["got"]
    id: int


class Answer(Body):
    type: Literal["answer"]
    id: int
    answer: str = Field(max_length=20)


class Review(Body):
    type: Literal["review"]
    id: int
    accept: bool


class Decide(Body):
    type: Literal["decide"]
    id: int
    approve: bool
    hash: str = Field(max_length=64)


class Link(Body):
    type: Literal["link"]


class Clear(Body):
    type: Literal["clear"]


parse = TypeAdapter(
    Annotated[Got | Answer | Review | Decide | Link | Clear, Field(discriminator="type")]
).validate_json


@router.websocket("/resident")
async def live(ws: WebSocket):
    origin, token = ws.headers.get("origin"), ws.cookies.get(COOKIE)
    if origin not in config.ALLOWED_ORIGINS or not auth.is_resident(token) or len(hub.phones) >= MAX_PHONES:
        await ws.close(1008)
        return
    await ws.accept()
    try:
        for item in db.messages():  # notice deadlines that passed while no phone was looking
            if item["gate"] == "approve":
                approvals.current(item["id"])
        await ws.send_json({"type": "items", "items": [hub.view(item) for item in db.messages()], "now": time.time()})
        hub.phones.add(ws)
        window, count = time.monotonic(), 0
        while True:
            text = await ws.receive_text()
            if time.monotonic() - window > 10:
                window, count = time.monotonic(), 0
            count += 1
            if count > config.MAX_MESSAGES_PER_10S or not auth.is_resident(token):  # may be unpaired meanwhile
                await ws.close(1008)
                return
            try:
                await handle(ws, parse(text), origin)
            except (ValidationError, approvals.Refused) as error:
                code = str(error) if isinstance(error, approvals.Refused) else "bad_message"
                await ws.send_json({"type": "error", "code": code})
    except (WebSocketDisconnect, RuntimeError, KeyError):
        pass
    finally:
        hub.phones.discard(ws)


async def handle(ws: WebSocket, msg, origin: str):
    match msg:
        case Got():
            hub.acknowledged(msg.id)
        case Answer():
            item = db.message(msg.id)
            if not item or msg.answer not in item.get("options", []) or item.get("answer"):
                raise approvals.Refused("not_waiting")
            if not hub.being_watched(msg.id):
                raise approvals.Refused("visitor_left")
            await hub.update(msg.id, answer=msg.answer)
        case Review():
            await approvals.review(msg.id, msg.accept)
        case Decide():
            await approvals.decide(msg.id, msg.approve, msg.hash)
        case Link():
            await ws.send_json({"type": "link", "url": f"{origin}/#call={auth.new_caller_link()}"})
        case Clear():
            db.clear()
            await hub.push({"type": "items", "items": []})
