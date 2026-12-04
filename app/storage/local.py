from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .base import Storage


class LocalStorage(Storage):
    """開発・動作確認用。本番はR2を使う。"""

    name = "local"

    def __init__(self, root: str, secret: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.secret = secret.encode("utf-8")

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("invalid key")
        return p

    def put_json(self, key: str, obj: Any) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(p)

    def get_json(self, key: str) -> Any | None:
        p = self._path(key)
        if not p.exists():
            return None
        return json.loads(p.read_text("utf-8"))

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get_bytes(self, key: str) -> bytes | None:
        p = self._path(key)
        return p.read_bytes() if p.exists() else None

    def delete(self, key: str) -> None:
        p = self._path(key)
        if p.exists():
            p.unlink()

    def list_keys(self, prefix: str) -> list[str]:
        base = self._path(prefix) if prefix else self.root
        if not base.exists():
            return []
        return sorted(
            str(p.relative_to(self.root)).replace(os.sep, "/")
            for p in base.rglob("*")
            if p.is_file() and not p.name.endswith(".tmp")
        )

    def size(self, key: str) -> int | None:
        p = self._path(key)
        return p.stat().st_size if p.exists() else None

    # --- 署名付きアップロード(ローカル版) ---
    def sign(self, key: str, exp: int) -> str:
        return hmac.new(self.secret, f"{key}:{exp}".encode(), hashlib.sha256).hexdigest()

    def verify(self, key: str, exp: int, sig: str) -> bool:
        return exp >= int(time.time()) and hmac.compare_digest(self.sign(key, exp), sig)

    def create_upload(self, key: str, content_type: str) -> dict:
        exp = int(time.time()) + 3600
        url = f"/api/local-upload/{quote(key)}?exp={exp}&sig={self.sign(key, exp)}"
        return {"url": url, "method": "PUT", "headers": {"Content-Type": content_type}}

    def write_stream(self, key: str, stream, chunk: int = 1024 * 1024) -> int:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        total = 0
        with open(tmp, "wb") as f:
            while True:
                buf = stream.read(chunk)
                if not buf:
                    break
                f.write(buf)
                total += len(buf)
        tmp.replace(p)
        return total

    def download_url(self, key: str, expires: int = 3600, filename: str | None = None) -> str:
        exp = int(time.time()) + expires
        url = f"/media/{quote(key)}?exp={exp}&sig={self.sign(key, exp)}"
        if filename:
            url += "&dl=" + quote(filename)
        return url

    def local_path(self, key: str) -> str | None:
        p = self._path(key)
        return str(p) if p.exists() else None
