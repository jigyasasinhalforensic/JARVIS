import ctypes
from ctypes import wintypes
import math
import os
import queue
import threading
import time
import traceback
import tkinter as tk
from PIL import Image, ImageDraw, ImageTk

# --- Windows Native Per-Pixel Alpha Constants ---
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_byte),
        ("BlendFlags", ctypes.c_byte),
        ("SourceConstantAlpha", ctypes.c_byte),
        ("AlphaFormat", ctypes.c_byte),
    ]


user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

# --- Palette: Royal Burgundy & Metallic Gold ---
BURGUNDY_DEEP = "#180207"
BURGUNDY_DARK = "#2B050E"
BURGUNDY_MID = "#580C1F"
BURGUNDY_BRIGHT = "#8A0E2B"
GOLD_PRIMARY = "#D4AF37"
GOLD_BRIGHT = "#F7D36F"
GOLD_SOFT = "#E6C775"
TEXT_LIGHT = "#FDF6E7"

# --- Thread-Safe Shared State ---
_hud_state = "boot"
_silent_mode = False
_mic_wake_requested = False
_text_command_queue: queue.Queue[str] = queue.Queue()
_ui_event_queue: queue.Queue[tuple[str, str]] = queue.Queue()


def set_hud_state(state: str) -> None:
    global _hud_state
    _hud_state = state


def is_silent_mode() -> bool:
    return _silent_mode


def set_silent_mode(enabled: bool) -> None:
    global _silent_mode
    _silent_mode = bool(enabled)


def request_mic_wake() -> None:
    global _mic_wake_requested
    _mic_wake_requested = True


def consume_mic_wake() -> bool:
    global _mic_wake_requested
    if _mic_wake_requested:
        _mic_wake_requested = False
        return True
    return False


def submit_text_command(cmd: str) -> None:
    clean = (cmd or "").strip()
    if clean:
        _text_command_queue.put(clean)


def poll_text_command() -> str:
    try:
        return _text_command_queue.get_nowait()
    except queue.Empty:
        return ""


def show_hud_reply(text: str) -> None:
    clean = (text or "").strip()
    if clean:
        _ui_event_queue.put(("reply", clean))


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _apply_per_pixel_alpha(hwnd: int, pil_rgba: Image.Image, x: int, y: int) -> None:
    """Blits a 32-bit RGBA Pillow image directly to a Windows layered window with smooth per-pixel alpha."""
    w, h = pil_rgba.size
    try:
        import numpy as np
        arr = np.array(pil_rgba, dtype=np.float32)
        alpha_f = arr[:, :, 3:4] / 255.0
        bgra = np.zeros_like(arr, dtype=np.uint8)
        bgra[:, :, 0] = np.clip(arr[:, :, 2] * alpha_f[:, :, 0], 0, 255).astype(np.uint8)
        bgra[:, :, 1] = np.clip(arr[:, :, 1] * alpha_f[:, :, 0], 0, 255).astype(np.uint8)
        bgra[:, :, 2] = np.clip(arr[:, :, 0] * alpha_f[:, :, 0], 0, 255).astype(np.uint8)
        bgra[:, :, 3] = arr[:, :, 3].astype(np.uint8)
        raw_bytes = bgra.tobytes()
    except Exception:
        r, g, b, a = pil_rgba.split()
        raw_bytes = Image.merge("RGBA", (b, g, r, a)).tobytes()

    hdc_screen = user32.GetDC(0)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0

    bits = ctypes.c_void_p()
    hbitmap = gdi32.CreateDIBSection(
        hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0
    )
    ctypes.memmove(bits, raw_bytes, len(raw_bytes))
    old_bitmap = gdi32.SelectObject(hdc_mem, hbitmap)

    pt_dst = wintypes.POINT(int(x), int(y))
    sz = wintypes.SIZE(w, h)
    pt_src = wintypes.POINT(0, 0)
    blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)

    user32.UpdateLayeredWindow(
        hwnd,
        hdc_screen,
        ctypes.byref(pt_dst),
        ctypes.byref(sz),
        hdc_mem,
        ctypes.byref(pt_src),
        0,
        ctypes.byref(blend),
        ULW_ALPHA,
    )

    gdi32.SelectObject(hdc_mem, old_bitmap)
    gdi32.DeleteObject(hbitmap)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(0, hdc_screen)


