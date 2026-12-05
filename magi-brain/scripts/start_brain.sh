#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${MAGI_PROJECT_DIR:-/mnt/e/pro/smart}"
VENV_DIR="${MAGI_WSL_VENV:-$HOME/.local/share/magi/venv}"
export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"

if [ ! -d "$VENV_DIR" ]; then
  echo "[magi-brain] Venv not found at $VENV_DIR. Run $PROJECT_DIR/scripts/setup_ubuntu.sh first." >&2
  exit 1
fi

# Start Ollama in the background if installed and not already listening.
# Disable CUDA probing if GPU has < 3 GB VRAM (avoids 10s Maxwell discovery timeout in WSL2).
if command -v ollama >/dev/null 2>&1; then
  if ! curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    VRAM_MB=0
    if command -v nvidia-smi >/dev/null 2>&1; then
      VRAM_MB=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -n1 | tr -dc '0-9' || echo 0)
    fi
    if [ "${VRAM_MB:-0}" -lt 3072 ]; then
      export CUDA_VISIBLE_DEVICES=""
      export OLLAMA_LLM_LIBRARY="cpu_avx2"
    fi
    export OLLAMA_KEEP_ALIVE="2m"
    nohup ollama serve > "$HOME/.local/share/magi/ollama.log" 2>&1 &
    sleep 1
  fi
fi

export PYTHONPATH="$PROJECT_DIR/shared:$PROJECT_DIR/magi-brain:${PYTHONPATH:-}"
exec "$VENV_DIR/bin/python" -m magi_brain.main
