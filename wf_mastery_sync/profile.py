"""DE 공개 프로필 데이터 가져오기와 해석.

주의: 비공식 엔드포인트다. 요청을 많이 보내거나 잘못된 ID로 반복 요청하면
IP가 일시 차단되어 게임 접속까지 막힐 수 있다고 알려져 있다.
그래서 이 모듈은 요청 사이에 대기 시간(쿨다운)을 강제하고, 받은 결과를 저장해 재사용한다.
"""
from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import __version__, net, paths

PROFILE_URL = "https://api.warframe.com/cdn/getProfileViewingData.php?playerId={id}"
COOLDOWN_SECONDS = 30 * 60
USER_AGENT = f"wf-mastery-sync/{__version__}"

# ProfileError.kind
BLOCKED = "blocked"        # 403/429: 요청 제한
NOT_FOUND = "not_found"    # 결과 없음: 계정 ID가 틀렸을 가능성
NETWORK = "network"        # 인터넷 연결 문제
FORMAT = "format"          # 프로필 형식이 아님
OTHER = "other"


class ProfileError(Exception):
    def __init__(self, message: str, kind: str = OTHER, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


class CooldownError(ProfileError):
    def __init__(self, remaining: int):
        self.remaining = remaining
        super().__init__(f"마지막 요청 후 대기 시간이 남았습니다. {remaining // 60}분 {remaining % 60}초 뒤에 다시 시도하세요.", BLOCKED)


@dataclass
class Profile:
    display_name: str
    mastery_rank: int
    xp: dict[str, int] = field(default_factory=dict)  # uniqueName(소문자) -> 누적 경험치
    challenges: dict[str, int] = field(default_factory=dict)  # 도전 과제 이름 -> 진행도 (아너리아 자동 체크, honoria.py)
    missions: dict[str, int] = field(default_factory=dict)  # 완료한 노드 태그 -> 1(강철의 길까지) / 0 (마스터리 XP, mxp.py)
    skills: dict[str, int] = field(default_factory=dict)  # 인트린직 LPS_… -> 랭크 (mxp.py)

    def xp_for(self, unique_names: list[str]) -> int:
        return max((self.xp.get(u.lower(), 0) for u in unique_names), default=0)


# ---------------------------------------------------------------- 설정 파일

def state_dir() -> Path:
    return paths.user_dir()


def _state_file() -> Path:
    return state_dir() / "state.json"


def load_state() -> dict:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    _state_file().write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def cooldown_remaining() -> int:
    """다음 요청까지 남은 초 (0이면 바로 요청 가능)."""
    last = load_state().get("last_fetch", {})
    return max(0, int(last.get("time", 0) + COOLDOWN_SECONDS - time.time()))


def last_cache(account_id: str | None = None) -> Path | None:
    """마지막으로 받은 프로필 원문. account_id를 주면 그 계정 것일 때만."""
    last = load_state().get("last_fetch", {})
    if account_id and last.get("account_id") != account_id.strip().lower():
        return None
    cache = last.get("cache")
    return Path(cache) if cache and Path(cache).is_file() else None


def profile_url(account_id: str) -> str:
    return PROFILE_URL.format(id=account_id.strip().lower())


# ---------------------------------------------------------------- 계정 ID

_HEX24 = r"[0-9a-fA-F]{24}"
_ID_NEAR_KEY = re.compile(rf"(?i)\b(?:user|account|player)_?id\b\W{{0,12}}({_HEX24})(?![0-9a-fA-F])")
_ID_ALONE = re.compile(rf"^\W*({_HEX24})\W*$")


# warframe.com 은 로그인하면 'user-info' 쿠키에 {"user_id": ...} 를 넣어 둔다 (예전 /api/user-data 주소는 2026년에 없어짐).
# 홈페이지에서 F12 → 콘솔에 이 한 줄을 넣으면 계정 번호만 클립보드로 복사된다 (copy 는 개발자 도구 콘솔 전용 함수).
CONSOLE_COMMAND = (
    "var wfid='';try{wfid=JSON.parse(decodeURIComponent(document.cookie.match(/(?:^|; )user-info=([^;]*)/)[1])).user_id}"
    "catch(e){} /^[0-9a-f]{24}$/.test(wfid)?(copy(wfid),'복사됨! 프로그램으로 돌아가세요')"
    ":'워프레임 홈페이지에 로그인한 뒤 다시 실행하세요'"
)


def extract_account_id(text: str) -> str | None:
    """복사한 글에서 계정 ID(24자리 16진수)를 찾는다.

    - 콘솔 명령으로 복사한 ID만 있는 글
    - "user_id":"..." 가 들어 있는 글 (쿠키 값을 직접 복사한 경우 URL 인코딩돼 있어도 됨)
    """
    if not text:
        return None
    text = text.strip()
    if "%22" in text or "%3A" in text.upper():
        from urllib.parse import unquote
        text = unquote(text)
    m = _ID_NEAR_KEY.search(text) or _ID_ALONE.match(text)
    return m.group(1).lower() if m else None


def is_console_command(text: str) -> bool:
    return "user-info=" in (text or "")


# ---------------------------------------------------------------- 프로필 해석

def looks_like_profile(text: str) -> bool:
    return "XPInfo" in text or "LoadOutInventory" in text


def parse(raw: bytes | str) -> Profile:
    """응답 원문(JSON)을 해석한다. 브라우저에서 통째로 복사한 글이나 저장한 HTML도 받는다."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    text = text.strip().lstrip("﻿")
    if not text:
        raise ProfileError("서버 응답이 비어 있습니다. 계정 연결이 잘못됐거나, 요청이 잠시 막힌 것일 수 있습니다.", NOT_FOUND)
    if not text.startswith("{"):
        # 저장한 HTML, 또는 브라우저 화면을 Ctrl+A로 복사해서 앞뒤에 다른 글자가 붙은 경우
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < start:
            raise ProfileError("프로필 정보가 들어 있지 않습니다.", FORMAT)
        text = text[start:end + 1]
        if "&quot;" in text:
            text = html.unescape(text)
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ProfileError("프로필 정보를 읽지 못했습니다. 페이지 전체를 그대로 복사했는지 확인해 주세요.", FORMAT) from e

    body = data
    if isinstance(data, dict) and isinstance(data.get("Results"), list):
        if not data["Results"]:
            raise ProfileError("이 계정 ID로는 프로필을 찾지 못했습니다.", NOT_FOUND)
        body = data["Results"][0]
    if not isinstance(body, dict):
        raise ProfileError("프로필 형식을 알 수 없습니다.", FORMAT)

    inv = body.get("LoadOutInventory") or {}
    xp_info = inv.get("XPInfo") or []
    if not xp_info:
        raise ProfileError("프로필에 무기 경험치 정보가 없습니다.", FORMAT)

    xp: dict[str, int] = {}
    for e in xp_info:
        item = e.get("ItemType") or e.get("itemType")
        value = e.get("XP") or e.get("xp") or 0
        if item:
            key = item.lower()
            xp[key] = xp.get(key, 0) + int(value)

    # 도전 과제 진행도 (Edge Function profile 의 ch 와 같은 규칙)
    chal: dict[str, int] = {}
    for c in body.get("ChallengeProgress") or []:
        if isinstance(c, dict) and isinstance(c.get("Name"), str) and isinstance(c.get("Progress"), (int, float)):
            chal[c["Name"]] = int(c["Progress"])

    # 신디케이트·나이트웨이브 랭크 → 'sy:<태그>' (아너리아 자동 체크, 음수 랭크는 0) — Edge Function profile 의 ch 와 같은 규칙
    for a in body.get("Affiliations") or []:
        if isinstance(a, dict) and isinstance(a.get("Tag"), str) and isinstance(a.get("Title"), (int, float)):
            chal["sy:" + a["Tag"]] = max(0, int(a["Title"]))

    # 노드 완료 (Edge Function profile 의 ms 와 같은 규칙): 처음 완료했거나 강철의 길(Tier 1)을 깬 노드
    missions: dict[str, int] = {}
    for m in body.get("Missions") or []:
        if not isinstance(m, dict) or not isinstance(m.get("Tag"), str):
            continue
        sp = m.get("Tier") == 1
        if sp or (isinstance(m.get("Completes"), (int, float)) and m["Completes"] > 0):
            missions[m["Tag"]] = 1 if sp or missions.get(m["Tag"]) == 1 else 0
    # 인트린직 랭크 (sk)
    skills = {k: int(v) for k, v in (body.get("PlayerSkills") or {}).items()
              if isinstance(k, str) and k.startswith("LPS_") and isinstance(v, (int, float))}         if isinstance(body.get("PlayerSkills"), dict) else {}

    name = "".join(ch for ch in str(body.get("DisplayName", "")) if not 0xE000 <= ord(ch) <= 0xF8FF)
    return Profile(display_name=name.strip(), mastery_rank=int(body.get("PlayerLevel") or 0), xp=xp, challenges=chal,
                   missions=missions, skills=skills)


def _store(raw: bytes, account_id: str, source: str) -> Path:
    cache = paths.cache_dir() / f"profile_{datetime.now():%Y%m%d_%H%M%S}_{source}.json"
    cache.write_bytes(raw)
    return cache


def save_browser_copy(text: str, account_id: str) -> tuple[Profile, Path]:
    """브라우저에서 복사해 온 프로필을 해석하고, 다음에 다시 쓸 수 있게 저장한다."""
    profile = parse(text)
    cache = _store(text.encode("utf-8"), account_id, "browser")
    state = load_state()
    state["last_fetch"] = {"time": time.time(), "account_id": account_id.strip().lower(), "cache": str(cache)}
    save_state(state)
    return profile, cache


# ---------------------------------------------------------------- 요청

def fetch(account_id: str, *, ignore_cooldown: bool = False, timeout: int = 30) -> tuple[Profile, Path]:
    """프로필을 1회 요청해서 해석하고, 원문을 캐시 폴더에 저장한다."""
    account_id = account_id.strip().lower()
    state = load_state()
    last = state.get("last_fetch", {})
    if not ignore_cooldown and last.get("time"):
        remaining = int(last["time"] + COOLDOWN_SECONDS - time.time())
        if remaining > 0:
            raise CooldownError(remaining)

    # 요청 시각을 먼저 기록해서, 실패하더라도 연속 요청이 나가지 않게 한다.
    state["last_fetch"] = {"time": time.time(), "account_id": account_id}
    save_state(state)

    req = urllib.request.Request(profile_url(account_id), headers={"User-Agent": USER_AGENT})
    try:
        with net.urlopen(req, timeout=timeout, retries=0) as resp:  # 비공식 주소라 다시 시도하지 않음 (인증서 방식만 바꿈)
            raw = resp.read()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ProfileError(f"워프레임 서버가 요청을 잠시 막았습니다(HTTP {e.code}).", BLOCKED, e.code) from e
        if e.code == 409:
            raise ProfileError("다른 플랫폼(콘솔 등) 계정입니다. 이 프로그램은 PC 계정용입니다.", NOT_FOUND, e.code) from e
        raise ProfileError(f"워프레임 서버 오류(HTTP {e.code})", OTHER, e.code) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ProfileError(f"{net.describe(e)} ({getattr(e, 'reason', e)})", NETWORK) from e

    # 해석에 실패해도 원문은 남겨 둔다(문제 확인용).
    cache = _store(raw, account_id, "app")
    profile = parse(raw)
    state["last_fetch"]["cache"] = str(cache)
    save_state(state)
    return profile, cache
