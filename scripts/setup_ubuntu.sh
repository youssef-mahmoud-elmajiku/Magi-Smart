#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${MAGI_PROJECT_DIR:-/mnt/e/pro/smart}"
VENV_DIR="${MAGI_WSL_VENV:-$HOME/.local/share/magi/venv}"
WITH_VOICE="${1:-}"

echo "[magi-setup] Creating Ubuntu Python venv at $VENV_DIR..."
mkdir -p "$(dirname "$VENV_DIR")"
if [ ! -x "$VENV_DIR/bin/pip" ]; then
  rm -rf "$VENV_DIR"
  if ! python3 -m venv "$VENV_DIR" 2>/dev/null; then
    echo "[magi-setup] ensurepip unavailable; creating venv with --without-pip and bootstrapping pip..."
    python3 -m venv --without-pip "$VENV_DIR"
    curl -fsSL https://bootstrap.pypa.io/get-pip.py -o /tmp/magi_get_pip.py
    "$VENV_DIR/bin/python" /tmp/magi_get_pip.py
    rm -f /tmp/magi_get_pip.py
  fi
fi
"$VENV_DIR/bin/python" -m pip install --upgrade pip setuptools

echo "[magi-setup] Installing shared and magi-brain packages..."
"$VENV_DIR/bin/pip" install --no-build-isolation -e "$PROJECT_DIR/shared" -e "$PROJECT_DIR/magi-brain" pytest pytest-asyncio

if [ "$WITH_VOICE" = "--with-voice" ]; then
  echo "[magi-setup] Installing optional voice dependencies (edge-tts, faster-whisper, piper-tts)..."
  "$VENV_DIR/bin/pip" install edge-tts || echo "[warn] edge-tts install skipped"
  "$VENV_DIR/bin/pip" install faster-whisper || echo "[warn] faster-whisper wheel unavailable for this Python version; use cloud/text or Python 3.12"
  "$VENV_DIR/bin/pip" install piper-tts || echo "[warn] piper-tts optional install skipped"
fi

if ! command -v ollama >/dev/null 2>&1; then
  echo "[magi-setup] Ollama not detected inside Ubuntu."
  echo "To install Ollama inside Ubuntu WSL2, run:"
  echo "  curl -fsSL https://ollama.com/install.sh | sh && ollama pull qwen2.5:3b"
else
  echo "[magi-setup] Ollama found: $(command -v ollama)"
fi

echo "[magi-setup] Ubuntu Brain setup complete!"