def _render_hd_ring_layer(size: int, radii_specs: list[dict], ss: int = 4) -> Image.Image:
    hi = size * ss
    cx = hi / 2.0
    cy = hi / 2.0
    canvas = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    for spec in radii_specs:
        r = (size * spec["r_ratio"]) * ss
        width = max(2, int(spec.get("width", 2) * ss))
        color = _hex_to_rgba(spec["color"], spec.get("alpha", 255))
        bbox = [cx - r, cy - r, cx + r, cy + r]

        kind = spec.get("kind", "arcs")
        if kind == "circle":
            draw.ellipse(bbox, outline=color, width=width)
        elif kind == "arcs":
            for start_deg, span_deg in spec["segments"]:
                draw.arc(bbox, start=start_deg, end=start_deg + span_deg, fill=color, width=width)
        elif kind == "ticks":
            count = spec.get("count", 48)
            tick_len = spec.get("tick_len", 5) * ss
            for i in range(count):
                ang = math.radians((360.0 / count) * i)
                r_in = r - tick_len
                x1 = cx + math.cos(ang) * r_in
                y1 = cy + math.sin(ang) * r_in
                x2 = cx + math.cos(ang) * r
                y2 = cy + math.sin(ang) * r
                draw.line([(x1, y1), (x2, y2)], fill=color, width=max(1, width // 2))

    return canvas.resize((size, size), Image.Resampling.LANCZOS)


class JarvisHUD:
    def __init__(self) -> None:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)

        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()

        self.box_size = 180
        self.corner_x = self.screen_w - self.box_size - 20
        self.corner_y = 20
        self.root.geometry(f"{self.box_size}x{self.box_size}+{self.corner_x}+{self.corner_y}")
        self.root.update_idletasks()

        self.hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        ex_style = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex_style | WS_EX_LAYERED | WS_EX_TOPMOST)

        self.root.bind("<Button-1>", self._toggle_control_panel)

        self.current_scale = 0.56
        self.angle = 0.0
        self.boot_started = time.time()
        self.boot_duration = 4.5

        self.logo_raw = self._load_circular_logo()
        self._build_hd_ring_caches()

        self.panel_win: tk.Toplevel | None = None
        self.reply_win: tk.Toplevel | None = None
        self.silent_btn: tk.Button | None = None

        print("[HUD] Native 32-bit Per-Pixel Alpha Burgundy & Gold HUD initialized.")
        self._launch_fullscreen_boot()

    def _load_circular_logo(self) -> Image.Image | None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        for rel in ("logo.png", os.path.join("assets", "logo.png")):
            candidate = os.path.join(base_dir, rel)
            if os.path.exists(candidate):
                try:
                    img = Image.open(candidate).convert("RGBA")
                    w, h = img.size
                    side = min(w, h)
                    left = (w - side) // 2
                    top = (h - side) // 2
                    img = img.crop((left, top, left + side, top + side))

                    mask_hi = Image.new("L", (side * 4, side * 4), 0)
                    draw = ImageDraw.Draw(mask_hi)
                    draw.ellipse((4, 4, side * 4 - 4, side * 4 - 4), fill=255)
                    mask = mask_hi.resize((side, side), Image.Resampling.LANCZOS)
                    img.putalpha(mask)
                    return img
                except Exception as exc:
                    print(f"[HUD logo load warning]: {exc}")
        return None

    def _build_hd_ring_caches(self) -> None:
        outer_specs = [
            {"kind": "arcs", "r_ratio": 0.47, "width": 2.8, "color": GOLD_BRIGHT, "alpha": 250,
             "segments": [(0, 68), (90, 68), (180, 68), (270, 68)]},
            {"kind": "ticks", "r_ratio": 0.44, "width": 1.4, "color": GOLD_PRIMARY, "alpha": 200,
             "count": 60, "tick_len": 4.5},
        ]
        mid_specs = [
            {"kind": "arcs", "r_ratio": 0.39, "width": 2.6, "color": BURGUNDY_BRIGHT, "alpha": 245,
             "segments": [(20, 95), (140, 95), (260, 95)]},
            {"kind": "arcs", "r_ratio": 0.355, "width": 1.8, "color": GOLD_SOFT, "alpha": 225,
             "segments": [(0, 140), (180, 140)]},
        ]
        inner_specs = [
            {"kind": "arcs", "r_ratio": 0.30, "width": 2.2, "color": GOLD_BRIGHT, "alpha": 240,
             "segments": [(15, 55), (105, 55), (195, 55), (285, 55)]},
            {"kind": "circle", "r_ratio": 0.265, "width": 1.3, "color": GOLD_PRIMARY, "alpha": 180},
        ]

        self.corner_outer_base = _render_hd_ring_layer(180, outer_specs, ss=4)
        self.corner_mid_base = _render_hd_ring_layer(180, mid_specs, ss=4)
        self.corner_inner_base = _render_hd_ring_layer(180, inner_specs, ss=4)

        disc_hi = 180 * 4
        disc_img = Image.new("RGBA", (disc_hi, disc_hi), (0, 0, 0, 0))
        d = ImageDraw.Draw(disc_img)
        pad = 24 * 4
        d.ellipse(
            [pad, pad, disc_hi - pad, disc_hi - pad],
            fill=_hex_to_rgba(BURGUNDY_DARK, 238),
            outline=_hex_to_rgba(GOLD_PRIMARY, 220),
            width=8,
        )
        self.corner_disc_base = disc_img.resize((180, 180), Image.Resampling.LANCZOS)

        self.boot_outer_base = _render_hd_ring_layer(520, outer_specs, ss=3)
        self.boot_mid_base = _render_hd_ring_layer(520, mid_specs, ss=3)
        self.boot_inner_base = _render_hd_ring_layer(520, inner_specs, ss=3)

    def _launch_fullscreen_boot(self) -> None:
        """Full-screen Avengers-style initialization overlay forced on top of all windows."""
        boot_win = tk.Toplevel(self.root)
        boot_win.overrideredirect(True)
        boot_win.attributes("-topmost", True)
        boot_win.geometry(f"{self.screen_w}x{self.screen_h}+0+0")
        boot_win.configure(bg=BURGUNDY_DEEP)
        boot_win.update_idletasks()
        boot_win.deiconify()
        boot_win.lift()
        boot_win.focus_force()

        try:
            b_hwnd = user32.GetParent(boot_win.winfo_id()) or boot_win.winfo_id()
            user32.SetWindowPos(b_hwnd, -1, 0, 0, self.screen_w, self.screen_h, 0x0040)
        except Exception:
            pass

        # Reset timer NOW so the full 4.5s animation plays after image caching finishes
        self.boot_started = time.time()
        self.boot_duration = 4.5

        b_canvas = tk.Canvas(
            boot_win,
            width=self.screen_w,
            height=self.screen_h,
            bg=BURGUNDY_DEEP,
            highlightthickness=0,
        )
        b_canvas.pack(fill="both", expand=True)

        cx = self.screen_w / 2.0
        cy = self.screen_h / 2.0

        for gx in range(0, self.screen_w, 72):
            b_canvas.create_line(gx, 0, gx, self.screen_h, fill="#24040C", width=1)
        for gy in range(0, self.screen_h, 72):
            b_canvas.create_line(0, gy, self.screen_w, gy, fill="#24040C", width=1)

        b_canvas.create_line(0, cy, self.screen_w, cy, fill="#3D0916", width=1)
        b_canvas.create_line(cx, 0, cx, self.screen_h, fill="#3D0916", width=1)

        m = 40
        bl = 56
        for (bx, by, dx, dy) in [
            (m, m, 1, 1),
            (self.screen_w - m, m, -1, 1),
            (m, self.screen_h - m, 1, -1),
            (self.screen_w - m, self.screen_h - m, -1, -1),
        ]:
            b_canvas.create_line(bx, by, bx + dx * bl, by, fill=GOLD_PRIMARY, width=2)
            b_canvas.create_line(bx, by, bx, by + dy * bl, fill=GOLD_PRIMARY, width=2)

        b_canvas.create_text(
            m + 16, m + 20, anchor="nw",
            text="J.A.R.V.I.S. // NEURAL CORE v4.0\nSTATUS: INITIALIZING SUBSYSTEMS",
            fill=GOLD_SOFT, font=("Consolas", 11, "bold")
        )
        b_canvas.create_text(
            self.screen_w - m - 16, m + 20, anchor="ne",
            text="BRIDGE: 100.81.85.100:5051\nVOICE ENGINE: SOUNDDEVICE HD",
            fill=GOLD_SOFT, font=("Consolas", 11, "bold")
        )
        b_canvas.create_text(
            m + 16, self.screen_h - m - 20, anchor="sw",
            text="PROTOCOL: BURGUNDY-GOLD ROYAL HUD\nHOTKEY: ALT+J  |  WAKE: HEY JARVIS",
            fill=GOLD_PRIMARY, font=("Consolas", 10)
        )

        boot_logo_tk = None
        if self.logo_raw is not None:
            resized_logo = self.logo_raw.resize((240, 240), Image.Resampling.LANCZOS)
            boot_logo_tk = ImageTk.PhotoImage(resized_logo)

        refs: dict[str, ImageTk.PhotoImage] = {}

        def _animate_boot() -> None:
            global _hud_state
            elapsed = time.time() - self.boot_started
            progress = min(1.0, elapsed / self.boot_duration)

            if progress >= 1.0:
                _hud_state = "idle"
                try:
                    boot_win.destroy()
                except Exception:
                    pass
                return

            b_canvas.delete("dynamic")
            ang = elapsed * 120.0

            r_out = self.boot_outer_base.rotate(-ang, resample=Image.Resampling.BICUBIC)
            r_mid = self.boot_mid_base.rotate(ang * 1.45, resample=Image.Resampling.BICUBIC)
            r_in = self.boot_inner_base.rotate(-ang * 2.1, resample=Image.Resampling.BICUBIC)

            composed = Image.alpha_composite(r_out, r_mid)
            composed = Image.alpha_composite(composed, r_in)
            refs["rings"] = ImageTk.PhotoImage(composed)

            b_canvas.create_image(cx, cy, image=refs["rings"], tags="dynamic")
            if boot_logo_tk is not None:
                b_canvas.create_image(cx, cy, image=boot_logo_tk, tags="dynamic")

            pct = int(progress * 100)
            bar_w = 340
            bx0 = cx - bar_w / 2
            by0 = cy + 280
            b_canvas.create_rectangle(
                bx0, by0, bx0 + bar_w, by0 + 6,
                outline=GOLD_PRIMARY, fill=BURGUNDY_DARK, width=1, tags="dynamic"
            )
            b_canvas.create_rectangle(
                bx0 + 1, by0 + 1, bx0 + 1 + (bar_w - 2) * progress, by0 + 5,
                outline="", fill=GOLD_BRIGHT, tags="dynamic"
            )
            b_canvas.create_text(
                cx, by0 + 24,
                text=f"J.A.R.V.I.S. SYSTEM CALIBRATION  [{pct}%]",
                fill=GOLD_BRIGHT,
                font=("Consolas", 11, "bold"),
                tags="dynamic",
            )

            boot_win.after(16, _animate_boot)

        _animate_boot()

    def _toggle_control_panel(self, _event=None) -> None:
        if self.panel_win is not None and self.panel_win.winfo_exists():
            self.panel_win.destroy()
            self.panel_win = None
            return

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=GOLD_PRIMARY, padx=2, pady=2)
        self.panel_win = win

        panel_w = 300
        panel_h = 212
        px = self.screen_w - panel_w - 24
        py = 196
        win.geometry(f"{panel_w}x{panel_h}+{px}+{py}")

        frame = tk.Frame(win, bg=BURGUNDY_DARK, padx=12, pady=10)
        frame.pack(fill="both", expand=True)

        header = tk.Frame(frame, bg=BURGUNDY_DARK)
        header.pack(fill="x", pady=(0, 8))
        tk.Label(
            header,
            text="J.A.R.V.I.S. COMMAND",
            fg=GOLD_BRIGHT,
            bg=BURGUNDY_DARK,
            font=("Consolas", 10, "bold"),
        ).pack(side="left")
        tk.Button(
            header,
            text="✕",
            command=win.destroy,
            fg=GOLD_SOFT,
            bg=BURGUNDY_DARK,
            activebackground=BURGUNDY_MID,
            activeforeground=GOLD_BRIGHT,
            bd=0,
            font=("Consolas", 10, "bold"),
            cursor="hand2",
        ).pack(side="right")

        tk.Button(
            frame,
            text="🎙  Listen Now (Voice)",
            command=self._on_talk_now,
            fg=TEXT_LIGHT,
            bg=BURGUNDY_MID,
            activebackground=BURGUNDY_BRIGHT,
            activeforeground=GOLD_BRIGHT,
            bd=1,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            pady=5,
            cursor="hand2",
        ).pack(fill="x", pady=(0, 6))

        self.silent_btn = tk.Button(
            frame,
            text=self._silent_btn_label(),
            command=self._on_toggle_silent,
            fg=GOLD_BRIGHT if _silent_mode else TEXT_LIGHT,
            bg=BURGUNDY_BRIGHT if _silent_mode else BURGUNDY_MID,
            activebackground=BURGUNDY_BRIGHT,
            activeforeground=GOLD_BRIGHT,
            bd=1,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            pady=5,
            cursor="hand2",
        )
        self.silent_btn.pack(fill="x", pady=(0, 8))

        tk.Label(
            frame,
            text="Send Text Command:",
            fg=GOLD_SOFT,
            bg=BURGUNDY_DARK,
            font=("Segoe UI", 8),
        ).pack(anchor="w")

        input_row = tk.Frame(frame, bg=BURGUNDY_DARK)
        input_row.pack(fill="x", pady=(3, 0))

        entry = tk.Entry(
            input_row,
            bg="#1A0308",
            fg=TEXT_LIGHT,
            insertbackground=GOLD_BRIGHT,
            relief="flat",
            font=("Segoe UI", 9),
        )
        entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 6))
        entry.focus_set()

        def _send(_evt=None) -> None:
            txt = entry.get().strip()
            if txt:
                submit_text_command(txt)
                win.destroy()

        entry.bind("<Return>", _send)

        tk.Button(
            input_row,
            text="Send",
            command=_send,
            fg=BURGUNDY_DARK,
            bg=GOLD_PRIMARY,
            activebackground=GOLD_BRIGHT,
            activeforeground=BURGUNDY_DARK,
            bd=0,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

    def _silent_btn_label(self) -> str:
        return "🔇  Silent Mode: ON (Text Only)" if _silent_mode else "🔊  Silent Mode: OFF (Voice + Text)"

    def _on_talk_now(self) -> None:
        request_mic_wake()
        if self.panel_win is not None and self.panel_win.winfo_exists():
            self.panel_win.destroy()

    def _on_toggle_silent(self) -> None:
        set_silent_mode(not _silent_mode)
        if self.silent_btn is not None and self.silent_btn.winfo_exists():
            self.silent_btn.config(
                text=self._silent_btn_label(),
                fg=GOLD_BRIGHT if _silent_mode else TEXT_LIGHT,
                bg=BURGUNDY_BRIGHT if _silent_mode else BURGUNDY_MID,
            )

    def _display_reply_card(self, message: str) -> None:
        if self.reply_win is not None and self.reply_win.winfo_exists():
            self.reply_win.destroy()

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=GOLD_PRIMARY, padx=2, pady=2)
        self.reply_win = win

        card_w = 340
        px = self.screen_w - card_w - 24
        py = 196
        win.geometry(f"{card_w}x185+{px}+{py}")

        frame = tk.Frame(win, bg=BURGUNDY_DARK, padx=12, pady=10)
        frame.pack(fill="both", expand=True)

        top = tk.Frame(frame, bg=BURGUNDY_DARK)
        top.pack(fill="x", pady=(0, 6))
        tk.Label(
            top,
            text="J.A.R.V.I.S.  •  TEXT RESPONSE",
            fg=GOLD_BRIGHT,
            bg=BURGUNDY_DARK,
            font=("Consolas", 9, "bold"),
        ).pack(side="left")

        def _copy() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(message)

        tk.Button(
            top,
            text="Copy",
            command=_copy,
            fg=GOLD_SOFT,
            bg=BURGUNDY_MID,
            bd=0,
            font=("Segoe UI", 8, "bold"),
            padx=6,
            cursor="hand2",
        ).pack(side="right", padx=(4, 0))

        tk.Button(
            top,
            text="✕",
            command=win.destroy,
            fg=GOLD_SOFT,
            bg=BURGUNDY_DARK,
            bd=0,
            font=("Consolas", 9, "bold"),
            cursor="hand2",
        ).pack(side="right")

        text_box = tk.Text(
            frame,
            wrap="word",
            bg="#1A0308",
            fg=TEXT_LIGHT,
            bd=0,
            padx=8,
            pady=6,
            font=("Segoe UI", 9),
            height=6,
        )
        text_box.insert("1.0", message)
        text_box.config(state="disabled")
        text_box.pack(fill="both", expand=True)

    def _process_ui_events(self) -> None:
        while True:
            try:
                kind, payload = _ui_event_queue.get_nowait()
                if kind == "reply":
                    self._display_reply_card(payload)
            except queue.Empty:
                break

    def _draw_frame(self) -> None:
        self._process_ui_events()

        if _hud_state in ("listening", "speaking"):
            target_scale = 0.96
            speed = 4.2
        elif _hud_state == "thinking":
            target_scale = 0.80
            speed = 7.0
        else:
            target_scale = 0.56
            speed = 1.4

        self.current_scale += (target_scale - self.current_scale) * 0.16
        self.angle = (self.angle + speed) % 360

        r_out = self.corner_outer_base.rotate(-self.angle, resample=Image.Resampling.BICUBIC)
        r_mid = self.corner_mid_base.rotate(self.angle * 1.5, resample=Image.Resampling.BICUBIC)
        r_in = self.corner_inner_base.rotate(-self.angle * 2.1, resample=Image.Resampling.BICUBIC)

        composed = Image.alpha_composite(self.corner_disc_base, r_out)
        composed = Image.alpha_composite(composed, r_mid)
        composed = Image.alpha_composite(composed, r_in)

        if self.logo_raw is not None:
            logo_dim = 90
            logo_resized = self.logo_raw.resize((logo_dim, logo_dim), Image.Resampling.LANCZOS)
            offset = (180 - logo_dim) // 2
            composed.alpha_composite(logo_resized, (offset, offset))

        scaled_dim = max(84, int(round(180 * self.current_scale)))
        scaled = composed.resize((scaled_dim, scaled_dim), Image.Resampling.LANCZOS)
        frame_rgba = Image.new("RGBA", (self.box_size, self.box_size), (0, 0, 0, 0))
        pad = (self.box_size - scaled_dim) // 2
        frame_rgba.alpha_composite(scaled, (pad, pad))

        if _silent_mode and _hud_state != "boot":
            d = ImageDraw.Draw(frame_rgba)
            bx = int(self.box_size / 2 - scaled_dim * 0.34)
            by = int(self.box_size / 2 + scaled_dim * 0.34)
            d.ellipse([bx - 8, by - 8, bx + 8, by + 8], fill=_hex_to_rgba(BURGUNDY_DARK, 250),
                      outline=_hex_to_rgba(GOLD_BRIGHT, 255), width=2)
            d.line([(bx - 3, by - 3), (bx + 3, by + 3)], fill=_hex_to_rgba(GOLD_BRIGHT, 255), width=2)

        _apply_per_pixel_alpha(self.hwnd, frame_rgba, self.corner_x, self.corner_y)

        self.root.after(16, self._draw_frame)

    def run(self) -> None:
        self._draw_frame()
        self.root.mainloop()


def start_hud_thread() -> None:
    """Starts the 32-bit per-pixel alpha HD burgundy & gold HUD in a background UI thread."""
    def _launch() -> None:
        try:
            hud = JarvisHUD()
            hud.run()
        except Exception as exc:
            print(f"[HUD Fatal Error]: {exc}")
            traceback.print_exc()

    t = threading.Thread(target=_launch, daemon=True)
    t.start()