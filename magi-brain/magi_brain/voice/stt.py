"""Speech-to-Text engine (faster-whisper with Arabic + English support) on Ubuntu."""

from __future__ import annotations

import base64
import io
import wave
from typing import Any

import numpy as np


def wav_bytes_to_float32_mono(
    wav_bytes: bytes, target_sr: int = 16000
) -> tuple[np.ndarray, float, int]:
    """Decode PCM WAV bytes directly into 16kHz float32 mono array (bypasses PyAV metadata_errors)."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if not raw:
        return np.zeros(0, dtype=np.float32), 0.0, 0

    if sampwidth == 2:
        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        pcm = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif sampwidth == 1:
        pcm = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)

    rms = float(np.sqrt(np.mean(pcm * pcm))) * 32768.0 if len(pcm) else 0.0
    peak = int(float(np.max(np.abs(pcm))) * 32768.0) if len(pcm) else 0

    if framerate != target_sr and len(pcm) > 0:
        duration = len(pcm) / float(framerate)
        new_len = max(1, int(round(duration * target_sr)))
        x_old = np.linspace(0.0, 1.0, num=len(pcm), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        pcm = np.interp(x_new, x_old, pcm).astype(np.float32)

    return pcm.astype(np.float32), rms, peak


class STTEngine:
    """Lazy-loading Whisper transcriber supporting Arabic & English audio."""

    def __init__(
        self,
        model_size: str = "base",
        compute_type: str = "int8",
        language: str = "ar",
    ) -> None:
        self.model_size = model_size
        self.compute_type = compute_type
        self.language = language
        self._model: Any = None
        self._load_error: str | None = None

    def is_available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
            return True
        except Exception:
            return False

    def is_loaded(self) -> bool:
        return self._model is not None

    def warmup(self) -> bool:
        """Preload Whisper model in background so the first voice command is fast."""
        try:
            self._ensure_model()
            return True
        except Exception:
            return False

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            self._load_error = (
                "faster-whisper غير مثبت في بيئة Ubuntu. شغّل setup_ubuntu.sh مع تفعيل الصوت."
            )
            raise RuntimeError(self._load_error) from exc
        self._model = WhisperModel(
            self.model_size,
            device="cpu",
            compute_type=self.compute_type,
            cpu_threads=4,
        )
        return self._model

    def transcribe_wav_bytes(self, wav_bytes: bytes) -> dict[str, Any]:
        """Transcribe raw WAV audio bytes into text and detected language."""
        if not wav_bytes:
            return {"ok": False, "error": "لم يصل أي تسجيل صوتي."}

        try:
            audio_f32, rms, peak = wav_bytes_to_float32_mono(wav_bytes, target_sr=16000)
        except Exception as exc:
            return {"ok": False, "error": f"تعذّر قراءة ملف الصوت: {exc}"}

        if len(audio_f32) < 1600 or (rms < 20.0 and peak < 180):
            return {
                "ok": False,
                "error": "لم يتم التقاط صوت واضح من المايكروفون. تأكد من رفع صوت المايك أو عدم كتمه.",
            }

        model = self._ensure_model()
        lang = None if self.language in ("", "auto") else self.language
        segments, info = model.transcribe(
            audio_f32,
            language=lang,
            vad_filter=True,
            vad_parameters={
                "min_silence_duration_ms": 350,
                "min_speech_duration_ms": 140,
                "speech_pad_ms": 220,
            },
            beam_size=1,
            condition_on_previous_text=False,
            no_speech_threshold=0.60,
            log_prob_threshold=-0.75,
            compression_ratio_threshold=1.8,
            without_timestamps=True,
        )
        text = " ".join(seg.text.strip() for seg in segments).strip()
        # Reject meaningless punctuation-only Whisper noise
        if text.strip(" .،,!؟?-_"):
            return {
                "ok": True,
                "text": text,
                "language": getattr(info, "language", "unknown"),
                "error": "",
            }
        return {
            "ok": False,
            "text": "",
            "language": getattr(info, "language", "unknown"),
            "error": "لم أتمكن من فهم الكلام، حاول التحدث بوضوح أكثر.",
        }

    def transcribe_base64(self, audio_b64: str) -> dict[str, Any]:
        return self.transcribe_wav_bytes(base64.b64decode(audio_b64))

    @staticmethod
    def _has_energy(wav_bytes: bytes, rms_threshold: float = 20.0) -> bool:
        """Lightweight energy check acting as fallback VAD."""
        try:
            _arr, rms, peak = wav_bytes_to_float32_mono(wav_bytes, target_sr=16000)
            return rms >= rms_threshold or peak >= 180
        except Exception:
            return True
