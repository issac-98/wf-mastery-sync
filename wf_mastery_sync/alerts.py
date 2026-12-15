"""월드·숙제 알림 (커뮤니티 알림과 따로).

알리는 것 (설정에서 고름):
  - 중재: 고른 티어(S 또는 S·A)가 1시간 안에 시작하거나 진행 중일 때 한 번
  - 좋은 보상 얼럿: 포르마·오로킨 카탈리스트·리액터·엑실러스·니타인이 걸린 얼럿이 뜨면 한 번
  - 바로 키티어가 도착하면 한 번 (게임 기록이 있으면 그중 내가 마스터 안 한 것 수·이름도)
  - 두비리 순환로: 이번 주 보상에 마스터 안 한 워프레임이나 좋은 인카논이 있으면 그 주에 한 번
  - 주간 숙제 마감: 주간 초기화(월요일 UTC 0시 = 한국 오전 9시) 12시간 전부터, 남은 주간 숙제가 있으면 그 주에 한 번

같은 규칙이 세 군데: PC 이 파일 ↔ 안드로이드 Notify.kt (worldAlerts·choresDue) ↔ 서버 supabase/functions/push/rules.js (아이폰 등 웹 푸시).
한쪽을 바꾸면 나머지도 똑같이.

설정은 내 저장 공간(user_data.alerts)으로 PC·휴대폰·안드로이드·서버가 같이 쓴다 (at 이 더 나중 것).
'여러 PC에서 쓰기'를 안 켰으면 이 PC에만 둔다. 이미 띄운 것은 이 PC의 alerts.json 에 적어 두고 다시 안 띄운다.
"""
from __future__ import annotations

import json
import math
import threading
import time
from datetime import datetime, timedelta, timezone

from . import paths

DEFAULTS = {"arb": "S", "reward": True, "baro": True, "chores": True, "circuit": True, "vendor": True}
ARB_TIERS = {"S": ("S",), "SA": ("S", "A"), "off": ()}
WORDS = ("카탈리스트", "리액터", "포르마", "엑실러스", "니타인", "catalyst", "reactor", "forma", "exilus", "nitain")
LEAD = 60 * 60_000            # 중재: 시작 1시간 전부터
CHORE_LEAD = 12 * 3600_000    # 숙제: 주간 초기화 12시간 전부터
STALE = 30 * 60_000           # 이보다 오래된 월드 정보로는 알리지 않음
PULSES_PER_WEEK = 5
PULSE_COST = {"netracell": 1, "deepArchimedea": 2, "temporalArchimedea": 2}
_lock = threading.Lock()
on_change: list = []          # 설정이 바뀌면 부를 함수들 (클라우드 맞추기)
baro_source = None           # () -> (게임 기록 snapshot, baro_index) — 서버가 넣음 (없으면 바로 알림에 마스터 표시 안 함)


def now_ms() -> int:
    return int(time.time() * 1000)


def _int(x) -> int:
    try:
        return max(0, int(x))
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- 설정
def clean(p) -> dict:
    p = p if isinstance(p, dict) else {}
    out = {"at": _int(p.get("at"))}
    out["arb"] = p.get("arb") if p.get("arb") in ARB_TIERS else DEFAULTS["arb"]
    for k in ("reward", "baro", "chores", "circuit", "vendor"):
        out[k] = p[k] if isinstance(p.get(k), bool) else DEFAULTS[k]
    return out


def merge(a, b) -> dict:
    """더 나중에 바꾼 쪽"""
    a, b = clean(a), clean(b)
    return b if b["at"] > a["at"] else a


def _file():
    return paths.user_dir() / "alerts.json"


def _load_all() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_all(d: dict) -> None:
    f = _file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def prefs() -> dict:
    return clean(_load_all().get("prefs"))


def set_prefs(change: dict) -> dict:
    with _lock:
        d = _load_all()
        cur = clean(d.get("prefs"))
        cur.update({k: v for k, v in (change or {}).items() if k in DEFAULTS})
        cur = clean({**cur, "at": now_ms()})
        d["prefs"] = cur
        _save_all(d)
    for fn in list(on_change):
        try:
            fn()
        except Exception:  # noqa: BLE001 - 맞추기 알림 실패가 저장을 막으면 안 됨
            pass
    return cur


