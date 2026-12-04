"""台本 → 録音 → 編集 → 確認・書き出し の画面とAPI。"""
from __future__ import annotations

import os
import subprocess
import tempfile

from flask import abort, current_app, jsonify, redirect, render_template, request, url_for

from . import materials as M
from . import render as R
from . import script_gen as S
from .routes import _with_urls, bp, store

AUDIO_EXT = {"audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/aac": ".m4a", "audio/mpeg": ".mp3",
             "audio/webm": ".webm", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/x-wav": ".wav"}
MAX_AUDIO = 60 * 1024 * 1024


def _project_or_404(pid):
    p = M.get_project(store(), pid)
    if not p:
        abort(404)
    return p


def _audio_duration(data: bytes, ext: str) -> float:
    with tempfile.NamedTemporaryFile(suffix=ext) as f:
        f.write(data)
        f.flush()
        return R.media_duration(f.name)


# ---------------- 台本 ----------------

@bp.get("/projects/<pid>/script")
def script_page(pid):
    p = _project_or_404(pid)
    sc = S.get_script(store(), pid)
    mats = {m["id"]: m for m in _with_urls(M.list_materials(store(), pid))}
    notes = S.check(sc) if sc else []
    return render_template("script.html", project=p, script=sc, mats=mats, parts=S.PARTS,
                           notes=notes, est=S.est_seconds, nav="script", backend=store().name,
                           ai_ready=current_app.extensions.get("script_writer") is not None)


@bp.post("/projects/<pid>/facts")
def save_facts(pid):
    p = _project_or_404(pid)
    p["facts"] = (request.form.get("facts") or "").strip()[:3000]
    p["updated_at"] = M.now_iso()
    store().put_json(f"projects/{pid}/project.json", p)
    return redirect(url_for("main.script_page", pid=pid))


@bp.post("/api/projects/<pid>/script/generate")
def api_generate(pid):
    w = current_app.extensions.get("script_writer")
    if w is None:
        return jsonify(error="AIの設定がありません(.env の ANTHROPIC_API_KEY)"), 400
    try:
        sc = S.generate(store(), pid, w)
    except Exception as e:  # noqa: BLE001
        return jsonify(error=str(e)[:300]), 400
    return jsonify(ok=True, sections=len(sc["sections"]))


@bp.post("/api/projects/<pid>/script")
def api_save_script(pid):
    try:
        S.save_edits(store(), pid, request.get_json(force=True) or {})
    except S.ScriptError as e:
        return jsonify(error=str(e)), 400
    return jsonify(ok=True)


# ---------------- 録音 ----------------

@bp.get("/projects/<pid>/record")
def record_page(pid):
    p = _project_or_404(pid)
    sc = S.get_script(store(), pid)
    if sc:
        for s in sc["sections"]:
            if s.get("audio"):
                s["audio"]["url"] = store().download_url(s["audio"]["key"])
    return render_template("record.html", project=p, script=sc, parts=S.PARTS, est=S.est_seconds,
                           nav="record", backend=store().name)


@bp.post("/api/projects/<pid>/narration/<sid>")
def api_narration(pid, sid):
    sc = S.get_script(store(), pid)
    if not sc:
        return jsonify(error="台本がありません"), 400
    sec = next((s for s in sc["sections"] if s["id"] == sid), None)
    if not sec:
        return jsonify(error="セクションが見つかりません"), 404
    ctype = (request.content_type or "").split(";")[0].strip().lower()
    ext = AUDIO_EXT.get(ctype)
    if not ext:
        return jsonify(error=f"対応していない音声形式です({ctype})"), 400
    data = request.get_data(cache=False)
    if not data or len(data) > MAX_AUDIO:
        return jsonify(error="録音データが空か、大きすぎます"), 400
    dur = _audio_duration(data, ext)
    if dur < 0.5:
        return jsonify(error="録音が短すぎるか、読み込めませんでした"), 400
    key = f"projects/{pid}/narration/{sid}_{M.new_id()}{ext}"
    store().put_bytes(key, data, ctype)
    sec["audio"] = {"key": key, "ext": ext, "duration": round(dur, 1), "recorded_at": M.now_iso()}
    sc["updated_at"] = M.now_iso()
    store().put_json(S.script_key(pid), sc)
    if all(s.get("audio") and not s["audio"].get("stale") for s in sc["sections"]):
        S.set_status(store(), pid, "音声完成")
    return jsonify(ok=True, duration=round(dur, 1), url=store().download_url(key))


# ---------------- 編集・確認・書き出し ----------------

def _render_view(pid):
    st = R.get_status(store(), pid) or {}
    if st.get("state") == "running" and not R.is_running(pid):
        st["state"] = "error"
        st["error"] = "編集が中断されました(サーバーの再起動など)。もう一度実行してください"
    out = st.get("outputs") or {}
    if out.get("long"):
        title = "beauty-shift"
        out["long"]["url"] = store().download_url(out["long"]["key"])
        out["long"]["dl"] = store().download_url(out["long"]["key"], filename=f"{title}-long-v{out['version']}.mp4")
        for i, sh in enumerate(out.get("shorts", []), 1):
            sh["url"] = store().download_url(sh["key"])
            sh["dl"] = store().download_url(sh["key"], filename=f"{title}-short{i}-v{out['version']}.mp4")
        if out.get("thumbnail"):
            out["thumbnail"]["url"] = store().download_url(out["thumbnail"]["key"])
            out["thumbnail"]["dl"] = store().download_url(out["thumbnail"]["key"],
                                                          filename=f"{title}-thumbnail-v{out['version']}.jpg")
    return st


@bp.get("/projects/<pid>/render")
def render_page(pid):
    p = _project_or_404(pid)
    sc = S.get_script(store(), pid)
    missing = [s for s in (sc or {}).get("sections", []) if not s.get("audio")]
    return render_template("render.html", project=p, script=sc, st=_render_view(pid), missing=missing,
                           nav="render", backend=store().name)


@bp.get("/api/projects/<pid>/render")
def api_render_status(pid):
    st = _render_view(pid)
    return jsonify(state=st.get("state"), step=st.get("step"), error=st.get("error"),
                   log=st.get("log", [])[-5:])


@bp.post("/api/projects/<pid>/render")
def api_render_start(pid):
    _project_or_404(pid)
    if not S.get_script(store(), pid):
        return jsonify(error="先に台本を作ってください"), 400
    try:
        R.start_render(store(), pid, sync=current_app.config.get("RENDER_SYNC", False))
    except R.RenderError as e:
        return jsonify(error=str(e)), 409
    return jsonify(ok=True)


@bp.post("/api/projects/<pid>/bgm")
def api_bgm(pid):
    p = _project_or_404(pid)
    ctype = (request.content_type or "").split(";")[0].strip().lower()
    ext = AUDIO_EXT.get(ctype)
    data = request.get_data(cache=False)
    if not ext or not data or len(data) > MAX_AUDIO:
        return jsonify(error="BGMはMP3/M4A/WAVで、60MBまでです"), 400
    if _audio_duration(data, ext) < 1:
        return jsonify(error="音声を読み込めませんでした"), 400
    key = f"projects/{pid}/bgm{ext}"
    store().put_bytes(key, data, ctype)
    p["bgm_key"] = key
    store().put_json(f"projects/{pid}/project.json", p)
    return jsonify(ok=True)


@bp.post("/api/projects/<pid>/review")
def api_review(pid):
    p = _project_or_404(pid)
    d = request.get_json(force=True) or {}
    if "approved" in d:
        p["approved"] = bool(d["approved"])
        p["approved_at"] = M.now_iso() if p["approved"] else None
    if d.get("posted"):
        if not p.get("approved"):
            return jsonify(error="先に最終確認をしてください"), 400
        p["status"] = "投稿済み"
    p["updated_at"] = M.now_iso()
    store().put_json(f"projects/{pid}/project.json", p)
    return jsonify(ok=True, status=p["status"])
