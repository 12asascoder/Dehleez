"""Settings, read once from the environment (or a local .env file)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))

# Exact origins allowed to open a WebSocket, e.g. https://gate.example.com
ALLOWED_ORIGINS = {
    o.strip().rstrip("/")
    for o in os.getenv(
        "ALLOWED_ORIGINS", f"http://localhost:{PORT},http://127.0.0.1:{PORT}"
    ).split(",")
    if o.strip()
}

MAX_SESSIONS = int(os.getenv("MAX_SESSIONS", "20"))
MAX_SESSIONS_PER_IP = int(os.getenv("MAX_SESSIONS_PER_IP", "4"))
MAX_SESSION_SECONDS = float(os.getenv("MAX_SESSION_SECONDS", "900"))
MAX_MESSAGE_BYTES = int(os.getenv("MAX_MESSAGE_BYTES", "16384"))
MAX_MESSAGES_PER_10S = int(os.getenv("MAX_MESSAGES_PER_10S", "30"))

# Models live outside the project folder, which may be synced to a cloud drive.
MODEL_DIR = Path(os.getenv("MODEL_DIR", "~/.local/share/dehleez/models")).expanduser()
STT_MODEL = os.getenv("STT_MODEL", "whisper-small")  # folder name inside MODEL_DIR
STT_DEVICE = os.getenv("STT_DEVICE", "auto")  # auto, cuda, mps (Apple GPU) or cpu
STT_THREADS = int(os.getenv("STT_THREADS", "4"))
STT_TIMEOUT = float(os.getenv("STT_TIMEOUT", "8"))
VOICES = {  # file names inside MODEL_DIR/piper
    "hi": os.getenv("VOICE_HI", "hi_IN-rohan-medium"),
    "en": os.getenv("VOICE_EN", "en_GB-vctk-medium"),
}
VOICE_EN_SPEAKER = os.getenv("VOICE_EN_SPEAKER", "p251")  # for a voice file with several speakers
LIFT = {"hi": 1.08, "en": 1.12}  # above 1 is higher and lighter
PACE = {"hi": 1.0, "en": 1.05}  # above 1 is slower

# Turn detection. Raise the BARGE_IN values if Dehleez interrupts himself on loud speakers.
END_SILENCE_MS = int(os.getenv("END_SILENCE_MS", "600"))
BARGE_IN_MS = int(os.getenv("BARGE_IN_MS", "250"))
BARGE_IN_PROB = float(os.getenv("BARGE_IN_PROB", "0.7"))
MAX_TURN_SECONDS = float(os.getenv("MAX_TURN_SECONDS", "20"))
QUIET_PROMPT_SECONDS = float(os.getenv("QUIET_PROMPT_SECONDS", "25"))

# The language model only interprets unusual phrasing. Rules make every decision.
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen3.5:2b")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "4"))

# Pairing a resident's phone starts with this password. Without it, pairing is off.
RESIDENT_PASSWORD = os.getenv("RESIDENT_PASSWORD", "")
REPLY_SECONDS = float(os.getenv("REPLY_SECONDS", "60"))  # how long a visitor waits for the resident
APPROVAL_SECONDS = 120.0

DB_PATH = Path(os.getenv("DB_PATH", "~/.local/share/dehleez/dehleez.db")).expanduser()
KEEP_HOURS = float(os.getenv("KEEP_HOURS", "24"))
