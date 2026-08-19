"""Claude vision API integration for trading chart analysis."""

import anthropic
import base64
import io
import re
from dataclasses import dataclass, field
from datetime import datetime
from PIL import Image
from typing import Optional

MAX_HISTORY_EXCHANGES = 4  # keep last N screenshot exchanges in context


ANALYSIS_PROMPT = """\
You are a professional trading analyst. Look at this chart and give a direct, actionable answer.

Respond in EXACTLY this format — no other text:

SIGNAL: [BUY or SELL or HOLD or UNCLEAR]
CONFIDENCE: [LOW or MEDIUM or HIGH]
REASONING: [1-2 წინადადება ქართულად: რატომ უნდა გახსნა ან არ გახსნა პოზიცია. კონკრეტული მიზეზი, არ აღწერო სანთლები.]
EXIT: [1 წინადადება ქართულად: სად დახურო — კონკრეტული დონე, სიგნალი ან პირობა.]

Rules:
- UNCLEAR if no chart is visible
- HOLD if setup is not clear enough to act
- BUY/SELL only when there is a specific, high-probability reason
- EXIT must mention a concrete level (support/resistance/MA) or condition (RSI overbought, breakdown, etc.)
- All text fields must be in Georgian"""


@dataclass
class AnalysisResult:
    signal: str        # BUY | SELL | HOLD | UNCLEAR | CHAT
    confidence: str    # LOW | MEDIUM | HIGH
    reasoning: str
    exit_condition: str
    timestamp: str
    raw_response: str
    is_chat: bool = False


def _encode_image(img: Image.Image, max_px: int = 1568) -> tuple[str, str]:
    w, h = img.size
    if max(w, h) > max_px:
        scale = max_px / max(w, h)
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = base64.standard_b64encode(buf.getvalue()).decode()
    return data, "image/png"


def _parse(text: str) -> dict[str, str]:
    patterns = {
        "signal":         r"SIGNAL:\s*(BUY|SELL|HOLD|UNCLEAR)",
        "confidence":     r"CONFIDENCE:\s*(LOW|MEDIUM|HIGH)",
        "reasoning":      r"REASONING:\s*(.+?)(?=\nEXIT:|$)",
        "exit_condition": r"EXIT:\s*(.+?)$",
    }
    out: dict[str, str] = {}
    for key, pat in patterns.items():
        m = re.search(pat, text, re.IGNORECASE | re.DOTALL | re.MULTILINE)
        out[key] = m.group(1).strip() if m else "UNKNOWN"
    return out


def analyze_screenshot(
    img: Image.Image,
    api_key: str,
    model: str = "claude-opus-4-8",
    history: Optional[list] = None,
    user_prompt: Optional[str] = None,
) -> tuple[AnalysisResult, list]:
    """
    Send a screenshot to Claude. If user_prompt is given, ask it as a free-form
    chat question (response shown as-is). Otherwise use the structured signal prompt.
    Returns (result, updated_history).
    """
    if history is None:
        history = []

    client = anthropic.Anthropic(api_key=api_key)
    img_data, media_type = _encode_image(img)

    prompt_text = user_prompt if user_prompt else ANALYSIS_PROMPT
    is_chat = bool(user_prompt)

    new_user_msg: dict = {
        "role": "user",
        "content": [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": media_type, "data": img_data},
            },
            {"type": "text", "text": prompt_text},
        ],
    }

    response = client.messages.create(
        model=model,
        max_tokens=1024 if is_chat else 512,
        thinking={"type": "adaptive"},
        messages=history + [new_user_msg],
    )

    raw = ""
    for block in response.content:
        if block.type == "text":
            raw = block.text
            break

    # Build updated history — strip images from old turns to save tokens,
    # but keep current turn's image. Strip thinking blocks entirely.
    assistant_msg: dict = {
        "role": "assistant",
        "content": [{"type": "text", "text": raw}],
    }
    new_history = history + [new_user_msg, assistant_msg]

    # Strip images from all turns except the most recent user turn
    trimmed: list = []
    for i, msg in enumerate(new_history):
        is_last_user = (i == len(new_history) - 2)  # second-to-last = current user msg
        if msg["role"] == "user" and not is_last_user:
            text_only = [b for b in msg["content"] if b["type"] == "text"]
            trimmed.append({"role": "user", "content": text_only})
        else:
            trimmed.append(msg)

    # Cap history length
    max_msgs = MAX_HISTORY_EXCHANGES * 2
    if len(trimmed) > max_msgs:
        trimmed = trimmed[-max_msgs:]

    if is_chat:
        result = AnalysisResult(
            signal="CHAT",
            confidence="—",
            reasoning=raw,
            exit_condition="",
            timestamp=datetime.now().strftime("%H:%M:%S"),
            raw_response=raw,
            is_chat=True,
        )
    else:
        parsed = _parse(raw)
        result = AnalysisResult(
            signal=parsed.get("signal", "UNCLEAR"),
            confidence=parsed.get("confidence", "LOW"),
            reasoning=parsed.get("reasoning", ""),
            exit_condition=parsed.get("exit_condition", ""),
            timestamp=datetime.now().strftime("%H:%M:%S"),
            raw_response=raw,
            is_chat=False,
        )

    return result, trimmed
