import os
import re
import threading
import time

import keyboard
import numpy as np
import pygame
import pyttsx3
import sounddevice as sd
from faster_whisper import WhisperModel
from openwakeword.model import Model

from hud import (
    consume_mic_wake,
    is_silent_mode,
    poll_text_command,
    set_hud_state,
    show_hud_reply,
)

WAKE_MODEL_NAME = os.getenv("WAKE_WORD_MODEL", "hey_jarvis")
WHISPER_SIZE = os.getenv("WHISPER_MODEL_SIZE", "base.en")

_hotkey_triggered = False
_tts_lock = threading.Lock()
_wake_model: Model | None = None
_whisper_model: WhisperModel | None = None

pygame.mixer.init()


def _get_wake_model() -> Model:
    global _wake_model
    if _wake_model is None:
        _wake_model = Model(wakeword_models=[WAKE_MODEL_NAME], inference_framework="onnx")
    return _wake_model


def _get_whisper_model() -> WhisperModel:
    global _whisper_model
    if _whisper_model is None:
        print(f"[Voice] Loading offline Whisper model ({WHISPER_SIZE})...")
        _whisper_model = WhisperModel(WHISPER_SIZE, device="cpu", compute_type="int8")
        print("[Voice] Offline Whisper ready.")
    return _whisper_model


def start_hotkey_listener(hotkey: str = "alt+j") -> None:
    def _on_hotkey() -> None:
        global _hotkey_triggered
        _hotkey_triggered = True

    try:
        keyboard.add_hotkey(hotkey, _on_hotkey)
        print(f"[Hotkey listener active: {hotkey.upper()}]")
    except Exception as exc:
        print(f"[Hotkey listener warning]: {exc}")


def play_chime(freq: int = 880, duration_ms: int = 140) -> None:
    if is_silent_mode():
        return
    try:
        sample_rate = 22050
        t = np.linspace(0, duration_ms / 1000.0, int(sample_rate * duration_ms / 1000.0), False)
        envelope = np.exp(-t * 14.0)
        tone = (np.sin(2 * np.pi * freq * t) * envelope * 0.25 * 32767).astype(np.int16)
        stereo = np.column_stack((tone, tone))
        sound = pygame.sndarray.make_sound(stereo)
        sound.play()
    except Exception:
        pass


def wait_for_wake_or_hotkey(threshold: float = 0.55) -> tuple[str, str]:
    global _hotkey_triggered
    _hotkey_triggered = False
    model = _get_wake_model()
    model.reset()

    sample_rate = 16000
    chunk_size = 1280

    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=chunk_size) as stream:
        while True:
            typed_cmd = poll_text_command()
            if typed_cmd:
                return ("hud_text", typed_cmd)

            if consume_mic_wake():
                play_chime(980, 140)
                return ("hud_mic", "")

            if _hotkey_triggered:
                _hotkey_triggered = False
                play_chime(980, 140)
                return ("hotkey", "")

            audio_chunk, _ = stream.read(chunk_size)
            pcm = audio_chunk.flatten()
            prediction = model.predict(pcm)
            score = max(prediction.values()) if prediction else 0.0

            if score >= threshold:
                model.reset()
                play_chime(880, 140)
                return ("wake_word", "")


def listen_command(timeout: float = 6.0, phrase_time_limit: float = 15.0) -> str:
    set_hud_state("listening")
    sample_rate = 16000
    block_duration = 0.25
    block_size = int(sample_rate * block_duration)
    silence_threshold = 280.0
    max_silence_blocks = int(1.4 / block_duration)

    recorded_chunks = []
    started_speaking = False
    silent_blocks = 0
    start_time = time.time()

    try:
        with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=block_size) as stream:
            while True:
                elapsed = time.time() - start_time
                if not started_speaking and elapsed > timeout:
                    return ""
                if started_speaking and elapsed > (timeout + phrase_time_limit):
                    break

                indata, _ = stream.read(block_size)
                rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2)))

                if rms > silence_threshold:
                    started_speaking = True
                    silent_blocks = 0
                    recorded_chunks.append(indata.copy())
                elif started_speaking:
                    recorded_chunks.append(indata.copy())
                    silent_blocks += 1
                    if silent_blocks >= max_silence_blocks:
                        break

        if not recorded_chunks:
            return ""

        audio_np = np.concatenate(recorded_chunks, axis=0).flatten().astype(np.float32) / 32768.0
        whisper = _get_whisper_model()
        segments, _ = whisper.transcribe(audio_np, beam_size=1, language="en", vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        return text
    except Exception as exc:
        print(f"[Offline STT Error]: {exc}")
        return ""
    finally:
        set_hud_state("idle")


def speak(text: str) -> None:
    """Speaks only when verbal reply is needed; never speaks the word 'silent'."""
    raw = (text or "").strip()
    if not raw:
        return

    is_quiet_action = bool(re.match(r"^[\[\(]?\s*silent\s*[\]\):.-]+\s*", raw, re.IGNORECASE))
    clean = re.sub(r"^[\[\(]?\s*silent\s*[\]\):.-]*\s*", "", raw, flags=re.IGNORECASE).strip()

    if not clean:
        set_hud_state("idle")
        return

    if is_quiet_action:
        if is_silent_mode():
            show_hud_reply(clean)
        set_hud_state("idle")
        return

    if is_silent_mode():
        show_hud_reply(clean)
        set_hud_state("idle")
        return

    set_hud_state("speaking")
    with _tts_lock:
        was_music_playing = False
        prev_volume = 1.0
        try:
            if pygame.mixer.music.get_busy():
                was_music_playing = True
                prev_volume = pygame.mixer.music.get_volume()
                pygame.mixer.music.set_volume(max(0.12, prev_volume * 0.25))

            engine = pyttsx3.init()
            for v in engine.getProperty("voices"):
                v_name = (getattr(v, "name", "") or "").lower()
                if "george" in v_name or "hazel" in v_name or "great britain" in v_name or "david" in v_name:
                    engine.setProperty("voice", v.id)
                    if "george" in v_name or "david" in v_name:
                        break
            engine.setProperty("rate", 182)
            engine.say(clean)
            engine.runAndWait()
            engine.stop()
        except Exception as exc:
            print(f"[Offline TTS Error]: {exc}")
        finally:
            if was_music_playing:
                pygame.mixer.music.set_volume(prev_volume)
            set_hud_state("idle")