"""R2の接続確認: python scripts/check_r2.py

.env の設定でR2に小さなファイルを書き込み→読み出し→一覧→削除する。
キーの値は表示しない。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.envfile import load_dotenv  # noqa: E402

load_dotenv()

from app import load_config  # noqa: E402
from app.storage import R2Storage, make_storage  # noqa: E402


def main() -> int:
    cfg = load_config()
    cfg["STORAGE_BACKEND"] = "r2"
    cfg["SECRET_KEY"] = cfg["SECRET_KEY"] or "check"
    try:
        s = make_storage(cfg)
    except RuntimeError as e:
        print("設定エラー:", e)
        return 1
    assert isinstance(s, R2Storage)
    key = f"_healthcheck/{int(time.time())}.json"
    steps = [
        ("書き込み", lambda: s.put_json(key, {"ok": True})),
        ("読み出し", lambda: s.get_json(key) == {"ok": True} or (_ for _ in ()).throw(RuntimeError("内容が一致しません"))),
        ("一覧", lambda: key in s.list_keys("_healthcheck/") or (_ for _ in ()).throw(RuntimeError("一覧に出ません"))),
        ("削除", lambda: s.delete(key)),
    ]
    for name, fn in steps:
        try:
            fn()
            print(f"  {name}: OK")
        except Exception as e:  # noqa: BLE001
            print(f"  {name}: 失敗 ({str(e)[:200]})")
            return 1
    print("R2 接続OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
