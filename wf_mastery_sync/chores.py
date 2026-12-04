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
# col: "side" 이면 오른쪽(탐색 펄스 아래) '자주 보는 숙제'에 놓는다. 순서는 이 목록 순서 (끌어서 바꿀 수 있음)
DEFAULT_ITEMS = [
    {"id": "sortie", "name": "출격", "cycle": "daily", "max": 1, "group": "mission", "note": "월드 탭에서 오늘 출격 미션 확인"},
    {"id": "perita", "name": "페리타 반란 자원 교환", "cycle": "daily", "max": 1, "group": "exchange", "note": "헤부의 성역 - 마리"},
    {"id": "pinion-8h", "name": "칼깃 교환", "cycle": "hours", "hours": 8, "max": 1, "group": "exchange",
     "note": "체크하면 8시간 뒤 다시 가능"},
    {"id": "yonta-kuva", "name": "아르키메디안 욘타: 칼깃 5개 → 쿠바 35,000", "cycle": "weekly", "max": 1, "group": "exchange",
     "note": "자리만 함선 · 크리살리스"},
    {"id": "palladino-riven", "name": "팔라디노: 리벤 조각 → 리벤 모드", "cycle": "weekly", "max": 2, "group": "exchange",
     "note": "지구 · 아이언 웨이크"},
    {"id": "palladino-kuva", "name": "팔라디노: 리벤 조각 → 쿠바 35,000", "cycle": "weekly", "max": 1, "group": "exchange",
     "note": "지구 · 아이언 웨이크"},
    {"id": "acrithis-kuva", "name": "아크리티스: 쿠바 5,000", "cycle": "weekly", "max": 1, "group": "exchange",
     "note": "두비리 · 파토스 클램프"},
    {"id": "binjuryeong", "name": "빙주령 미션", "cycle": "tickets", "perWeek": 3, "cap": 6, "max": 1, "group": "mission",
     "note": "나린의 검 업데이트 · 입장권 주 3장, 안 쓰면 최대 6장까지 쌓입니다", "canGraduate": True, "col": "side"},
    {"id": "kahl", "name": "칼의 주둔지", "cycle": "weekly", "max": 1, "group": "mission",
     "note": "드리프터 캠프 · 칼 상점을 다 사면 졸업", "canGraduate": True},
    {"id": "circuit", "name": "서킷 (일반): 워프레임 부품", "cycle": "weekly", "max": 1, "group": "mission",
     "note": "두비리 · 이번 주 워프레임이 다 있으면 졸업", "canGraduate": True},
    {"id": "circuit-sp", "name": "순환로 (강철의 길): 인카논 해금", "cycle": "weekly", "max": 2, "group": "mission",
     "note": "두비리 · 5개 무기중 2가지 해금"},
    {"id": "archon", "name": "집정관 사냥", "cycle": "weekly", "max": 1, "group": "mission",
     "note": "월드 탭에서 이번 주 집정관 확인", "canGraduate": True, "col": "side"},
]
# 예전 기본값 → 지금 기본값. 저장된 항목이 예전 기본값 그대로일 때만 바꾼다 (사용자가 고친 것은 그대로)
OLD_DEFAULTS = {
    "sortie": {"name": ["소티"], "note": ["월드 탭에서 오늘 소티 확인"]},
    "perita": {"note": [""]},
    "yonta-kuva": {"name": ["아르키메디안 욘타: 칼깃 → 쿠바 35,000"], "note": ["자리만스 텐 제로 · 크리살리스"]},
    "circuit-sp": {"name": ["서킷 (강철의 길): 인카논 어댑터"],
                   "note": ["듀비리 · 인카논을 다 모으면 졸업", "듀비리 · 5개 무기중 2가지 해금"]},
    "circuit": {"note": ["듀비리 · 이번 주 워프레임이 다 있으면 졸업"]},
    "acrithis-kuva": {"note": ["듀비리 · 파토스 클램프"]},
    "archon": {"name": ["아르콘 사냥"], "note": ["월드 탭에서 이번 주 아르콘 확인"]},
}
LAYOUT_VERSION = 1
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
    _migrate(d)
    d.setdefault("progress", {})
    d.setdefault("pulses", {})
    return d


