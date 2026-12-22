"""Minimal Gemini API client (https://ai.google.dev/gemini-api/docs)."""
import os
import time

import requests

DEFAULT_MODEL = "gemini-3.1-flash-lite"

# After "too many requests", calls fail at once for this long instead of
# making every search wait for another rejection.
RATE_LIMIT_COOLDOWN_SECONDS = 120
_blocked_until = 0.0


def is_configured() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def generate(system: str, text: str, timeout: float, thinking: str = "minimal", schema: dict | None = None) -> str:
    """The model's text answer (JSON text if schema is given). Raises on failure."""
    global _blocked_until
    if time.monotonic() < _blocked_until:
        raise RuntimeError("Gemini: too many requests, waiting before the next try")

    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    config: dict = {}
    if model.startswith("gemini-3"):
        config["thinkingConfig"] = {"thinkingLevel": thinking}
    if schema:
        config["responseMimeType"] = "application/json"
        config["responseSchema"] = schema

    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": os.getenv("GEMINI_API_KEY", "").strip()},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": config,
        },
        timeout=timeout,
    )
    if response.status_code == 429:
        _blocked_until = time.monotonic() + RATE_LIMIT_COOLDOWN_SECONDS
    response.raise_for_status()
    parts = response.json()["candidates"][0]["content"]["parts"]
    return "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()
