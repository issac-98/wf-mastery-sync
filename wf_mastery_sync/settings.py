"""프로그램 설정 (화면 테마 등). 저장: %APPDATA%\\wf-mastery-sync\\settings.json

화면 주소(포트)가 실행할 때마다 바뀌어서 브라우저 저장소에는 남지 않으므로, 설정은 여기에 둔다.
"""
from __future__ import annotations

import json
import threading

from . import paths

THEMES = ("auto", "light", "dark")
DEFAULTS = {"theme": "auto", "popup": True, "newsSeen": ""}  # popup: 커뮤니티 새 알림을 윈도우 알림으로, newsSeen: 본 업데이트 소식 버전
_lock = threading.Lock()


def _file():
    return paths.user_dir() / "settings.json"


def load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    out = dict(DEFAULTS)
    if d.get("theme") in THEMES:
        out["theme"] = d["theme"]
    if isinstance(d.get("popup"), bool):
        out["popup"] = d["popup"]
    if isinstance(d.get("newsSeen"), str):
        out["newsSeen"] = d["newsSeen"][:20]
    return out


def update(change: dict) -> dict:
    with _lock:
        cur = load()
        if "theme" in change:
            if change["theme"] not in THEMES:
                raise ValueError("알 수 없는 테마입니다")
            cur["theme"] = change["theme"]
        if "popup" in change:
            cur["popup"] = bool(change["popup"])
        if "newsSeen" in change:
            cur["newsSeen"] = str(change["newsSeen"] or "")[:20]
        tmp = _file().with_suffix(".tmp")
        tmp.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_file())
    return cur
