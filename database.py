import sqlite3
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "jarvis.db"


def get_connection() -> sqlite3.Connection:
    """Ensures the data directory exists and returns a configured SQLite connection."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Initializes all tables for facts/memory, tasks, reminders, and interaction logs."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL DEFAULT 'general',
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                priority TEXT NOT NULL DEFAULT 'normal',
                due_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message TEXT NOT NULL,
                remind_at TEXT NOT NULL,
                triggered INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def save_memory(content: str, category: str = "general") -> str:
    """Stores a note, preference, or fact into SQLite memory."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO memories (category, content, created_at) VALUES (?, ?, ?)",
            (category.strip().lower(), content.strip(), now),
        )
    return f"Saved to memory under {category}: {content}"


def recall_memories(query: str = "") -> str:
    """Searches or retrieves stored notes and memories so JARVIS can read them aloud."""
    with get_connection() as conn:
        if query.strip():
            rows = conn.execute(
                "SELECT id, category, content, created_at FROM memories "
                "WHERE content LIKE ? OR category LIKE ? ORDER BY id DESC LIMIT 15",
                (f"%{query.strip()}%", f"%{query.strip()}%"),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, category, content, created_at FROM memories ORDER BY id DESC LIMIT 15"
            ).fetchall()

    if not rows:
        return "No matching memories found in the database."
    lines = [f"[{r['category']}] {r['content']} (recorded {r['created_at']})" for r in rows]
    return "\n".join(lines)


def delete_memory(keyword: str) -> str:
    """Deletes stored memories matching a keyword."""
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM memories WHERE content LIKE ?", (f"%{keyword.strip()}%",))
        count = cur.rowcount
    return f"Deleted {count} memory entry(s) matching '{keyword}'."


def add_task(title: str, priority: str = "normal", due_at: str = "") -> str:
    """Adds a new task or to-do item to SQLite."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO tasks (title, status, priority, due_at, created_at) VALUES (?, 'pending', ?, ?, ?)",
            (title.strip(), priority.strip().lower(), due_at.strip() or None, now),
        )
    return f"Added task: {title}"


def list_tasks(status: str = "pending") -> str:
    """Lists pending or completed tasks from SQLite."""
    with get_connection() as conn:
        if status.strip().lower() == "all":
            rows = conn.execute("SELECT id, title, status, priority, due_at FROM tasks ORDER BY id DESC").fetchall()
        else:
            rows = conn.execute(
                "SELECT id, title, status, priority, due_at FROM tasks WHERE status = ? ORDER BY id ASC",
                (status.strip().lower(),),
            ).fetchall()

    if not rows:
        return f"You have no {status} tasks."
    result = []
    for r in rows:
        due = f" (due {r['due_at']})" if r["due_at"] else ""
        result.append(f"#{r['id']} [{r['priority']}] {r['title']}{due} - {r['status']}")
    return "\n".join(result)


def complete_task(task_identifier: str) -> str:
    """Marks a task as completed by task ID number or matching title text."""
    ident = str(task_identifier).strip().lstrip("#")
    with get_connection() as conn:
        if ident.isdigit():
            cur = conn.execute("UPDATE tasks SET status = 'completed' WHERE id = ?", (int(ident),))
        else:
            cur = conn.execute(
                "UPDATE tasks SET status = 'completed' WHERE title LIKE ? AND status = 'pending'",
                (f"%{ident}%",),
            )
        count = cur.rowcount
    if count:
        return f"Marked task '{task_identifier}' as completed."
    return f"Could not find a pending task matching '{task_identifier}'."


def add_reminder(message: str, remind_at: str) -> str:
    """Schedules a timed reminder (remind_at format: 'YYYY-MM-DD HH:MM')."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO reminders (message, remind_at, triggered, created_at) VALUES (?, ?, 0, ?)",
            (message.strip(), remind_at.strip(), now),
        )
    return f"Reminder scheduled for {remind_at}: {message}"


def get_due_reminders() -> list[dict]:
    """Fetches and marks due reminders as triggered for the proactive background watcher."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, message, remind_at FROM reminders WHERE triggered = 0 AND remind_at <= ?",
            (now_str,),
        ).fetchall()
        due = [dict(r) for r in rows]
        if due:
            ids = [(r["id"],) for r in due]
            conn.executemany("UPDATE reminders SET triggered = 1 WHERE id = ?", ids)
    return due


def log_chat(role: str, content: str) -> None:
    """Stores recent conversation turns in SQLite."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO chat_history (role, content, created_at) VALUES (?, ?, ?)",
            (role, content, now),
        )


def get_recent_chat(limit: int = 8) -> list[dict]:
    """Returns the last N conversation turns for multi-turn context."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT role, content FROM chat_history ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


MEMORY_TOOLS = [
    save_memory,
    recall_memories,
    delete_memory,
    add_task,
    list_tasks,
    complete_task,
    add_reminder,
]

if __name__ == "__main__":
    init_db()
    print(f"Database initialized cleanly at: {DB_PATH}")