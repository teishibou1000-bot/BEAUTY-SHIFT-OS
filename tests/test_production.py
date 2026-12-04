"""台本 → 録音 → 編集 → 確認 の通しテスト(AIは差し替え、FFmpegは本物)。"""
import io
import subprocess

import pytest
from PIL import Image

from app import create_app
from app import analysis as A
from app import render as R
from app import script_gen as S


def clf(frames, ctx):
    cat = ctx["category_hint"] if ctx["category_hint"] in ("before", "during", "after") else "other"
    return A.normalize({"category": cat, "confidence": 0.9, "process_step": "その他", "best_frame": 0})


def writer_for(calls):
    def write(prompt):
        calls.append(prompt)
        ids = [ln.split('"id": "')[1].split('"')[0] for ln in prompt.splitlines() if '"id": "' in ln]
        return {
            "youtube_title": "白髪を隠さない選択",
            "thumbnail_text": "白髪を\\n活かす。",
            "description": "説明。施術結果には個人差があります。",
            "hashtags": ["脱白髪染め", "#白髪ぼかし"],
            "sections": [
                {"id": "s1", "part": "hook", "heading": "白髪は隠すだけ？", "narration": "白髪は隠すもの。そう思っていませんか。",
                 "material_ids": ids[:1]},
                {"id": "s2", "part": "before_after", "heading": "仕上がり", "narration": "仕上がりです。白髪がなじみました。",
                 "material_ids": ids[1:] + ["存在しないID"]},
            ],
            "shorts": [{"title": "白髪を活かす", "hook": "隠さなくていい", "section_ids": ["s1", "s2"]},
                       {"title": "仕上がり", "hook": "この仕上がり", "section_ids": ["s2", "x"]},
                       {"title": "空", "hook": "", "section_ids": ["nope"]}],
        }
    return write


@pytest.fixture
def env(tmp_path):
    calls = []
    app = create_app({"SECRET_KEY": "t", "LOCAL_STORAGE_DIR": str(tmp_path / "s"), "APP_PASSWORD": "",
                      "CLASSIFIER": clf, "SCRIPT_WRITER": writer_for(calls), "RENDER_SYNC": True})
    return app.test_client(), tmp_path, calls


def _upload(c, pid, name, data, cat):
    r = c.post(f"/api/projects/{pid}/uploads", json={
        "files": [{"name": name, "size": len(data)}], "category_hint": cat, "customer_code": "C-1",
        "consent": {"confirmed": True, "note": "同意書"}})
    it = r.get_json()["items"][0]
    c.put(it["upload"]["url"], data=io.BytesIO(data))
    c.post(f"/api/projects/{pid}/materials/{it['material_id']}/complete")
    c.post(f"/api/projects/{pid}/materials/{it['material_id']}/analyze")
    return it["material_id"]


