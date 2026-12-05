"""Text-to-Speech engine supporting offline Piper TTS and optional Egyptian Edge-TTS."""

from __future__ import annotations

import asyncio
import base64
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_MARKDOWN_RE = re.compile(r"[*_`#>~|]+")


def clean_for_speech(text: str) -> str:
    """Strip URLs and markdown symbols so spoken output sounds natural."""
    cleaned = _URL_RE.sub("", text or "")
    cleaned = _MARKDOWN_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:600]


def detect_language(text: str) -> str:
    """Return 'ar' if text contains Arabic script, otherwise 'en'."""
    return "ar" if _ARABIC_RE.search(text or "") else "en"


class TTSEngine:
    """Synthesizes Arabic and English replies into audio bytes for Windows playback."""

    def __init__(self, voice_config: dict[str, Any]) -> None:
        self.config = voice_config
        self._phrase_cache: dict[tuple[str, str], dict[str, Any]] = {}

    async def warmup_common_phrases(self) -> None:
        """Pre-cache common wake & ack replies so Magi responds instantaneously."""
        for phrase in ("أهلاً! عاوز تعمل إيه؟", "أيوة، سامعك!", "حاضر، جاري التنفيذ."):
            try:
                await self.synthesize_base64(phrase)
            except Exception:
                pass

    def is_available(self) -> dict[str, bool]:
        piper_ok = False
        edge_ok = False
        try:
            import piper  # noqa: F401
            piper_ok = True
        except Exception:
            piper_ok = False
        try:
            import edge_tts  # noqa: F401
            edge_ok = True
        except Exception:
            edge_ok = False
        return {"piper": piper_ok, "edge_tts": edge_ok}

    async def synthesize_base64(self, text: str) -> dict[str, Any]:
        clean = clean_for_speech(text)
        if not clean:
            return {"ok": False, "error": "Empty TTS text."}

        lang = detect_language(clean)
        engine = str(self.config.get("tts_engine", "edge")).lower()
        cache_key = (engine, clean)
        if len(clean) <= 80 and cache_key in self._phrase_cache:
            return dict(self._phrase_cache[cache_key])

        res: dict[str, Any] = {"ok": False}
        if engine == "edge":
            res = await self._synth_edge(clean, lang)
            if not res.get("ok"):
                res = await asyncio.to_thread(self._synth_piper, clean, lang)
        else:
            res = await asyncio.to_thread(self._synth_piper, clean, lang)
            if not res.get("ok"):
                res = await self._synth_edge(clean, lang)

        if res.get("ok") and len(clean) <= 80:
            self._phrase_cache[cache_key] = dict(res)
        return res

    def _synth_piper(self, text: str, lang: str) -> dict[str, Any]:
        model_key = "piper_ar_model" if lang == "ar" else "piper_en_model"
        model_path = Path(str(self.config.get(model_key, ""))).expanduser()
        if not model_path.exists():
            return {"ok": False, "error": f"Piper voice model not found: {model_path}"}

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            out_path = Path(tmp.name)
        try:
            proc = subprocess.run(
                ["piper", "--model", str(model_path), "--output_file", str(out_path)],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=30,
                check=False,
            )
            if proc.returncode != 0 or not out_path.exists():
                return {"ok": False, "error": proc.stderr.decode(errors="ignore")}
            data = out_path.read_bytes()
            return {
                "ok": True,
                "format": "wav",
                "language": lang,
                "audio_base64": base64.b64encode(data).decode("ascii"),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            out_path.unlink(missing_ok=True)

    async def _synth_edge(self, text: str, lang: str) -> dict[str, Any]:
        try:
            import edge_tts
        except ImportError:
            return {"ok": False, "error": "edge-tts is not installed."}

        voice_name = (
            self.config.get("edge_tts_ar_voice", "ar-EG-ShakirNeural")
            if lang == "ar"
            else self.config.get("edge_tts_en_voice", "en-US-AndrewNeural")
        )
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            out_path = Path(tmp.name)
        try:
            comm = edge_tts.Communicate(text, str(voice_name))
            await comm.save(str(out_path))
            data = out_path.read_bytes()
            return {
                "ok": True,
                "format": "mp3",
                "language": lang,
                "audio_base64": base64.b64encode(data).decode("ascii"),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            out_path.unlink(missing_ok=True)
