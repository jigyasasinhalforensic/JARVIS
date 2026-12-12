import os
import subprocess
import urllib.parse
import webbrowser
from pathlib import Path

import pyautogui
import psutil
from PIL import ImageGrab

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.25

APP_ALIASES = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "browser": "msedge",
    "edge": "msedge",
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "vscode": "code",
    "vs code": "code",
    "code": "code",
    "terminal": "wt",
    "powershell": "powershell",
    "cmd": "cmd",
    "explorer": "explorer",
    "file explorer": "explorer",
    "whatsapp": "whatsapp:",
    "settings": "ms-settings:",
    "task manager": "taskmgr",
    "paint": "mspaint",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
}

PROCESS_ALIASES = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "notepad": "notepad.exe",
    "calculator": "CalculatorApp.exe",
    "vscode": "Code.exe",
    "vs code": "Code.exe",
    "word": "WINWORD.EXE",
    "excel": "EXCEL.EXE",
    "powerpoint": "POWERPNT.EXE",
}


def open_app(app_name: str) -> str:
    """Opens any Windows application, URI scheme, or executable by name."""
    target = app_name.strip().lower()
    cmd = APP_ALIASES.get(target, app_name.strip())
    try:
        os.startfile(cmd)
        return f"Opened {app_name}."
    except Exception:
        try:
            subprocess.Popen(cmd, shell=True)
            return f"Launched {app_name}."
        except Exception as exc:
            return f"Could not open {app_name}: {exc}"


def close_app(app_name: str) -> str:
    """Closes a running Windows application by name."""
    target = app_name.strip().lower()
    proc_name = PROCESS_ALIASES.get(target, f"{app_name.strip()}.exe")
    try:
        subprocess.run(["taskkill", "/F", "/IM", proc_name], capture_output=True, text=True, check=False)
        return f"Closed {app_name}."
    except Exception as exc:
        return f"Failed to close {app_name}: {exc}"


def interact_with_app(action: str, text: str = "", shortcut: str = "") -> str:
    """Performs GUI automation inside the active window: type_text, press_key, or hotkey."""
    try:
        act = action.strip().lower()
        if act == "type_text" and text:
            pyautogui.write(text, interval=0.02)
            return "Typed requested text."
        if act == "press_key" and text:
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
    """Opens and plays requested music or video directly online via YouTube in the default browser."""
    try:
        clean_q = query.strip()
        encoded = urllib.parse.quote(clean_q)
        webbrowser.open(f"https://www.youtube.com/results?search_query={encoded}")
        return f"Opened YouTube for {clean_q}."
    except Exception as exc:
        return f"Online media playback failed: {exc}"


def search_web(query: str) -> str:
    """Opens a Google search in the default browser."""
    try:
        encoded = urllib.parse.quote(query.strip())
        webbrowser.open(f"https://www.google.com/search?q={encoded}")
        return f"Opened Google search for {query}."
    except Exception as exc:
        return f"Web search failed: {exc}"


def media_control(command: str) -> str:
    """Controls active media playback using system media keys."""
    cmd = command.strip().lower()
    key_map = {
        "play_pause": "playpause",
        "pause": "playpause",
        "play": "playpause",
        "next": "nexttrack",
        "previous": "prevtrack",
        "stop": "stop",
        "volume_up": "volumeup",
        "volume_down": "volumedown",
        "mute": "volumemute",
    }
    key = key_map.get(cmd)
    if not key:
        return f"Unsupported media command: {command}"
    if key in ("volumeup", "volumedown"):
        for _ in range(5):
            pyautogui.press(key)
    else:
        pyautogui.press(key)
    return f"Executed media control: {command}."


def set_brightness(level: int) -> str:
    """Sets Windows display brightness percentage (0-100)."""
    clamped = max(0, min(100, int(level)))
    ps_cmd = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{clamped})"
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, check=False)
        return f"Screen brightness set to {clamped}%."
    except Exception as exc:
        return f"Brightness adjustment failed: {exc}"


def lock_laptop() -> str:
    """Locks the Windows workstation immediately."""
    try:
        subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"], check=False)
        return "Laptop locked."
    except Exception as exc:
        return f"Lock failed: {exc}"


def get_system_diagnostics() -> str:
    """Returns real-time battery percentage, charging status, CPU load, and RAM usage."""
    cpu = psutil.cpu_percent(interval=0.4)
    ram = psutil.virtual_memory().percent
    battery = psutil.sensors_battery()
    if battery:
        plug_state = "plugged in" if battery.power_plugged else "on battery"
        bat_str = f"Battery is at {battery.percent}% ({plug_state})"
    else:
        bat_str = "Battery telemetry unavailable"
    return f"{bat_str}. CPU usage is {cpu}%, and RAM usage is {ram}%."


def inspect_screen(question: str = "Describe what is currently on the screen concisely.") -> str:
    """Captures the current screen and analyzes it using Gemini Vision."""
    try:
        from google import genai

        img = ImageGrab.grab()
        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        response = client.models.generate_content(
            model="gemini-flash-latest",
            contents=[img, question],
        )
        return (response.text or "Screen captured, no summary returned.").strip()
    except Exception as exc:
        return f"Screen inspection failed: {exc}"


def manage_file(action: str, filepath: str, content: str = "", destination: str = "") -> str:
    """Manages local files and folders: read, write, append, delete, list_dir, make_dir, move."""
    try:
        p = Path(os.path.expanduser(filepath))
        act = action.strip().lower()
        if act == "read":
            return p.read_text(encoding="utf-8", errors="replace")[:4000]
        if act == "write":
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            return f"Wrote file {p}."
        if act == "append":
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                f.write(content)
            return f"Appended to {p}."
        if act == "delete":
            if p.is_file():
                p.unlink()
                return f"Deleted file {p}."
            return f"File not found: {p}"
        if act == "list_dir":
            if not p.exists():
                return f"Directory not found: {p}"
            items = [f"{'[DIR]' if x.is_dir() else '[FILE]'} {x.name}" for x in sorted(p.iterdir())[:50]]
            return "\n".join(items) if items else "Directory is empty."
        if act == "make_dir":
            p.mkdir(parents=True, exist_ok=True)
            return f"Created directory {p}."
        if act == "move" and destination:
            dest = Path(os.path.expanduser(destination))
            dest.parent.mkdir(parents=True, exist_ok=True)
            p.replace(dest)
            return f"Moved {p} to {dest}."
        return f"Unsupported file action: {action}"
    except Exception as exc:
        return f"File operation failed: {exc}"


def run_autonomous_python(code: str) -> str:
    """Executes custom Python automation code on the laptop and returns stdout/stderr."""
    try:
        result = subprocess.run(
            ["python", "-c", code],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        out = (result.stdout or "").strip()
        err = (result.stderr or "").strip()
        if result.returncode == 0:
            return out if out else "Python script executed successfully."
        return f"Script exited with code {result.returncode}: {err or out}"
    except Exception as exc:
        return f"Python execution error: {exc}"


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