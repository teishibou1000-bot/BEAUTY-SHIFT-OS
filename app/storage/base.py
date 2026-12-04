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
    def list_keys(self, prefix: str) -> list[str]: ...

    @abstractmethod
    def size(self, key: str) -> int | None:
        """オブジェクトのバイト数。存在しなければ None。"""

    @abstractmethod
    def create_upload(self, key: str, content_type: str) -> dict:
        """ブラウザが直接ファイルを送るための {url, method, headers} を返す。"""

    @abstractmethod
    def download_url(self, key: str, expires: int = 3600) -> str: ...

    def local_path(self, key: str) -> str | None:
        """ローカルにファイルがある場合のみパスを返す(解析処理用)。"""
        return None
