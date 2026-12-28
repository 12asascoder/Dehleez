"""One WebSocket per conversation: origin check, limits, turn taking and speech."""
import asyncio
import logging
import struct
import time
from collections import Counter
from typing import Annotated, Literal

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from . import auth, config, engine, hub, stt, tts, vad
from .engine import Reply
from .gates import approve, call, door, vendor

log = logging.getLogger("uvicorn.error")
Lang = Literal["hi", "en"]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Start(Message):
    type: Literal["start"]
    gate: Literal["door", "call", "vendor", "approve"]
    lang: Lang
    token: str | None = Field(default=None, max_length=100)  # from a caller link


class SetLang(Message):
    type: Literal["lang"]
    lang: Lang


class Stop(Message):
    type: Literal["stop"]


class Human(Message):
    type: Literal["human"]


class End(Message):
    type: Literal["end"]


parse = TypeAdapter(
    Annotated[Start | SetLang | Stop | Human | End, Field(discriminator="type")]
).validate_json

GATES = {"door": door.Door, "call": call.Call, "vendor": vendor.Vendor, "approve": approve.Approve}
SCRIPTED = [*engine.COMMON, *door.LINES, *call.LINES, *vendor.LINES, *approve.LINES]  # spoken often, so prepared in advance

live: Counter[str] = Counter()  # open sessions per client address


async def endpoint(ws: WebSocket):
    if ws.headers.get("origin") not in config.ALLOWED_ORIGINS:
        await ws.close(1008)  # before accept: the browser sees HTTP 403
        return
    await ws.accept()
    ip = ws.client.host if ws.client else "unknown"
    if live.total() >= config.MAX_SESSIONS or live[ip] >= config.MAX_SESSIONS_PER_IP:
        await refuse(ws, "busy", 1013)
        return
    live[ip] += 1
    session = Session(ws)
    try:
        async with asyncio.timeout(config.MAX_SESSION_SECONDS):
            await session.run()
    except TimeoutError:
        await refuse(ws, "expired", 1000)
    except WebSocketDisconnect:
        pass
    finally:
        session.close()
        live[ip] -= 1
        if not live[ip]:
            del live[ip]


async def refuse(ws: WebSocket, code: str, close_code: int):
    try:
        await ws.send_json({"type": "error", "code": code})
        await ws.close(close_code)
    except (WebSocketDisconnect, RuntimeError):
        pass  # the visitor has already gone


