"""Thin Gemini API client (REST). The API key is read from the server environment
and is never sent to the browser. Every caller has a non-AI fallback."""
import requests
from flask import current_app


class GeminiError(Exception):
    pass


def is_configured() -> bool:
    return bool(current_app.config.get("GEMINI_API_KEY"))


def generate(prompt, system=None, temperature=0.3, max_tokens=2048, timeout=25) -> str:
    if not is_configured():
        raise GeminiError("Gemini API key is not configured.")
    key = current_app.config["GEMINI_API_KEY"]
    model = current_app.config["GEMINI_MODEL"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    try:
        resp = requests.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                             json=body, timeout=timeout)
    except requests.RequestException as exc:
        raise GeminiError(f"Could not reach the Gemini API ({exc.__class__.__name__}).")
    if resp.status_code != 200:
        try:
            message = resp.json().get("error", {}).get("message", "")
        except ValueError:
            message = ""
        raise GeminiError(f"Gemini API returned {resp.status_code}. {message[:160]}".strip())
    try:
        parts = resp.json()["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
    except (KeyError, IndexError, ValueError, TypeError):
        raise GeminiError("Gemini returned an empty or unexpected response.")
    if not text:
        raise GeminiError("Gemini returned an empty response.")
    return text
