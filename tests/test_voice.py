"""Turn taking with stand-in models, then one round trip with the real ones if installed."""
import asyncio
import json
import struct
import time
from difflib import SequenceMatcher

import numpy as np
import pytest
from fastapi.testclient import TestClient

from server import config, db, llm, stt, supertonic, tts, vad
from server.gates import door
from server.main import app

ORIGIN = {"origin": "http://localhost:8000"}
LOUD = np.full(vad.FRAME, 9000, dtype="<i2").tobytes()
QUIET = bytes(vad.FRAME * 2)


def by_volume(frame):
    return 0.95 if abs(int(frame[0])) > 1000 else 0.0


# ---------- turn detection ----------

def events(ears, pcm, **kw):
    return list(ears.feed(pcm, **kw))


def test_turn_has_start_pause_and_end():
    ears = vad.Ears(by_volume)
    assert events(ears, LOUD * 2) == []
    assert events(ears, LOUD * 8) == ["start"]
    assert events(ears, QUIET * 6) == ["pause"]
    assert events(ears, QUIET * 12) == []
    assert events(ears, QUIET) == ["end"]
    assert not ears.talking and ears.turn == []


def test_short_pause_does_not_end_the_turn():
    ears = vad.Ears(by_volume)
    assert events(ears, LOUD * 8 + QUIET * 10 + LOUD * 8) == ["start", "pause"]
    assert ears.talking


def test_frames_may_arrive_in_any_size():
    ears, seen = vad.Ears(by_volume), []
    stream = LOUD * 8 + QUIET * 19
    for i in range(0, len(stream), 700):
        seen += events(ears, stream[i:i + 700])
    assert seen == ["start", "pause", "end"]


def test_interrupting_needs_longer_speech():
    ears = vad.Ears(by_volume)
    assert events(ears, LOUD * 7 + QUIET, barge_in=True) == []
    assert events(ears, LOUD * 8, barge_in=True) == ["start"]


def test_endless_speech_is_cut(monkeypatch):
    monkeypatch.setattr(config, "MAX_TURN_SECONDS", 1)
    assert events(vad.Ears(by_volume), LOUD * 32) == ["start", "end"]


# ---------- mouth shapes ----------

def test_sounds_become_timed_mouth_shapes():
    # "bye": the stress mark's time goes to the vowel, and the diphthong gets two shapes
    cues = tts.mouth_cues([("^", 100), ("b", 50), ("ˈ", 20), ("aɪ", 100), ("$", 30)])
    assert cues == [(0, "sil", 0), (100, "PP", 0), (150, "AA", 1), (216, "EE", 1),
                    (270, "sil", 0), (300, "sil", 0)]


def test_hindi_marks_hold_the_shape_before_them():
    cues = tts.mouth_cues([("p", 40), ("ʰ", 30), ("u", 60), ("ː", 50), ("l", 40)])
    assert [c[:2] for c in cues] == [(0, "PP"), (70, "OO"), (180, "DD"), (220, "sil")]


# ---------- sessions with stand-in models ----------

@pytest.fixture
def session(monkeypatch, tmp_path):
    """A started session; stt.heard is what the stand-in transcriber returns."""
    monkeypatch.setattr(config, "ALLOWED_ORIGINS", {ORIGIN["origin"]})
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(db, "_db", None)

    async def no_model(expects, text):
        return None

    monkeypatch.setattr(llm, "read", no_model)
    monkeypatch.setattr(vad, "silero", lambda: by_volume)
    monkeypatch.setattr(stt, "_model", object())
    monkeypatch.setattr(stt, "heard", "I am Asha.", raising=False)
    monkeypatch.setattr(stt, "sizes", [], raising=False)

    def fake(model, audio, lang, hint=None):
        stt.sizes.append(len(audio))
        if isinstance(stt.heard, Exception):
            raise stt.heard
        return stt.heard

    monkeypatch.setattr(stt, "_run", fake)
    monkeypatch.setattr(tts, "ready", lambda: True)

    async def speak(sentence, lang, mood):
        return bytes(22050 * 2), [(0, "sil", 0)], 22050  # one second

    monkeypatch.setattr(tts, "speak", speak)
    with TestClient(app).websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "start", "gate": "door", "lang": "en"})
        read(ws, "said")
        yield ws


def read(ws, last):
    """Everything up to and including the next message of type `last`."""
    seen = []
    while True:
        frame = ws.receive()
        if frame.get("bytes"):
            seen.append({"type": "audio", "id": struct.unpack("<I", frame["bytes"][:4])[0]})
            continue
        seen.append(json.loads(frame["text"]))
        if seen[-1]["type"] == last:
            return seen


def kinds(messages):
    return [m["type"] for m in messages]


def test_spoken_turn_is_captioned_and_answered(session):
    session.send_bytes(LOUD * 14)
    session.send_bytes(QUIET * 19)
    seen = read(session, "said")
    assert {"type": "heard", "text": "I am Asha.", "final": True} in seen
    order = [k for k in kinds(seen) if k in ("cancel", "heard", "say", "audio", "said")]
    assert order == ["cancel", "heard", "say", "audio", "audio", "said"]


def test_the_pause_transcription_is_reused(session):
    session.send_bytes(LOUD * 14)
    session.send_bytes(QUIET * 19)
    read(session, "said")
    assert len(stt.sizes) == 1


