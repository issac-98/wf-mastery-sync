"""일일·주간 숙제 체크.

- 일일: 매일 UTC 0시(한국 오전 9시) 초기화 / 주간: 월요일 UTC 0시(한국 월요일 오전 9시) 초기화
- N시간마다(예: 8시간 칼깃 교환): 체크한 순간부터 N시간 뒤 다시 가능 (개인 타이머)
- 입장권(예: 빙주령): 매주 N장 받고, 안 쓰면 다음 주로 넘어가 최대 M장까지 쌓인다
- 졸업: 보상을 다 모은 미션(예: 칼의 주둔지)은 '졸업'으로 표시하면 할 일 목록에서 빠진다 (언제든 되돌리기 가능)
- 횟수형(예: 3/3)도 된다. 기록은 '어느 기간의 기록인지'와 함께 저장해서, 기간이 바뀌면 저절로 0이 된다.
- 탐색 펄스(주 5개): 네트라셀 1개씩, 딥 아르키메디아·템포럴 아르키메디아 해금 각 2개 (위키 Search Pulse 기준)
저장: %APPDATA%\\wf-mastery-sync\\chores.json
"""
from __future__ import annotations

import json
import secrets
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import paths

PULSES_PER_WEEK = 5
PULSE_COST = {"netracell": 1, "deepArchimedea": 2, "temporalArchimedea": 2}

# 기본 항목 (사용자가 이름·주기·횟수를 고치거나 지울 수 있다)
# group: 화면에서 묶어 보여 줄 칸 (exchange 교환 / mission 미션)
DEFAULT_ITEMS = [
    {"id": "yonta-kuva", "name": "아르키메디안 욘타: 칼깃 → 쿠바 35,000", "cycle": "weekly", "max": 1, "group": "exchange",
     "note": "자리만스 텐 제로 · 크리살리스"},
    {"id": "palladino-riven", "name": "팔라디노: 리벤 조각 → 리벤 모드", "cycle": "weekly", "max": 2, "group": "exchange",
     "note": "지구 · 아이언 웨이크"},
    {"id": "palladino-kuva", "name": "팔라디노: 리벤 조각 → 쿠바 35,000", "cycle": "weekly", "max": 1, "group": "exchange",
     "note": "지구 · 아이언 웨이크"},
    {"id": "acrithis-kuva", "name": "아크리티스: 쿠바 5,000", "cycle": "weekly", "max": 1, "group": "exchange",
     "note": "듀비리 · 파토스 클램프"},
    {"id": "pinion-8h", "name": "칼깃 교환", "cycle": "hours", "hours": 8, "max": 1, "group": "exchange",
     "note": "체크하면 8시간 뒤 다시 가능"},
    {"id": "perita", "name": "페리타 반란 자원 교환", "cycle": "daily", "max": 1, "group": "exchange", "note": ""},
    {"id": "binjuryeong", "name": "빙주령 미션", "cycle": "tickets", "perWeek": 3, "cap": 6, "max": 1, "group": "mission",
     "note": "나린의 검 업데이트 · 입장권 주 3장, 안 쓰면 최대 6장까지 쌓여요", "canGraduate": True},
    {"id": "kahl", "name": "칼의 주둔지", "cycle": "weekly", "max": 1, "group": "mission",
     "note": "드리프터 캠프 · 칼 상점을 다 사면 졸업", "canGraduate": True},
    {"id": "circuit", "name": "서킷 (일반): 워프레임 부품", "cycle": "weekly", "max": 1, "group": "mission",
     "note": "듀비리 · 이번 주 워프레임이 다 있으면 졸업", "canGraduate": True},
    {"id": "circuit-sp", "name": "서킷 (강철의 길): 인카논 어댑터", "cycle": "weekly", "max": 1, "group": "mission",
     "note": "듀비리 · 인카논을 다 모으면 졸업", "canGraduate": True},
    {"id": "archon", "name": "아르콘 사냥", "cycle": "weekly", "max": 1, "group": "mission",
     "note": "월드 탭에서 이번 주 아르콘 확인", "canGraduate": True},
    {"id": "sortie", "name": "소티", "cycle": "daily", "max": 1, "group": "mission", "note": "월드 탭에서 오늘 소티 확인"},
]
CYCLES = ("daily", "weekly", "hours", "tickets")
_lock = threading.RLock()


def _file() -> Path:
    return paths.user_dir() / "chores.json"