def export() -> dict | None:
    """다른 기기와 맞출 설정 (한 번도 안 바꿨으면 None = 서버 것을 그대로 둠)"""
    p = prefs()
    return p if p["at"] else None


def merge_remote(remote) -> dict:
    """(동기화) 서버 것과 합쳐 저장. 합친 것"""
    with _lock:
        d = _load_all()
        local = clean(d.get("prefs"))
        m = merge(local, remote) if isinstance(remote, dict) else local
        if m != local:
            d["prefs"] = m
            _save_all(d)
        return m


# ---------------------------------------------------------------- 규칙 (세 군데 같게)
def week_start(now: int) -> datetime:
    dt = datetime.fromtimestamp(now / 1000, timezone.utc)
    return datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc) - timedelta(days=dt.weekday())


def week_key(now: int) -> str:
    return "W" + week_start(now).date().isoformat()  # chores.period("weekly") 와 같은 모양


def world_alerts(w: dict | None, p: dict, now: int, snap: dict | None = None, ux: dict | None = None) -> list[dict]:
    """월드 정보 → 지금 알릴 것 [{key, title, text}] (snap·ux 가 있으면 바로 키티어에 마스터 안 한 것)"""
    p = clean(p)
    if not isinstance(w, dict) or now - _int(w.get("fetchedAt")) > STALE:
        return []
    out: list[dict] = []
    tiers = ARB_TIERS[p["arb"]]
    a = w.get("arbitration") or {}
    seen: set[int] = set()
    for x in [a.get("current")] + list(a.get("next") or []) + list(a.get("best") or []):
        if not isinstance(x, dict):
            continue
        start, exp = _int(x.get("start")), _int(x.get("expiry"))
        if start in seen or x.get("tier") not in tiers or not (start - now <= LEAD and now < exp):
            continue
        seen.add(start)
        when = f"{math.ceil((start - now) / 60000)}분 뒤 시작" if start > now else "진행 중"
        out.append({"key": f"arb:{start}", "title": f"{x['tier']}티어 중재 · {when}",
                    "text": f"{x.get('mission', '')} · {x.get('node', '')} · {x.get('enemy', '')}"})
    if p["reward"]:
        for x in w.get("alerts") or []:
            if not isinstance(x, dict) or _int(x.get("expiry")) <= now:
                continue
            rw = [str(r) for r in x.get("rewards") or []]
            low = " ".join(rw).lower()
            if any(k in low for k in WORDS):
                out.append({"key": f"alert:{x.get('node', '')}:{_int(x.get('expiry'))}", "title": "좋은 보상 얼럿",
                            "text": f"{', '.join(rw)} · {x.get('mission', '')} · {x.get('node', '')}"})
    b = w.get("baro")
    if p["baro"] and isinstance(b, dict) and _int(b.get("activation")) <= now < _int(b.get("expiry")):
        n = len(b.get("items") or [])
        todo = baro_todo(b.get("items"), snap, ux) if snap and ux else []
        k = len(todo)
        names = f" · {', '.join(todo[:3])}{f' 외 {k - 3}개' if k > 3 else ''}" if k else ""
        out.append({"key": f"baro:{_int(b.get('activation'))}",
                    "title": f"바로 키티어 도착 · 마스터 안 한 것 {k}개" if k else "바로 키티어 도착",
                    "text": f"{b.get('location', '')}{f' · 물건 {n}개' if n else ''}{names}"})
    c = w.get("circuit")
    if p["circuit"] and isinstance(c, dict) and _int(c.get("activation")) <= now < _int(c.get("expiry")):
        frames, goods = circuit_todo(c, snap)
        if frames or goods:
            parts = ([f"마스터 안 한 워프레임 {', '.join(frames)}"] if frames else []) + ([f"좋은 인카논 {', '.join(goods)}"] if goods else [])
            out.append({"key": f"circuit:{_int(c.get('activation'))}", "title": "두비리 순환로 이번 주 보상", "text": " · ".join(parts)})
    v = w.get("vendors")
    if p["vendor"] and isinstance(v, dict):
        out += vendor_alerts(v, now)
    return out


VENDOR_HOT = 50  # 코다·테넷 상인 보너스 이만큼(%) 넘으면 알림 (화면 강조도 같은 기준)


