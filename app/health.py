"""設定チェック画面: iPhoneから R2・Claude API・編集環境 を確認する。"""
from __future__ import annotations

import os
import shutil
import time

from flask import current_app, jsonify, render_template

from .llm import LLMError, call_claude
from .routes import bp, store


def _check_storage() -> dict:
    s = store()
    key = f"_healthcheck/{int(time.time() * 1000)}.json"
    try:
        s.put_json(key, {"ok": True})
        if s.get_json(key) != {"ok": True}:
            return {"ok": False, "detail": "書き込んだ内容を読み出せませんでした"}
        if key not in s.list_keys("_healthcheck/"):
            return {"ok": False, "detail": "一覧に表示されませんでした"}
        s.delete(key)
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        hint = ""
        if "403" in msg or "SignatureDoesNotMatch" in msg or "InvalidAccessKeyId" in msg:
            hint = "(キーの貼り間違いの可能性。前後の空白も確認)"
        elif "404" in msg or "NoSuchBucket" in msg:
            hint = "(バケット名 R2_BUCKET を確認)"
        return {"ok": False, "detail": f"接続できませんでした{hint}: {msg[:160]}"}
    name = "Cloudflare R2" if s.name == "r2" else "ローカル(開発用)"
    return {"ok": s.name == "r2", "detail": f"{name} に保存できます" +
            ("" if s.name == "r2" else "。本番では STORAGE_BACKEND=r2 にしてください")}


def _check_claude() -> dict:
    cfg = current_app.config
    if not cfg.get("ANTHROPIC_API_KEY"):
        return {"ok": False, "detail": "ANTHROPIC_API_KEY が設定されていません"}
    try:
        call_claude(cfg["ANTHROPIC_API_KEY"], cfg["ANALYSIS_MODEL"], "「OK」とだけ返してください。",
                    max_tokens=5, timeout=30)
    except LLMError as e:
        msg = str(e)
        hint = "(キーが正しいか確認)" if "401" in msg else ("(残高・利用上限を確認)" if "402" in msg or "credit" in msg else "")
        return {"ok": False, "detail": f"{msg[:160]}{hint}"}
    return {"ok": True, "detail": "Claude API に接続できます"}


def _check_editor() -> dict:
    from .render import RenderError, font_path
    if not shutil.which("ffmpeg"):
        return {"ok": False, "detail": "FFmpeg が見つかりません"}
    try:
        font_path()
    except RenderError as e:
        return {"ok": False, "detail": str(e)}
    return {"ok": True, "detail": "動画編集(FFmpeg・日本語フォント)を使えます"}


def _check_password() -> dict:
    ok = bool(current_app.config.get("APP_PASSWORD"))
    return {"ok": ok, "detail": "パスワードで保護されています" if ok else "APP_PASSWORD が未設定です(誰でも開けてしまいます)"}


@bp.get("/settings")
def settings_page():
    return render_template("settings.html", backend=store().name)


@bp.post("/api/settings/check")
def api_settings_check():
    return jsonify(
        password=_check_password(),
        storage=_check_storage(),
        claude=_check_claude(),
        editor=_check_editor(),
    )


@bp.post("/api/settings/upload-test")
def api_upload_test():
    """iPhoneから直接保存先へ送れるか(R2のCORS設定)を確かめるための一時URL。"""
    key = f"_healthcheck/upload-{int(time.time() * 1000)}.txt"
    return jsonify(key=key, upload=store().create_upload(key, "text/plain"))


@bp.post("/api/settings/upload-test/done/<path:key>")
def api_upload_test_done(key):
    if not key.startswith("_healthcheck/"):
        return jsonify(ok=False), 400
    size = store().size(key)
    try:
        store().delete(key)
    except Exception:  # noqa: BLE001
        pass
    return jsonify(ok=size is not None)
