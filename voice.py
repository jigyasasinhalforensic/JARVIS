import asyncio
import io
import os
import tempfile
import threading
import time

import edge_tts
import keyboard
import numpy as np
import pygame
import sounddevice as sd
import speech_recognition as sr
from openwakeword.model import Model
from scipy.io.wavfile import write as wav_write

VOICE_NAME = os.getenv("JARVIS_VOICE", "en-GB-RyanNeural")
WAKE_MODEL_NAME = os.getenv("WAKE_WORD_MODEL", "hey_jarvis")

_hotkey_triggered = False
_tts_lock = threading.Lock()
_wake_model: Model | None = None

pygame.mixer.init()


def _get_wake_model() -> Model:
    global _wake_model
    if _wake_model is None:
        _wake_model = Model(wakeword_models=[WAKE_MODEL_NAME], inference_framework="onnx")
    return _wake_model


def start_hotkey_listener(hotkey: str = "alt+j") -> None:
    """Registers a global fallback hotkey (default Alt+J) to wake JARVIS anytime."""
    def _on_hotkey() -> None:
        global _hotkey_triggered
        _hotkey_triggered = True

    try:
        keyboard.add_hotkey(hotkey, _on_hotkey)
        print(f"[Hotkey listener active: {hotkey.upper()}]")
    except Exception as exc:
        print(f"[Hotkey listener warning]: {exc}")


def play_chime(freq: int = 880, duration_ms: int = 140) -> None:
    """Plays a subtle Iron Man-style acoustic acknowledgment tone."""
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


def wait_for_wake_or_hotkey(threshold: float = 0.55) -> str:
    """Continuously monitors the microphone for 'Hey Jarvis' or the global hotkey."""
    global _hotkey_triggered
    _hotkey_triggered = False
    model = _get_wake_model()
    model.reset()

    sample_rate = 16000
    chunk_size = 1280  # 80ms frame expected by openwakeword

    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=chunk_size) as stream:
        while True:
            if _hotkey_triggered:
                _hotkey_triggered = False
                play_chime(980, 140)
                return "hotkey"

            audio_chunk, _ = stream.read(chunk_size)
            pcm = audio_chunk.flatten()
            prediction = model.predict(pcm)
            score = max(prediction.values()) if prediction else 0.0

            if score >= threshold:
                model.reset()
                play_chime(880, 140)
                return "wake_word"


def listen_command(timeout: float = 6.0, phrase_time_limit: float = 15.0) -> str:
    """Records speech via sounddevice (no PyAudio required) and transcribes via Google STT."""
    recognizer = sr.Recognizer()
    sample_rate = 16000
    block_duration = 0.25  # 250ms chunks
    block_size = int(sample_rate * block_duration)
    silence_threshold = 300.0  # RMS amplitude threshold
    max_silence_blocks = int(1.5 / block_duration)  # stop 1.5s after you finish speaking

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

        audio_np = np.concatenate(recorded_chunks, axis=0)
        wav_buf = io.BytesIO()
        wav_write(wav_buf, sample_rate, audio_np)
        wav_buf.seek(0)

        with sr.AudioFile(wav_buf) as source:
            audio_data = recognizer.record(source)

        text = recognizer.recognize_google(audio_data, language="en-IN")
        return text.strip()
    except sr.UnknownValueError:
        return ""
    except Exception as exc:
        print(f"[STT Error]: {exc}")
        return ""


async def _synthesize_mp3(text: str, out_path: str) -> None:
    communicate = edge_tts.Communicate(text=text, voice=VOICE_NAME, rate="+4%")
    await communicate.save(out_path)


def speak(text: str) -> None:
    """Speaks text aloud in a British butler voice while ducking any playing music."""
    clean = (text or "").strip()
    if not clean:
        return

    with _tts_lock:
        tmp_path = None
        was_music_playing = False
        prev_volume = 1.0
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
                tmp_path = tmp.name

            asyncio.run(_synthesize_mp3(clean, tmp_path))

            if pygame.mixer.music.get_busy():
                was_music_playing = True
                prev_volume = pygame.mixer.music.get_volume()
                pygame.mixer.music.set_volume(max(0.12, prev_volume * 0.25))

            voice_sound = pygame.mixer.Sound(tmp_path)
            channel = voice_sound.play()
            while channel and channel.get_busy():
                time.sleep(0.05)

        except Exception as exc:
            print(f"[TTS Error]: {exc}")
        finally:
            if was_music_playing:
                pygame.mixer.music.set_volume(prev_volume)
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass