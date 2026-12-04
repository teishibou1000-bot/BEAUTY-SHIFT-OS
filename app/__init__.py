from __future__ import annotations

import base64
import hmac
import os

from flask import Flask, Response, request

from .storage import make_storage


def load_config() -> dict:
    cfg = {
        "SECRET_KEY": os.environ.get("SECRET_KEY", ""),
        "APP_PASSWORD": os.environ.get("APP_PASSWORD", ""),
        "STORAGE_BACKEND": os.environ.get("STORAGE_BACKEND", "local"),
        "LOCAL_STORAGE_DIR": os.environ.get("LOCAL_STORAGE_DIR", os.path.abspath("data")),
        "R2_ACCOUNT_ID": os.environ.get("R2_ACCOUNT_ID", ""),
        "R2_ACCESS_KEY_ID": os.environ.get("R2_ACCESS_KEY_ID", ""),
        "R2_SECRET_ACCESS_KEY": os.environ.get("R2_SECRET_ACCESS_KEY", ""),
        "R2_BUCKET": os.environ.get("R2_BUCKET", ""),
        "R2_ENDPOINT": os.environ.get("R2_ENDPOINT", ""),
        "MAX_UPLOAD_MB": int(os.environ.get("MAX_UPLOAD_MB", "4096")),
        "ANTHROPIC_API_KEY": os.environ.get("ANTHROPIC_API_KEY", ""),
        "ANALYSIS_MODEL": os.environ.get("ANALYSIS_MODEL", "claude-sonnet-5-5"),
        "SCRIPT_MODEL": os.environ.get("SCRIPT_MODEL", "claude-opus-5-5"),
    }
    return cfg


def create_app(overrides: dict | None = None) -> Flask:
    cfg = load_config()
    cfg.update(overrides or {})
    if not cfg["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY を環境変数で設定してください(.env.example 参照)")

    app = Flask(__name__)
    app.config.update(cfg)
    app.config["MAX_CONTENT_LENGTH"] = cfg["MAX_UPLOAD_MB"] * 1024 * 1024
    app.extensions["storage"] = make_storage(cfg)

    # 素材解析AI。テストでは CLASSIFIER を差し替える
    from .analysis import claude_classifier
    if cfg.get("CLASSIFIER"):
        app.extensions["classifier"] = cfg["CLASSIFIER"]
    elif cfg["ANTHROPIC_API_KEY"]:
        app.extensions["classifier"] = claude_classifier(cfg["ANTHROPIC_API_KEY"], cfg["ANALYSIS_MODEL"])
    else:
        app.extensions["classifier"] = None

    # 台本生成AI。テストでは SCRIPT_WRITER を差し替える
    from .script_gen import claude_writer
    if cfg.get("SCRIPT_WRITER"):
        app.extensions["script_writer"] = cfg["SCRIPT_WRITER"]
    elif cfg["ANTHROPIC_API_KEY"]:
        app.extensions["script_writer"] = claude_writer(cfg["ANTHROPIC_API_KEY"], cfg["SCRIPT_MODEL"])
    else:
        app.extensions["script_writer"] = None

    @app.before_request
    def _auth():
        # 署名付きのローカルアップロード/閲覧はパスワード不要(署名で守る)
        if request.path.startswith(("/api/local-upload/", "/media/", "/static/")):
            return None
        pw = app.config["APP_PASSWORD"]
        if not pw:
            return None
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Basic "):
            try:
                _, given = base64.b64decode(auth[6:]).decode().split(":", 1)
                if hmac.compare_digest(given, pw):
                    return None
            except Exception:
                pass
        return Response("ログインが必要です", 401, {"WWW-Authenticate": 'Basic realm="BEAUTY SHIFT"'})

    from .routes import bp
    from . import production  # noqa: F401  台本・録音・編集・確認の画面
    from . import health  # noqa: F401  設定チェック
    app.register_blueprint(bp)
    return app
