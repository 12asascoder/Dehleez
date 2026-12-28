"""Pairing, tokens and what each kind of visitor may do."""
import json
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server import auth, config, db, hub, main, resident, ws
from server.gates.door import ANSWERS, Door
from server.main import app

ORIGIN = "http://localhost:8000"
HEAD = {"origin": ORIGIN}
PASSWORD = "only-for-this-test"

pytestmark = pytest.mark.usefixtures("offline")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(config, "RESIDENT_PASSWORD", PASSWORD)
    monkeypatch.setattr(config, "ALLOWED_ORIGINS", {ORIGIN})
    auth._pairs.clear()
    auth._attempts.clear()
    hub.phones.clear()


@pytest.fixture
def kiosk():
    return TestClient(app, base_url=ORIGIN)


@pytest.fixture
def phone():
    return TestClient(app, base_url=ORIGIN)


def post(client, path, **body):
    return client.post(path, json=body, headers=HEAD)


def begin(kiosk):
    started = post(kiosk, "/pair/start", password=PASSWORD).json()
    return started["secret"], started["url"].split("#pair=")[1]


def pair(kiosk, phone):
    secret, token = begin(kiosk)
    claimed = post(phone, "/pair/claim", secret=token).json()
    code = post(kiosk, "/pair/look", secret=secret).json()["code"]
    assert code == claimed["code"] and len(code) == 4
    assert post(phone, "/pair/finish", secret=claimed["secret"]).json() == {"ok": False}  # not confirmed yet
    assert post(kiosk, "/pair/confirm", secret=secret, code=code).json() == {"ok": True}
    done = post(phone, "/pair/finish", secret=claimed["secret"])
    assert done.json() == {"ok": True}
    return done, claimed["secret"]


def test_pairing_sets_a_locked_down_cookie(kiosk, phone):
    done, _ = pair(kiosk, phone)
    cookie = done.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert phone.get("/resident/me").json() == {"paired": True}
    assert kiosk.get("/resident/me").json() == {"paired": False}


