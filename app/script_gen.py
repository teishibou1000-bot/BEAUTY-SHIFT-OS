"""動画構成・ナレーション台本・ショート案・投稿文の生成と保存。

台本は「セクション」の並び。1セクション = 1回の録音。
ショート動画は長尺のセクションの録音をそのまま使うので、追加の録音は不要。
"""
from __future__ import annotations

import json
from typing import Callable

from . import analysis as A
from . import materials as M
from .llm import call_claude, extract_json
from .storage import Storage

PARTS = {
    "hook": "冒頭(引き込み)",
    "problem": "問題提起",
    "explain": "技術・施術・背景の解説",
    "before_after": "ビフォーアフター",
    "analysis": "結果の分析",
    "message": "美容師へのメッセージ",
}

CHARS_PER_SEC = 5.0          # 落ち着いたナレーションの目安(日本語)
SHORT_MAX_SEC = 60

Writer = Callable[[str], dict]


class ScriptError(RuntimeError):
    pass


def script_key(pid: str) -> str:
    return f"projects/{pid}/script.json"


def get_script(store: Storage, pid: str) -> dict | None:
    return store.get_json(script_key(pid))


def est_seconds(text: str) -> float:
    return round(len((text or "").replace("\n", "")) / CHARS_PER_SEC, 1)


# ---------------- プロンプト ----------------

PROMPT = """あなたは美容業界向けYouTubeメディア「BEAUTY SHIFT」の構成作家です。
コンセプト: 「美容師の仕事と美容業界の未来を変える。」
トーン: 高級感のある美容ドキュメンタリー。落ち着いた語り。誇張しない。運営者(美容師)本人が一人称で語る。顔出しなし。

# 今回の動画
タイトル(仮): {title}
テーマ: {theme}
チャンネルの柱: {pillar}

# 運営者の施術メモ・薬剤情報(これ以外の薬剤情報は使用禁止)
{facts}

# 使える素材(公開同意済み)
{materials}

# ルール
- 薬剤のメーカー名・商品名・配合比率・放置時間・%などは、上の「施術メモ・薬剤情報」に書かれたものだけを使う。
  書かれていない数値や商品名は作らない。不明な点は一般的な考え方として語る。
- 「絶対」「100%」「必ず治る」など断定や誇張、医学的な効能の表現は使わない。
- お客様の個人情報(名前・年齢・住所など)には触れない。
- 長尺は6〜9分。sections は次の順番で10〜14個: hook(冒頭20秒、1個) → problem → explain → before_after → analysis → message。
- 各セクションの narration は1回で読み上げる原稿。hook は80〜100字、それ以外は150〜280字(1秒5字が目安)。
- material_ids には上の素材IDから、そのセクションの映像に合うものを1〜3個入れる。
- shorts は3本。各ショートは長尺のセクションを1〜2個組み合わせ、narrationの合計が290字以内になるように選ぶ。
  hook は冒頭3秒に大きく出す短い一文(15字以内)。
- thumbnail_text は大きく載せる2行の文字(各行10字以内、改行は\\nで)。

# 出力(JSONのみ。説明文やコードブロックは不要)
{{
  "youtube_title": "60字以内",
  "title_candidates": ["案1", "案2", "案3"],
  "thumbnail_text": "1行目\\n2行目",
  "description": "概要欄(300〜600字。冒頭2行で内容が分かるように。最後に注意書き『施術結果には個人差があります。』)",
  "hashtags": ["#脱白髪染め", "..."],
  "sections": [
    {{"id": "s1", "part": "hook", "heading": "画面に出す短い見出し(15字以内)", "narration": "...", "material_ids": ["..."]}}
  ],
  "shorts": [
    {{"title": "...", "hook": "...", "section_ids": ["s1"], "caption": "ショート用キャプション(100字以内)", "hashtags": ["#shorts", "..."]}}
  ]
}}"""


def describe_materials(mats: list[dict]) -> str:
    lines = []
    for m in mats:
        ai = m.get("ai") or {}
        dur = (m.get("probe") or {}).get("duration")
        lines.append(json.dumps({
            "id": m["id"],
            "種類": "動画" if m["kind"] == "video" else "写真",
            "秒数": dur if m["kind"] == "video" else None,
            "分類": M.CATEGORIES.get(A.final_category(m)),
            "工程": A.final_step(m),
            "内容": ai.get("description", ""),
            "髪の状態": ai.get("hair_observation", ""),
            "写っている文字": ai.get("visible_text", ""),
            "お客様コード": m.get("customer_code", ""),
        }, ensure_ascii=False))
    return "\n".join(lines) or "(なし)"


def build_prompt(project: dict, mats: list[dict]) -> str:
    return PROMPT.format(
        title=project.get("title", ""),
        theme=project.get("theme", ""),
        pillar=project.get("pillar", ""),
        facts=(project.get("facts") or "").strip() or "(記入なし。薬剤名・数値は一切出さないこと)",
        materials=describe_materials(mats),
    )


def claude_writer(api_key: str, model: str) -> Writer:
    def write(prompt: str) -> dict:
        return extract_json(call_claude(api_key, model, prompt, max_tokens=8000))
    return write


# ---------------- 整形・検証 ----------------

