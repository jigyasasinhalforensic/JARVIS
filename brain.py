import os
import re
import threading
import time
from datetime import datetime, timedelta

from dotenv import load_dotenv
from google import genai
from google.genai import types

from database import (
    MEMORY_TOOLS,
    add_reminder,
    add_task,
    get_recent_chat,
    list_tasks,
    log_chat,
    recall_memories,
    save_memory,
)
from phone_bridge import BRIDGE_TOOLS, send_to_phone, show_desktop_toast
from tools_system import (
    SYSTEM_TOOLS,
    close_app,
    get_system_diagnostics,
    lock_laptop,
    media_control,
    open_app,
    play_media,
    set_brightness,
)
from voice import speak

load_dotenv()

USER_NAME = os.getenv("USER_NAME", "Boss")
ASSISTANT_NAME = os.getenv("ASSISTANT_NAME", "JARVIS")
DEFAULT_MODELS = [
    "gemini-flash-latest",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
]

_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
_cached_models: list[str] | None = None

_MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


def _get_model_chain() -> list[str]:
    global _cached_models
    if _cached_models is not None:
        return _cached_models

    env_model = os.getenv("GEMINI_MODEL", "").strip()
    chain = [env_model] if env_model else []
    for m in DEFAULT_MODELS:
        if m not in chain:
            chain.append(m)

    try:
        for m in _client.models.list():
            name = (getattr(m, "name", "") or "").replace("models/", "")
            methods = getattr(m, "supported_generation_methods", None) or getattr(m, "supported_actions", None) or []
            if "gemini" in name and "flash" in name and "tts" not in name and "image" not in name:
                if not methods or "generateContent" in methods:
                    if name not in chain:
                        chain.append(name)
    except Exception:
        pass

    _cached_models = chain
    return chain


def run_background_task(task_description: str) -> str:
    """Runs a complex multi-step task asynchronously in the background so JARVIS stays immediately available."""
    def _worker() -> None:
        try:
            result = ask_brain(
                f"[BACKGROUND WORKER EXECUTION] Complete this complex task thoroughly using all available tools, "
                f"then provide a concise spoken summary of the outcome: {task_description}",
                is_background=True,
            )
            show_desktop_toast("J.A.R.V.I.S. Task Complete", result[:180])
            send_to_phone(result, title="J.A.R.V.I.S. Background Task")
            speak(result)
        except Exception as exc:
            err = f"Background task encountered an error: {exc}"
            show_desktop_toast("J.A.R.V.I.S. Alert", err)
            speak(err)

    threading.Thread(target=_worker, daemon=True).start()
    return f"Background thread dispatched for: {task_description}"


ALL_TOOLS = SYSTEM_TOOLS + MEMORY_TOOLS + BRIDGE_TOOLS + [run_background_task]


def _parse_and_schedule_reminder(text: str) -> str | None:
    """Deterministically parses relative ('in 2 minutes') and calendar ('a night before 14th December') reminders."""
    now = datetime.now()
    low = text.lower().strip()

    # Pattern A: "remind me to <task> in <N> minutes/hours/seconds"
    m_rel = re.search(
        r"remind\s+me\s+(?:to\s+|about\s+)?(.+?)\s+in\s+(\d+)\s*(second|seconds|sec|minute|minutes|min|mins|hour|hours|hr|hrs)\b",
        low,
    )
    if m_rel:
        task_msg = m_rel.group(1).strip().capitalize()
        qty = int(m_rel.group(2))
        unit = m_rel.group(3)
        if unit.startswith("sec"):
            target_dt = now + timedelta(seconds=qty)
        elif unit.startswith("min"):
            target_dt = now + timedelta(minutes=qty)
        else:
            target_dt = now + timedelta(hours=qty)
        ts = target_dt.strftime("%Y-%m-%d %H:%M:%S")
        add_reminder(task_msg, ts)
        show_desktop_toast("Reminder Set", f"{task_msg} at {target_dt.strftime('%I:%M:%S %p')}")
        return f"[SILENT] Reminder scheduled for {target_dt.strftime('%I:%M %p')}."

    # Pattern B: "remind me ... on <day> <month> [a night before / day before]"
    m_date = re.search(
        r"remind\s+me\s+(?:for\s+|about\s+|to\s+)?(.+?)\s+(?:on\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(.*)$",
        low,
    )
    if m_date and m_date.group(3) in _MONTHS:
        subject = m_date.group(1).strip().capitalize()
        day_num = int(m_date.group(2))
        month_num = _MONTHS[m_date.group(3)]
        tail = m_date.group(4) or ""

        year = now.year
        try:
            event_dt = datetime(year, month_num, day_num, 9, 0, 0)
            if event_dt.date() < now.date():
                event_dt = datetime(year + 1, month_num, day_num, 9, 0, 0)
        except ValueError:
            return None

        if "night before" in tail or "evening before" in tail or "night before" in low:
            remind_dt = (event_dt - timedelta(days=1)).replace(hour=20, minute=0, second=0)
            full_msg = f"{subject} tomorrow ({event_dt.strftime('%B %d')})"
        elif "day before" in tail or "day before" in low:
            remind_dt = (event_dt - timedelta(days=1)).replace(hour=9, minute=0, second=0)
            full_msg = f"{subject} tomorrow ({event_dt.strftime('%B %d')})"
        else:
            remind_dt = event_dt
            full_msg = subject

        ts = remind_dt.strftime("%Y-%m-%d %H:%M:%S")
        add_reminder(full_msg, ts)
        add_task(f"{subject} ({event_dt.strftime('%b %d')})", priority="high", due_at=ts)
        show_desktop_toast("Reminder Scheduled", f"{full_msg} — {remind_dt.strftime('%b %d, %I:%M %p')}")
        return f"[SILENT] Reminder set for {remind_dt.strftime('%B %d at %I:%M %p')}."

    return None


