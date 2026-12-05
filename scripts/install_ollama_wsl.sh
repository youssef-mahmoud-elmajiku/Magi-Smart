#!/usr/bin/env bash
set -euo pipefail

mkdir -p "$HOME/.local/bin" "$HOME/.local/lib" "$HOME/.local/share/magi"
export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"

if ! command -v ollama >/dev/null 2>&1; then
  echo "[ollama-wsl] Downloading Ollama Linux amd64 package to ~/.local..."
  TMP_ARCHIVE="/tmp/ollama-linux-amd64.tar.zst"
  curl -fL --progress-bar "https://ollama.com/download/ollama-linux-amd64.tar.zst" -o "$TMP_ARCHIVE"

  echo "[ollama-wsl] Extracting archive via Python 3.14 compression.zstd into ~/.local..."
  python3 - "$TMP_ARCHIVE" <<'PYEOF' | tar -xf - -C "$HOME/.local"
import sys
from compression import zstd

with open(sys.argv[1], "rb") as src, zstd.open(src, "rb") as zf:
    while chunk := zf.read(1024 * 1024):
        sys.stdout.buffer.write(chunk)
PYEOF
  rm -f "$TMP_ARCHIVE"
  chmod +x "$HOME/.local/bin/ollama"
  echo "[ollama-wsl] Installed ollama at: $(command -v ollama)"
else
  echo "[ollama-wsl] Ollama already available: $(command -v ollama)"
fi

if ! curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  echo "[ollama-wsl] Starting ollama serve..."
  nohup ollama serve > "$HOME/.local/share/magi/ollama.log" 2>&1 &
  for _ in $(seq 1 30); do
    if curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done
fi

echo "[ollama-wsl] Pulling qwen2.5:3b..."
ollama pull qwen2.5:3b
echo "[ollama-wsl] Done! Available models:"
ollama list