def vendor_alerts(v: dict, now: int) -> list[dict]:
    """월드 vendors (vendors.parse) → 이번 순환에 보너스 50% 이상인 무기 (상인마다 순환에 한 번)"""
    out = []
    for kind, label in (("coda", "코다 무기"), ("tenet", "테넷 근접 무기")):
        x = v.get(kind)
        if not isinstance(x, dict) or not (_int(x.get("start")) <= now < _int(x.get("expiry"))) or not isinstance(x.get("items"), list):
            continue
        hot = [it for it in x["items"] if isinstance(it, dict) and _num(it.get("pct")) >= VENDOR_HOT]
        if hot:
            out.append({"key": f"vendor:{kind}:{_int(x.get('start'))}", "title": f"{label} 보너스 50% 넘음",
                        "text": " · ".join(f"{_s(it.get('name'))} {_s(it.get('el'))} {_pct_txt(_num(it.get('pct')))}%" for it in hot)})
    return out


def _s(x) -> str:
    return x if isinstance(x, str) else ""


def _num(x) -> float:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else 0.0


def _pct_txt(x: float) -> str:
    return str(int(x)) if x == int(x) else repr(x)


def circuit_todo(c: dict, snap) -> tuple[list[str], list[str]]:
    """순환로: (일반 워프레임 중 게임 기록 코드가 n·p 인 것, 강철의 길 인카논 중 좋은 것 — 강력 추천은 이름 뒤에 표시)"""
    it = snap.get("items") if isinstance(snap, dict) and isinstance(snap.get("items"), dict) else {}
    frames, goods = [], []
    for x in c.get("normal") if isinstance(c.get("normal"), list) else []:
        if not isinstance(x, dict):
            continue
        v = it.get(_js_str(x.get("k"))) if x.get("k") else None
        v = v[0] if isinstance(v, list) and v else None
        if isinstance(v, list) and v and v[0] in ("n", "p"):
            frames.append(_js_str(x.get("name")))
    for x in c.get("hard") if isinstance(c.get("hard"), list) else []:
        if isinstance(x, dict) and isinstance(x.get("g"), int) and not isinstance(x.get("g"), bool) and x["g"] >= 1:
            goods.append(_js_str(x.get("name")) + (" (강력 추천)" if x["g"] >= 2 else ""))
    return frames, goods


# ---------------------------------------------------------------- 바로 키티어: 내가 마스터 안 한 물건
def baro_index(mx) -> dict:
    """mastery_index(= 휴대폰 data/mastery.json: {열쇠: [[u…], 랭크, 단위, 마스터] | {b: […], p: […]}}) → {u: [열쇠, 'b'|'p'|'']} (먼저 나온 것)"""
    out: dict[str, list] = {}

    def add(spec, k, part):
        for u in spec[0] if isinstance(spec, list) and spec and isinstance(spec[0], list) else []:
            if isinstance(u, str):
                out.setdefault(u, [k, part])
    for k, v in (mx.items() if isinstance(mx, dict) else []):
        if isinstance(v, list):
            add(v, k, "")
        else:
            for part in ("b", "p"):
                add(v.get(part) if isinstance(v, dict) else None, k, part)
    return out


def baro_todo(items, snap, ux) -> list[str]:
    """바로 물건(u) 중 내 게임 기록(snapshot.items 코드)이 'n'(안 함)·'p'(랭크 중)인 것의 이름 (바로가 늘어놓은 순서)"""
    it = snap.get("items") if isinstance(snap, dict) and isinstance(snap.get("items"), dict) else {}
    ux = ux if isinstance(ux, dict) else {}
    out = []
    for x in items if isinstance(items, list) else []:
        if not isinstance(x, dict):
            continue
        hit = ux.get(_js_str(x.get("u")))
        if not hit:
            continue
        k, part = hit
        v = it.get(k)
        if part:
            v = v[1 if part == "p" else 0] if isinstance(v, list) and len(v) > (1 if part == "p" else 0) else None
        code = v[0] if isinstance(v, list) and v else None
        if code in ("n", "p"):
            out.append(_js_str(x.get("name")))
    return out


def _js_str(x) -> str:
    """JS String(x ?? "") 와 같게 (None → '')"""
    if x is None:
        return ""
    if isinstance(x, bool):
        return "true" if x else "false"
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)


