from __future__ import annotations

from urllib.parse import unquote

from flask import (Blueprint, abort, current_app, jsonify, redirect, render_template,
                   request, send_file, url_for)

from . import analysis as A
from . import materials as M
from .storage import LocalStorage

bp = Blueprint("main", __name__)


def store():
    return current_app.extensions["storage"]


@bp.get("/")
def index():
    return render_template("index.html", projects=M.list_projects(store()),
                           backend=store().name)


@bp.post("/projects")
def create_project():
    try:
        p = M.create_project(store(), request.form.get("title"), request.form.get("theme"),
                             request.form.get("pillar"))
    except M.ValidationError as e:
        return render_template("index.html", projects=M.list_projects(store()),
                               backend=store().name, error=str(e)), 400
    return redirect(url_for("main.project", pid=p["id"]))


@bp.get("/projects/<pid>")
def project(pid):
    p = M.get_project(store(), pid)
    if not p:
        abort(404)
    mats = _with_urls(M.list_materials(store(), pid))
    return render_template("project.html", project=p, materials=mats,
                           categories=M.CATEGORIES, steps=A.PROCESS_STEPS,
                           ai_ready=current_app.extensions.get("classifier") is not None,
                           nav="materials", backend=store().name)


def _with_urls(mats):
    for m in mats:
        if m["status"] == "uploaded":
            m["preview_url"] = store().download_url(m["key"])
        frames = m.get("frames") or []
        if frames:
            best = (m.get("ai") or {}).get("best_frame", 0)
            m["thumb_url"] = store().download_url(frames[min(best, len(frames) - 1)]["key"])
        m["final_category"] = A.final_category(m)
        m["final_step"] = A.final_step(m)
    return mats


@bp.get("/projects/<pid>/timeline")
def timeline(pid):
    p = M.get_project(store(), pid)
    if not p:
        abort(404)
    org = A.organize(_with_urls(M.list_materials(store(), pid)))
    return render_template("timeline.html", project=p, org=org, categories=M.CATEGORIES,
                           nav="materials", backend=store().name)


@bp.post("/api/projects/<pid>/materials/<mid>/analyze")
def api_analyze(pid, mid):
    clf = current_app.extensions.get("classifier")
    if clf is None:
        return jsonify(error="AI解析の設定がありません(.env の ANTHROPIC_API_KEY)"), 400
    try:
        m = A.analyze_material(store(), pid, mid, clf)
    except A.AnalysisError as e:
        return jsonify(error=str(e)), 400
    return jsonify(material={"id": m["id"], "ai": m["ai"]})


@bp.post("/api/projects/<pid>/materials/<mid>/update")
def api_update(pid, mid):
    try:
        m = A.update_material(store(), pid, mid, request.get_json(force=True) or {})
    except A.AnalysisError as e:
        return jsonify(error=str(e)), 400
    return jsonify(material={"id": m["id"], "manual": m["manual"]})


@bp.post("/api/projects/<pid>/uploads")
def api_init_uploads(pid):
    try:
        items = M.init_uploads(store(), pid, request.get_json(force=True) or {},
                               current_app.config["MAX_UPLOAD_MB"] * 1024 * 1024)
    except M.ValidationError as e:
        return jsonify(error=str(e)), 400
    return jsonify(items=items)


@bp.post("/api/projects/<pid>/materials/<mid>/complete")
def api_complete(pid, mid):
    try:
        m = M.complete_upload(store(), pid, mid)
    except M.ValidationError as e:
        return jsonify(error=str(e)), 400
    return jsonify(material=m)


# ---- ローカル保存の時だけ使う(R2の時はブラウザ→R2へ直接送る) ----

def _local_signed(key: str) -> LocalStorage:
    s = store()
    if not isinstance(s, LocalStorage):
        abort(404)
    try:
        exp = int(request.args.get("exp", "0"))
    except ValueError:
        abort(403)
    if not s.verify(key, exp, request.args.get("sig", "")):
        abort(403)
    return s


@bp.put("/api/local-upload/<path:key>")
def local_upload(key):
    key = unquote(key)
    s = _local_signed(key)
    n = s.write_stream(key, request.stream)
    return jsonify(ok=True, size=n)


@bp.get("/media/<path:key>")
def media(key):
    key = unquote(key)
    s = _local_signed(key)
    path = s.local_path(key)
    if not path:
        abort(404)
    dl = request.args.get("dl")
    return send_file(path, conditional=True, as_attachment=bool(dl), download_name=dl or None)