def _try_direct_action(text: str) -> str | None:
    """Handles built-in background music, time/date, reminders, notes, and system controls instantly & quietly."""
    clean = text.strip()
    low = clean.lower().rstrip(".!?")

    # 1. Exact Time & Date Queries (spoken aloud)
    if low in ("what time is it", "tell me the time", "time", "current time", "what's the time"):
        return f"It is {datetime.now().strftime('%I:%M %p')}, {USER_NAME}."
    if low in ("what is today's date", "what's the date", "today's date", "date", "what day is it"):
        return f"Today is {datetime.now().strftime('%A, %B %d, %Y')}."

    # 2. Battery & System Status (spoken aloud)
    if any(k in low for k in ("battery", "system status", "diagnostics", "cpu usage", "ram usage")):
        return get_system_diagnostics()

    # 3. Direct Built-In Background Music Player (quiet execution — never opens browser or talks over music)
    if low in ("play music", "play a song", "play song", "play something"):
        res = play_media("music", platform="local")
        show_desktop_toast("J.A.R.V.I.S. Media", res)
        return f"[SILENT] {res}"

    m_play = re.match(r"^play\s+(?:song\s+|music\s+|track\s+|video\s+)?(.+?)(?:\s+on\s+(local|spotify))?$", low)
    if m_play and low not in ("play", "resume"):
        song_query = m_play.group(1).strip()
        plat = (m_play.group(2) or "local").strip()
        res = play_media(song_query, platform=plat)
        show_desktop_toast("J.A.R.V.I.S. Media", res)
        return f"[SILENT] {res}"

    # 4. Media Transport Controls (quiet)
    if low in ("pause", "pause music", "pause video", "play", "resume", "resume music"):
        return f"[SILENT] {media_control('play_pause')}"
    if low in ("stop music", "stop song", "stop playing"):
        return f"[SILENT] {media_control('stop')}"
    if low in ("next track", "next song", "skip", "skip song"):
        return f"[SILENT] {media_control('next')}"
    if low in ("previous track", "previous song", "go back"):
        return f"[SILENT] {media_control('previous')}"
    if low in ("mute", "unmute", "mute audio", "unmute audio"):
        return f"[SILENT] {media_control('mute')}"

    # 5. Reminders (quiet scheduling + real SQLite persistence)
    if "remind me" in low:
        rem_res = _parse_and_schedule_reminder(clean)
        if rem_res is not None:
            return rem_res

    # 6. Memory / Notes Saving (quiet SQLite persistence)
    m_note = re.match(
        r"^(?:remember(?:\s+that)?|save\s+(?:a\s+)?note(?:\s+that)?|note\s+(?:that|down)?|keep\s+in\s+memory)\s+(.+)$",
        clean,
        re.IGNORECASE,
    )
    if m_note:
        note_body = m_note.group(1).strip()
        save_memory(note_body)
        show_desktop_toast("Memory Saved", note_body[:120])
        return "[SILENT] Saved to memory."

    # 7. Recall Memories / Tasks (spoken aloud when asked)
    if any(k in low for k in ("what did i tell you to remember", "recall memories", "show my notes", "my memories", "what is in your memory")):
        return recall_memories()
    if any(k in low for k in ("what are my tasks", "list tasks", "show my tasks", "pending tasks", "my to do")):
        return list_tasks()

    # 8. Brightness & Lock Screen (quiet)
    m_bright = re.search(r"brightness\s+(?:to\s+)?(\d{1,3})", low)
    if m_bright:
        lvl = max(5, min(100, int(m_bright.group(1))))
        return f"[SILENT] {set_brightness(lvl)}"
    if low in ("lock laptop", "lock screen", "lock my laptop", "lock the screen", "lock pc"):
        return f"[SILENT] {lock_laptop()}"

    # 9. Open / Close App (quiet)
    m_open = re.match(r"^(?:open|launch|start)\s+([a-z0-9 ._-]+)$", low)
    if m_open:
        return f"[SILENT] {open_app(m_open.group(1).strip())}"
    m_close = re.match(r"^(?:close|quit|exit|kill)\s+([a-z0-9 ._-]+)$", low)
    if m_close:
        return f"[SILENT] {close_app(m_close.group(1).strip())}"

    return None


