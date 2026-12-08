import asyncio
import os
import re
import threading
import time
from pathlib import Path

import edge_tts
import keyboard
import numpy as np
import pygame
import sounddevice as sd
import speech_recognition as sr
from openwakeword.model import Model as WakeWordModel

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
VOICE_ID = os.getenv("VOICE_ID", "en-GB-RyanNeural")

_speech_lock = threading.Lock()
_manual_trigger_event = threading.Event()


def _clean_for_speech(text: str) -> str:
    """Strips markdown symbols and code formatting so TTS reads cleanly."""
    cleaned = re.sub(r"```[\s\S]*?```", " code block omitted. ", text)
    cleaned = re.sub(r"[`*_#>~]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def set_system_music_ducking(duck: bool) -> None:
    """Lowers or restores Windows media volume while JARVIS speaks."""
    try:
        from pycaw.pycaw import AudioUtilities

        sessions = AudioUtilities.GetAllSessions()
        target_apps = {"spotify.exe", "chrome.exe", "msedge.exe", "vlc.exe", "brave.exe"}
        for session in sessions:
            if session.Process and session.Process.name().lower() in target_apps:
                volume = session.SimpleAudioVolume
                volume.SetMasterVolume(0.20 if duck else 1.0, None)
    except Exception:
        pass


async def _synthesize_audio(text: str, out_path: Path) -> None:
    communicate = edge_tts.Communicate(text, voice=VOICE_ID, rate="+4%")
    await communicate.save(str(out_path))


def speak(text: str) -> None:
    """Speaks text aloud in the British butler voice while ducking background media."""
    spoken_text = _clean_for_speech(text)
    if not spoken_text:
        return

    with _speech_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        out_path = DATA_DIR / f"tts_{threading.get_ident()}.mp3"
        try:
            asyncio.run(_synthesize_audio(spoken_text, out_path))
            set_system_music_ducking(True)

            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.load(str(out_path))
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.08)
            pygame.mixer.music.unload()
        except Exception as exc:
            print(f"[Voice TTS Error]: {exc}")
        finally:
            set_system_music_ducking(False)
            if out_path.exists():
                try:
                    out_path.unlink()
                except OSError:
                    pass


def play_chime(freq: int = 880, duration: float = 0.12) -> None:
    """Plays a subtle futuristic activation tone when wake word or hotkey triggers."""
    try:
        sample_rate = 44100
        t = np.linspace(0, duration, int(sample_rate * duration), False)
        tone = 0.25 * np.sin(2 * np.pi * freq * t) * np.exp(-6 * t)
        sd.play(tone.astype(np.float32), sample_rate)
        sd.wait()
    except Exception:
        pass


def listen_command(timeout: float = 6.0, phrase_time_limit: float = 15.0) -> str:
    """Listens via the microphone and transcribes spoken commands to text."""
    recognizer = sr.Recognizer()
    recognizer.pause_threshold = 0.9
    recognizer.energy_threshold = 300
    recognizer.dynamic_energy_threshold = True

    try:
        with sr.Microphone() as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.35)
            audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
        text = recognizer.recognize_google(audio)
        return text.strip()
    except sr.WaitTimeoutError:
        return ""
    except sr.UnknownValueError:
        return ""
    except Exception as exc:
        print(f"[STT Error]: {exc}")
        return ""


def start_hotkey_listener(hotkey: str = "alt+j") -> None:
    """Registers a global hotkey fallback (Alt + J) to trigger JARVIS in noisy rooms."""
    def _on_hotkey() -> None:
        print(f"[Hotkey {hotkey.upper()} triggered]")
        _manual_trigger_event.set()

    try:
        keyboard.add_hotkey(hotkey, _on_hotkey)
    except Exception as exc:
        print(f"[Hotkey Warning]: Could not bind {hotkey}: {exc}")


def wait_for_wake_or_hotkey(threshold: float = 0.55) -> str:
    """Blocks until either 'Hey Jarvis' wake word or Alt+J hotkey is detected."""
    _manual_trigger_event.clear()
    oww_model = WakeWordModel(wakeword_models=["hey_jarvis"], inference_framework="onnx")
    sample_rate = 16000
    chunk_size = 1280

    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=chunk_size) as stream:
        while True:
            if _manual_trigger_event.is_set():
                _manual_trigger_event.clear()
                play_chime(980, 0.12)
                return "hotkey"

            audio_chunk, _ = stream.read(chunk_size)
            pcm = audio_chunk.flatten()
            prediction = oww_model.predict(pcm)
            score = prediction.get("hey_jarvis", 0.0)
            if score >= threshold:
                oww_model.reset()
                play_chime(880, 0.12)
                return "wake_word"


if __name__ == "__main__":
    print("Testing British Butler voice...")
    speak("Good evening. Voice synthesis and audio ducking systems are calibrated and ready.")