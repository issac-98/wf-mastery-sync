"""월드 상태: 중재·얼럿·균열·소티·아르콘 사냥·바로 키티어.

- 공식 월드 상태: https://api.warframe.com/cdn/worldState.php (게임 클라이언트도 쓰는 공개 데이터, 1~2분 캐시)
- 중재 일정: https://browse.wf/arbys.txt (중재는 미리 정해진 순서라 커뮤니티가 일정표를 공개함, 하루 캐시)
- 이름 번역: 내장 data/world.json (WFCD/warframe-worldstate-data 한국어 + 영어 보충)
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from pathlib import Path

from . import __version__, paths

WORLDSTATE_URL = "https://api.warframe.com/cdn/worldState.php"
ARBYS_URL = "https://browse.wf/arbys.txt"
WORLD_TTL = 90           # 초
ARBYS_TTL = 12 * 3600

_lock = threading.Lock()
_cache: dict = {"ws": None, "ws_at": 0.0, "arbys": None, "arbys_at": 0.0}
_data: dict | None = None


def data() -> dict:
    global _data
    if _data is None:
        _data = json.loads((paths.DATA_DIR / "world.json").read_text(encoding="utf-8"))
    return _data


def _get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"wf-mastery-sync/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- 이름 풀이

def ms(v) -> int | None:
    """{"$date":{"$numberLong":"..."}} / {"$date": 123} / 123 → 밀리초"""
    if isinstance(v, dict):
        d = v.get("$date", v)
        if isinstance(d, dict):
            d = d.get("$numberLong")
        try:
            return int(d)
        except (TypeError, ValueError):
            return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def node(nid: str) -> dict:
    n = data()["nodes"].get(nid)
    if not n:
        return {"name": nid, "enemy": "", "type": ""}
    return n


def mission(mt: str) -> str:
    return data()["missions"].get(mt) or mt.replace("MT_", "").title()


def faction(fc: str) -> str:
    return data()["factions"].get(fc) or fc.replace("FC_", "").title()


_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")


def item_name(path: str) -> str:
    if not path:
        return ""
    lang = data()["lang"]
    low = path.lower()
    for key in (low, low.replace("/storeitems/", "/")):
        if key in lang:
            return lang[key]
    tail = path.rstrip("/").split("/")[-1]
    return _CAMEL.sub(" ", tail).replace("Blueprint", " 설계도").strip()


# ---------------------------------------------------------------- 받기 (캐시)

def worldstate(force: bool = False) -> tuple[dict, float]:
    with _lock:
        if not force and _cache["ws"] and time.time() - _cache["ws_at"] < WORLD_TTL:
            return _cache["ws"], _cache["ws_at"]
    raw = _get(WORLDSTATE_URL)
    ws = json.loads(raw.decode("utf-8"))
    with _lock:
        _cache["ws"], _cache["ws_at"] = ws, time.time()
    try:
        (paths.cache_dir() / "worldState.json").write_bytes(raw)
    except OSError:
        pass
    return ws, _cache["ws_at"]


def _arbys_file() -> Path:
    return paths.cache_dir() / "arbys.txt"


def arbys() -> list[tuple[int, str]]:
    """[(시작 초, 노드)]"""
    with _lock:
        if _cache["arbys"] and time.time() - _cache["arbys_at"] < ARBYS_TTL:
            return _cache["arbys"]
    text = None
    f = _arbys_file()
    try:
        if f.is_file() and time.time() - f.stat().st_mtime < ARBYS_TTL:
            text = f.read_text(encoding="utf-8")
    except OSError:
        text = None
    if text is None:
        try:
            text = _get(ARBYS_URL, timeout=30).decode("utf-8")
            f.write_text(text, encoding="utf-8")
        except OSError:
            text = f.read_text(encoding="utf-8") if f.is_file() else ""
    rows = []
    for line in text.splitlines():
        parts = line.strip().split(",")
        if len(parts) >= 2 and parts[0].isdigit():
            rows.append((int(parts[0]), parts[1].strip()))
    rows.sort()
    with _lock:
        _cache["arbys"], _cache["arbys_at"] = rows, time.time()
    return rows


# ---------------------------------------------------------------- 해석

def _rewards(reward: dict | None) -> list[str]:
    reward = reward or {}
    out = []
    for c in reward.get("countedItems") or []:
        n = item_name(c.get("ItemType", ""))
        cnt = c.get("ItemCount", 1)
        out.append(f"{n} ×{cnt}" if cnt and cnt > 1 else n)
    for it in reward.get("items") or []:
        out.append(item_name(it))
    if reward.get("credits"):
        out.append(f"{reward['credits']:,} 크레딧")
    return out


_ARCHONS = {"amar": "아르콘 아마르", "nira": "아르콘 니라", "boreal": "아르콘 보레알"}


def _archon_ko(name: str) -> str:
    low = name.lower()
    for k, v in _ARCHONS.items():
        if k in low:
            return v
    return name.replace("Archon ", "아르콘 ")


def parse(ws: dict, arb_rows: list[tuple[int, str]] | None = None, now: float | None = None) -> dict:
    now = now or time.time()
    now_ms = int(now * 1000)
    d = data()

    fissures = []
    for m in ws.get("ActiveMissions") or []:
        exp = ms(m.get("Expiry"))
        if exp and exp < now_ms:
            continue
        n = node(m.get("Node", ""))
        tier = m.get("Modifier", "")
        fissures.append({
            "tier": d["tiers"].get(tier, tier), "tierNum": int(tier[-1]) if tier[-1:].isdigit() else 9,
            "node": n["name"], "mission": mission(m.get("MissionType", "")) or n["type"], "enemy": n["enemy"],
            "expiry": exp, "hard": bool(m.get("Hard")), "storm": False,
        })
    for m in ws.get("VoidStorms") or []:
        exp = ms(m.get("Expiry"))
        if exp and exp < now_ms:
            continue
        n = node(m.get("Node", ""))
        tier = m.get("ActiveMissionTier", "")
        fissures.append({
            "tier": d["tiers"].get(tier, tier), "tierNum": int(tier[-1]) if tier[-1:].isdigit() else 9,
            "node": n["name"], "mission": n["type"] or "레일잭", "enemy": n["enemy"],
            "expiry": exp, "hard": False, "storm": True,
        })
    fissures.sort(key=lambda f: (f["tierNum"], f["expiry"] or 0))

    alerts = []
    for a in ws.get("Alerts") or []:
        exp = ms(a.get("Expiry"))
        if exp and exp < now_ms:
            continue
        mi = a.get("MissionInfo") or {}
        n = node(mi.get("location", ""))
        lv = (mi.get("minEnemyLevel"), mi.get("maxEnemyLevel"))
        alerts.append({
            "node": n["name"], "mission": mission(mi.get("missionType", "")), "faction": faction(mi.get("faction", "")),
            "levels": f"{lv[0]}-{lv[1]}" if all(lv) else "", "rewards": _rewards(mi.get("missionReward")),
            "expiry": exp,
        })

    sortie = None
    for s in ws.get("Sorties") or []:
        exp = ms(s.get("Expiry"))
        if exp and exp < now_ms:
            continue
        boss = d["bosses"].get(s.get("Boss", ""), {})
        sortie = {
            "boss": boss.get("name", s.get("Boss", "")), "faction": boss.get("faction", ""), "expiry": exp,
            "missions": [{"mission": mission(v.get("missionType", "")), "node": node(v.get("node", ""))["name"],
                          "modifier": d["modifiers"].get(v.get("modifierType", ""), v.get("modifierType", "")),
                          "desc": d["modifierDesc"].get(v.get("modifierType", ""), "")}
                         for v in s.get("Variants") or []],
        }
        break

    archon = None
    for s in ws.get("LiteSorties") or []:
        exp = ms(s.get("Expiry"))
        if exp and exp < now_ms:
            continue
        boss = d["bosses"].get(s.get("Boss", ""), {})
        archon = {
            "boss": _archon_ko(boss.get("name", s.get("Boss", ""))), "expiry": exp,
            "missions": [{"mission": mission(m.get("missionType", "")), "node": node(m.get("node", ""))["name"]}
                         for m in s.get("Missions") or []],
        }
        break

    baro = None
    for t in ws.get("VoidTraders") or []:
        act, exp = ms(t.get("Activation")), ms(t.get("Expiry"))
        if exp and exp < now_ms:
            continue
        active = bool(act and act <= now_ms)
        baro = {
            "active": active, "activation": act, "expiry": exp,
            "location": node(t.get("Node", ""))["name"],
            "items": [{"name": item_name(i.get("ItemType", "")), "ducats": i.get("PrimePrice"),
                       "credits": i.get("RegularPrice")} for i in (t.get("Manifest") or [])] if active else [],
        }
        break

    arb = {"current": None, "next": []}
    if arb_rows:
        now_s = int(now)
        idx = None
        for i, (start, _) in enumerate(arb_rows):
            if start <= now_s < start + 3600:
                idx = i
                break
        if idx is not None:
            def arb_entry(i):
                start, nid = arb_rows[i]
                n = node(nid)
                return {"node": n["name"], "mission": n["type"], "enemy": n["enemy"],
                        "start": start * 1000, "expiry": (start + 3600) * 1000}
            arb["current"] = arb_entry(idx)
            arb["next"] = [arb_entry(i) for i in range(idx + 1, min(idx + 6, len(arb_rows)))]

    return {"time": (ws.get("Time") or int(now)) * 1000, "fissures": fissures, "alerts": alerts,
            "arbitration": arb, "sortie": sortie, "archon": archon, "baro": baro}


def get(force: bool = False) -> dict:
    """화면용 월드 상태. 실패하면 마지막으로 받은 것 + 오류 문구."""
    error = None
    try:
        ws, at = worldstate(force)
    except Exception as e:  # noqa: BLE001
        error = "월드 상태를 새로 받지 못했어요. 인터넷 연결을 확인해 주세요."
        detail = str(e)[:200]
        with _lock:
            ws, at = _cache["ws"], _cache["ws_at"]
        if not ws:
            try:
                ws = json.loads((paths.cache_dir() / "worldState.json").read_text(encoding="utf-8"))
                at = (paths.cache_dir() / "worldState.json").stat().st_mtime
            except (OSError, ValueError):
                return {"ok": False, "message": error, "detail": detail}
    try:
        rows = arbys()
    except Exception:  # noqa: BLE001
        rows = []
    res = parse(ws, rows)
    res.update(ok=True, fetchedAt=int(at * 1000), error=error, arbysOk=bool(rows))
    return res
