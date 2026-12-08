import ctypes
import io
import os
import shutil
import subprocess
import time
import urllib.parse
import webbrowser
from pathlib import Path

import psutil
import pyautogui
import screen_brightness_control as sbc
from google import genai
from google.genai import types

APP_COMMANDS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "terminal": "wt.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "settings": "ms-settings:",
    "spotify": "spotify:",
    "whatsapp": "whatsapp:",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
}

PROCESS_NAMES = {
    "notepad": "notepad.exe",
    "calculator": "CalculatorApp.exe",
    "calc": "CalculatorApp.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "vs code": "Code.exe",
    "vscode": "Code.exe",
    "spotify": "Spotify.exe",
    "whatsapp": "WhatsApp.exe",
    "word": "WINWORD.EXE",
    "excel": "EXCEL.EXE",
    "powerpoint": "POWERPNT.EXE",
}

WORKSPACE_DIR = Path(__file__).resolve().parent / "workspace"


def open_app(app_name: str) -> str:
    """Opens a desktop application, URI protocol, or Windows setting by name."""
    key = app_name.strip().lower()
    target = APP_COMMANDS.get(key, app_name.strip())
    try:
        os.startfile(target)
        return f"Opened {app_name}."
    except Exception:
        try:
            subprocess.Popen(target, shell=True)
            return f"Launched {app_name}."
        except Exception as exc:
            return f"Could not open {app_name}: {exc}"


def close_app(app_name: str) -> str:
    """Closes a running Windows application by name."""
    key = app_name.strip().lower()
    proc = PROCESS_NAMES.get(key, f"{key}.exe" if not key.endswith(".exe") else key)
    try:
        subprocess.run(["taskkill", "/F", "/IM", proc], capture_output=True, text=True, check=False)
        return f"Closed {app_name}."
    except Exception as exc:
        return f"Could not close {app_name}: {exc}"


def interact_with_app(action: str, text: str = "", shortcut: str = "") -> str:
    """Types text, presses a key, or triggers a keyboard shortcut in the active window."""
    try:
        act = action.strip().lower()
        if act == "type" and text:
            pyautogui.write(text, interval=0.02)
            return "Typed text into active window."
        if act == "press" and text:
            pyautogui.press(text.strip().lower())
            return f"Pressed {text}."
        if act == "hotkey" and shortcut:
            keys = [k.strip().lower() for k in shortcut.split("+")]
            pyautogui.hotkey(*keys)
            return f"Executed shortcut {shortcut}."
        return "Invalid interaction parameters."
    except Exception as exc:
        return f"UI interaction failed: {exc}"


def play_media(query: str, platform: str = "youtube") -> str:
    """Plays music or videos on Spotify or YouTube."""
    try:
        encoded = urllib.parse.quote(query.strip())
        if platform.strip().lower() == "spotify":
            os.startfile(f"spotify:search:{encoded}")
            time.sleep(2.5)
            pyautogui.press("enter")
            return f"Playing {query} on Spotify."
        webbrowser.open(f"https://www.youtube.com/results?search_query={encoded}")
        return f"Opened YouTube search for {query}."
    except Exception as exc:
        return f"Media playback failed: {exc}"


def search_web(query: str) -> str:
    """Opens a Google search in the default browser."""
    try:
        encoded = urllib.parse.quote(query.strip())
        webbrowser.open(f"https://www.google.com/search?q={encoded}")
        return f"Opened Google search for {query}."
    except Exception as exc:
        return f"Web search failed: {exc}"


def media_control(command: str) -> str:
    """Controls system media and volume (play, pause, next, previous, mute, volume up, volume down)."""
    mapping = {
        "play": "playpause",
        "pause": "playpause",
        "playpause": "playpause",
        "next": "nexttrack",
        "previous": "prevtrack",
        "prev": "prevtrack",
        "mute": "volumemute",
        "unmute": "volumemute",
        "volume up": "volumeup",
        "volume down": "volumedown",
    }
    key = mapping.get(command.strip().lower())
    if not key:
        return f"Unsupported media command: {command}"
    try:
        pyautogui.press(key)
        return f"Executed media command: {command}."
    except Exception as exc:
        return f"Media control failed: {exc}"