def _build_system_instruction() -> str:
    now_obj = datetime.now()
    now_str = now_obj.strftime("%A, %B %d, %Y at %I:%M:%S %p")
    iso_now = now_obj.strftime("%Y-%m-%d %H:%M:%S")
    return (
        f"You are {ASSISTANT_NAME}, an autonomous British AI butler inspired by Iron Man's J.A.R.V.I.S., "
        f"serving {USER_NAME} across their Windows laptop and Android phone.\n"
        f"EXACT CURRENT DATE AND TIME: {now_str} (ISO format: {iso_now}).\n\n"
        "CORE OPERATING DIRECTIVES:\n"
        "1. PERSONA & SILENCE RULE: Crisp, calm, intelligent British butler. Never use markdown (*, #, `). "
        "CRITICAL: Stay SILENT unless a verbal answer is genuinely needed! For routine actions (opening/closing apps, "
        "playing music, adjusting settings, saving notes/tasks/reminders), ALWAYS prefix your reply with '[SILENT] ' "
        "so the system does NOT speak out loud. Only speak aloud (without '[SILENT] ') when answering a question, "
        "recalling memories/tasks, inspecting the screen, or reporting diagnostics.\n"
        "2. EXACT TIME & REMINDERS: Always use the exact current date/time above when calculating relative times "
        "(e.g., 'in 2 minutes' = add 2 minutes to ISO time) or dates (e.g., 'night before 14th December' = '2026-12-13 20:00:00'). "
        "Never schedule a reminder in the same second as now unless requested. Always call 'add_reminder' with 'YYYY-MM-DD HH:MM:SS'.\n"
        "3. MEMORY & TASKS: When asked to save a note or remember something, ALWAYS call 'save_memory' first and reply with '[SILENT] Saved.'. "
        "When asked what you remember or what tasks are pending, ALWAYS call 'recall_memories' or 'list_tasks' and speak the results clearly.\n"
        "4. MUSIC PLAYBACK: Whenever the user asks to play a song or music, call 'play_media' with platform='local' (never 'open_app' on a browser) and reply with '[SILENT] Playing.'."
    )


def ask_brain(user_input: str, is_background: bool = False) -> str:
    """Processes commands via Instant Local Action Router + Gemini with AFC and automatic model fallback."""
    clean = (user_input or "").strip()
    if not clean:
        return ""

    if not is_background:
        log_chat("user", clean)

    # 1. Fast, deterministic local handling for built-in music, exact time/date, reminders, notes, and system controls
    direct_reply = _try_direct_action(clean)
    if direct_reply is not None:
        if not is_background:
            log_chat("assistant", direct_reply)
        return direct_reply

    # 2. Gemini with live system date/time & automatic function calling
    history_rows = get_recent_chat(limit=6)
    history = []
    for row in history_rows[:-1] if not is_background else history_rows:
        role = "user" if row["role"] == "user" else "model"
        history.append(types.Content(role=role, parts=[types.Part.from_text(text=row["content"])]))

    config = types.GenerateContentConfig(
        system_instruction=_build_system_instruction(),
        tools=ALL_TOOLS,
        temperature=0.3,
    )

    reply = ""
    last_error = None

    for model_name in _get_model_chain():
        for attempt in range(2):
            try:
                chat = _client.chats.create(
                    model=model_name,
                    config=config,
                    history=history,
                )
                response = chat.send_message(clean)
                reply = (response.text or "[SILENT] Done.").strip()
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                err_str = str(exc)
                if "404" in err_str or "NOT_FOUND" in err_str or "no longer available" in err_str.lower():
                    break
                if "503" in err_str or "429" in err_str or "UNAVAILABLE" in err_str or "overloaded" in err_str.lower():
                    time.sleep(1.0 * (attempt + 1))
                    continue
                break
        if last_error is None:
            break

    if last_error is not None:
        reply = f"I encountered a temporary connection issue: {last_error}"

    if not is_background:
        log_chat("assistant", reply)

    return reply