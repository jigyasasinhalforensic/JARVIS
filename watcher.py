import threading
import time

import psutil

from database import get_due_reminders
from phone_bridge import send_to_phone, show_desktop_toast
from voice import speak

_low_battery_alerted = False


def _watcher_loop() -> None:
    """Checks scheduled SQLite reminders and battery levels every 30 seconds."""
    global _low_battery_alerted
    while True:
        try:
            due_items = get_due_reminders()
            for item in due_items:
                msg = f"Reminder: {item['message']}"
                print(f"[Proactive Reminder]: {msg}")
                show_desktop_toast("J.A.R.V.I.S. Reminder", item["message"])
                send_to_phone(msg, title="J.A.R.V.I.S. Reminder")
                speak(msg)

            battery = psutil.sensors_battery()
            if battery and not battery.power_plugged and battery.percent <= 20:
                if not _low_battery_alerted:
                    _low_battery_alerted = True
                    alert = f"Power reserve is at {battery.percent} percent. I recommend connecting the charger."
                    show_desktop_toast("Power Advisory", alert)
                    send_to_phone(alert, title="J.A.R.V.I.S. Power")
                    speak(alert)
            elif battery and (battery.power_plugged or battery.percent > 25):
                _low_battery_alerted = False
        except Exception as exc:
            print(f"[Watcher Error]: {exc}")

        time.sleep(30)


def start_watcher() -> None:
    """Launches the proactive background monitor thread."""
    threading.Thread(target=_watcher_loop, daemon=True).start()
    print("[Proactive Watcher active]")