from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class Storage(ABC):
    """素材・メタデータの保存先。ローカルとクラウド(R2)を同じ形で扱う。"""

    name = "base"

    @abstractmethod
    def put_json(self, key: str, obj: Any) -> None: ...

    @abstractmethod
    def get_json(self, key: str) -> Any | None: ...

    @abstractmethod
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def get_bytes(self, key: str) -> bytes | None: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    def fetch_to_file(self, key: str, dest: str) -> str:
        """解析のために元ファイルを手元に置く。ローカル保存ならそのままのパスを返す。"""
        p = self.local_path(key)
        if p:
            return p
        data = self.get_bytes(key)
        if data is None:
            raise FileNotFoundError(key)
        with open(dest, "wb") as f:
            f.write(data)
        return dest

    @abstractmethod
    def list_keys(self, prefix: str) -> list[str]: ...

    @abstractmethod
    def size(self, key: str) -> int | None:
        """オブジェクトのバイト数。存在しなければ None。"""

    @abstractmethod
    def create_upload(self, key: str, content_type: str) -> dict:
        """ブラウザが直接ファイルを送るための {url, method, headers} を返す。"""

    @abstractmethod
    def download_url(self, key: str, expires: int = 3600, filename: str | None = None) -> str:
        """filename を渡すと「保存」用(ダウンロード)のURLになる。"""

    def local_path(self, key: str) -> str | None:
        """ローカルにファイルがある場合のみパスを返す(解析処理用)。"""
        return None
