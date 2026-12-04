"""制作プロジェクトと素材のデータ管理。

保存先のキー構成:
  projects/{pid}/project.json            プロジェクト情報
  projects/{pid}/materials/{mid}.json    素材のメタデータ(公開同意の記録を含む)
  projects/{pid}/raw/{mid}{ext}          元ファイル(iPhoneの動画・写真)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import secrets
import subprocess

from .storage import Storage

STATUSES = ["未着手", "素材解析中", "台本完成", "音声完成", "編集完了", "確認待ち", "投稿済み"]

CATEGORIES = {
    "unknown": "未分類(AIで解析)",
    "before": "ビフォー",
    "during": "施術中",
    "after": "アフター",
    "chemical": "薬剤",
    "other": "その他",
}

VIDEO_EXT = {".mov", ".mp4", ".m4v"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif"}
CONTENT_TYPES = {
    ".mov": "video/quicktime", ".mp4": "video/mp4", ".m4v": "video/x-m4v",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".heic": "image/heic", ".heif": "image/heif",
}


class ValidationError(ValueError):
    pass


def now_iso() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds")


def new_id() -> str:
    return dt.datetime.now().strftime("%Y%m%d") + "-" + secrets.token_hex(3)


def _valid_id(s: str) -> bool:
    return bool(s) and len(s) < 40 and all(c.isalnum() or c == "-" for c in s)


# ---------------- プロジェクト ----------------

def create_project(store: Storage, title: str, theme: str, pillar: str) -> dict:
    title = (title or "").strip()
    if not title:
        raise ValidationError("タイトルを入力してください")
    pid = new_id()
    project = {
        "id": pid,
        "title": title[:120],
        "theme": (theme or "").strip()[:120],
        "pillar": (pillar or "").strip()[:60],
        "status": "未着手",
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    store.put_json(f"projects/{pid}/project.json", project)
    return project


def get_project(store: Storage, pid: str) -> dict | None:
    if not _valid_id(pid):
        return None
    return store.get_json(f"projects/{pid}/project.json")


def list_projects(store: Storage) -> list[dict]:
    out = []
    for key in store.list_keys("projects/"):
        if key.endswith("/project.json") and key.count("/") == 2:
            p = store.get_json(key)
            if p:
                out.append(p)
    return sorted(out, key=lambda p: p["created_at"], reverse=True)


# ---------------- 素材 ----------------

def init_uploads(store: Storage, pid: str, payload: dict, max_bytes: int) -> list[dict]:
    """アップロード開始。公開同意の確認がない素材は受け付けない。"""
    if not get_project(store, pid):
        raise ValidationError("プロジェクトが見つかりません")

    consent = payload.get("consent") or {}
    if consent.get("confirmed") is not True:
        raise ValidationError("お客様の公開同意を確認した素材だけアップロードできます")
    consent_note = (consent.get("note") or "").strip()
    if not consent_note:
        raise ValidationError("同意の記録(同意書の保管場所や日付など)を入力してください")

    category = payload.get("category_hint") or "unknown"
    if category not in CATEGORIES:
        raise ValidationError("分類が正しくありません")

    customer_code = (payload.get("customer_code") or "").strip()[:30]

    files = payload.get("files") or []
    if not files:
        raise ValidationError("ファイルを選択してください")
    if len(files) > 50:
        raise ValidationError("一度に送れるのは50件までです")

    results = []
    for f in files:
        name = str(f.get("name") or "")
        ext = os.path.splitext(name)[1].lower()
        if ext not in VIDEO_EXT | IMAGE_EXT:
            raise ValidationError(f"{name}: 対応していない形式です(MOV/MP4/JPG/PNG/HEIC)")
        size = int(f.get("size") or 0)
        if size <= 0:
            raise ValidationError(f"{name}: ファイルが空です")
        if size > max_bytes:
            raise ValidationError(f"{name}: ファイルが大きすぎます(上限 {max_bytes // 1024 // 1024}MB)")

        mid = new_id()
        key = f"projects/{pid}/raw/{mid}{ext}"
        content_type = CONTENT_TYPES[ext]
        material = {
            "id": mid,
            "project_id": pid,
            "kind": "video" if ext in VIDEO_EXT else "image",
            "original_name": name[:200],
            "ext": ext,
            "content_type": content_type,
            "size": size,
            "key": key,
            "category_hint": category,
            "category_ai": None,
            "customer_code": customer_code,
            "consent": {"confirmed": True, "note": consent_note[:300], "confirmed_at": now_iso()},
            "status": "pending_upload",
            "created_at": now_iso(),
            "uploaded_at": None,
            "probe": None,
        }
        store.put_json(f"projects/{pid}/materials/{mid}.json", material)
        upload = store.create_upload(key, content_type)
        results.append({"material_id": mid, "name": name, "upload": upload})
    return results


def complete_upload(store: Storage, pid: str, mid: str) -> dict:
    if not (_valid_id(pid) and _valid_id(mid)):
        raise ValidationError("IDが正しくありません")
    mkey = f"projects/{pid}/materials/{mid}.json"
    m = store.get_json(mkey)
    if not m:
        raise ValidationError("素材が見つかりません")
    actual = store.size(m["key"])
    if actual is None:
        raise ValidationError("ファイルがまだ届いていません")
    m["size"] = actual
    m["status"] = "uploaded"
    m["uploaded_at"] = now_iso()
    path = store.local_path(m["key"])
    if path:
        m["probe"] = probe(path)
    store.put_json(mkey, m)
    return m


def list_materials(store: Storage, pid: str, *, consented_only: bool = False) -> list[dict]:
    out = []
    for key in store.list_keys(f"projects/{pid}/materials/"):
        if key.endswith(".json"):
            m = store.get_json(key)
            if not m:
                continue
            if consented_only and not (m.get("consent") or {}).get("confirmed"):
                continue
            out.append(m)
    return sorted(out, key=lambda m: m["created_at"])


def probe(path: str) -> dict | None:
    """ffprobeで長さ・解像度・向きなどを取得する。"""
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
            capture_output=True, text=True, timeout=60,
        )
        data = json.loads(r.stdout or "{}")
    except Exception:
        return None
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v:
        return None
    rotation = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = int(sd["rotation"])
    rotation = rotation or int((v.get("tags") or {}).get("rotate", 0) or 0)
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    if abs(rotation) in (90, 270):
        w, h = h, w
    dur = data.get("format", {}).get("duration")
    return {
        "duration": round(float(dur), 2) if dur else None,
        "width": w,
        "height": h,
        "orientation": "縦" if h > w else ("横" if w > h else "正方形"),
        "codec": v.get("codec_name"),
        "fps": v.get("avg_frame_rate"),
        "has_audio": a is not None,
    }
