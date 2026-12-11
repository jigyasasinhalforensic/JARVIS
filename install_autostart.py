import os
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VBS_PATH = BASE_DIR / "start_jarvis.vbs"
STARTUP_DIR = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
SHORTCUT_PATH = STARTUP_DIR / "JARVIS_Autostart.lnk"


def register_startup() -> None:
    ps_cmd = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$sc = $ws.CreateShortcut("{SHORTCUT_PATH}"); '
        f'$sc.TargetPath = "{VBS_PATH}"; '
        f'$sc.WorkingDirectory = "{BASE_DIR}"; '
        f'$sc.Description = "J.A.R.V.I.S. Always-On AI Ecosystem"; '
        f'$sc.Save()'
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=True)
    print(f"Auto-start registered! JARVIS will now start automatically on every Windows login:\n{SHORTCUT_PATH}")


if __name__ == "__main__":
    register_startup()