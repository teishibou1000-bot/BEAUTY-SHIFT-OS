from __future__ import annotations

from urllib.parse import unquote

from flask import (Blueprint, abort, current_app, jsonify, redirect, render_template,
                   request, send_file, url_for)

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
    mats = M.list_materials(store(), pid)
    for m in mats:
        if m["status"] == "uploaded":
            m["preview_url"] = store().download_url(m["key"])
    return render_template("project.html", project=p, materials=mats,
                           categories=M.CATEGORIES, backend=store().name)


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
    return send_file(path, conditional=True)
