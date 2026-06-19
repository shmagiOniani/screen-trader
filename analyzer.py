"""Claude vision API integration for trading chart analysis."""

import anthropic
import base64
import io
import re
from dataclasses import dataclass
from datetime import datetime
from PIL import Image
from typing import Optional


ANALYSIS_PROMPT = """\
You are a professional trading analyst reviewing a screenshot from a trading platform.

Analyze what you see and provide a trading signal. Respond in EXACTLY this format — no other text:

SIGNAL: [BUY or SELL or HOLD or UNCLEAR]
CONFIDENCE: [LOW or MEDIUM or HIGH]
KEY_INDICATORS: [comma-separated list of what you observed, e.g. "RSI oversold at 28, bullish engulfing candle, above 50-day MA, volume spike"]
REASONING: [One concise sentence explaining your signal]

Rules:
- UNCLEAR if no financial/trading data is visible on screen
- HOLD when signals are mixed, neutral, or insufficient
- BUY or SELL only when there are clear, specific technical reasons
- Consider: trend direction, momentum (RSI/MACD/Stochastics), moving averages, volume, support/resistance, candlestick patterns, breakouts, divergences"""


@dataclass
class AnalysisResult:
    signal: str        # BUY | SELL | HOLD | UNCLEAR
    confidence: str    # LOW | MEDIUM | HIGH
    key_indicators: str
    reasoning: str
    timestamp: str
    raw_response: str


def _encode_image(img: Image.Image, max_px: int = 1568) -> tuple[str, str]:
    """Resize if needed and return (base64_data, media_type)."""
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
        "key_indicators": r"KEY_INDICATORS:\s*(.+?)(?=\nREASONING:|$)",
        "reasoning":      r"REASONING:\s*(.+?)$",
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
) -> AnalysisResult:
    """
    Send a PIL screenshot to Claude for trading analysis.

    Returns an AnalysisResult with signal, confidence, indicators, and reasoning.
    """
    client = anthropic.Anthropic(api_key=api_key)
    img_data, media_type = _encode_image(img)

    response = client.messages.create(
        model=model,
        max_tokens=512,
        thinking={"type": "adaptive"},
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": img_data,
                        },
                    },
                    {"type": "text", "text": ANALYSIS_PROMPT},
                ],
            }
        ],
    )

    raw = ""
    for block in response.content:
        if block.type == "text":
            raw = block.text
            break

    parsed = _parse(raw)
    return AnalysisResult(
        signal=parsed.get("signal", "UNCLEAR"),
        confidence=parsed.get("confidence", "LOW"),
        key_indicators=parsed.get("key_indicators", ""),
        reasoning=parsed.get("reasoning", ""),
        timestamp=datetime.now().strftime("%H:%M:%S"),
        raw_response=raw,
    )
