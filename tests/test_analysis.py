import io
import subprocess

import pytest
from PIL import Image

from app import create_app
from app import analysis as A


def fake_classifier(calls):
    """AIの代わり。運営者の分類ヒントをそのまま返す。"""
    steps = {"before": "施術前の状態", "during": "根元塗布", "after": "仕上がり", "chemical": "薬剤・道具"}

    def clf(frames, ctx):
        calls.append((len(frames), ctx))
        cat = ctx["category_hint"] if ctx["category_hint"] in steps else "other"
        return A.normalize({"category": cat, "confidence": 0.9, "process_step": steps.get(cat, "その他"),
                            "description": f"{cat}の素材", "face_visible": False, "best_frame": 9})
    return clf


@pytest.fixture
def env(tmp_path):
    calls = []
    app = create_app({"SECRET_KEY": "t", "LOCAL_STORAGE_DIR": str(tmp_path / "store"),
                      "APP_PASSWORD": "", "CLASSIFIER": fake_classifier(calls)})
    return app.test_client(), tmp_path, calls


def _video(path):
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=540x960:rate=30",
                    "-t", "2", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


def _jpg():
    buf = io.BytesIO()
    Image.new("RGB", (600, 800), (200, 190, 180)).save(buf, "JPEG")
    return buf.getvalue()


def _upload(client, pid, name, data, category, customer="C-001"):
    r = client.post(f"/api/projects/{pid}/uploads", json={
        "files": [{"name": name, "size": len(data)}], "category_hint": category,
        "customer_code": customer, "consent": {"confirmed": True, "note": "同意書あり"}})
    item = r.get_json()["items"][0]
    client.put(item["upload"]["url"], data=io.BytesIO(data))
    client.post(f"/api/projects/{pid}/materials/{item['material_id']}/complete")
    return item["material_id"]


def _project(client):
    r = client.post("/projects", data={"title": "ブリーチに頼らない脱白髪染めの可能性",
                                        "theme": "脱白髪染め", "pillar": "HAIR TRANSFORMATION"})
    return r.headers["Location"].rsplit("/", 1)[-1]


def test_analyze_and_organize(env):
    client, tmp, calls = env
    pid = _project(client)
    video = _video(tmp / "v.MOV")
    after = _upload(client, pid, "after.MOV", video, "after")
    before = _upload(client, pid, "before.JPG", _jpg(), "before")
    during = _upload(client, pid, "during.MOV", video, "during")

    for mid in (after, before, during):
        r = client.post(f"/api/projects/{pid}/materials/{mid}/analyze")
        assert r.status_code == 200, r.get_json()

    # 動画は4コマ、写真は1コマをAIに渡している。テーマも渡っている
    assert sorted(n for n, _ in calls) == [1, 4, 4]
    assert all(ctx["theme"] == "脱白髪染め" for _, ctx in calls)

    page = client.get(f"/projects/{pid}/timeline").get_data(as_text=True)
    # 工程順: ビフォー → 施術中 → アフター
    assert page.index("before.JPG") < page.index("during.MOV") < page.index("after.MOV")
    assert "BEFORE" in page and "AFTER" in page
    assert "確認が必要なこと" not in page

    # プロジェクトのステータスが進む
    assert "素材解析中" in client.get("/").get_data(as_text=True)


def test_manual_override_and_exclude(env):
    client, tmp, _ = env
    pid = _project(client)
    mid = _upload(client, pid, "x.JPG", _jpg(), "unknown")
    client.post(f"/api/projects/{pid}/materials/{mid}/analyze")
    r = client.post(f"/api/projects/{pid}/materials/{mid}/update",
                    json={"category": "after", "process_step": "仕上がり"})
    assert r.status_code == 200
    page = client.get(f"/projects/{pid}/timeline").get_data(as_text=True)
    assert "ビフォーがありません" in page  # アフターだけなので警告
    client.post(f"/api/projects/{pid}/materials/{mid}/update", json={"excluded": True})
    page = client.get(f"/projects/{pid}/timeline").get_data(as_text=True)
    assert "x.JPG" not in page.split("動画の並び")[1]

    bad = client.post(f"/api/projects/{pid}/materials/{mid}/update", json={"category": "nope"})
    assert bad.status_code == 400


def test_face_warning():
    m = {"status": "uploaded", "consent": {"confirmed": True}, "original_name": "a.MOV",
         "ai": {"category": "after", "face_visible": True, "confidence": 0.9}, "category_ai": "after"}
    org = A.organize([m])
    assert any("顔" in w for w in org["warnings"])


def test_no_api_key_gives_clear_error(tmp_path):
    app = create_app({"SECRET_KEY": "t", "LOCAL_STORAGE_DIR": str(tmp_path), "APP_PASSWORD": "",
                      "ANTHROPIC_API_KEY": ""})
    r = app.test_client().post("/api/projects/x/materials/y/analyze")
    assert r.status_code == 400 and "ANTHROPIC_API_KEY" in r.get_json()["error"]


def test_parse_and_normalize_are_strict():
    r = A.parse_result('結果です\n{"category":"BEFORE","confidence":"1.7","process_step":"謎",'
                       '"usable_for":["長尺","テレビ"],"face_visible":1}')
    assert r["category"] == "before"
    assert r["confidence"] == 1.0
    assert r["process_step"] == "その他"
    assert r["usable_for"] == ["長尺"]
    assert r["face_visible"] is True
    with pytest.raises(A.AnalysisError):
        A.parse_result("JSONなし")


def test_prompt_forbids_guessing_chemicals():
    p = A.build_prompt({"theme": "脱白髪染め", "category_hint": "chemical", "kind": "image"}, 1)
    assert "推測しない" in p and "脱白髪染め" in p