def _weeks_between(a: str, b: str) -> int:
    try:
        da = datetime.fromisoformat(a[1:]).date()
        db = datetime.fromisoformat(b[1:]).date()
    except (TypeError, ValueError):
        return 0
    return max(0, (db - da).days // 7)


def chores_left(d: dict | None, now: int) -> list[str]:
    """남은 주간 숙제 이름 (chores.py 의 주간·입장권·탐색 펄스 계산과 같게)"""
    if not isinstance(d, dict) or not isinstance(d.get("items"), list):
        return []
    wk = week_key(now)
    prog = d.get("progress") if isinstance(d.get("progress"), dict) else {}
    left: list[str] = []
    for it in d["items"]:
        if not isinstance(it, dict) or it.get("graduated"):
            continue
        p = prog.get(it.get("id")) if isinstance(prog.get(it.get("id")), dict) else {}
        if it.get("cycle") == "weekly":
            cnt = _int(p.get("count")) if p.get("period") == wk else 0
            if cnt < max(1, _int(it.get("max")) or 1):
                left.append(str(it.get("name", "")))
        elif it.get("cycle") == "tickets":
            per = max(1, min(20, _int(it.get("perWeek")) or 3))
            cap = max(per, min(99, _int(it.get("cap")) or per * 2))
            if "left" not in p:
                tickets = per
            else:
                tickets = _int(p.get("left"))
                weeks = _weeks_between(str(p.get("week") or wk), wk)
                if weeks:
                    tickets = min(cap, tickets + per * weeks)
                tickets = max(0, min(cap, tickets))
            must = max(0, tickets + per - cap)
            if must:
                left.append(f"{it.get('name', '')} ({must}장)")
    pu = d.get("pulses") if isinstance(d.get("pulses"), dict) else {}
    used = 0
    if pu.get("period") == wk:
        used = _int(pu.get("netracell")) * PULSE_COST["netracell"] \
            + (PULSE_COST["deepArchimedea"] if pu.get("deepArchimedea") else 0) \
            + (PULSE_COST["temporalArchimedea"] if pu.get("temporalArchimedea") else 0)
    if PULSES_PER_WEEK - used > 0:
        left.append(f"탐색 펄스 {PULSES_PER_WEEK - used}개")
    return left


def chores_due(d: dict | None, p: dict, now: int) -> list[dict]:
    """주간 초기화 12시간 전부터 남은 주간 숙제가 있으면 [{key, title, text}] (그 주에 한 번)"""
    if not clean(p)["chores"]:
        return []
    reset = int((week_start(now) + timedelta(days=7)).timestamp() * 1000)
    if not (reset - CHORE_LEAD <= now < reset):
        return []
    left = chores_left(d, now)
    if not left:
        return []
    hours = math.ceil((reset - now) / 3600_000)
    more = f" 외 {len(left) - 4}개" if len(left) > 4 else ""
    return [{"key": f"chores:{week_key(now)}", "title": f"주간 숙제 마감까지 {hours}시간",
             "text": "남은 것: " + ", ".join(left[:4]) + more}]


# ---------------------------------------------------------------- PC: 확인 → 윈도우 알림
def fresh(items: list[dict], now: int | None = None) -> list[dict]:
    """아직 안 띄운 것만 (띄운 것으로 적어 둠, 2주 지난 기록은 지움)"""
    now = now or now_ms()
    with _lock:
        d = _load_all()
        sent = {k: _int(v) for k, v in (d.get("sent") or {}).items()} if isinstance(d.get("sent"), dict) else {}
        new = [it for it in items if it["key"] not in sent]
        if new:
            for it in new:
                sent[it["key"]] = now
            d["sent"] = {k: v for k, v in sent.items() if now - v < 14 * 86400_000}
            _save_all(d)
    return new


def check(world_state: dict | None, chores_raw: dict | None, now: int | None = None) -> list[dict]:
    now = now or now_ms()
    p = prefs()
    snap = ux = None
    if baro_source and isinstance(world_state, dict) and ((world_state.get("baro") or {}).get("items") or world_state.get("circuit")):
        try:
            snap, ux = baro_source()
        except Exception:  # noqa: BLE001 - 마스터 표시는 덤
            snap = ux = None
    return fresh(world_alerts(world_state, p, now, snap, ux) + chores_due(chores_raw, p, now), now)
