#!/usr/bin/env bash
# Creates the Python environment and downloads the speech models. Safe to run again.
# Usage: ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"

VENV="${VENV:-$HOME/.venvs/dehleez}"
MODEL_DIR="${MODEL_DIR:-$HOME/.local/share/dehleez/models}"
WHISPER=https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120
SUPERTONIC=https://huggingface.co/Supertone/supertonic-3/resolve/3cadd1ee6394adea1bd021217a0e650ede09a323
PIPER=https://huggingface.co/rhasspy/piper-voices/resolve/6992629d6fdfcf57cbf19cae34e747a532a390f6

PYTHON=""
for candidate in python3.12 python3.13 python3.14 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    PYTHON=$candidate
    break
  fi
done
[ -n "$PYTHON" ] || { echo "Python 3.12 or newer is needed." >&2; exit 1; }

[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
if "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
  "$VENV/bin/python" -m pip install --quiet -r requirements.txt
else
  uv pip install --quiet --python "$VENV/bin/python" -r requirements.txt
fi

sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

# fetch URL FILE [SHA256]
fetch() {
  if [ -f "$2" ]; then return; fi
  echo "Downloading $(basename "$2")"
  mkdir -p "$(dirname "$2")"
  curl --fail --location --retry 5 --continue-at - --progress-bar --output "$2.part" "$1"
  if [ -n "${3:-}" ] && [ "$(sha256 "$2.part")" != "$3" ]; then
    rm "$2.part"
    echo "Checksum mismatch for $2" >&2
    exit 1
  fi
  mv "$2.part" "$2"
}

for file in config.json tokenizer.json vocabulary.txt; do
  fetch "$WHISPER/$file" "$MODEL_DIR/whisper-small/$file"
done
fetch "$WHISPER/model.bin" "$MODEL_DIR/whisper-small/model.bin" \
  3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671

# The voice that people hear
for file in onnx/tts.json onnx/unicode_indexer.json voice_styles/M1.json LICENSE; do
  fetch "$SUPERTONIC/$file" "$MODEL_DIR/supertonic-3/$file"
done
network() { # name sha256
  fetch "$SUPERTONIC/onnx/$1.onnx" "$MODEL_DIR/supertonic-3/onnx/$1.onnx" "$2"
}
network duration_predictor c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db
network text_encoder c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff
network vector_estimator 883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c
network vocoder 085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba

# Never heard: these say when each sound happens, for the lips
voice() { # folder name sha256
  fetch "$PIPER/$1/$2.onnx.json" "$MODEL_DIR/piper/$2.onnx.json"
  fetch "$PIPER/$1/$2.onnx" "$MODEL_DIR/piper/$2.onnx" "$3"
}
voice hi/hi_IN/rohan/medium hi_IN-rohan-medium \
  e82106e40596a508ee0fabea75cdcd0386cb2a7df87a26e81aef9b08d79eb592
voice en/en_GB/northern_english_male/medium en_GB-northern_english_male-medium \
  41199d55776c142c151e018cf77bea80ca5f01b7b834f81cd781df5b751bf2fb

[ -f .env ] || cp .env.example .env
if ! grep -q '^RESIDENT_PASSWORD=..*' .env; then
  sed -i.bak '/^RESIDENT_PASSWORD=/d' .env && rm .env.bak
  echo "RESIDENT_PASSWORD=$("$VENV/bin/python" -c 'import secrets; print(secrets.token_urlsafe(9))')" >> .env
  echo "A resident password was written to .env. You need it to pair a phone."
fi
chmod 600 .env

echo "Optional: Ollama (https://ollama.com/download) helps with unusual phrasing. Get its model with:"
echo "  ollama pull $(sed -n 's/^LLM_MODEL=//p' .env.example)"
echo "Ready. Start with: $VENV/bin/python -m server.main"