def period(cycle: str, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    if cycle == "weekly":
        monday = (now - timedelta(days=now.weekday())).date()
        return f"W{monday.isoformat()}"
    return f"D{now.date().isoformat()}"


def next_reset(cycle: str, now: datetime | None = None) -> int:
    """다음 초기화 시각 (밀리초)"""
    now = now or datetime.now(timezone.utc)
    start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    nxt = start + timedelta(days=1) if cycle == "daily" else start + timedelta(days=7 - now.weekday())
    return int(nxt.timestamp() * 1000)


def _load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("items", [dict(x) for x in DEFAULT_ITEMS])
    d.setdefault("progress", {})
    d.setdefault("pulses", {})
    return d


def _save(d: dict) -> None:
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(_file())


def _hours(item: dict) -> int:
    return max(1, min(168, int(item.get("hours") or 8)))


def _now_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def _count(d: dict, item: dict) -> int:
    p = d["progress"].get(item["id"])
    if not p:
        return 0
    if item["cycle"] == "hours":
        # 마지막으로 체크한 뒤 N시간이 지나면 다시 0
        last = int(p.get("at") or 0)
        return int(p.get("count", 0)) if _now_ms() < last + _hours(item) * 3600_000 else 0
    return int(p["count"]) if p.get("period") == period(item["cycle"]) else 0


def _weeks_between(a: str, b: str) -> int:
    """주간 기간 표시 'W2026-11-23' 두 개 사이의 주 수"""
    from datetime import date
    try:
        da, db = date.fromisoformat(a[1:]), date.fromisoformat(b[1:])
    except ValueError:
        return 0
    return max(0, (db - da).days // 7)


def _ticket_limits(it: dict) -> tuple[int, int]:
    per = max(1, min(20, int(it.get("perWeek") or 3)))
    cap = max(per, min(99, int(it.get("cap") or per * 2)))
    return per, cap


def _tickets(d: dict, it: dict) -> dict:
    """입장권: 지난 기록에서 지금까지 지난 주마다 perWeek장씩 더하고 cap에서 자른다."""
    per, cap = _ticket_limits(it)
    p = d["progress"].get(it["id"]) or {}
    now = period("weekly")
    if "left" not in p:
        return {"left": per, "week": now, "calibrated": False}
    left = int(p["left"])
    weeks = _weeks_between(p.get("week", now), now)
    if weeks:
        left = min(cap, left + per * weeks)
    return {"left": max(0, min(cap, left)), "week": now, "calibrated": bool(p.get("calibrated"))}


def _view(d: dict, it: dict) -> dict:
    if it["cycle"] == "tickets":
        per, cap = _ticket_limits(it)
        t = _tickets(d, it)
        must = max(0, t["left"] + per - cap)  # 이만큼은 이번 주에 써야 다음 주에 안 버려진다
        return {**it, "perWeek": per, "cap": cap, "left": t["left"], "mustUse": must,
                "calibrated": t["calibrated"], "count": 0 if must else 1, "max": 1, "readyAt": None}
    v = {**it, "count": _count(d, it)}
    if it["cycle"] == "hours":
        p = d["progress"].get(it["id"]) or {}
        v["hours"] = _hours(it)
        v["readyAt"] = int(p["at"]) + v["hours"] * 3600_000 if v["count"] and p.get("at") else None
    else:
        v["readyAt"] = None
    return v


def _pulses(d: dict) -> dict:
    p = d.get("pulses") or {}
    if p.get("period") != period("weekly"):
        p = {"period": period("weekly"), "netracell": 0, "deepArchimedea": False, "temporalArchimedea": False,
             "deepDone": False, "temporalDone": False}
    used = p["netracell"] * PULSE_COST["netracell"] + (PULSE_COST["deepArchimedea"] if p["deepArchimedea"] else 0) \
        + (PULSE_COST["temporalArchimedea"] if p["temporalArchimedea"] else 0)
    left = PULSES_PER_WEEK - used
    return {**p, "used": used, "left": left, "total": PULSES_PER_WEEK,
            "canDeep": not p["deepArchimedea"] and left >= 2, "canTemporal": not p["temporalArchimedea"] and left >= 2,
            "netracellMore": max(0, left)}


def state() -> dict:
    with _lock:
        d = _load()
        items = [_view(d, it) for it in d["items"]]
        todo = [x for x in items if not x.get("graduated")]
        summary = {c: {"done": sum(1 for x in todo if x["cycle"] == c and x["count"] >= x["max"]),
                       "total": sum(1 for x in todo if x["cycle"] == c)} for c in CYCLES}
        summary["graduated"] = sum(1 for x in items if x.get("graduated"))
        return {"items": items, "pulses": _pulses(d), "summary": summary,
                "reset": {"daily": next_reset("daily"), "weekly": next_reset("weekly")}}


def bump(item_id: str, delta: int) -> dict:
    with _lock:
        d = _load()
        it = next((x for x in d["items"] if x["id"] == item_id), None)
        if not it:
            raise ValueError("없는 항목이에요")
        if it["cycle"] == "tickets":
            # delta -1 = 한 장 사용, +1 = 개수 바로잡기
            _, cap = _ticket_limits(it)
            t = _tickets(d, it)
            d["progress"][item_id] = {"week": t["week"], "left": max(0, min(cap, t["left"] + delta)), "calibrated": True}
            _save(d)
            return state()
        before = _count(d, it)
        c = max(0, min(int(it.get("max", 1)), before + delta))
        if it["cycle"] == "hours":
            old = d["progress"].get(item_id) or {}
            # 0에서 처음 체크한 순간부터 시간을 센다 (이미 진행 중이면 시작 시각 유지)
            at = old.get("at") if before > 0 and old.get("at") else _now_ms()
            d["progress"][item_id] = {"at": at, "count": c} if c else {}
        else:
            d["progress"][item_id] = {"period": period(it["cycle"]), "count": c}
        _save(d)
    return state()


def upsert(item: dict) -> dict:
    name = str(item.get("name", "")).strip()
    if not name:
        raise ValueError("이름을 넣어 주세요")
    cycle = item.get("cycle") if item.get("cycle") in CYCLES else "daily"
    mx = max(1, min(99, int(item.get("max") or 1)))
    hours = max(1, min(168, int(item.get("hours") or 8)))
    per = max(1, min(20, int(item.get("perWeek") or 3)))
    cap = max(per, min(99, int(item.get("cap") or per * 2)))
    group = "mission" if item.get("group") == "mission" else "exchange"
    can_grad = bool(item.get("canGraduate"))
    with _lock:
        d = _load()
        it = next((x for x in d["items"] if x["id"] == item.get("id")), None)
        if it:
            if it["cycle"] != cycle:
                d["progress"].pop(it["id"], None)
            it.update(name=name, cycle=cycle, max=mx, group=group, canGraduate=can_grad,
                      note=str(item.get("note", ""))[:200])
            if not can_grad:
                it.pop("graduated", None)
            for k in ("hours", "perWeek", "cap"):
                it.pop(k, None)
            if cycle == "hours":
                it["hours"] = hours
            if cycle == "tickets":
                it.update(perWeek=per, cap=cap)
        else:
            new = {"id": secrets.token_hex(4), "name": name, "cycle": cycle, "max": mx, "group": group,
                   "canGraduate": can_grad, "note": str(item.get("note", ""))[:200]}
            if cycle == "hours":
                new["hours"] = hours
            if cycle == "tickets":
                new.update(perWeek=per, cap=cap)
            d["items"].append(new)
        _save(d)
    return state()


def graduate(item_id: str, on: bool) -> dict:
    """졸업 표시 / 되돌리기"""
    with _lock:
        d = _load()
        it = next((x for x in d["items"] if x["id"] == item_id), None)
        if not it:
            raise ValueError("없는 항목이에요")
        if on:
            it["canGraduate"] = True
            it["graduated"] = True
        else:
            it.pop("graduated", None)
        _save(d)
    return state()


def remove(item_id: str) -> dict:
    with _lock:
        d = _load()
        d["items"] = [x for x in d["items"] if x["id"] != item_id]
        d["progress"].pop(item_id, None)
        _save(d)
    return state()


def set_pulses(change: dict) -> dict:
    """change: {netracell: +1/-1} 또는 {deepArchimedea: true/false} 등. 펄스가 모자라면 거절."""
    with _lock:
        d = _load()
        p = _pulses(d)
        new = {k: p[k] for k in ("period", "netracell", "deepArchimedea", "temporalArchimedea", "deepDone", "temporalDone")}
        if "netracell" in change:
            new["netracell"] = max(0, new["netracell"] + int(change["netracell"]))
        for k in ("deepArchimedea", "temporalArchimedea", "deepDone", "temporalDone"):
            if k in change:
                new[k] = bool(change[k])
        if new["deepDone"]:
            new["deepArchimedea"] = True
        if new["temporalDone"]:
            new["temporalArchimedea"] = True
        used = new["netracell"] + 2 * new["deepArchimedea"] + 2 * new["temporalArchimedea"]
        if used > PULSES_PER_WEEK:
            raise ValueError(f"탐색 펄스가 모자라요 (주 {PULSES_PER_WEEK}개)")
        d["pulses"] = new
        _save(d)
    return state()


def reset_defaults() -> dict:
    with _lock:
        d = _load()
        d["items"] = [dict(x) for x in DEFAULT_ITEMS]
        d["progress"] = {}
        _save(d)
    return state()
