"""EE.log(게임 로그)에서 계정 ID를 찾는다. PC(스팀) 전용."""
from __future__ import annotations

import os
import re
from pathlib import Path

# 예: "... Sys [Info]: Logged in 닉네임 (0123456789abcdef01234567)"
_LOGIN_RE = re.compile(r"Logged in\s+(.*?)\s*\(([0-9a-fA-F]{24})\)")
_ID_RE = re.compile(r"\b([0-9a-fA-F]{24})\b")


def default_log_path() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "Warframe" / "EE.log"


def find_account_id(log_path: Path | None = None) -> tuple[str, str] | None:
    """(계정 ID, 닉네임)을 돌려준다. 못 찾으면 None.

    로그인 줄이 여러 번 있으면 가장 마지막 줄을 쓴다.
    """
    path = Path(log_path) if log_path else default_log_path()
    if not path.exists():
        return None
    found = None
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if "Logged in" not in line:
                continue
            m = _LOGIN_RE.search(line)
            if m:
                found = (m.group(2).lower(), m.group(1).strip())
                continue
            m = _ID_RE.search(line)
            if m:
                found = (m.group(1).lower(), "")
    return found


def is_valid_account_id(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-fA-F]{24}", (value or "").strip()))
