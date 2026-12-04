from __future__ import annotations

import json
import re
from typing import Any

import requests

from .base import Storage
from .sigv4 import presign_url, sign_headers


class R2Storage(Storage):
    """Cloudflare R2(S3互換)。大容量の動画・写真の保存先。

    ブラウザ(iPhoneのSafari含む)から署名付きURLでR2へ直接アップロードするため、
    アプリのサーバーを動画データが通らない。
    """

    name = "r2"
    region = "auto"

    def __init__(self, account_id: str, access_key: str, secret_key: str, bucket: str,
                 endpoint: str | None = None):
        self.host = (endpoint or f"{account_id}.r2.cloudflarestorage.com").replace("https://", "").rstrip("/")
        self.access_key = access_key
        self.secret_key = secret_key
        self.bucket = bucket

    def _path(self, key: str = "") -> str:
        return f"/{self.bucket}/{key}" if key else f"/{self.bucket}"

    def _request(self, method: str, key: str = "", *, query=None, body: bytes = b"",
                 headers=None) -> requests.Response:
        path = self._path(key)
        signed = sign_headers(
            method=method, host=self.host, path=path, access_key=self.access_key,
            secret_key=self.secret_key, region=self.region, query=query, body=body,
            headers=headers,
        )
        from .sigv4 import _canonical_query, _uri_encode_path
        url = f"https://{self.host}{_uri_encode_path(path)}"
        if query:
            url += "?" + _canonical_query(query)
        return requests.request(method, url, data=body or None, headers=signed, timeout=30)

    def put_json(self, key: str, obj: Any) -> None:
        body = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        r = self._request("PUT", key, body=body,
                          headers={"content-type": "application/json; charset=utf-8"})
        r.raise_for_status()

    def get_json(self, key: str) -> Any | None:
        r = self._request("GET", key)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        r = self._request("PUT", key, body=data, headers={"content-type": content_type})
        r.raise_for_status()

    def get_bytes(self, key: str) -> bytes | None:
        # 大きな動画も扱うので署名付きURLからストリームで取得
        r = requests.get(self.download_url(key, 600), timeout=600)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.content

    def delete(self, key: str) -> None:
        r = self._request("DELETE", key)
        if r.status_code not in (200, 204, 404):
            r.raise_for_status()

    def list_keys(self, prefix: str) -> list[str]:
        keys: list[str] = []
        token = None
        while True:
            q = {"list-type": "2", "prefix": prefix}
            if token:
                q["continuation-token"] = token
            r = self._request("GET", query=q)
            r.raise_for_status()
            keys += re.findall(r"<Key>(.*?)</Key>", r.text)
            m = re.search(r"<NextContinuationToken>(.*?)</NextContinuationToken>", r.text)
            if not m:
                break
            token = m.group(1)
        return sorted(keys)

    def size(self, key: str) -> int | None:
        r = self._request("HEAD", key)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return int(r.headers.get("Content-Length", 0))

    def create_upload(self, key: str, content_type: str) -> dict:
        url = presign_url(method="PUT", host=self.host, path=self._path(key),
                          access_key=self.access_key, secret_key=self.secret_key,
                          region=self.region, expires=3600)
        return {"url": url, "method": "PUT", "headers": {"Content-Type": content_type}}

    def download_url(self, key: str, expires: int = 3600, filename: str | None = None) -> str:
        extra = None
        if filename:
            from urllib.parse import quote
            extra = {"response-content-disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
        return presign_url(method="GET", host=self.host, path=self._path(key),
                           access_key=self.access_key, secret_key=self.secret_key,
                           region=self.region, expires=expires, extra_query=extra)
