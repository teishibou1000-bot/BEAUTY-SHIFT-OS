"""素材解析: 分類(ビフォー/施術中/アフター/薬剤/その他)、施術工程、写り込みチェック。

流れ:
  1. 動画から数枚のコマを切り出す(写真はそのまま縮小)
  2. コマをAI(Claude API)に渡し、見えている事実だけをJSONで返してもらう
  3. 結果を素材のメタデータに保存。最終判断は人が画面で修正できる

AIには「薬剤名・配合・数値を推測しない」よう指示し、ラベルに写っている文字だけを
visible_text として拾う。薬剤情報の確定は運営者が行う。
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import tempfile
from typing import Callable

import requests
from PIL import Image, ImageOps

from . import materials as M
from .storage import Storage

PROCESS_STEPS = [
    "カウンセリング",
    "施術前の状態",
    "薬剤・道具",
    "薬剤調合",
    "根元塗布",
    "全体塗布",
    "デザイン塗布(ハイライト等)",
    "放置",
    "流し・シャンプー",
    "ドライ・ブロー",
    "仕上がり",
    "その他",
]

# 動画内での並び(ビフォー → 施術中(工程順) → アフター)
CATEGORY_ORDER = {"before": 0, "chemical": 1, "during": 2, "after": 3, "other": 4, "unknown": 5}

FRAME_POSITIONS = (0.1, 0.35, 0.6, 0.85)
FRAME_LONG_EDGE = 768

Classifier = Callable[[list[bytes], dict], dict]


class AnalysisError(RuntimeError):
    pass


# ---------------- コマの切り出し ----------------

def _jpeg(img: Image.Image) -> bytes:
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((FRAME_LONG_EDGE, FRAME_LONG_EDGE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def extract_frames(path: str, kind: str, duration: float | None) -> list[tuple[float | None, bytes]]:
    """(秒数, JPEGバイト) のリストを返す。"""
    if kind == "image":
        try:
            with Image.open(path) as im:
                return [(None, _jpeg(im))]
        except Exception:
            # HEICなどPillowで開けない形式はFFmpegで変換を試す
            data = _ffmpeg_frame(path, None)
            if data is None:
                raise AnalysisError(
                    "この写真形式を読み込めませんでした。iPhoneの「設定 > カメラ > フォーマット > "
                    "互換性優先」で撮るか、JPGで書き出してください")
            return [(None, data)]

    if not duration:
        duration = 1.0
    out = []
    for pos in FRAME_POSITIONS:
        t = round(max(0.0, duration * pos), 2)
        data = _ffmpeg_frame(path, t)
        if data:
            out.append((t, data))
    if not out:
        raise AnalysisError("動画からコマを取り出せませんでした")
    return out


def _ffmpeg_frame(path: str, t: float | None) -> bytes | None:
    cmd = ["ffmpeg", "-v", "error"]
    if t is not None:
        cmd += ["-ss", str(t)]
    cmd += ["-i", path, "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=120)
    if r.returncode != 0 or not r.stdout:
        return None
    with Image.open(io.BytesIO(r.stdout)) as im:
        return _jpeg(im)


def capture_time(path: str, kind: str) -> str | None:
    """撮影日時(工程の並べ替えに使う)。"""
    if kind == "image":
        try:
            with Image.open(path) as im:
                exif = im.getexif()
                v = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal / DateTime
                if v:
                    d, t = str(v).split(" ")
                    return d.replace(":", "-") + "T" + t
        except Exception:
            return None
        return None
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", path],
                           capture_output=True, text=True, timeout=60)
        tags = json.loads(r.stdout or "{}").get("format", {}).get("tags", {})
    except Exception:
        return None
    return tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time")


# ---------------- AI分類 ----------------

PROMPT = """あなたは美容室の施術記録を整理するアシスタントです。
YouTubeチャンネル「BEAUTY SHIFT」の動画素材を分類します。
動画テーマ: {theme}
運営者が付けた分類(参考・未確定の場合あり): {hint}
素材の種類: {kind}(画像は{n}枚。動画の場合は時間順のコマ)

画像に「見えている事実」だけで判断してください。
- 薬剤のメーカー名・商品名・配合比率・放置時間・パーセントなどを推測しないこと。
  ラベルなどに文字が写っていれば、読めた文字だけを visible_text にそのまま書く。
- 髪の状態は見た目で言える範囲(例: 根元に白髪が多い、毛先が明るい)に留める。
- 人物の顔が判別できる、または名前・住所などの個人情報が写っている場合は必ず true にする。

