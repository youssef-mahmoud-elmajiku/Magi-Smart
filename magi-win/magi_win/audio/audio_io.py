"""Windows microphone capture, hands-free wake-word VAD, permission checks, and real-waveform TTS playback."""

from __future__ import annotations

import base64
import collections
import ctypes
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Any, Callable


def check_microphone_permission() -> dict[str, Any]:
    """Check Windows 11 microphone privacy settings and audio input availability."""
    info: dict[str, Any] = {
        "ok": True,
        "permission_allowed": True,
        "device_name": "",
        "error": "",
    }
    if sys.platform == "win32":
        try:
            import winreg

            checks = [
                (
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone",
                ),
                (
                    winreg.HKEY_CURRENT_USER,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone",
                ),
                (
                    winreg.HKEY_CURRENT_USER,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged",
                ),
            ]
            for hive, subkey in checks:
                try:
                    with winreg.OpenKey(hive, subkey) as key:
                        val, _ = winreg.QueryValueEx(key, "Value")
                        if str(val).strip().lower() != "allow":
                            info["permission_allowed"] = False
                            info["ok"] = False
                            info["error"] = (
                                "صلاحية المايكروفون مغلقة في إعدادات الخصوصية لويندوز. "
                                "افتح إعدادات المايكروفون وفعّل الوصول لتطبيقات سطح المكتب."
                            )
                            return info
                except FileNotFoundError:
                    continue
        except Exception:
            pass

    try:
        import sounddevice as sd

        devs = sd.query_devices()
        default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else None
        in_devs = [d for d in devs if d.get("max_input_channels", 0) > 0]
        if not in_devs:
            info["ok"] = False
            info["error"] = "لم يتم اكتشاف أي مايكروفون متصل بالجهاز."
            return info
        if default_in is not None and 0 <= int(default_in) < len(devs):
            info["device_name"] = str(devs[int(default_in)].get("name") or "")
        else:
            info["device_name"] = str(in_devs[0].get("name") or "")
    except Exception as exc:
        info["ok"] = False
        info["error"] = f"تعذّر تهيئة مكتبة الصوت: {exc}"
    return info


def open_mic_privacy_settings() -> bool:
    """Open Windows 11 Microphone Privacy settings page directly."""
    if sys.platform != "win32":
        return False
    try:
        os.startfile("ms-settings:privacy-microphone")  # type: ignore[attr-defined]
        return True
    except Exception:
        return False


def _encode_wav_16k_mono(frames: list[Any], src_rate: int, target_rate: int = 16000) -> bytes:
    import numpy as np

    audio = np.concatenate(frames, axis=0)
    if audio.ndim > 1 and audio.shape[1] > 1:
        audio = audio.mean(axis=1).astype(np.int16)
    else:
        audio = audio.reshape(-1).astype(np.int16)

    if src_rate != target_rate and len(audio) > 0:
        duration = len(audio) / float(src_rate)
        target_len = max(1, int(round(duration * target_rate)))
        x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
        audio = np.interp(x_new, x_old, audio.astype(np.float32)).astype(np.int16)

    # Auto-gain normalization for quiet mics so Whisper & Silero VAD hear clearly
    if len(audio) > 0:
        peak_val = float(np.max(np.abs(audio)))
        if 40.0 < peak_val < 12000.0:
            gain = min(14.0, 14000.0 / peak_val)
            audio = np.clip(audio.astype(np.float32) * gain, -32767.0, 32767.0).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(target_rate)
        wf.writeframes(audio.tobytes())
    return buf.getvalue()


