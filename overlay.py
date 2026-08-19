"""Floating always-on-top tkinter overlay showing live trading signals."""

import queue
import threading
import tkinter as tk
from analyzer import AnalysisResult


_COLORS = {
    "BUY":    {"accent": "#00e676", "dim": "#1b5e20", "glow": "#0d2b10"},
    "SELL":   {"accent": "#ff1744", "dim": "#7f0000", "glow": "#2b0a0a"},
    "HOLD":   {"accent": "#ffd600", "dim": "#827717", "glow": "#201c00"},
    "CHAT":   {"accent": "#7c9cff", "dim": "#1a237e", "glow": "#0a0c1a"},
    "UNCLEAR":{"accent": "#5c7cfa", "dim": "#1a237e", "glow": "#0a0c1a"},
}
_DEFAULT = {"accent": "#5c7cfa", "dim": "#1a237e", "glow": "#0a0c1a"}

_BG       = "#0d0d12"
_TITLE_BG = "#13131a"
_STATUS_BG = "#0a0a10"
_INPUT_BG = "#12121c"
_MUTED    = "#3a3a4a"
_TEXT     = "#c8d0e0"


class TradingOverlay:

    def __init__(
        self,
        result_queue: queue.Queue,
        stop_event: threading.Event,
        pause_event: threading.Event,
        manual_event: threading.Event,
        prompt_queue: queue.Queue,
        interval: int,
    ) -> None:
        self._q       = result_queue
        self._stop    = stop_event
        self._pause   = pause_event
        self._manual  = manual_event
        self._prompt_q = prompt_queue
        self._interval = interval
        self._analyzing = False

        self._build_window()
        self._build_widgets()

    # ------------------------------------------------------------------ #
    # Window construction
    # ------------------------------------------------------------------ #

    def _build_window(self) -> None:
        self.root = tk.Tk()
        self.root.title("Trading Assistant")
        self.root.configure(bg=_BG)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.93)

        # overrideredirect blocks keyboard input on XWayland; splash type
        # gives the same borderless look while keeping WM focus management.
        try:
            self.root.wm_attributes("-type", "splash")
        except tk.TclError:
            try:
                self.root.overrideredirect(True)
            except Exception:
                pass

        sw = self.root.winfo_screenwidth()
        self.root.geometry(f"360x340+{sw - 378}+18")

        self._dx = self._dy = 0

    def _build_widgets(self) -> None:
        root = self.root

        # ── Title bar ────────────────────────────────────────────────── #
        title_bar = tk.Frame(root, bg=_TITLE_BG, height=26)
        title_bar.pack(fill=tk.X)
        title_bar.pack_propagate(False)

        title_lbl = tk.Label(
            title_bar, text="  ⚡ Trading Assistant",
            bg=_TITLE_BG, fg="#556688",
            font=("Helvetica", 8, "bold"), anchor="w",
        )
        title_lbl.pack(side=tk.LEFT, fill=tk.Y)
        title_lbl.bind("<ButtonPress-1>", self._drag_start)
        title_lbl.bind("<B1-Motion>", self._drag_move)
        title_bar.bind("<ButtonPress-1>", self._drag_start)
        title_bar.bind("<B1-Motion>", self._drag_move)

        close = tk.Label(
            title_bar, text=" ✕ ", bg=_TITLE_BG, fg="#553333",
            font=("Helvetica", 10, "bold"), cursor="hand2",
        )
        close.pack(side=tk.RIGHT, fill=tk.Y)
        close.bind("<Button-1>", lambda _: self._on_close())
        close.bind("<Enter>", lambda _: close.configure(fg="#ff4444"))
        close.bind("<Leave>", lambda _: close.configure(fg="#553333"))

        # ── Signal row ───────────────────────────────────────────────── #
        sig_row = tk.Frame(root, bg=_BG)
        sig_row.pack(fill=tk.X, padx=12, pady=(10, 2))
        sig_row.bind("<ButtonPress-1>", self._drag_start)
        sig_row.bind("<B1-Motion>", self._drag_move)

        self._signal_lbl = tk.Label(
            sig_row, text="—", bg=_BG, fg=_MUTED,
            font=("Helvetica", 38, "bold"), anchor="w",
        )
        self._signal_lbl.pack(side=tk.LEFT)

        meta = tk.Frame(sig_row, bg=_BG)
        meta.pack(side=tk.LEFT, padx=10)

        self._conf_lbl = tk.Label(
            meta, text="Waiting for first scan…", bg=_BG, fg=_MUTED,
            font=("Helvetica", 10), anchor="w",
        )
        self._conf_lbl.pack(anchor="w")

        self._time_lbl = tk.Label(
            meta, text="", bg=_BG, fg="#282838",
            font=("Helvetica", 8), anchor="w",
        )
        self._time_lbl.pack(anchor="w")

        # ── Divider ──────────────────────────────────────────────────── #
        tk.Frame(root, bg="#1e1e2e", height=1).pack(fill=tk.X, padx=8)

        # ── Reasoning / response area ─────────────────────────────────── #
        reason_frame = tk.Frame(root, bg=_BG)
        reason_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=6)

        self._reason_lbl = tk.Label(
            reason_frame, text="Starting up…", bg=_BG, fg="#505060",
            font=("Helvetica", 9), wraplength=330,
            justify=tk.LEFT, anchor="nw",
        )
        self._reason_lbl.pack(fill=tk.BOTH, expand=True)

        # ── Divider ──────────────────────────────────────────────────── #
        tk.Frame(root, bg="#1e1e2e", height=1).pack(fill=tk.X, padx=8)

        # ── Chat input ───────────────────────────────────────────────── #
        input_frame = tk.Frame(root, bg=_INPUT_BG, pady=6)
        input_frame.pack(fill=tk.X, padx=0)

        self._entry = tk.Entry(
            input_frame,
            bg="#1a1a28", fg=_TEXT, insertbackground=_TEXT,
            relief=tk.FLAT, font=("Helvetica", 9),
            highlightthickness=1, highlightcolor="#2a3a5a",
            highlightbackground="#1e1e30",
        )
        self._entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 4))
        self._entry.insert(0, "შეკითხვა…")
        self._entry.configure(fg="#3a3a5a")
        self._entry.bind("<FocusIn>",    self._entry_focus_in)
        self._entry.bind("<FocusOut>",   self._entry_focus_out)
        self._entry.bind("<Return>",     lambda _: self._send_prompt())
        self._entry.bind("<Button-1>",   lambda _: self._focus_entry())

        send_btn = tk.Label(
            input_frame, text="გაგზავნა", bg="#1e3a5a", fg="#6699cc",
            font=("Helvetica", 8, "bold"), cursor="hand2", padx=8, pady=4,
        )
        send_btn.pack(side=tk.RIGHT, padx=(0, 8))
        send_btn.bind("<Button-1>", lambda _: self._send_prompt())
        send_btn.bind("<Enter>",    lambda _: send_btn.configure(fg="#aaccff"))
        send_btn.bind("<Leave>",    lambda _: send_btn.configure(fg="#6699cc"))

        # ── Status bar ───────────────────────────────────────────────── #
        status_bar = tk.Frame(root, bg=_STATUS_BG, height=24)
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)
        status_bar.pack_propagate(False)

        self._status_lbl = tk.Label(
            status_bar, text=f"⟳ every {self._interval}s",
            bg=_STATUS_BG, fg="#2a3545",
            font=("Helvetica", 7), anchor="w", padx=6,
        )
        self._status_lbl.pack(side=tk.LEFT, fill=tk.Y)

        self._now_btn = self._make_btn(status_bar, "▶ Analyze Now", self._trigger_now)
        self._now_btn.pack(side=tk.RIGHT, fill=tk.Y)

        self._pause_btn = self._make_btn(status_bar, "⏸ Pause", self._toggle_pause)
        self._pause_btn.pack(side=tk.RIGHT, fill=tk.Y)

    def _make_btn(self, parent: tk.Frame, text: str, cmd) -> tk.Label:
        btn = tk.Label(
            parent, text=text, bg=_STATUS_BG, fg="#2a4060",
            font=("Helvetica", 7), cursor="hand2", padx=6,
        )
        btn.bind("<Button-1>", lambda _: cmd())
        btn.bind("<Enter>", lambda _: btn.configure(fg="#6699cc"))
        btn.bind("<Leave>", lambda _: btn.configure(fg="#2a4060"))
        return btn

    # ------------------------------------------------------------------ #
    # Input field helpers
    # ------------------------------------------------------------------ #

    def _focus_entry(self) -> None:
        self.root.focus_force()
        self._entry.focus_set()

    def _entry_focus_in(self, _) -> None:
        if self._entry.get() == "შეკითხვა…":
            self._entry.delete(0, tk.END)
            self._entry.configure(fg=_TEXT)

    def _entry_focus_out(self, _) -> None:
        if not self._entry.get().strip():
            self._entry.insert(0, "შეკითხვა…")
            self._entry.configure(fg="#3a3a5a")

    def _send_prompt(self) -> None:
        text = self._entry.get().strip()
        if not text or text == "შეკითხვა…":
            return
        self._entry.delete(0, tk.END)
        self._entry.insert(0, "შეკითხვა…")
        self._entry.configure(fg="#3a3a5a")
        self._prompt_q.put(text)
        self._status_lbl.configure(text="⟳ Analyzing…")
        self._analyzing = True

    # ------------------------------------------------------------------ #
    # Drag support
    # ------------------------------------------------------------------ #

    def _drag_start(self, e: tk.Event) -> None:
        self._dx, self._dy = e.x, e.y

    def _drag_move(self, e: tk.Event) -> None:
        x = self.root.winfo_x() + e.x - self._dx
        y = self.root.winfo_y() + e.y - self._dy
        self.root.geometry(f"+{x}+{y}")

    # ------------------------------------------------------------------ #
    # Button actions
    # ------------------------------------------------------------------ #

    def _toggle_pause(self) -> None:
        if self._pause.is_set():
            self._pause.clear()
            self._pause_btn.configure(text="⏸ Pause")
            self._status_lbl.configure(text=f"⟳ every {self._interval}s")
        else:
            self._pause.set()
            self._pause_btn.configure(text="▶ Resume")
            self._status_lbl.configure(text="⏸ Paused")

    def _trigger_now(self) -> None:
        if not self._analyzing:
            self._manual.set()
            self._status_lbl.configure(text="⟳ Analyzing…")

    def _on_close(self) -> None:
        self._stop.set()
        self.root.destroy()

    # ------------------------------------------------------------------ #
    # Display update
    # ------------------------------------------------------------------ #

    def _show_result(self, result: AnalysisResult) -> None:
        c = _COLORS.get(result.signal, _DEFAULT)

        if result.is_chat:
            self._signal_lbl.configure(text="💬", fg=c["accent"])
            self._conf_lbl.configure(text="Chat", fg=c["accent"])
            self._time_lbl.configure(text=f"Updated {result.timestamp}", fg=_MUTED)
            self._reason_lbl.configure(text=result.reasoning, fg=_TEXT)
        else:
            self._signal_lbl.configure(text=result.signal, fg=c["accent"])
            self._conf_lbl.configure(text=f"Confidence: {result.confidence}", fg=c["accent"])
            self._time_lbl.configure(text=f"Updated {result.timestamp}", fg=_MUTED)

            body = result.reasoning
            if result.exit_condition and result.exit_condition not in ("", "UNKNOWN"):
                body = f"{result.reasoning}\n\n🚪 {result.exit_condition}"
            self._reason_lbl.configure(text=body, fg=_TEXT)

        self._status_lbl.configure(
            text=f"⟳ every {self._interval}s"
            if not self._pause.is_set()
            else "⏸ Paused"
        )
        self._analyzing = False

    def _show_error(self, msg: str) -> None:
        self._status_lbl.configure(text=f"⚠ {msg[:40]}", fg="#aa3333")
        self._analyzing = False

    # ------------------------------------------------------------------ #
    # Queue poll
    # ------------------------------------------------------------------ #

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self._q.get_nowait()
                if kind == "result":
                    self._show_result(payload)
                elif kind == "analyzing":
                    self._analyzing = True
                    self._status_lbl.configure(text="⟳ Analyzing…")
                else:
                    self._show_error(str(payload))
        except queue.Empty:
            pass

        if not self._stop.is_set():
            self.root.after(400, self._poll)

    # ------------------------------------------------------------------ #
    # Entry point
    # ------------------------------------------------------------------ #

    def run(self) -> None:
        self.root.after(400, self._poll)
        self.root.mainloop()
