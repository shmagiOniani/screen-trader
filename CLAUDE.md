# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`screen-trader` is a floating desktop assistant that periodically captures your screen (or a drag-selected region), sends the screenshot to a Claude vision model, and displays a BUY / SELL / HOLD / UNCLEAR signal in an always-on-top overlay. Analysis reasoning and exit conditions are always returned in Georgian (ქართული).

## Running

```bash
export ANTHROPIC_API_KEY='sk-ant-...'
pip install -r requirements.txt

python main.py                          # full screen, 30s interval
python main.py --region                 # drag-select a chart region first
python main.py --interval 15            # analyze every 15 seconds
python main.py --model claude-sonnet-4-6  # override model
```

No build step, no test suite. Python 3.10+ required (uses `tuple[…]` type hints).

## Architecture

The app has two concurrent threads that communicate via queues and events:

**Main thread** — runs the tkinter event loop (`TradingOverlay` in `overlay.py`). Every 400 ms it polls `result_q` for new results from the worker and updates the UI.

**Worker thread** (`_worker` in `main.py`) — capture → Claude API → result, on a configurable interval. Blocks when `pause_ev` is set; wakes early when `manual_ev` fires or a user prompt arrives on `prompt_q`.

### Thread communication
| Object | Direction | Purpose |
|---|---|---|
| `result_q` | worker → UI | `("result", AnalysisResult)`, `("analyzing", None)`, `("error", str)` |
| `prompt_q` | UI → worker | free-form chat string typed by user |
| `stop_ev` | UI → worker | shutdown signal |
| `pause_ev` | UI ↔ worker | pauses the interval loop |
| `manual_ev` | UI → worker | "Analyze Now" button — skips the wait |

### Module responsibilities

- **`capture.py`** — screen capture. Detects `XDG_SESSION_TYPE=wayland` and switches to the XDG Desktop Portal (dbus) path; falls back to `mss` on X11. `select_region()` shows a transparent fullscreen tkinter canvas for drag-selection.

- **`analyzer.py`** — Claude API wrapper. `analyze_screenshot()` maintains a rolling `history` list (capped at `MAX_HISTORY_EXCHANGES = 4` exchanges). Images are stripped from all history turns except the most recent user message to save tokens. When `user_prompt` is provided the call is treated as free-form chat (signal `"CHAT"`, shown verbatim); otherwise the structured `ANALYSIS_PROMPT` is used and `_parse()` extracts the four fields.

- **`overlay.py`** — `TradingOverlay` tkinter widget. Uses `wm_attributes("-type", "splash")` on XWayland to stay borderless while still receiving keyboard input (falling back to `overrideredirect` if that fails). Signal colors are defined in `_COLORS`. The chat input field placeholder is the Georgian word "შეკითხვა…".

## Key constants / defaults

| Constant | Location | Value |
|---|---|---|
| `MAX_HISTORY_EXCHANGES` | `analyzer.py:12` | 4 (keeps last 8 messages) |
| Default model | `main.py:134` | `claude-opus-4-8` |
| Default interval | `main.py:126` | 30 s |
| Max image dimension | `analyzer.py:44` | 1568 px (longest side) |
| Overlay size/position | `overlay.py:70` | 360×340, top-right corner |

## Wayland note

The Wayland path (`_capture_wayland_portal`) subscribes to the DBus `Response` signal **before** calling `Screenshot()` to avoid a race condition where the portal responds before the listener is registered.
