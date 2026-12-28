#!/usr/bin/env bash
# Creates the Python environment and downloads the speech models. Safe to run again.
# Usage: ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"

VENV="${VENV:-$HOME/.venvs/dehleez}"
MODEL_DIR="${MODEL_DIR:-$HOME/.local/share/dehleez/models}"
WHISPER=https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120
KOKORO=https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX-timestamped/resolve/dd4401a9add81ac692d20e240d22ec9dda82cc29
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

voice() { # folder name sha256
  fetch "$PIPER/$1/$2.onnx.json" "$MODEL_DIR/piper/$2.onnx.json"
  fetch "$PIPER/$1/$2.onnx" "$MODEL_DIR/piper/$2.onnx" "$3"
}
voice hi/hi_IN/rohan/medium hi_IN-rohan-medium \
  e82106e40596a508ee0fabea75cdcd0386cb2a7df87a26e81aef9b08d79eb592
for file in \
  "onnx/model_quantized.onnx model.onnx c0c02b3299fd97c34ea92a98e6d41eaa1a739c8f77bf685aac34bd7b34c1132c" \
  "voices/bm_george.bin bm_george.bin c4b235a4c1f2cd3b939fed08b899ce9385638b763f7b73a59616c4fc9bd6c9bc" \
  "tokenizer.json tokenizer.json 77a02c8e164413299b4b4c403b14f8e0e1c1b727db4d46a09d6327b861060a34"; do
  read -r from to sum <<< "$file"
  fetch "$KOKORO/$from" "$MODEL_DIR/kokoro/$to" "$sum"
done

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
