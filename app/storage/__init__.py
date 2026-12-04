from __future__ import annotations

import os

from .base import Storage
from .local import LocalStorage
from .r2 import R2Storage


def make_storage(cfg: dict) -> Storage:
    backend = cfg.get("STORAGE_BACKEND", "local")
    if backend == "r2":
        missing = [k for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
                   if not cfg.get(k)]
        if missing:
            raise RuntimeError("R2の設定が足りません: " + ", ".join(missing))
        return R2Storage(cfg["R2_ACCOUNT_ID"], cfg["R2_ACCESS_KEY_ID"],
                         cfg["R2_SECRET_ACCESS_KEY"], cfg["R2_BUCKET"], cfg.get("R2_ENDPOINT"))
    return LocalStorage(cfg.get("LOCAL_STORAGE_DIR", os.path.abspath("data")), cfg["SECRET_KEY"])


__all__ = ["Storage", "LocalStorage", "R2Storage", "make_storage"]