def normalize(raw: dict, material_ids: set[str]) -> dict:
    sections = []
    seen = set()
    for i, s in enumerate(raw.get("sections") or []):
        sid = str(s.get("id") or f"s{i + 1}")
        if sid in seen or not sid.replace("-", "").replace("_", "").isalnum():
            sid = f"s{i + 1}"
        seen.add(sid)
        part = s.get("part") if s.get("part") in PARTS else "explain"
        sections.append({
            "id": sid,
            "part": part,
            "heading": str(s.get("heading") or "")[:40],
            "narration": str(s.get("narration") or "").strip()[:1200],
            "material_ids": [x for x in (s.get("material_ids") or []) if x in material_ids][:3],
        })
    if not sections:
        raise ScriptError("台本を作れませんでした(セクションが空)")
    sid_set = {s["id"] for s in sections}
    shorts = []
    for sh in (raw.get("shorts") or [])[:3]:
        ids = [x for x in (sh.get("section_ids") or []) if x in sid_set][:3]
        if not ids:
            continue
        shorts.append({
            "title": str(sh.get("title") or "")[:60],
            "hook": str(sh.get("hook") or "")[:30],
            "section_ids": ids,
            "caption": str(sh.get("caption") or "")[:300],
            "hashtags": [str(h) for h in (sh.get("hashtags") or [])][:10],
        })
    tags = []
    for h in raw.get("hashtags") or []:
        h = str(h).strip()
        if h and not h.startswith("#"):
            h = "#" + h
        if h:
            tags.append(h)
    return {
        "youtube_title": str(raw.get("youtube_title") or "")[:100],
        "title_candidates": [str(t)[:100] for t in (raw.get("title_candidates") or [])][:5],
        "thumbnail_text": str(raw.get("thumbnail_text") or "").replace("\\n", "\n")[:40],
        "description": str(raw.get("description") or "")[:4000],
        "hashtags": tags[:15],
        "sections": sections,
        "shorts": shorts,
    }


def check(script: dict) -> list[str]:
    """人が確認すべき点(長さなど)。"""
    notes = []
    total = sum(est_seconds(s["narration"]) for s in script["sections"])
    if total < 300:
        notes.append(f"ナレーションの合計が約{int(total // 60)}分{int(total % 60)}秒です(目安6〜9分)")
    if total > 600:
        notes.append(f"ナレーションの合計が約{int(total // 60)}分です(目安6〜9分)")
    by_id = {s["id"]: s for s in script["sections"]}
    if len(script["shorts"]) < 3:
        notes.append(f"ショート案が{len(script['shorts'])}本しかありません")
    for i, sh in enumerate(script["shorts"], 1):
        sec = sum(est_seconds(by_id[x]["narration"]) for x in sh["section_ids"] if x in by_id)
        if sec > SHORT_MAX_SEC:
            notes.append(f"ショート{i}が約{int(sec)}秒です。60秒を超えた分はカットされます")
    for s in script["sections"]:
        if not s["material_ids"]:
            notes.append(f"「{s['heading'] or s['id']}」に映像が選ばれていません(自動で補います)")
    return notes


# ---------------- 生成・保存 ----------------

def generate(store: Storage, pid: str, writer: Writer) -> dict:
    project = M.get_project(store, pid)
    if not project:
        raise ScriptError("プロジェクトが見つかりません")
    org = A.organize(M.list_materials(store, pid))
    mats = org["timeline"]
    if not mats:
        raise ScriptError("使える素材がありません。先に素材をアップロードしてください")
    raw = writer(build_prompt(project, mats))
    script = normalize(raw, {m["id"] for m in mats})
    old = get_script(store, pid)
    script["version"] = (old or {}).get("version", 0) + 1
    script["generated_at"] = M.now_iso()
    script["updated_at"] = M.now_iso()
    # 同じIDのセクションの録音は、原稿が変わっていなければ引き継ぐ
    if old:
        old_by = {s["id"]: s for s in old.get("sections", [])}
        for s in script["sections"]:
            o = old_by.get(s["id"])
            if o and o.get("narration") == s["narration"] and o.get("audio"):
                s["audio"] = o["audio"]
    store.put_json(script_key(pid), script)
    _set_status(store, project, "台本完成")
    return script


def save_edits(store: Storage, pid: str, data: dict) -> dict:
    script = get_script(store, pid)
    if not script:
        raise ScriptError("台本がありません")
    for k in ("youtube_title", "thumbnail_text", "description"):
        if k in data:
            script[k] = str(data[k])[:4000]
    if "hashtags" in data:
        script["hashtags"] = [t if t.startswith("#") else "#" + t
                              for t in str(data["hashtags"]).split() if t.strip()][:15]
    by_id = {s["id"]: s for s in script["sections"]}
    for sid, upd in (data.get("sections") or {}).items():
        s = by_id.get(sid)
        if not s:
            continue
        if "heading" in upd:
            s["heading"] = str(upd["heading"])[:40]
        if "narration" in upd:
            new = str(upd["narration"]).strip()[:1200]
            if new != s["narration"] and s.get("audio"):
                s["audio"]["stale"] = True   # 原稿が変わったので録り直し推奨
            s["narration"] = new
        if "material_ids" in upd:
            s["material_ids"] = [str(x) for x in upd["material_ids"]][:3]
    for i, upd in (data.get("shorts") or {}).items():
        try:
            sh = script["shorts"][int(i)]
        except (ValueError, IndexError):
            continue
        for k in ("title", "hook", "caption"):
            if k in upd:
                sh[k] = str(upd[k])[:300]
    script["updated_at"] = M.now_iso()
    store.put_json(script_key(pid), script)
    return script


def _set_status(store: Storage, project: dict, status: str) -> None:
    if M.STATUSES.index(status) > M.STATUSES.index(project.get("status", "未着手")):
        project["status"] = status
        project["updated_at"] = M.now_iso()
        store.put_json(f"projects/{project['id']}/project.json", project)


def set_status(store: Storage, pid: str, status: str, *, force: bool = False) -> None:
    p = M.get_project(store, pid)
    if not p:
        return
    if force:
        p["status"] = status
        p["updated_at"] = M.now_iso()
        store.put_json(f"projects/{pid}/project.json", p)
    else:
        _set_status(store, p, status)
