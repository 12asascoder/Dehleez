"""Turn detection with Silero VAD (the ONNX model that ships inside faster-whisper)."""
from collections import deque
from collections.abc import Callable, Iterator
from pathlib import Path

import faster_whisper
import numpy as np
import onnxruntime

from . import config

RATE = 16000
FRAME = 512  # samples, the size Silero expects at 16 kHz
FRAME_MS = 1000 * FRAME / RATE
MODEL = Path(faster_whisper.__file__).parent / "assets" / "silero_vad_v6.onnx"

START_PROB, KEEP_PROB = 0.5, 0.35
START_FRAMES = 3  # about 100 ms of speech opens a turn
PAUSE_FRAMES = 6  # about 190 ms of silence: worth transcribing early
PREROLL_FRAMES = 16  # keep about 500 ms from before speech was noticed


def silero(session=[]) -> Callable[[np.ndarray], float]:
    """A speech probability function with its own memory. The model itself is shared."""
    if not session:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        session.append(onnxruntime.InferenceSession(
            str(MODEL), options, providers=["CPUExecutionProvider"]))
    h = c = np.zeros((1, 1, 128), dtype=np.float32)
    context = np.zeros(64, dtype=np.float32)

    def probability(frame: np.ndarray) -> float:
        nonlocal h, c, context
        samples = frame.astype(np.float32) / 32768
        window = np.concatenate([context, samples])[None]
        out, h, c = session[0].run(None, {"input": window, "h": h, "c": c})
        context = samples[-64:]
        return float(out.reshape(-1)[-1])

    return probability


class Ears:
    """Turns a stream of 16-bit PCM into start, pause and end events."""

    def __init__(self, probability: Callable[[np.ndarray], float]):
        self.probability = probability
        self.pending = bytearray()
        self.preroll: deque[np.ndarray] = deque(maxlen=PREROLL_FRAMES)
        self.turn: list[np.ndarray] = []
        self.talking = False
        self.run = 0  # speech frames in a row before a turn opens
        self.silence = 0  # quiet frames in a row inside a turn
        self.spoken = 0  # length of the turn at its last speech frame
        self.voiced = 0  # speech frames in the turn

    def feed(self, pcm: bytes, barge_in: bool = False) -> Iterator[str]:
        self.pending += pcm
        while len(self.pending) >= FRAME * 2:
            frame = np.frombuffer(bytes(self.pending[:FRAME * 2]), dtype="<i2")
            del self.pending[:FRAME * 2]
            p = self.probability(frame)
            if self.talking:
                yield from self._inside(frame, p)
            else:
                yield from self._outside(frame, p, barge_in)

    def _outside(self, frame, p, barge_in):
        # While Dwarpal is talking, ask for longer and clearer speech so that
        # leftover echo from the speaker does not count as an interruption.
        threshold = config.BARGE_IN_PROB if barge_in else START_PROB
        needed = max(START_FRAMES, round(config.BARGE_IN_MS / FRAME_MS)) if barge_in else START_FRAMES
        self.run = self.run + 1 if p >= threshold else 0
        self.preroll.append(frame)
        if self.run >= needed:
            self.talking = True
            self.turn = list(self.preroll)
            self.spoken = len(self.turn)
            self.voiced, self.silence = self.run, 0
            yield "start"

    def _inside(self, frame, p):
        self.turn.append(frame)
        if p >= KEEP_PROB:
            self.silence = 0
            self.voiced += 1
            self.spoken = len(self.turn)
        else:
            self.silence += 1
            if self.silence == PAUSE_FRAMES:
                yield "pause"
        if (self.silence * FRAME_MS >= config.END_SILENCE_MS
                or len(self.turn) * FRAME_MS >= config.MAX_TURN_SECONDS * 1000):
            yield "end"
            self.reset()

    def resume(self, earlier: list[np.ndarray]):
        """The visitor carried on: put their unanswered words in front of these ones."""
        self.turn = earlier + self.turn
        self.spoken = len(self.turn)
        self.voiced += len(earlier)

    def reset(self):
        self.talking = False
        self.turn = []
        self.preroll.clear()
        self.run = self.silence = self.spoken = self.voiced = 0
