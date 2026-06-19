"""Screen capture utilities — cross-platform (macOS + Linux/X11)."""

import mss
from PIL import Image
from typing import Optional, Tuple
import tkinter as tk


def capture_screen(region: Optional[Tuple[int, int, int, int]] = None) -> Image.Image:
    """
    Capture the primary monitor or a sub-region.

    Args:
        region: (left, top, right, bottom) in screen pixels, or None for full primary monitor.

    Returns:
        RGB PIL Image.
    """
    with mss.mss() as sct:
        if region:
            left, top, right, bottom = region
            mon = {"left": left, "top": top, "width": right - left, "height": bottom - top}
        else:
            mon = sct.monitors[1]  # index 0 = all monitors combined; 1 = primary

        shot = sct.grab(mon)
        # mss returns BGRA bytes; "BGRX" decoder converts to RGB, ignoring alpha
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def select_region() -> Optional[Tuple[int, int, int, int]]:
    """
    Show a semi-transparent fullscreen overlay so the user can drag-select a region.

    Returns:
        (left, top, right, bottom) or None if the user cancelled.
    """
    result: list[Optional[Tuple[int, int, int, int]]] = [None]
    start_x: list[int] = [0]
    start_y: list[int] = [0]
    rect_id: list[Optional[int]] = [None]

    root = tk.Tk()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()

    root.geometry(f"{sw}x{sh}+0+0")
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.25)

    try:
        root.overrideredirect(True)
    except Exception:
        pass

    root.configure(bg="gray10")
    canvas = tk.Canvas(root, bg="gray10", highlightthickness=0, cursor="cross")
    canvas.pack(fill=tk.BOTH, expand=True)

    canvas.create_text(
        sw // 2, 36,
        text="Click and drag to select the chart region  •  Esc to cancel",
        fill="white",
        font=("Helvetica", 14, "bold"),
    )

    def on_press(event: tk.Event) -> None:
        start_x[0], start_y[0] = event.x, event.y
        if rect_id[0]:
            canvas.delete(rect_id[0])

    def on_drag(event: tk.Event) -> None:
        if rect_id[0]:
            canvas.delete(rect_id[0])
        rect_id[0] = canvas.create_rectangle(
            start_x[0], start_y[0], event.x, event.y,
            outline="#00ff88", width=2,
        )

    def on_release(event: tk.Event) -> None:
        x1 = min(start_x[0], event.x)
        y1 = min(start_y[0], event.y)
        x2 = max(start_x[0], event.x)
        y2 = max(start_y[0], event.y)
        if x2 - x1 > 20 and y2 - y1 > 20:
            result[0] = (x1, y1, x2, y2)
        root.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", lambda _: root.destroy())

    root.mainloop()
    return result[0]