def test_a_cough_is_ignored(session):
    stop_playing(session)
    session.send_bytes(LOUD * 4)
    session.send_bytes(QUIET * 19)
    session.send_json({"type": "human"})
    seen = read(session, "said")
    assert "heard" not in kinds(seen)
    assert [m["text"] for m in seen if m["type"] == "say"] == [door.HUMAN["en"]]


def test_silence_from_the_transcriber_escalates_to_a_person(session):
    stt.heard = ""
    lines = []
    for _ in range(3):
        stop_playing(session)
        session.send_bytes(LOUD * 14)
        session.send_bytes(QUIET * 19)
        lines += [m["text"] for m in read(session, "said") if m["type"] == "say"]
    assert "did not understand" in lines[0]
    assert "ask for a person" in lines[2]


def test_slow_model_gives_a_plain_message(session):
    stt.heard = TimeoutError()
    session.send_bytes(LOUD * 14)
    session.send_bytes(QUIET * 19)
    assert read(session, "error")[-1]["code"] == "overloaded"


@pytest.fixture
def slow_model(session, monkeypatch):
    def slow(model, audio, lang, hint=None):
        stt.sizes.append(len(audio))
        time.sleep(0.3)
        return "words"

    monkeypatch.setattr(stt, "_run", slow)
    stop_playing(session)


def test_stop_forgets_the_unanswered_turn(session, slow_model):
    session.send_bytes(LOUD * 14)
    session.send_bytes(QUIET * 19)
    read(session, "status")
    stop_playing(session)  # while the first turn is still being transcribed
    session.send_bytes(LOUD * 14)
    session.send_bytes(QUIET * 19)
    read(session, "said")
    assert max(stt.sizes) < vad.FRAME * 40


def test_carrying_on_after_a_pause_joins_both_halves(session, slow_model):
    session.send_bytes(LOUD * 14)
    session.send_bytes(QUIET * 19)  # turn over, transcription still running
    session.send_bytes(LOUD * 14)
    session.send_bytes(QUIET * 19)
    seen = read(session, "said")
    assert kinds(seen).count("heard") == 1
    assert max(stt.sizes) >= vad.FRAME * 40


def test_faster_than_real_time_audio_is_cut_off(session):
    for _ in range(20):
        session.send_bytes(QUIET * 16)
    assert read(session, "error")[-1]["code"] == "too_fast"


def stop_playing(ws):
    ws.send_json({"type": "stop"})
    read(ws, "cancel")


# ---------- the real models ----------

@pytest.mark.skipif(
    not (config.MODEL_DIR / config.STT_MODEL / "model.bin").exists(), reason="models not installed")
@pytest.mark.parametrize("lang,sentence", [
    ("en", "I have a parcel for the second floor."),
    ("hi", "मेरे पास एक पार्सल है।"),
])
def test_real_voice_is_heard_by_the_real_models(lang, sentence):
    if not stt.ready():
        stt.load()
        tts.load()
    speech, cues, rate = tts._run(sentence, lang)
    pcm = np.frombuffer(speech, dtype=np.int16)
    assert len({shape for _, shape, _ in cues}) >= 6
    assert abs(cues[-1][0] - len(pcm) * 1000 / rate) < 2  # timings match the audio
    at_16k = np.interp(np.arange(0, len(pcm), rate / vad.RATE), np.arange(len(pcm)), pcm)
    stream = at_16k.astype("<i2").tobytes() + QUIET * 25
    ears, turn = vad.Ears(vad.silero()), None
    for event in ears.feed(stream):
        if event == "end":
            turn = np.concatenate(ears.turn)
    text = stt._run(stt._model, turn, lang)
    # Close, not exact: this checks the pipeline, and the small model does misspell words
    assert SequenceMatcher(None, text, sentence).ratio() > 0.8, text


def test_lips_find_their_place_in_another_recording():
    """The same tones, said at another pace, must be matched up to within 40 ms."""
    def tones(lengths, rate):
        return np.concatenate([np.sin(np.arange(int(s * rate)) * 2 * np.pi * hz / rate) if hz else np.zeros(int(s * rate))
                               for s, hz in zip(lengths, (0, 300, 900, 0, 2200, 500, 0))])
    slow, fast = (0.2, 0.3, 0.2, 0.2, 0.3, 0.4, 0.2), (0.05, 0.2, 0.2, 0.1, 0.15, 0.3, 0.1)
    times = supertonic.match(tones(slow, 22050), 22050, tones(fast, 44100), 44100)
    found = np.interp(np.cumsum(slow)[:-1] * 1000, np.arange(len(times)) * 10, times)
    assert np.abs(found - np.cumsum(fast)[:-1] * 1000).max() < 40


def test_visitor_words_never_reach_the_disk(monkeypatch):
    monkeypatch.setattr(tts, "_fixed", lambda *_: pytest.fail("a visitor's words were kept"))
    monkeypatch.setattr(tts, "_run", lambda *_: (b"", [], 44100))
    asyncio.run(tts.speak("Asha Verma, with a parcel.", "en"))


def test_hindi_flap_is_not_a_pause():
    assert [c[1] for c in tts.mouth_cues([("o", 50), ("r", 30), (".", 30), ("n", 40)])] == ["OH", "RR", "DD", "sil"]


def test_hindi_numbers_are_written_out():
    assert len(tts.HINDI) == 100
    said = {"5": "पाँच", "100": "एक सौ", "20000": "बीस हज़ार", "9450": "नौ हज़ार चार सौ पचास", "05": "शून्य, पाँच"}
    assert {digits: tts.hindi_number(digits) for digits in said} == said