次のJSONだけを返してください(説明文やコードブロックは不要):
{{
  "category": "before | during | after | chemical | other のどれか",
  "confidence": 0から1の数値,
  "process_step": {steps} のどれか,
  "description": "何が写っているか(60字以内)",
  "hair_observation": "白髪の量・分布、明るさ、ツヤなど見た目の観察(80字以内。分からなければ空文字)",
  "visible_text": "読めた文字(なければ空文字)",
  "face_visible": true または false,
  "personal_info_visible": true または false,
  "best_frame": 一番よく状態がわかるコマの番号(0始まり),
  "usable_for": ["長尺", "ショート", "サムネイル"] のうち向いているもの,
  "reason": "判断理由(60字以内)"
}}"""


def build_prompt(context: dict, n_frames: int) -> str:
    return PROMPT.format(
        theme=context.get("theme") or "未設定",
        hint=M.CATEGORIES.get(context.get("category_hint") or "unknown", "未分類"),
        kind="動画" if context.get("kind") == "video" else "写真",
        n=n_frames,
        steps=json.dumps(PROCESS_STEPS, ensure_ascii=False),
    )


def claude_classifier(api_key: str, model: str) -> Classifier:
    def classify(frames: list[bytes], context: dict) -> dict:
        content = []
        for i, jpg in enumerate(frames):
            content.append({"type": "text", "text": f"コマ{i}"})
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/jpeg",
                "data": base64.b64encode(jpg).decode()}})
        content.append({"type": "text", "text": build_prompt(context, len(frames))})
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": model, "max_tokens": 800,
                  "messages": [{"role": "user", "content": content}]},
            timeout=120,
        )
        if r.status_code != 200:
            raise AnalysisError(f"AI解析に失敗しました(HTTP {r.status_code}): {r.text[:200]}")
        text = "".join(b.get("text", "") for b in r.json().get("content", []))
        return parse_result(text)
    return classify


def parse_result(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise AnalysisError("AIの返答を読み取れませんでした")
    try:
        raw = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise AnalysisError("AIの返答を読み取れませんでした") from e
    return normalize(raw)


def normalize(raw: dict) -> dict:
    cat = str(raw.get("category", "other")).strip().lower()
    if cat not in ("before", "during", "after", "chemical", "other"):
        cat = "other"
    step = raw.get("process_step")
    if step not in PROCESS_STEPS:
        step = "その他"
    try:
        conf = max(0.0, min(1.0, float(raw.get("confidence", 0))))
    except (TypeError, ValueError):
        conf = 0.0
    usable = [u for u in (raw.get("usable_for") or []) if u in ("長尺", "ショート", "サムネイル")]
    try:
        best = int(raw.get("best_frame", 0))
    except (TypeError, ValueError):
        best = 0
    return {
        "category": cat,
        "confidence": round(conf, 2),
        "process_step": step,
        "description": str(raw.get("description", ""))[:120],
        "hair_observation": str(raw.get("hair_observation", ""))[:160],
        "visible_text": str(raw.get("visible_text", ""))[:200],
        "face_visible": bool(raw.get("face_visible")),
        "personal_info_visible": bool(raw.get("personal_info_visible")),
        "best_frame": best,
        "usable_for": usable,
        "reason": str(raw.get("reason", ""))[:120],
    }


# ---------------- 1素材の解析 ----------------

def analyze_material(store: Storage, pid: str, mid: str, classifier: Classifier) -> dict:
    project = M.get_project(store, pid)
    mkey = f"projects/{pid}/materials/{mid}.json"
    m = store.get_json(mkey) if project else None
    if not m:
        raise AnalysisError("素材が見つかりません")
    if m.get("status") != "uploaded":
        raise AnalysisError("アップロードが終わっていない素材です")
    if not (m.get("consent") or {}).get("confirmed"):
        raise AnalysisError("公開同意が確認されていない素材は解析しません")

    with tempfile.TemporaryDirectory() as tmp:
        path = store.fetch_to_file(m["key"], os.path.join(tmp, "src" + m["ext"]))
        if m["kind"] == "video" and not m.get("probe"):
            m["probe"] = M.probe(path)
        duration = (m.get("probe") or {}).get("duration")
        frames = extract_frames(path, m["kind"], duration)
        m["captured_at"] = m.get("captured_at") or capture_time(path, m["kind"])

    frame_keys = []
    for i, (t, jpg) in enumerate(frames):
        fk = f"projects/{pid}/frames/{mid}_{i}.jpg"
        store.put_bytes(fk, jpg, "image/jpeg")
        frame_keys.append({"key": fk, "t": t})

    result = classifier([jpg for _, jpg in frames], {
        "theme": project.get("theme") or project.get("title"),
        "category_hint": m.get("category_hint"),
        "kind": m["kind"],
    })
    result["best_frame"] = min(max(result.get("best_frame", 0), 0), len(frame_keys) - 1)

    m["frames"] = frame_keys
    m["ai"] = result
    m["category_ai"] = result["category"]
    m["analyzed_at"] = M.now_iso()
    store.put_json(mkey, m)

    if project.get("status") == "未着手":
        project["status"] = "素材解析中"
        project["updated_at"] = M.now_iso()
        store.put_json(f"projects/{pid}/project.json", project)
    return m


def update_material(store: Storage, pid: str, mid: str, data: dict) -> dict:
    """人による修正。AIの結果は残したまま、manual 側に記録する。"""
    mkey = f"projects/{pid}/materials/{mid}.json"
    m = store.get_json(mkey)
    if not m:
        raise AnalysisError("素材が見つかりません")
    manual = m.get("manual") or {}
    if "category" in data:
        if data["category"] not in M.CATEGORIES or data["category"] == "unknown":
            raise AnalysisError("分類が正しくありません")
        manual["category"] = data["category"]
    if "process_step" in data:
        if data["process_step"] not in PROCESS_STEPS:
            raise AnalysisError("工程が正しくありません")
        manual["process_step"] = data["process_step"]
    if "excluded" in data:
        manual["excluded"] = bool(data["excluded"])
    manual["updated_at"] = M.now_iso()
    m["manual"] = manual
    store.put_json(mkey, m)
    return m


# ---------------- 工程の整理 ----------------

def final_category(m: dict) -> str:
    return (m.get("manual") or {}).get("category") or m.get("category_ai") or m.get("category_hint") or "unknown"


def final_step(m: dict) -> str | None:
    return (m.get("manual") or {}).get("process_step") or (m.get("ai") or {}).get("process_step")


def organize(materials: list[dict]) -> dict:
    """ビフォーアフターの対応づけと、施術工程順の並び、足りないものの警告を作る。"""
    usable = [m for m in materials
              if m.get("status") == "uploaded"
              and (m.get("consent") or {}).get("confirmed")
              and not (m.get("manual") or {}).get("excluded")]

    def sort_key(m):
        step = final_step(m)
        return (CATEGORY_ORDER.get(final_category(m), 9),
                PROCESS_STEPS.index(step) if step in PROCESS_STEPS else 99,
                m.get("captured_at") or "", m.get("created_at") or "")

    timeline = sorted(usable, key=sort_key)

    groups: dict[str, dict] = {}
    for m in usable:
        code = m.get("customer_code") or "(お客様コードなし)"
        g = groups.setdefault(code, {"customer_code": code, "before": [], "after": []})
        cat = final_category(m)
        if cat in ("before", "after"):
            g[cat].append(m)
    pairs = [g for g in groups.values() if g["before"] or g["after"]]

    warnings = []
    cats = [final_category(m) for m in usable]
    if "before" not in cats:
        warnings.append("ビフォーの素材がありません")
    if "after" not in cats:
        warnings.append("アフターの素材がありません")
    if "during" not in cats:
        warnings.append("施術中の素材がありません")
    for g in pairs:
        if g["before"] and not g["after"]:
            warnings.append(f"{g['customer_code']}: アフターがありません")
        if g["after"] and not g["before"]:
            warnings.append(f"{g['customer_code']}: ビフォーがありません")
    not_analyzed = [m for m in usable if not m.get("ai") and not (m.get("manual") or {}).get("category")]
    if not_analyzed:
        warnings.append(f"未解析の素材が{len(not_analyzed)}件あります")
    for m in usable:
        ai = m.get("ai") or {}
        if ai.get("face_visible") or ai.get("personal_info_visible"):
            warnings.append(f"{m['original_name']}: 顔または個人情報が写っています(ぼかし・トリミングが必要)")
        elif ai and ai.get("confidence", 1) < 0.6 and not (m.get("manual") or {}).get("category"):
            warnings.append(f"{m['original_name']}: AIの判定に自信がありません。分類を確認してください")

    return {"timeline": timeline, "pairs": pairs, "warnings": warnings}