class Session:
    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.lang: Lang = "en"
        self.started = False
        self.gate: engine.Gate | None = None

        self.ears = vad.Ears(vad.silero())
        self.reply: asyncio.Task | None = None  # what Dehleez is preparing or saying
        self.guess: asyncio.Task | None = None  # latest transcription of the open turn
        self.guess_spoken = 0  # how much speech that transcription covers
        self.unanswered: list[np.ndarray] = []  # a turn that has had no caption yet
        self.say_id = 0
        self.playing_until = 0.0  # when the audio sent so far will have been played

        self.last_activity = time.monotonic()
        self.nudged = False
        self.nudger: asyncio.Task | None = None
        self.waiter: asyncio.Task | None = None  # waits for the resident

    # ---------- receiving ----------

    async def run(self):
        opened = time.monotonic()
        samples = 0
        window, count = opened, 0
        while True:
            frame = await self.ws.receive()
            if frame["type"] == "websocket.disconnect":
                return
            now = time.monotonic()

            if pcm := frame.get("bytes"):
                samples += len(pcm) // 2
                if samples > (now - opened + 5) * vad.RATE * 1.2:  # faster than real time
                    await refuse(self.ws, "too_fast", 1008)
                    return
                if self.gate and stt.ready():
                    await self.on_audio(pcm)
                continue

            if now - window > 10:
                window, count = now, 0
            count += 1
            if count > config.MAX_MESSAGES_PER_10S:
                await refuse(self.ws, "too_fast", 1008)
                return
            try:
                msg = parse(frame.get("text") or "")
            except ValidationError:
                msg = None
            if not await self.on_message(msg):
                return

    async def on_message(self, msg) -> bool:
        """Returns False when the conversation is over."""
        self.touch()
        match msg:
            case Start() if not self.started:
                self.started, self.lang = True, msg.lang
                await self.ws.send_json({"type": "voice", "stt": stt.ready()})
                if msg.gate == "call" and not auth.is_caller(msg.token):
                    await refuse(self.ws, "link_expired", 1000)
                    return False
                self.gate = GATES[msg.gate]()
                self.answer(self.say(self.gate.open()))
                self.nudger = asyncio.create_task(self.nudge())
            case SetLang():
                self.lang = msg.lang
            case Stop() if self.gate:
                await self.interrupt()
                self.unanswered = []
            case Human() if self.gate:
                await self.interrupt()
                self.answer(self.human())
            case End():
                await self.interrupt()
                await self.say(Reply([(engine.GOODBYE, {})], done=True))
                return False
            case _:
                await self.ws.send_json({"type": "error", "code": "bad_message"})
        return True

    async def on_audio(self, pcm: bytes):
        for event in self.ears.feed(pcm, barge_in=time.monotonic() < self.playing_until):
            self.touch()
            if event == "start":
                await self.interrupt()
                if self.unanswered:  # it was only a pause: join the two halves
                    self.ears.resume(self.unanswered)
                    self.unanswered = []
                await self.ws.send_json({"type": "status", "value": "listening"})
            elif event == "pause":
                # Transcribe during the silence, so the text is ready if the turn is over.
                self.listen()
            elif event == "end":
                quiet = self.ears.silence * vad.FRAME_MS / 1000
                if self.ears.voiced * vad.FRAME_MS < 200:
                    continue  # a click or a cough
                if self.guess_spoken != self.ears.spoken or self.guess is None:
                    self.listen()
                self.unanswered = list(self.ears.turn)
                self.answer(self.hear(self.guess, time.monotonic() - quiet, quiet))
        # Partial captions, only as often as this machine can afford.
        gap = max(1.0, 3 * stt.last_seconds) * 1000 / vad.FRAME_MS
        idle = self.guess is None or self.guess.done()
        if self.ears.talking and idle and self.ears.spoken - self.guess_spoken > gap:
            self.listen()

    # ---------- understanding ----------

    def listen(self):
        """Start transcribing the open turn so far."""
        audio = np.concatenate(self.ears.turn)
        self.guess_spoken = self.ears.spoken
        self.guess = asyncio.create_task(self.transcribe(audio))

    async def transcribe(self, audio: np.ndarray) -> str | None:
        """The text, or None if the server could not keep up."""
        try:
            text = await stt.transcribe(audio, self.lang, self.gate.hint(self.lang))
        except (stt.Overloaded, TimeoutError):
            return None
        if self.ears.talking and text:
            await self.send({"type": "partial", "text": text})
        return text

    async def hear(self, guess: asyncio.Task, ended: float, quiet: float):
        """A spoken turn is over: finish its transcription and respond."""
        await self.ws.send_json({"type": "status", "value": "thinking"})
        begun = time.monotonic()
        text = await asyncio.shield(guess)
        waited = time.monotonic() - begun
        if text is None:
            self.unanswered = []
            await self.ws.send_json({"type": "error", "code": "overloaded"})
            return
        timing = {"silence": quiet, "stt": waited}
        begun = time.monotonic()
        if text:
            await self.ws.send_json({"type": "heard", "text": text, "final": True})
            reply = await self.gate.hear(text)
        else:
            reply = self.gate.missed()
        self.unanswered = []
        timing["understand"] = time.monotonic() - begun
        await self.say(reply, timing, ended)

    # ---------- speaking ----------

    def answer(self, coroutine):
        self.reply = asyncio.create_task(self.guard(coroutine))

    async def guard(self, coroutine):
        try:
            await coroutine
        except (WebSocketDisconnect, RuntimeError):
            pass  # the visitor has gone
        except Exception:
            log.exception("Reply failed")
            await self.send({"type": "error", "code": "internal"})

    async def human(self):
        await self.say(await self.gate.settle(self.gate.call_human()))

    async def wait_for_resident(self, message_id: int):
        """Tell the visitor whatever the resident decides, or that time ran out."""
        changes = hub.watch(message_id)
        try:
            while self.gate.watching == message_id:
                try:
                    item = await asyncio.wait_for(changes.get(), self.gate.patience)
                except TimeoutError:
                    item = None
                while (self.ears.talking or (self.reply and not self.reply.done())
                       or time.monotonic() < self.playing_until):
                    await asyncio.sleep(0.05)  # let whoever is speaking finish
                if reply := self.gate.resolved(item):
                    self.gate.last = reply
                    self.touch()
                    self.answer(self.say(reply))
                    await asyncio.wait([self.reply])
        finally:
            await hub.unwatch(message_id, changes)

    async def say(self, reply: Reply, timing: dict[str, float] | None = None, ended: float = 0):
        watching = self.gate and self.gate.watching
        if watching and (self.waiter is None or self.waiter.done()):
            self.waiter = asyncio.create_task(self.wait_for_resident(watching))
        lang = self.lang
        text = reply.text(lang)
        voice = tts.ready(lang)
        self.say_id += 1
        say_id = self.say_id
        await self.ws.send_json({"type": "say", "id": say_id, "text": text, "lang": lang,
                                 "mood": reply.mood, "voice": voice})
        if voice:
            for sentence in tts.sentences(text):
                begun = time.monotonic()
                pcm, cues = await tts.speak(sentence, lang)
                rate = tts.rate(lang)
                await self.ws.send_json({"type": "mouth", "id": say_id, "cues": cues})
                # Header: which line this belongs to, and its sample rate
                await self.ws.send_bytes(struct.pack("<II", say_id, rate) + pcm)
                now = time.monotonic()
                if timing is not None:
                    timing |= {"tts": now - begun, "total": now - ended}
                    self.report(timing)
                    timing = None
                self.playing_until = max(now, self.playing_until) + len(pcm) / 2 / rate
        await self.ws.send_json({"type": "said", "id": say_id})
        self.last_activity = max(time.monotonic(), self.playing_until)
        if reply.done:
            await self.ws.close(1000)  # the page lets him finish the sentence

    def report(self, timing: dict[str, float]):
        ms = {stage: round(seconds * 1000) for stage, seconds in timing.items()}
        log.info("turn timing ms %s", ms)  # numbers only, never words

    async def interrupt(self):
        """Stop talking and drop whatever was being prepared."""
        if self.reply and not self.reply.done():
            self.reply.cancel()
        self.playing_until = 0.0
        await self.ws.send_json({"type": "cancel", "id": self.say_id})

    # ---------- housekeeping ----------

    async def send(self, message: dict):
        try:
            await self.ws.send_json(message)
        except (WebSocketDisconnect, RuntimeError):
            pass

    def touch(self):
        self.last_activity = time.monotonic()
        self.nudged = False

    async def nudge(self):
        """After a long silence, ask once whether the visitor is still there, then end.
        The next visitor must not find this one's name on the screen."""
        while True:
            await asyncio.sleep(0.5)
            busy = self.ears.talking or (self.reply and not self.reply.done())
            quiet = time.monotonic() - self.last_activity
            if busy or quiet < config.QUIET_PROMPT_SECONDS or (self.gate and self.gate.watching):
                continue
            if self.nudged:
                self.answer(self.say(Reply([(engine.GOODBYE, {})], done=True)))
                return
            self.nudged = True
            self.answer(self.say(Reply([(engine.STILL_THERE, {})])))

    def close(self):
        for task in (self.reply, self.guess, self.nudger, self.waiter):
            if task:
                task.cancel()
