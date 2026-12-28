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

from . import config, stt, tts, vad

log = logging.getLogger("uvicorn.error")
Lang = Literal["hi", "en"]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Start(Message):
    type: Literal["start"]
    gate: Literal["door", "call", "vendor", "approve"]
    lang: Lang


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

GREETING = {
    "door": {
        "en": "Welcome. I am Dwarpal, an AI doorkeeper. May I have your name?",
        "hi": "नमस्ते। मैं द्वारपाल हूँ, एक एआई दरबान। आपका शुभ नाम?",
    },
    "call": {
        "en": "Hello. I am Dwarpal, an AI doorkeeper. Who is calling, please?",
        "hi": "नमस्ते। मैं द्वारपाल हूँ, एक एआई दरबान। कौन बोल रहे हैं?",
    },
    "vendor": {
        "en": "Hello. I am Dwarpal, an AI doorkeeper. Which company shall we check?",
        "hi": "नमस्ते। मैं द्वारपाल हूँ, एक एआई दरबान। किस कंपनी की जाँच करनी है?",
    },
    "approve": {
        "en": "Hello. I am Dwarpal, an AI doorkeeper. No action is waiting at present.",
        "hi": "नमस्ते। मैं द्वारपाल हूँ, एक एआई दरबान। अभी कोई काम मंज़ूरी के लिए नहीं है।",
    },
}
# There is no conversation engine yet, and Dwarpal never pretends to have understood.
HEARD = {
    "en": "I heard: {text}. I cannot act on that yet.",
    "hi": "मैंने सुना: {text}। मैं अभी इस पर कुछ कर नहीं सकता।",
}
UNCLEAR = {
    "en": "I am sorry, I did not catch that. Please say it again.",
    "hi": "माफ़ कीजिए, मैं सुन नहीं पाया। कृपया फिर से कहिए।",
}
STILL_UNCLEAR = {
    "en": "I still did not catch that. Please come closer and speak slowly, or call a human.",
    "hi": "मैं अब भी समझ नहीं पाया। कृपया पास आकर धीरे बोलिए, या इंसान को बुलाइए।",
}
STILL_THERE = {
    "en": "Are you still there? I am listening.",
    "hi": "क्या आप अभी वहाँ हैं? मैं सुन रहा हूँ।",
}
NO_HUMAN = {
    "en": "I am sorry, I cannot reach a person from here yet.",
    "hi": "माफ़ कीजिए, मैं अभी यहाँ से किसी व्यक्ति तक नहीं पहुँच सकता।",
}
GOODBYE = {"en": "Thank you. Goodbye.", "hi": "धन्यवाद। नमस्ते।"}

SCRIPTED = [*GREETING.values(), HEARD, UNCLEAR, STILL_UNCLEAR, STILL_THERE, NO_HUMAN, GOODBYE]
# The fixed second sentence of HEARD can be ready in advance too.
SCRIPTED.append({"en": "I cannot act on that yet.", "hi": "मैं अभी इस पर कुछ कर नहीं सकता।"})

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
        self.misses = 0  # failures to understand in a row

        self.ears = vad.Ears(vad.silero())
        self.reply: asyncio.Task | None = None  # what Dwarpal is preparing or saying
        self.guess: asyncio.Task | None = None  # latest transcription of the open turn
        self.guess_spoken = 0  # how much speech that transcription covers
        self.unanswered: list[np.ndarray] = []  # a turn that has had no caption yet
        self.say_id = 0
        self.playing_until = 0.0  # when the audio sent so far will have been played

        self.last_activity = time.monotonic()
        self.nudged = False
        self.nudger: asyncio.Task | None = None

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
                if self.started and stt.ready():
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
                self.answer(self.say(GREETING[msg.gate]))
                self.nudger = asyncio.create_task(self.nudge())
            case SetLang():
                self.lang = msg.lang
            case Stop() if self.started:
                await self.interrupt()
                self.unanswered = []
            case Human() if self.started:
                await self.interrupt()
                self.answer(self.say(NO_HUMAN, "concerned"))
            case End():
                await self.interrupt()
                await self.say(GOODBYE)
                await self.ws.close(1000)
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
            text = await stt.transcribe(audio, self.lang)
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
        self.unanswered = []
        if text is None:
            await self.ws.send_json({"type": "error", "code": "overloaded"})
        elif not text:
            self.misses += 1
            await self.say(UNCLEAR if self.misses < 2 else STILL_UNCLEAR, "concerned")
        else:
            await self.respond(text, {"silence": quiet, "stt": waited}, ended)

    async def respond(self, text: str, timing: dict[str, float], ended: float):
        self.misses = 0
        await self.ws.send_json({"type": "heard", "text": text, "final": True})
        await self.say(HEARD, "neutral", timing, ended, text=text.rstrip(".।?! "))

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

    async def say(self, line: dict[str, str], mood: str = "neutral",
                  timing: dict[str, float] | None = None, ended: float = 0, **details):
        lang = self.lang
        text = line[lang].format(**details)
        voice = tts.ready(lang)
        self.say_id += 1
        say_id = self.say_id
        await self.ws.send_json({"type": "say", "id": say_id, "text": text, "lang": lang,
                                 "mood": mood, "voice": voice})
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
        """After a long silence, ask once whether the visitor is still there."""
        while True:
            await asyncio.sleep(0.5)
            busy = self.ears.talking or (self.reply and not self.reply.done())
            quiet = time.monotonic() - self.last_activity
            if not busy and not self.nudged and quiet > config.QUIET_PROMPT_SECONDS:
                self.nudged = True
                self.answer(self.say(STILL_THERE))

    def close(self):
        for task in (self.reply, self.guess, self.nudger):
            if task:
                task.cancel()
