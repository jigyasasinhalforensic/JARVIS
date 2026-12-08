import os
import subprocess
import threading
from typing import Callable

import requests
from flask import Flask, jsonify, request

BRIDGE_PORT = int(os.getenv("BRIDGE_PORT", "5050"))
BRIDGE_TOKEN = os.getenv("BRIDGE_TOKEN", "jarvis_secure_bridge_2026")
PHONE_WEBHOOK_URL = os.getenv("PHONE_WEBHOOK_URL", "").strip()

app = Flask(__name__)
_command_handler: Callable[[str], str] | None = None


def show_desktop_toast(title: str, message: str) -> str:
    """Displays a silent Windows balloon/toast notification for background updates."""
    safe_title = title.replace('"', "'")[:60]
    safe_msg = message.replace('"', "'")[:200]
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Information; "
        "$n.Visible = $true; "
        f'$n.ShowBalloonTip(4000, "{safe_title}", "{safe_msg}", [System.Windows.Forms.ToolTipIcon]::Info);'
    )
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return "Desktop notification displayed."
    except Exception as exc:
        return f"Desktop toast failed: {exc}"


def send_to_phone(message: str, title: str = "J.A.R.V.I.S.") -> str:
    """Sends a message or alert from the laptop to the Android phone via Tailscale MacroDroid webhook."""
    if not PHONE_WEBHOOK_URL or "100.x.x.x" in PHONE_WEBHOOK_URL:
        show_desktop_toast(title, message)
        return "Phone webhook URL is not configured yet; displayed desktop notification instead."
    try:
        resp = requests.post(
            PHONE_WEBHOOK_URL,
            json={"title": title, "message": message},
            headers={"X-Jarvis-Token": BRIDGE_TOKEN},
            timeout=6,
        )
        if resp.ok:
            return f"Sent alert to phone: {message}"
        return f"Phone bridge returned HTTP {resp.status_code}."
    except Exception as exc:
        return f"Could not reach phone over Tailscale: {exc}"


@app.route("/health", methods=["GET"])
def health() -> tuple:
    return jsonify({"status": "online", "assistant": "JARVIS"}), 200


@app.route("/cmd", methods=["POST"])
def receive_phone_command() -> tuple:
    token = request.headers.get("X-Jarvis-Token", "")
    if BRIDGE_TOKEN and token and token != BRIDGE_TOKEN:
        return jsonify({"error": "Unauthorized token"}), 401

    payload = request.get_json(silent=True) or {}
    cmd = str(payload.get("cmd", "")).strip()
    if not cmd:
        return jsonify({"error": "Missing 'cmd' field"}), 400

    if _command_handler is None:
        return jsonify({"error": "Brain handler not initialized"}), 503

    def _run_async() -> None:
        reply = _command_handler(cmd)
        send_to_phone(reply, title="J.A.R.V.I.S. Response")

    threading.Thread(target=_run_async, daemon=True).start()
    return jsonify({"status": "accepted", "command": cmd}), 202


def start_phone_bridge(command_handler: Callable[[str], str]) -> None:
    """Starts the Flask bridge server in a background daemon thread."""
    global _command_handler
    _command_handler = command_handler

    def _serve() -> None:
        app.run(host="0.0.0.0", port=BRIDGE_PORT, debug=False, use_reloader=False)

    threading.Thread(target=_serve, daemon=True).start()
    print(f"[Phone Bridge listening on port {BRIDGE_PORT}]")


BRIDGE_TOOLS = [
    send_to_phone,
    show_desktop_toast,
]