def test_cookie_is_secure_over_https(monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_ORIGINS", {ORIGIN})
    done, _ = pair(TestClient(app, base_url=ORIGIN), TestClient(app, base_url="https://localhost:8000"))
    assert "secure" in done.headers["set-cookie"].lower()


def test_tokens_work_once(kiosk, phone):
    secret, token = begin(kiosk)
    first = post(phone, "/pair/claim", secret=token)
    assert first.status_code == 200
    assert post(phone, "/pair/claim", secret=token).json() == {"code": "pair_expired"}
    _, used = pair(kiosk, phone)
    assert post(phone, "/pair/finish", secret=used).status_code == 403


def test_pairing_expires(kiosk, phone, monkeypatch):
    secret, token = begin(kiosk)
    later = auth.time.time() + auth.PAIR_SECONDS + 1
    monkeypatch.setattr(auth.time, "time", lambda: later)
    assert post(phone, "/pair/claim", secret=token).status_code == 403


def test_wrong_code_does_not_confirm(kiosk, phone):
    secret, token = begin(kiosk)
    code = post(phone, "/pair/claim", secret=token).json()["code"]
    wrong = f"{(int(code) + 1) % 10000:04}"
    assert post(kiosk, "/pair/confirm", secret=secret, code=wrong).status_code == 403


def test_password_guessing_is_slowed_down(kiosk):
    for _ in range(5):
        assert post(kiosk, "/pair/start", password="guess").json() == {"code": "wrong_password"}
    assert post(kiosk, "/pair/start", password=PASSWORD).json() == {"code": "slow_down"}


@pytest.mark.parametrize("password", ["", "short"])
def test_no_pairing_without_a_real_password(kiosk, monkeypatch, password):
    monkeypatch.setattr(config, "RESIDENT_PASSWORD", password)
    assert post(kiosk, "/pair/start", password=password).json() == {"code": "no_password"}


@pytest.mark.parametrize("path", ["start", "claim", "look", "confirm", "finish"])
def test_other_sites_cannot_pair(kiosk, path):
    body = {"password": PASSWORD} if path == "start" else {"secret": "x", **({"code": "1234"} if path == "confirm" else {})}
    for headers in ({}, {"origin": "https://evil.example"}):
        assert kiosk.post(f"/pair/{path}", json=body, headers=headers).json() == {"code": "bad_origin"}


def test_oversized_requests_are_refused(kiosk):
    assert post(kiosk, "/pair/start", password="x" * 20000).status_code == 413
    chunked = kiosk.post("/pair/start", content=iter([b"{}"]), headers=HEAD)  # does not say how long it is
    assert chunked.status_code == 413


# ---------- the live connection ----------

def connect(client, headers=HEAD):
    return client.websocket_connect("ws://localhost:8000/resident", headers=headers)


def test_strangers_and_caller_links_cannot_open_the_resident_connection(kiosk):
    for cookie in (None, "nonsense", auth.new_caller_link()):
        if cookie:
            kiosk.cookies.set(resident.COOKIE, cookie)
        with pytest.raises(WebSocketDisconnect), connect(kiosk):
            pass


def test_other_sites_cannot_use_the_residents_cookie(kiosk, phone):
    pair(kiosk, phone)
    with pytest.raises(WebSocketDisconnect), connect(phone, {"origin": "https://evil.example"}):
        pass


def test_resident_token_is_not_a_caller_link(kiosk, phone):
    pair(kiosk, phone)
    assert not auth.is_caller(phone.cookies[resident.COOKIE])


def test_unread_messages_wait_for_the_phone_and_can_be_cleared(kiosk, phone):
    pair(kiosk, phone)
    db.save_message("door", {"name": "Asha"})
    with connect(phone) as live:
        assert live.receive_json()["items"][0]["name"] == "Asha"
        live.send_json({"type": "clear"})
        assert live.receive_json()["items"] == []
    assert db.messages() == []


def test_unpairing_ends_access(kiosk, phone):
    pair(kiosk, phone)
    with connect(phone) as live:
        live.receive_json()
        token = phone.cookies[resident.COOKIE]
        assert post(phone, "/resident/unpair").status_code == 200
        live.send_json({"type": "clear"})
        with pytest.raises(WebSocketDisconnect):
            live.receive_json()
    assert not auth.is_resident(token)


@pytest.mark.parametrize("bad", [
    "x", '{"type":"approve","id":1}', '{"type":"decide","id":1,"approve":true}',
    '{"type":"decide","id":1,"approve":true,"hash":"x","state":"approved"}'])
def test_malformed_taps_are_refused(kiosk, phone, bad):
    pair(kiosk, phone)
    with connect(phone) as live:
        live.receive_json()
        live.send_text(bad)
        assert live.receive_json() == {"type": "error", "code": "bad_message"}


def test_answer_after_the_visitor_left_is_not_pretended_to_arrive(kiosk, phone):
    pair(kiosk, phone)
    visit = db.save_message("door", {"options": ["later"]})
    with connect(phone) as live:
        live.receive_json()
        live.send_json({"type": "answer", "id": visit, "answer": "later"})
        assert live.receive_json() == {"type": "error", "code": "visitor_left"}
        live.send_json({"type": "answer", "id": visit, "answer": "open the gate"})
        assert live.receive_json() == {"type": "error", "code": "not_waiting"}


# ---------- caller links ----------

def test_call_gate_needs_a_link(kiosk, phone, monkeypatch):
    pair(kiosk, phone)
    with connect(phone) as live:
        live.receive_json()
        live.send_json({"type": "link"})
        token = live.receive_json()["url"].split("#call=")[1]
    for key, first in ((None, "error"), ("wrong", "error"), (token, "say")):
        with kiosk.websocket_connect("ws://localhost:8000/ws", headers=HEAD) as session:
            session.send_json({"type": "start", "gate": "call", "lang": "en", "token": key})
            assert session.receive_json()["type"] == "voice"
            assert session.receive_json()["type"] == first
    later = auth.time.time() + auth.LINK_SECONDS + 1
    monkeypatch.setattr(auth.time, "time", lambda: later)
    assert not auth.is_caller(token)


def test_only_hashes_are_stored():
    token = auth.new_caller_link()
    stored = json.dumps([list(row) for row in db.connect().execute("SELECT * FROM tokens")])
    assert token not in stored


# ---------- visitor and resident together ----------

def test_a_tap_on_the_phone_is_spoken_at_the_door(kiosk, phone, monkeypatch):
    pair(kiosk, phone)

    @dataclass
    class Ready(Door):  # what the visitor wants is already known
        details: dict = field(default_factory=lambda: {"name": "Asha", "purpose": "delivery", "company": "Amazon"})

    monkeypatch.setitem(ws.GATES, "door", Ready)
    monkeypatch.setattr(main, "load_models", lambda: None)  # no voices needed here

    with TestClient(app, base_url=ORIGIN) as shared:
        shared.cookies.update(phone.cookies)
        with connect(shared) as live, shared.websocket_connect("ws://localhost:8000/ws", headers=HEAD) as visitor:
            assert live.receive_json()["type"] == "items"
            visitor.send_json({"type": "start", "gate": "door", "lang": "en"})
            visitor.send_json({"type": "human"})
            item = live.receive_json()["item"]
            assert item["waiting"] and item["name"] == "Asha"
            live.send_json({"type": "got", "id": item["id"]})

            def line():
                while True:
                    message = visitor.receive()
                    if "text" in message and message["text"]:
                        message = json.loads(message["text"])
                        if message["type"] == "say":
                            return message["text"]
            text = line()
            while "sent this to the resident" not in text:
                text = line()
            live.send_json({"type": "answer", "id": item["id"], "answer": item["options"][0]})
            assert line() == ANSWERS[item["options"][0]]["en"]