def _migrate(d: dict) -> None:
    """예전 기본값 그대로인 항목만 지금 기본값으로 맞추고, 처음 한 번 오른쪽 자리를 정한다."""
    defaults = {x["id"]: x for x in DEFAULT_ITEMS}
    for it in d["items"]:
        old = OLD_DEFAULTS.get(it.get("id"))
        if not old:
            continue
        cur = defaults[it["id"]]
        changed_name = False
        for field, olds in old.items():
            if it.get(field, "") in olds:
                it[field] = cur[field]
                changed_name |= field == "name"
        if it["id"] == "circuit-sp" and changed_name:  # 이름을 새 기본값으로 바꿀 때만 횟수·졸업도 같이
            it["max"] = cur["max"]
            it.pop("canGraduate", None)
            it.pop("graduated", None)
    if d.get("layoutVersion", 0) < LAYOUT_VERSION:
        for it in d["items"]:
            if defaults.get(it.get("id"), {}).get("col") == "side" and "col" not in it:
                it["col"] = "side"
        d["layoutVersion"] = LAYOUT_VERSION


on_change: list = []  # 바뀌면 부를 함수들 (클라우드 동기화)


def _save(d: dict, notify: bool = True) -> None:
    if notify:
        d["t"] = _now_ms()  # 마지막으로 바꾼 시각 (여러 PC를 맞출 때 더 나중 것을 씀)
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(_file())
    if notify:
        for fn in list(on_change):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass


def raw() -> dict:
    """(동기화) 저장된 그대로"""
    with _lock:
        return _load()


def merge_remote(remote: dict | None) -> tuple[dict, bool]:
    """(동기화) 숙제는 통째로 더 나중에 바꾼 쪽. (고른 것, 이 PC 것이 바뀌었는지)"""
    with _lock:
        local = _load()
        if not isinstance(remote, dict) or not isinstance(remote.get("items"), list):
            return local, False
        lt, rt = int(local.get("t") or 0), int(remote.get("t") or 0)
        if rt > lt or (not lt and rt):
            _save(dict(remote), notify=False)
            return _load(), True
        return local, False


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
            raise ValueError("없는 항목입니다")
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
    side = item.get("col") == "side"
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
            if "col" in item:
                if side:
                    it["col"] = "side"
                else:
                    it.pop("col", None)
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
            if side:
                new["col"] = "side"
            d["items"].append(new)
        _save(d)
    return state()


def graduate(item_id: str, on: bool) -> dict:
    """졸업 표시 / 되돌리기"""
    with _lock:
        d = _load()
        it = next((x for x in d["items"] if x["id"] == item_id), None)
        if not it:
            raise ValueError("없는 항목입니다")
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
            raise ValueError(f"탐색 펄스가 모자랍니다 (주 {PULSES_PER_WEEK}개)")
        d["pulses"] = new
        _save(d)
    return state()


def reorder(order: list[str], side: list[str] | None = None) -> dict:
    """끌어서 바꾼 순서 저장. order: 항목 id를 보이는 순서대로, side: 오른쪽에 놓을 id들 (None이면 자리는 그대로)."""
    with _lock:
        d = _load()
        pos = {str(i): n for n, i in enumerate(order)}
        items = d["items"]
        rank = {it["id"]: (pos.get(it["id"], len(pos) + n)) for n, it in enumerate(items)}
        items.sort(key=lambda it: rank[it["id"]])
        if side is not None:
            side_set = {str(i) for i in side}
            for it in items:
                if it["id"] in side_set:
                    it["col"] = "side"
                else:
                    it.pop("col", None)
        _save(d)
    return state()


def reset_defaults() -> dict:
    with _lock:
        d = _load()
        d["items"] = [dict(x) for x in DEFAULT_ITEMS]
        d["progress"] = {}
        d["layoutVersion"] = LAYOUT_VERSION
        _save(d)
    return state()
