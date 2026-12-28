"""Measures reply times against a running server, sending speech in real time.

    python -m tests.measure                      Piper speaks the test sentences
    python -m tests.measure hi:one.wav en:two.wav     your own 16 kHz mono 16-bit recordings
"""
import asyncio
import json
import statistics
import sys
import time
import wave

import numpy as np
import websockets

from server import config, tts

SENTENCES = [
    ("en", "I have a parcel for the second floor."),
    ("en", "My name is Asha and I am here to meet Rohan."),
    ("en", "Can you open the gate, please?"),
    ("hi", "मेरे पास एक पार्सल है।"),
    ("hi", "मेरा नाम आशा है और मैं रोहन से मिलने आई हूँ।"),
    ("hi", "कृपया दरवाज़ा खोल दीजिए।"),
]
FRAME = 1024  # bytes, 32 ms


def spoken(lang, sentence):
    speech, _, rate = tts._run(sentence, lang)
    pcm = np.frombuffer(speech, dtype=np.int16)
    # Trim trailing silence, so that "last word" means the last word
    pcm = pcm[: np.flatnonzero(np.abs(pcm.astype(int)) > 300)[-1]]
    times = np.arange(0, len(pcm), rate / 16000)
    return np.interp(times, np.arange(len(pcm)), pcm).astype("<i2").tobytes()


async def one(lang, pcm):
    uri = f"ws://127.0.0.1:{config.PORT}/ws"
    origin = f"http://localhost:{config.PORT}"
    async with websockets.connect(uri, origin=origin, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "gate": "door", "lang": lang}))
        while True:
            message = await ws.recv()
            if isinstance(message, str) and json.loads(message)["type"] == "said":
                break
        await ws.send(json.dumps({"type": "stop"}))
        finished = 0.0

        async def microphone():
            nonlocal finished
            stream = bytes(FRAME * 10) + pcm
            begun = time.monotonic()
            for i in range(0, len(stream) + FRAME * 300, FRAME):
                await asyncio.sleep(max(0, begun + i / 32000 - time.monotonic()))
                await ws.send(stream[i:i + FRAME].ljust(FRAME, b"\0"))
                if not finished and i + FRAME >= len(stream):
                    finished = time.monotonic()

        talking = asyncio.create_task(microphone())
        heard, stages, partials = "", {}, 0
        try:
            async with asyncio.timeout(len(pcm) / 32000 + 9):
                while True:
                    message = await ws.recv()
                    if isinstance(message, bytes):
                        if heard:
                            return heard, round((time.monotonic() - finished) * 1000), partials
                        continue
                    message = json.loads(message)
                    partials += message["type"] == "partial"
                    if message["type"] == "heard":
                        heard = message["text"]
                    elif message["type"] == "error":
                        return message["code"], None, partials
        except TimeoutError:
            return heard or "(no reply)", None, partials
        finally:
            talking.cancel()


async def main():
    if len(sys.argv) > 1:
        clips = []
        for argument in sys.argv[1:]:
            lang, path = argument.split(":", 1)
            with wave.open(path) as file:
                assert (file.getframerate(), file.getnchannels(), file.getsampwidth()) == (16000, 1, 2), path
                clips.append((lang, file.readframes(file.getnframes()), path))
    else:
        tts.load()
        clips = [(lang, spoken(lang, sentence), sentence) for lang, sentence in SENTENCES]
    results = {"en": [], "hi": []}
    print("reply ms = from the end of the speech to the first sound of the reply leaving the server")
    for lang, pcm, name in clips:
        heard, ms, partials = await one(lang, pcm)
        print(f"{lang}  {ms} ms  partials {partials}\n    said  {name}\n    heard {heard}")
        if ms:
            results[lang].append(ms)
    for lang, times in results.items():
        if times:
            print(f"{lang}: median {statistics.median(times):.0f} ms, slowest {max(times)} ms, {len(times)} turns")


if __name__ == "__main__":
    asyncio.run(main())
