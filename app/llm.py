"""Claude API の呼び出し(標準のHTTPのみ。SDK不要)。"""
from __future__ import annotations

import json
import re

import requests

API_URL = "https://api.anthropic.com/v1/messages"


class LLMError(RuntimeError):
    pass


def call_claude(api_key: str, model: str, content: list | str, *, max_tokens: int = 1000,
                system: str | None = None, timeout: int = 180) -> str:
    body = {"model": model, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": content}]}
    if system:
        body["system"] = system
    try:
        r = requests.post(API_URL, timeout=timeout, json=body, headers={
            "x-api-key": api_key, "anthropic-version": "2023-06-01",
            "content-type": "application/json"})
    except requests.RequestException as e:
        raise LLMError(f"AIに接続できませんでした: {e}") from e
    if r.status_code != 200:
        raise LLMError(f"AIの呼び出しに失敗しました(HTTP {r.status_code}): {r.text[:200]}")
    return "".join(b.get("text", "") for b in r.json().get("content", []))


def extract_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise LLMError("AIの返答を読み取れませんでした")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise LLMError("AIの返答を読み取れませんでした") from e
