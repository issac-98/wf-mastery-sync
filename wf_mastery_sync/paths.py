"""파일 위치. 파이썬으로 실행할 때와 exe(PyInstaller)로 실행할 때 모두 같은 규칙을 쓴다."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _package_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)  # exe 실행 시 임시로 풀린 폴더
    if meipass:
        return Path(meipass) / "wf_mastery_sync"
    return Path(__file__).resolve().parent


PACKAGE_DIR = _package_dir()
DATA_DIR = PACKAGE_DIR / "data"
BUNDLED_CATALOG = DATA_DIR / "weapons_catalog.json"
ICON_FILE = DATA_DIR / "app.ico"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def user_dir() -> Path:
    """설정·캐시·업데이트한 무기 목록을 두는 곳: %APPDATA%\\wf-mastery-sync"""
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / "wf-mastery-sync"
    (d / "cache").mkdir(parents=True, exist_ok=True)
    return d


def cache_dir() -> Path:
    return user_dir() / "cache"


def user_catalog() -> Path:
    return user_dir() / "weapons_catalog.json"


def user_aliases() -> Path:
    return user_dir() / "aliases.json"


def error_log() -> Path:
    return user_dir() / "error.log"


def documents_dir() -> Path:
    """'문서' 폴더 (OneDrive로 옮겨진 경우도 윈도우에 물어봐서 찾는다)."""
    if sys.platform == "win32":
        try:
            import ctypes

            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:  # 5 = CSIDL_PERSONAL
                return Path(buf.value)
        except Exception:  # noqa: BLE001
            pass
    d = Path.home() / "Documents"
    return d if d.is_dir() else Path.home()
