import datetime as dt
import io
import subprocess
from urllib.parse import urlsplit

import pytest

from app import create_app
from app.storage.sigv4 import presign_url


def test_sigv4_matches_aws_documented_example():
    # AWSドキュメントの署名付きURLの公式例と一致することを確認
    url = presign_url(
        method="GET", host="examplebucket.s3.amazonaws.com", path="/test.txt",
        access_key="AKIAIOSFODNN7EXAMPLE",
        secret_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        region="us-east-1", expires=86400,
        now=dt.datetime(2013, 5, 24, tzinfo=dt.timezone.utc),
    )
    assert url.endswith(
        "X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"
    )


@pytest.fixture
def client(tmp_path):
    app = create_app({"SECRET_KEY": "test", "STORAGE_BACKEND": "local",
                      "LOCAL_STORAGE_DIR": str(tmp_path), "APP_PASSWORD": ""})
    return app.test_client()


def _project(client):
    r = client.post("/projects", data={"title": "テスト", "theme": "ブリーチレスカラー",
                                        "pillar": "HAIR TRANSFORMATION"})
    assert r.status_code == 302
    return r.headers["Location"].rsplit("/", 1)[-1]


def test_upload_requires_consent(client):
    pid = _project(client)
    body = {"files": [{"name": "IMG_0001.MOV", "size": 10}], "consent": {"confirmed": False}}
    r = client.post(f"/api/projects/{pid}/uploads", json=body)
    assert r.status_code == 400
    assert "同意" in r.get_json()["error"]

    body["consent"] = {"confirmed": True, "note": ""}
    assert client.post(f"/api/projects/{pid}/uploads", json=body).status_code == 400


def test_rejects_unknown_file_type(client):
    pid = _project(client)
    body = {"files": [{"name": "a.exe", "size": 10}], "consent": {"confirmed": True, "note": "同意書あり"}}
    assert client.post(f"/api/projects/{pid}/uploads", json=body).status_code == 400


def test_full_upload_flow_with_real_video(client, tmp_path):
    # iPhoneの縦動画を想定したテスト動画を作る
    src = tmp_path / "IMG_0001.MOV"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1080x1920:rate=30",
                    "-t", "2", "-pix_fmt", "yuv420p", str(src)], check=True)
    data = src.read_bytes()

    pid = _project(client)
    r = client.post(f"/api/projects/{pid}/uploads", json={
        "files": [{"name": "IMG_0001.MOV", "size": len(data)}],
        "category_hint": "before",
        "consent": {"confirmed": True, "note": "2026/12/01 同意書あり"},
    })
    assert r.status_code == 200, r.get_json()
    item = r.get_json()["items"][0]

    # 署名なし・改ざんは拒否
    path = urlsplit(item["upload"]["url"]).path
    assert client.put(path, data=b"x").status_code == 403

    up = client.put(item["upload"]["url"], data=io.BytesIO(data))
    assert up.status_code == 200

    c = client.post(f"/api/projects/{pid}/materials/{item['material_id']}/complete")
    m = c.get_json()["material"]
    assert m["status"] == "uploaded"
    assert m["consent"]["confirmed"] is True
    assert m["probe"]["orientation"] == "縦"
    assert m["probe"]["duration"] == pytest.approx(2, abs=0.2)

    page = client.get(f"/projects/{pid}")
    assert "IMG_0001.MOV" in page.get_data(as_text=True)


def test_password_protects_pages(tmp_path):
    app = create_app({"SECRET_KEY": "t", "LOCAL_STORAGE_DIR": str(tmp_path), "APP_PASSWORD": "pw"})
    c = app.test_client()
    assert c.get("/").status_code == 401
    import base64
    ok = c.get("/", headers={"Authorization": "Basic " + base64.b64encode(b"u:pw").decode()})
    assert ok.status_code == 200


def test_settings_check_page(client):
    assert client.get("/settings").status_code == 200
    r = client.post("/api/settings/check").get_json()
    assert r["storage"]["ok"] is False and "ローカル" in r["storage"]["detail"]   # 本番はR2にする
    assert r["claude"]["ok"] is False and "ANTHROPIC_API_KEY" in r["claude"]["detail"]
    assert r["editor"]["ok"] is True
    t = client.post("/api/settings/upload-test").get_json()
    assert client.put(t["upload"]["url"], data=b"ok").status_code == 200
    assert client.post("/api/settings/upload-test/done/" + t["key"]).get_json()["ok"] is True
    assert client.post("/api/settings/upload-test/done/projects/x").status_code == 400
