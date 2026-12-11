import time
from dotenv import load_dotenv

load_dotenv()

from brain import ask_brain
from database import init_db
from hud import set_hud_state, start_hud_thread
from phone_bridge import send_to_phone, start_phone_bridge
from voice import (
    listen_command,
    speak,
    start_hotkey_listener,
    wait_for_wake_or_hotkey,
)
from watcher import start_watcher


def _handle_command(command: str, from_phone: bool = False) -> str:
    """Processes any voice, HUD text, or Android phone command and returns the reply."""
    clean = (command or "").strip()
    if not clean:
        set_hud_state("idle")
        return ""

    print(f"[Command{' (Phone)' if from_phone else ''}]: {clean}")
    set_hud_state("thinking")

    try:
        reply = ask_brain(clean)
    except Exception as exc:
        print(f"[Brain Error]: {exc}")
        reply = "I encountered an error while processing that request."

    print(f"[JARVIS]: {reply}")
    speak(reply)

    if from_phone:
        try:
            send_to_phone(reply)
        except Exception as exc:
            print(f"[Phone Bridge Send Error]: {exc}")

    return reply


def main() -> None:
    print("Initializing J.A.R.V.I.S. core systems...")
    init_db()

    # 1. Start the Avengers-style burgundy & gold HUD overlay
    start_hud_thread()

    # 2. Start global hotkey listener (Alt+J)
    start_hotkey_listener("alt+j")

    # 3. Start proactive background watcher (reminders, battery/system alerts)
    start_watcher()

    # 4. Start Flask two-way phone bridge on port 5051
    start_phone_bridge(command_handler=lambda cmd: _handle_command(cmd, from_phone=True))

    time.sleep(0.6)
    speak("Good day. All systems are online and standing by.")

    # 5. Main continuous wake loop (Hey Jarvis, Alt+J, HUD Click, or HUD Typed Text)
    while True:
        try:
            trigger, prefilled_cmd = wait_for_wake_or_hotkey()

            if trigger == "hud_text" and prefilled_cmd:
                _handle_command(prefilled_cmd, from_phone=False)
            else:
                spoken_cmd = listen_command()
                if spoken_cmd:
                    _handle_command(spoken_cmd, from_phone=False)
                else:
                    set_hud_state("idle")
        except KeyboardInterrupt:
            print("\nShutting down J.A.R.V.I.S...")
            break
        except Exception as exc:
            print(f"[Main Loop Error]: {exc}")
            set_hud_state("idle")
            time.sleep(0.5)


if __name__ == "__main__":
    main()