def test_full_production_flow(env):
    c, tmp, calls = env
    r = c.post("/projects", data={"title": "ブリーチに頼らない脱白髪染めの可能性", "theme": "脱白髪染め",
                                   "pillar": "HAIR TRANSFORMATION"})
    pid = r.headers["Location"].rsplit("/", 1)[-1]

    img = io.BytesIO()
    Image.new("RGB", (600, 800), (150, 140, 130)).save(img, "JPEG")
    vid = tmp / "v.mov"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=360x640:rate=30", "-t", "3",
                    "-pix_fmt", "yuv420p", str(vid)], check=True)
    _upload(c, pid, "before.JPG", img.getvalue(), "before")
    _upload(c, pid, "after.MOV", vid.read_bytes(), "after")

    # 施術メモ → 台本生成(メモがプロンプトに入り、薬剤情報の創作禁止も入っている)
    c.post(f"/projects/{pid}/facts", data={"facts": "薬剤: テスト用カラー剤"})
    assert c.post(f"/api/projects/{pid}/script/generate").status_code == 200
    assert "薬剤: テスト用カラー剤" in calls[0] and "使用禁止" in calls[0]
    sc = S.get_script(c.application.extensions["storage"], pid)
    assert len(sc["shorts"]) == 2                      # 存在しないセクションだけのショートは除外
    assert "存在しないID" not in sc["sections"][1]["material_ids"]
    assert sc["hashtags"][0] == "#脱白髪染め"
    page = c.get(f"/projects/{pid}/script").get_data(as_text=True)
    assert "白髪は隠すもの" in page

    # 台本の手直し
    assert c.post(f"/api/projects/{pid}/script", json={
        "sections": {"s2": {"narration": "仕上がりです。白髪が自然になじみました。"}}}).status_code == 200

    # 録音(iPhoneのSafariと同じ audio/mp4)
    for sid, d in (("s1", 3), ("s2", 3)):
        a = tmp / f"{sid}.m4a"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=300:d={d}", "-c:a", "aac",
                        str(a)], check=True)
        r = c.post(f"/api/projects/{pid}/narration/{sid}", data=a.read_bytes(),
                   headers={"Content-Type": "audio/mp4"})
        assert r.status_code == 200, r.get_json()
    assert "音声完成" in c.get("/").get_data(as_text=True)
    bad = c.post(f"/api/projects/{pid}/narration/s1", data=b"xx", headers={"Content-Type": "text/plain"})
    assert bad.status_code == 400

    # クラウド編集(テストでは同期実行)
    r = c.post(f"/api/projects/{pid}/render")
    assert r.status_code == 200, r.get_json()
    st = c.get(f"/api/projects/{pid}/render").get_json()
    assert st["state"] == "done", st
    store = c.application.extensions["storage"]
    out = R.get_status(store, pid)["outputs"]
    assert out["draft"] is False

    def probe(key):
        p = store.local_path(key)
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height", "-of", "csv=p=0", p], capture_output=True, text=True)
        return r.stdout.strip(), R.media_duration(p)

    size, dur = probe(out["long"]["key"])
    assert size == "1920,1080"
    assert dur == pytest.approx(R.TITLE_SEC + R.END_SEC + 2 * (R.LEAD + 3 + R.TAIL), abs=0.6)
    for sh in out["shorts"]:
        size, dur = probe(sh["key"])
        assert size == "1080,1920" and dur <= 60
    with Image.open(store.local_path(out["thumbnail"]["key"])) as im:
        assert im.size == (1280, 720)

    page = c.get(f"/projects/{pid}/render").get_data(as_text=True)
    assert "長尺 v1" in page and "白髪を隠さない選択" in page and "dl=" in page

    # 確認前は投稿済みにできない
    assert c.post(f"/api/projects/{pid}/review", json={"posted": True}).status_code == 400
    c.post(f"/api/projects/{pid}/review", json={"approved": True})
    assert c.post(f"/api/projects/{pid}/review", json={"posted": True}).get_json()["status"] == "投稿済み"


def test_short_is_capped_at_60s():
    parts = [R.Part({"id": "a", "narration": "あ" * 10}, None, 40, 41), R.Part({"id": "b", "narration": "い"}, None, 40, 41)]
    # 実際の切り詰めは build_video 内。ここでは上限値の確認だけ
    assert R.SHORT_MAX < 60 and sum(p.dur for p in parts) > 60


def test_subtitle_chunks_are_short_enough():
    t = "今日は、ブリーチに頼らずに白髪を活かす方法をお見せします。ここで大切なのは、白髪を全部消そうとしないこと。"
    for c in R.chunk_text(t, 26):
        assert len(c) <= 26
    assert "お\n見" not in R.two_lines("白髪を活かす方法をお見せします。", 13)


def test_script_check_flags_long_shorts():
    sc = S.normalize({"sections": [{"id": "s1", "narration": "あ" * 400}],
                      "shorts": [{"section_ids": ["s1"]}]}, set())
    notes = S.check(sc)
    assert any("60秒" in n for n in notes) and any("ショート案が1本" in n for n in notes)