def _decode_mp3_to_pcm_24k(raw_mp3: bytes) -> tuple[bytes, int] | None:
    """Decode MP3 bytes to 24kHz mono int16 PCM using ffmpeg for crisp playback & lip-sync."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                "pipe:0",
                "-f",
                "s16le",
                "-acodec",
                "pcm_s16le",
                "-ar",
                "24000",
                "-ac",
                "1",
                "pipe:1",
            ],
            input=raw_mp3,
            capture_output=True,
            timeout=10,
            check=False,
            creationflags=creation_flags,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout, 24000
    except Exception:
        pass
    return None


class AudioIO:
    """Handles manual + hands-free wake-word mic capture and real-waveform TTS playback."""

    def __init__(
        self,
        sample_rate: int = 16000,
        *,
        on_speak_state: Callable[[bool, str], None] | None = None,
        on_speak_level: Callable[[float], None] | None = None,
        on_input_level: Callable[[float], None] | None = None,
        on_hands_free_utterance: Callable[[str, bool], None] | None = None,
        on_listen_mode: Callable[[str], None] | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.is_recording = False
        self.is_speaking = False
        self.hands_free_enabled = False
        self.last_error: str = ""
        self.input_level: float = 0.0

        self._capture_rate = sample_rate
        self._capture_channels = 1
        self._frames: list[Any] = []
        self._stream: Any = None
        self._lock = threading.Lock()
        self._play_lock = threading.Lock()
        self._speak_ended_at: float = 0.0

        # Hands-free continuous VAD listener state
        self._hf_stream: Any = None
        self._hf_rate = 16000
        self._hf_active_until: float = 0.0
        self._hf_busy: bool = False
        self._hf_busy_since: float = 0.0
        self._hf_stop = threading.Event()
        self._hf_thread: threading.Thread | None = None

        self._on_speak_state = on_speak_state
        self._on_speak_level = on_speak_level
        self._on_input_level = on_input_level
        self._on_hands_free_utterance = on_hands_free_utterance
        self._on_listen_mode = on_listen_mode

    def set_busy(self, busy: bool) -> None:
        self._hf_busy = busy
        self._hf_busy_since = time.monotonic() if busy else 0.0

    def activate_dialog_window(self, duration_sec: float = 14.0) -> None:
        """Keep hands-free listener in active command mode (no wake word needed)."""
        self._hf_active_until = time.monotonic() + duration_sec
        if self._on_listen_mode and self.hands_free_enabled:
            try:
                self._on_listen_mode("active")
            except Exception:
                pass

    def deactivate_dialog_window(self) -> None:
        self._hf_active_until = 0.0
        if self._on_listen_mode and self.hands_free_enabled:
            try:
                self._on_listen_mode("wake")
            except Exception:
                pass

    def is_in_active_dialog(self) -> bool:
        return time.monotonic() < self._hf_active_until

    def start_hands_free(self) -> bool:
        """Start always-on lightweight VAD listener for wake word ('يا ماجي') & follow-ups."""
        self.last_error = ""
        diag = check_microphone_permission()
        if not diag.get("ok"):
            self.last_error = str(diag.get("error") or "تعذّر الوصول للمايكروفون.")
            return False
        if self.hands_free_enabled and self._hf_thread and self._hf_thread.is_alive():
            return True

        self._hf_stop.clear()
        self.hands_free_enabled = True
        self._hf_thread = threading.Thread(
            target=self._hands_free_loop, name="MagiHandsFreeVAD", daemon=True
        )
        self._hf_thread.start()
        if self._on_listen_mode:
            try:
                self._on_listen_mode("wake")
            except Exception:
                pass
        return True

    def stop_hands_free(self) -> None:
        self.hands_free_enabled = False
        self._hf_active_until = 0.0
        self._hf_stop.set()
        if self._on_listen_mode:
            try:
                self._on_listen_mode("muted")
            except Exception:
                pass

    def _open_input_stream(self, callback: Callable[..., None], blocksize: int = 0) -> tuple[Any, int, int]:
        import sounddevice as sd

        candidates: list[tuple[int, int]] = []
        try:
            dev_info = sd.query_devices(kind="input")
            native_sr = int(float(dev_info.get("default_samplerate") or 44100))
            max_ch = max(1, min(2, int(dev_info.get("max_input_channels") or 1)))
            candidates.extend([(16000, 1), (native_sr, 1), (native_sr, max_ch), (44100, 1), (48000, 1)])
        except Exception:
            candidates = [(16000, 1), (44100, 1), (48000, 1)]

        seen: set[tuple[int, int]] = set()
        unique_candidates = [c for c in candidates if not (c in seen or seen.add(c))]
        last_exc: Exception | None = None
        for sr, ch in unique_candidates:
            try:
                kwargs: dict[str, Any] = {
                    "samplerate": sr,
                    "channels": ch,
                    "dtype": "int16",
                    "callback": callback,
                }
                if blocksize > 0:
                    kwargs["blocksize"] = max(256, int(sr * 0.08))
                stream = sd.InputStream(**kwargs)
                stream.start()
                return stream, sr, ch
            except Exception as exc:
                last_exc = exc
        raise RuntimeError(str(last_exc or "تعذّر فتح المايكروفون."))

    def _hands_free_loop(self) -> None:
        import numpy as np

        chunk_queue: collections.deque[Any] = collections.deque(maxlen=250)
        queue_evt = threading.Event()

        def _cb(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
            if not self._hf_stop.is_set():
                chunk_queue.append(indata.copy())
                queue_evt.set()

        try:
            stream, cap_sr, _cap_ch = self._open_input_stream(_cb, blocksize=1)
            self._hf_stream = stream
        except Exception as exc:
            self.last_error = f"تعذّر تفعيل الاستماع التلقائي: {exc}"
            self.hands_free_enabled = False
            if self._on_listen_mode:
                try:
                    self._on_listen_mode("muted")
                except Exception:
                    pass
            return

        pre_roll: collections.deque[Any] = collections.deque(maxlen=6)
        speech_buf: list[Any] = []
        in_speech = False
        voice_streak = 0
        speech_start = 0.0
        last_voice = 0.0
        noise_rms = 25.0
        was_active_dialog = False

        try:
            while not self._hf_stop.is_set():
                queue_evt.wait(timeout=0.15)
                queue_evt.clear()

                now = time.monotonic()
                # Safety auto-unlock if brain/network stalls > 18s
                if self._hf_busy and self._hf_busy_since and (now - self._hf_busy_since) > 18.0:
                    self._hf_busy = False
                    self._hf_busy_since = 0.0

                active_now = self.is_in_active_dialog()
                if was_active_dialog and not active_now and not in_speech:
                    was_active_dialog = False
                    if self._on_listen_mode:
                        try:
                            self._on_listen_mode("wake")
                        except Exception:
                            pass
                elif active_now and not was_active_dialog:
                    was_active_dialog = True

                # Pause capture while Magi speaks, busy thinking, or manual recording
                if (
                    self.is_recording
                    or self.is_speaking
                    or (now - self._speak_ended_at) < 0.55
                    or self._hf_busy
                ):
                    chunk_queue.clear()
                    pre_roll.clear()
                    speech_buf.clear()
                    in_speech = False
                    voice_streak = 0
                    if self._on_input_level:
                        try:
                            self._on_input_level(0.0)
                        except Exception:
                            pass
                    continue

                while chunk_queue:
                    chunk = chunk_queue.popleft()
                    f32 = chunk.astype(np.float32)
                    rms = float(np.sqrt(np.mean(f32 * f32)))
                    peak = float(np.max(np.abs(f32)))

                    # Normalize input level (0.0 to 1.0) and emit for live visual meter
                    normalized_lvl = min(1.0, max(0.0, (rms - 12.0) / 700.0))
                    if self._on_input_level:
                        try:
                            self._on_input_level(normalized_lvl)
                        except Exception:
                            pass

                    # Truly adaptive threshold: works for both quiet (RMS ~10) and loud rooms
                    thresh = max(28.0, noise_rms * 2.3)
                    peak_thresh = max(95.0, noise_rms * 4.5)
                    is_voice = (rms >= thresh and peak >= peak_thresh) or (peak >= 850.0 and rms >= max(24.0, noise_rms * 1.6))

                    if not in_speech:
                        pre_roll.append(chunk)
                        if is_voice:
                            voice_streak += 1
                            if voice_streak >= 2:
                                in_speech = True
                                voice_streak = 0
                                speech_start = now
                                last_voice = now
                                speech_buf = list(pre_roll)
                        else:
                            voice_streak = 0
                            # Smoothly track ambient noise floor
                            noise_rms = noise_rms * 0.94 + min(rms, 900.0) * 0.06
                    else:
                        speech_buf.append(chunk)
                        if is_voice:
                            last_voice = now

                        dur = now - speech_start
                        silence_tail = now - last_voice
                        max_dur = 12.0 if active_now else 4.5
                        end_pause = 0.85 if active_now else 0.60

                        if (silence_tail >= end_pause and dur >= 0.40) or dur >= max_dur:
                            captured = list(speech_buf)
                            speech_buf.clear()
                            pre_roll.clear()
                            in_speech = False
                            voice_streak = 0
                            if dur >= 0.35:
                                wav_bytes = _encode_wav_16k_mono(captured, cap_sr, self.sample_rate)
                                b64 = base64.b64encode(wav_bytes).decode("ascii")
                                wake_check = not self.is_in_active_dialog()
                                if self._on_hands_free_utterance:
                                    threading.Thread(
                                        target=self._on_hands_free_utterance,
                                        args=(b64, wake_check),
                                        daemon=True,
                                    ).start()
                            break
        finally:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
            self._hf_stream = None

    def start_recording(self) -> bool:
        """Start capturing manual microphone input into an in-memory PCM buffer."""
        self.last_error = ""
        diag = check_microphone_permission()
        if not diag.get("ok"):
            self.last_error = str(diag.get("error") or "تعذّر الوصول للمايكروفون.")
            return False

        try:
            import numpy as np
        except ImportError:
            self.last_error = "مكتبة numpy غير مثبتة."
            return False

        with self._lock:
            if self.is_recording:
                return True
            self._frames = []
            self.is_recording = True

            def _callback(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
                if self.is_recording:
                    self._frames.append(indata.copy())
                    rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2)))
                    lvl = min(1.0, rms / 2200.0)
                    self.input_level = lvl
                    if self._on_input_level:
                        try:
                            self._on_input_level(lvl)
                        except Exception:
                            pass

            try:
                stream, sr, ch = self._open_input_stream(_callback)
                self._stream = stream
                self._capture_rate = sr
                self._capture_channels = ch
                return True
            except Exception as exc:
                self.is_recording = False
                self._stream = None
                err_msg = str(exc)
                if any(w in err_msg.lower() for w in ("access", "denied", "permission")):
                    self.last_error = "المايكروفون مرفوض من صلاحيات ويندوز. افتح إعدادات الخصوصية لمنح الصلاحية."
                else:
                    self.last_error = f"تعذّر فتح المايكروفون ({err_msg or 'خطأ غير معروف'})."
                return False

    def stop_recording_wav_bytes(self) -> bytes:
        """Stop manual recording and encode captured audio as 16kHz mono WAV bytes."""
        with self._lock:
            self.is_recording = False
            stream = self._stream
            self._stream = None
            frames = list(self._frames)
            self._frames = []
            cap_rate = self._capture_rate

        self.input_level = 0.0
        if self._on_input_level:
            try:
                self._on_input_level(0.0)
            except Exception:
                pass

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

        if not frames:
            self.last_error = "لم يتم التقاط صوت. تأكد من المايكروفون."
            return b""

        wav_bytes = _encode_wav_16k_mono(frames, cap_rate, self.sample_rate)
        if len(wav_bytes) < int(self.sample_rate * 2 * 0.2):
            self.last_error = "التسجيل قصير جداً. تكلم بوضوح ثم أعد المحاولة."
            return b""
        return wav_bytes

    def stop_recording_base64(self) -> str:
        wav_bytes = self.stop_recording_wav_bytes()
        if not wav_bytes:
            return ""
        return base64.b64encode(wav_bytes).decode("ascii")

    def play_base64(
        self,
        audio_b64: str,
        fmt: str = "wav",
        text: str = "",
        *,
        on_done: Callable[[], None] | None = None,
    ) -> None:
        """Play synthesized audio bytes asynchronously with real-waveform lip-sync."""
        if not audio_b64 or sys.platform != "win32":
            if on_done:
                on_done()
            return
        raw = base64.b64decode(audio_b64)
        threading.Thread(
            target=self._play_sync_with_lipsync,
            args=(raw, fmt.lower(), text, on_done),
            daemon=True,
        ).start()

    def speak_local_fallback(
        self, text: str, *, on_done: Callable[[], None] | None = None
    ) -> None:
        """Fallback offline speech using Windows System.Speech if cloud/WSL TTS is unavailable."""
        clean = (text or "").strip()
        if not clean or sys.platform != "win32":
            if on_done:
                on_done()
            return
        threading.Thread(
            target=self._speak_sapi_sync, args=(clean, on_done), daemon=True
        ).start()

    def _emit_speak_state(self, speaking: bool, text: str = "") -> None:
        self.is_speaking = speaking
        if not speaking:
            self._speak_ended_at = time.monotonic()
        if self._on_speak_state:
            try:
                self._on_speak_state(speaking, text)
            except Exception:
                pass
        if not speaking and self._on_speak_level:
            try:
                self._on_speak_level(0.0)
            except Exception:
                pass

    def _run_pcm_lip_sync(
        self, pcm_bytes: bytes, sample_rate: int, stop_evt: threading.Event
    ) -> None:
        import numpy as np

        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
        chunk_samples = max(1, int(sample_rate * 0.04))
        t0 = time.monotonic()
        while not stop_evt.is_set():
            elapsed = time.monotonic() - t0
            idx = int(elapsed * sample_rate)
            if idx >= len(samples):
                break
            window = samples[idx : idx + chunk_samples]
            rms = float(np.sqrt(np.mean(window * window))) if len(window) else 0.0
            lvl = min(1.0, rms / 7500.0)
            if self._on_speak_level:
                try:
                    self._on_speak_level(lvl)
                except Exception:
                    pass
            time.sleep(0.04)

    def _run_synthetic_lip_sync(self, stop_evt: threading.Event) -> None:
        import math

        t0 = time.monotonic()
        while not stop_evt.is_set():
            elapsed = time.monotonic() - t0
            env = 0.42 + 0.35 * abs(math.sin(elapsed * 13.5)) + 0.2 * math.sin(elapsed * 22.0)
            if self._on_speak_level:
                try:
                    self._on_speak_level(max(0.1, min(1.0, env)))
                except Exception:
                    pass
            time.sleep(0.045)

    def _play_sync_with_lipsync(
        self,
        raw: bytes,
        fmt: str,
        text: str,
        on_done: Callable[[], None] | None,
    ) -> None:
        with self._play_lock:
            self._emit_speak_state(True, text)
            stop_pulse = threading.Event()
            pulse_thread: threading.Thread | None = None
            try:
                decoded_pcm: tuple[bytes, int] | None = None
                if fmt == "mp3":
                    decoded_pcm = _decode_mp3_to_pcm_24k(raw)

                if decoded_pcm is not None:
                    pcm_bytes, sr = decoded_pcm
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(2)
                        wf.setframerate(sr)
                        wf.writeframes(pcm_bytes)
                    wav_bytes = buf.getvalue()
                    pulse_thread = threading.Thread(
                        target=self._run_pcm_lip_sync,
                        args=(pcm_bytes, sr, stop_pulse),
                        daemon=True,
                    )
                    pulse_thread.start()
                    played = self._play_wav_bytes(wav_bytes)
                else:
                    pulse_thread = threading.Thread(
                        target=self._run_synthetic_lip_sync,
                        args=(stop_pulse,),
                        daemon=True,
                    )
                    pulse_thread.start()
                    played = self._play_sync_mci(raw, fmt)

                if not played and text:
                    self._speak_sapi_raw(text)
            finally:
                stop_pulse.set()
                if pulse_thread:
                    pulse_thread.join(timeout=0.3)
                self._emit_speak_state(False, "")
                if on_done:
                    try:
                        on_done()
                    except Exception:
                        pass

    @staticmethod
    def _play_wav_bytes(wav_bytes: bytes) -> bool:
        try:
            import winsound

            winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)
            return True
        except Exception:
            return False

    @staticmethod
    def _play_sync_mci(raw: bytes, fmt: str) -> bool:
        if fmt == "wav":
            if AudioIO._play_wav_bytes(raw):
                return True

        suffix = f".{fmt}" if fmt else ".mp3"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(raw)
            tmp_path = Path(tmp.name)

        alias = f"magi_{uuid.uuid4().hex[:8]}"
        winmm = ctypes.windll.winmm
        try:
            err1 = winmm.mciSendStringW(
                f'open "{tmp_path}" type mpegvideo alias {alias}', None, 0, None
            )
            if err1 == 0:
                err2 = winmm.mciSendStringW(f"play {alias} wait", None, 0, None)
                if err2 == 0:
                    return True
        except Exception:
            pass
        finally:
            winmm.mciSendStringW(f"close {alias}", None, 0, None)
            tmp_path.unlink(missing_ok=True)
        return False

    def _speak_sapi_sync(self, text: str, on_done: Callable[[], None] | None) -> None:
        self._emit_speak_state(True, text)
        stop_pulse = threading.Event()
        pulse_thread = threading.Thread(
            target=self._run_synthetic_lip_sync, args=(stop_pulse,), daemon=True
        )
        pulse_thread.start()
        try:
            self._speak_sapi_raw(text)
        finally:
            stop_pulse.set()
            pulse_thread.join(timeout=0.3)
            self._emit_speak_state(False, "")
            if on_done:
                try:
                    on_done()
                except Exception:
                    pass

    @staticmethod
    def _speak_sapi_raw(text: str) -> None:
        try:
            safe = text.replace("'", " ").replace('"', " ")[:400]
            ps_cmd = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.Speak('{safe}')"
            )
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                capture_output=True,
                timeout=20,
                check=False,
                creationflags=creation_flags,
            )
        except Exception:
            pass