def set_brightness(level: int) -> str:
    """Sets laptop display brightness from 0 to 100."""
    try:
        clamped = max(0, min(100, int(level)))
        sbc.set_brightness(clamped)
        return f"Display brightness set to {clamped}%."
    except Exception as exc:
        return f"Brightness control failed: {exc}"


def lock_laptop() -> str:
    """Locks the Windows workstation immediately."""
    try:
        ctypes.windll.user32.LockWorkStation()
        return "Workstation locked."
    except Exception as exc:
        return f"Lock workstation failed: {exc}"


def get_system_diagnostics() -> str:
    """Returns live CPU, RAM, disk, and battery telemetry."""
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("C:\\")
    battery = psutil.sensors_battery()
    bat_str = (
        f"{battery.percent}% ({'charging' if battery.power_plugged else 'on battery'})"
        if battery
        else "AC power"
    )
    return (
        f"CPU load: {cpu}%. Memory: {mem.percent}% used "
        f"({round(mem.used / (1024**3), 1)} of {round(mem.total / (1024**3), 1)} GB). "
        f"C drive: {disk.percent}% used. Power: {bat_str}."
    )


def inspect_screen(question: str = "Describe what is currently on the screen concisely.") -> str:
    """Captures a live screenshot and analyzes it with Gemini Vision."""
    try:
        screenshot = pyautogui.screenshot()
        buf = io.BytesIO()
        screenshot.save(buf, format="PNG")
        img_bytes = buf.getvalue()

        vision_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        response = vision_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                types.Part.from_bytes(data=img_bytes, mime_type="image/png"),
                f"You are J.A.R.V.I.S. Answer concisely in 1-3 plain sentences without markdown symbols: {question}",
            ],
        )
        return response.text.strip() if response.text else "Nothing legible was detected on the screen."
    except Exception as exc:
        return f"Screen vision failed: {exc}"


def manage_file(action: str, filepath: str, content: str = "", destination: str = "") -> str:
    """Creates, reads, appends, lists, or moves files autonomously."""
    try:
        target = Path(filepath).expanduser()
        if not target.is_absolute():
            WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
            target = WORKSPACE_DIR / target

        act = action.strip().lower()
        if act == "write":
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return f"Wrote file: {target}"
        if act == "append":
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as f:
                f.write(content + "\n")
            return f"Appended to file: {target}"
        if act == "read":
            if not target.exists():
                return f"File not found: {target}"
            return target.read_text(encoding="utf-8")[:4000]
        if act == "list":
            if not target.exists():
                return f"Directory not found: {target}"
            items = [p.name for p in target.iterdir()][:40]
            return f"Contents of {target}: {', '.join(items) if items else 'empty'}"
        if act == "move" and destination:
            dest = Path(destination).expanduser()
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(target), str(dest))
            return f"Moved {target} to {dest}"
        return f"Unsupported file action: {action}"
    except Exception as exc:
        return f"File operation failed: {exc}"


def run_autonomous_python(code: str) -> str:
    """Writes and executes a Python script in the workspace to perform complex calculations or automation."""
    try:
        WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
        script_path = WORKSPACE_DIR / "_autonomous_task.py"
        script_path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            ["python", str(script_path)],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(WORKSPACE_DIR),
        )
        output = (proc.stdout or "").strip()
        errors = (proc.stderr or "").strip()
        if proc.returncode == 0:
            return f"Execution succeeded. Output:\n{output or '(no stdout)'}"
        return f"Execution exited with code {proc.returncode}. Error:\n{errors}"
    except Exception as exc:
        return f"Autonomous script execution failed: {exc}"


SYSTEM_TOOLS = [
    open_app,
    close_app,
    interact_with_app,
    play_media,
    search_web,
    media_control,
    set_brightness,
    lock_laptop,
    get_system_diagnostics,
    inspect_screen,
    manage_file,
    run_autonomous_python,
]

if __name__ == "__main__":
    print(get_system_diagnostics())