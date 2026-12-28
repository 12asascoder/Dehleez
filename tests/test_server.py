import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server import auth, config, ws
from server.main import app

client = TestClient(app)
GOOD = {"origin": "http://localhost:8000"}


def connect(headers=GOOD):
    return client.websocket_connect("/ws", headers=headers)


def until(session, kind):
    """The next message of this kind, skipping others."""
    while True:
        message = session.receive_json()
        if message["type"] == kind:
            return message


@pytest.fixture(autouse=True)
def origins(monkeypatch, offline):
    monkeypatch.setattr(config, "ALLOWED_ORIGINS", {GOOD["origin"]})


def test_page_is_served_with_security_headers():
    r = client.get("/")
    assert r.status_code == 200 and "Dehleez" in r.text
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert "camera=()" in r.headers["permissions-policy"]


@pytest.mark.parametrize("headers", [{}, {"origin": "https://evil.example"}])
def test_foreign_origin_is_rejected(headers):
    with pytest.raises(WebSocketDisconnect), connect(headers):
        pass


@pytest.mark.parametrize("gate", ["door", "call", "vendor", "approve"])
@pytest.mark.parametrize("lang,ai", [("en", "AI"), ("hi", "एआई")])
def test_greeting_says_it_is_an_ai(gate, lang, ai):
    with connect() as s:
        s.send_json({"type": "start", "gate": gate, "lang": lang, "token": auth.new_caller_link()})
        assert ai in until(s, "say")["text"]


@pytest.mark.parametrize("bad", [
    "not json", '{"type":"approve"}', '{"type":"stop"}',
    '{"type":"text","text":"typing is not a thing"}', '{"type":"start","gate":"x","lang":"en"}',
    '{"type":"start","gate":"door","lang":"en","extra":1}',
])
def test_bad_messages_get_an_error_and_the_session_survives(bad):
    with connect() as s:
        s.send_text(bad)
        assert s.receive_json() == {"type": "error", "code": "bad_message"}
        s.send_bytes(b"\x00\x01")  # audio before Start is ignored
        s.send_json({"type": "start", "gate": "door", "lang": "en"})
        assert s.receive_json()["type"] == "voice"


def test_connection_cap_and_release(monkeypatch):
    monkeypatch.setattr(config, "MAX_SESSIONS_PER_IP", 1)
    with connect() as first:
        first.send_json({"type": "start", "gate": "door", "lang": "en"})
        until(first, "said")
        with connect() as second:
            assert second.receive_json()["code"] == "busy"
        first.send_json({"type": "end"})
        assert "Goodbye" in until(first, "say")["text"]
        until(first, "said")
    assert ws.live.total() == 0


def test_flood_is_cut_off(monkeypatch):
    monkeypatch.setattr(config, "MAX_MESSAGES_PER_10S", 2)
    with connect() as s:
        for _ in range(3):
            s.send_json({"type": "lang", "lang": "hi"})
        assert s.receive_json()["code"] == "too_fast"


def test_session_length_is_capped(monkeypatch):
    monkeypatch.setattr(config, "MAX_SESSION_SECONDS", 0.05)
    with connect() as s:
        assert s.receive_json()["code"] == "expired"
