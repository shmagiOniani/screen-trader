#!/usr/bin/env python3
"""
Screen Trading Assistant
Captures your screen and uses Claude vision to generate buy/sell/hold signals.

Usage:
    python main.py                          # full screen, 30s interval
    python main.py --region                 # drag-select a chart region first
    python main.py --interval 15            # analyze every 15 seconds
    python main.py --model claude-opus-4-8  # use Opus for sharper analysis
"""

import os
import sys
import argparse
import logging
import queue
import threading
import time

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ────────────────────────────────────────────────────────────────────────────
# Background worker
# ────────────────────────────────────────────────────────────────────────────

def _worker(
    result_q: queue.Queue,
    stop_ev: threading.Event,
    pause_ev: threading.Event,
    manual_ev: threading.Event,
    prompt_q: queue.Queue,
    region,
    api_key: str,
    model: str,
    interval: int,
) -> None:
    from capture import capture_screen
    from analyzer import analyze_screenshot

    history: list = []

    while not stop_ev.is_set():
        # ── Respect pause ────────────────────────────────────────────── #
        while pause_ev.is_set() and not stop_ev.is_set():
            if manual_ev.wait(timeout=0.5):
                manual_ev.clear()
                break
            try:
                user_prompt = prompt_q.get_nowait()
            except queue.Empty:
                user_prompt = None
            if user_prompt is not None:
                break

        if stop_ev.is_set():
            break

        # ── Check for user prompt ────────────────────────────────────── #
        user_prompt = None
        try:
            user_prompt = prompt_q.get_nowait()
        except queue.Empty:
            pass

        # ── Capture + analyze ────────────────────────────────────────── #
        result_q.put(("analyzing", None))
        try:
            log.info("Capturing screen…")
            img = capture_screen(region)

            log.info(f"Sending to {model}… (prompt={'user' if user_prompt else 'auto'})")
            result, history = analyze_screenshot(
                img, api_key, model,
                history=history,
                user_prompt=user_prompt,
            )
            result_q.put(("result", result))
            log.info(f"Signal: {result.signal}  ({result.confidence})")

        except Exception as exc:
            log.error(f"Analysis failed: {exc}")
            result_q.put(("error", str(exc)))

        # ── Wait for next interval (interruptible) ───────────────────── #
        if user_prompt:
            # After a user prompt just wait for next manual trigger or interval
            pass

        deadline = time.monotonic() + interval
        while time.monotonic() < deadline and not stop_ev.is_set():
            # Wake early if manual trigger or user prompt arrives
            if manual_ev.wait(timeout=0.3):
                manual_ev.clear()
                break
            try:
                prompt_q.get_nowait()
                # put it back — handled at top of loop
                # actually re-queue it so next iteration picks it up
                # use a flag instead
                break
            except queue.Empty:
                pass
            if pause_ev.is_set():
                break


# ────────────────────────────────────────────────────────────────────────────
# Entry point
# ────────────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(
        description="AI-powered screen trading assistant using Claude vision",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--interval", "-i", type=int, default=30, metavar="SEC",
        help="Seconds between automatic analyses (default: 30)",
    )
    ap.add_argument(
        "--region", "-r", action="store_true",
        help="Interactively draw a region around the chart to monitor",
    )
    ap.add_argument(
        "--model", "-m", default="claude-opus-4-8",
        help="Claude model ID (default: claude-opus-4-8)",
    )
    args = ap.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        sys.exit(
            "\nError: ANTHROPIC_API_KEY is not set.\n"
            "  export ANTHROPIC_API_KEY='sk-ant-...'\n"
        )

    region = None
    if args.region:
        from capture import select_region
        print("Draw a rectangle around the chart area you want to monitor.")
        print("Press Escape to cancel and fall back to full screen.\n")
        region = select_region()
        if region:
            log.info(f"Monitoring region: {region}")
        else:
            log.info("No region selected — monitoring full primary monitor.")

    print(
        f"\n  Model:    {args.model}\n"
        f"  Interval: {args.interval}s\n"
        f"  Region:   {region or 'full primary monitor'}\n"
        f"\n  The overlay will appear in the top-right corner of your screen.\n"
        f"  Drag it to reposition. Click ✕ or Ctrl-C to quit.\n"
    )

    result_q: queue.Queue = queue.Queue()
    prompt_q: queue.Queue = queue.Queue()
    stop_ev   = threading.Event()
    pause_ev  = threading.Event()
    manual_ev = threading.Event()

    worker = threading.Thread(
        target=_worker,
        args=(result_q, stop_ev, pause_ev, manual_ev, prompt_q,
              region, api_key, args.model, args.interval),
        daemon=True,
    )
    worker.start()

    from overlay import TradingOverlay
    ov = TradingOverlay(result_q, stop_ev, pause_ev, manual_ev, prompt_q, args.interval)

    try:
        ov.run()
    except KeyboardInterrupt:
        pass
    finally:
        stop_ev.set()
        log.info("Stopped.")


if __name__ == "__main__":
    main()
