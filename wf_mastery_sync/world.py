"""월드 상태: 중재·얼럿·균열·소티·집정관 사냥·바로 키티어.

- 공식 월드 상태: https://api.warframe.com/cdn/worldState.php (게임 클라이언트도 쓰는 공개 데이터, 1~2분 캐시)
  안 되면 예전 주소 https://content.warframe.com/dynamic/worldState.php 로 한 번 더
- 중재 일정: https://browse.wf/arbys.txt (중재는 미리 정해진 순서라 커뮤니티가 일정표를 공개함, 하루 캐시)
- 중재 티어(S~F): https://browse.wf/supplemental-data/arbyTiers.js (Arbitration Goons·arbi.guide 의 비투스 정수/분 기준,
  browse.wf 는 MIT). 일정과 함께 새로 받고, 못 받으면 내장 data/arby_tiers.json. 목록에 없는 노드는 F (browse.wf 와 같음)
- 이름 번역: 내장 data/world.json (WFCD/warframe-worldstate-data 한국어 + 영어 보충)
"""
from __future__ import annotations

import gzip
import json
import math
import re
import threading
import time
import urllib.request
from pathlib import Path

from . import __version__, net, paths

WORLDSTATE_URLS = ["https://api.warframe.com/cdn/worldState.php", "https://content.warframe.com/dynamic/worldState.php"]
WORLDSTATE_URL = WORLDSTATE_URLS[0]
ARBYS_URL = "https://browse.wf/arbys.txt"
ARBY_TIERS_URL = "https://browse.wf/supplemental-data/arbyTiers.js"
_TIER_RE = re.compile(r"""["']?([A-Za-z]+Node\d+)["']?\s*:\s*["']([SABCDF][+-]?)["']""")
WORLD_TTL = 90           # 초
FAIL_WAIT = 30           # 실패하면 이만큼은 다시 안 받음 (새로 고침 버튼은 예외)
ARBYS_TTL = 12 * 3600

_lock = threading.Lock()
_cache: dict = {"ws": None, "ws_at": 0.0, "arbys": None, "arbys_at": 0.0, "fail_at": 0.0, "fail": None, "url": 0}
_data: dict | None = None
vendor_source = None  # (now ms) -> 코다·테넷 상인 보너스 (vendors.current) — serve()에서만 넣음 (테스트는 위키를 안 부름)
acrithis_source = None  # (now ms) -> 아크리티스 이번 주 상품 (vendors.acrithis_now) — serve()에서만
descendia_source = None  # (now ms) -> 디센디아 이번 주 층별 보상 (vendors.descendia_now) — serve()에서만


def data() -> dict:
    global _data
    if _data is None:
        d = json.loads((paths.DATA_DIR / "world.json").read_text(encoding="utf-8"))
        try:  # 나이트웨이브·아르키메디아 한국어 + 빠진 세력 이름 (tools/build_worldtext.py, build_mobile 도 같게 합침)
            extra = json.loads((paths.DATA_DIR / "worldtext.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            extra = {}
        d["factions"] = {**d.get("factions", {}), **(extra.get("factions") or {})}
        d["nightwave"] = extra.get("nightwave") or {}
        d["conquest"] = extra.get("conquest") or {}
        d["calendar"] = extra.get("calendar") or {}  # 1999 달력 (tools/build_calendar.py)
        _data = d
    return _data


def _get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"wf-mastery-sync/{__version__}", "Accept-Encoding": "gzip",
                                               "Accept": "application/json, text/plain, */*", "Cache-Control": "no-cache"})
    with net.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if (r.headers.get("Content-Encoding") or "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return raw


# ---------------------------------------------------------------- 이름 풀이

def ms(v) -> int | None:
    """{"$date":{"$numberLong":"..."}} / {"$date": 123} / 123 → 밀리초"""
    if isinstance(v, dict):
        v = v.get("$date", v)
        if isinstance(v, dict):
            v = v.get("$numberLong")
    if isinstance(v, str):  # Edge Function ms() 와 같게: 숫자 글자만, true·'1_000'·'+5' 는 아님
        s = v.strip()
        return int(s) if re.fullmatch(r"-?[0-9]+", s) else None
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
        return int(v)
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


# ---------------------------------------------------------------- 두비리 순환로 (Edge Function world 와 같게)
_circuit: dict | None = None
_circuit_rank: dict | None = None


def _circuit_file() -> dict:
    try:
        return json.loads((paths.DATA_DIR / "circuit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def circuit_names() -> dict:
    """data/circuit.json (tools/build_mobile.py): {이름 정규화: [한국어, 컬렉션 열쇠, 좋은 인카논 2 강력 추천 · 1 추천 · 0]}"""
    global _circuit
    if _circuit is None:
        _circuit = _circuit_file().get("names") or {}
    return _circuit


def circuit_rank() -> dict:
    """컬렉션 열쇠 → 인카논 추천 순위 (1 = 가장 좋음, circuit.json rank = 휴대폰 items.json io)"""
    global _circuit_rank
    if _circuit_rank is None:
        _circuit_rank = _circuit_file().get("rank") or {}
    return _circuit_rank


def rank_hard(hard: list, rank_of) -> list:
    """순환로 강철의 길 인카논을 추천 순서로, 'o' = 이번 주 n순위 (휴대폰 docs/app.js renderWorld 와 같게)"""
    xs = [x for x in hard if isinstance(x, dict)]
    xs.sort(key=lambda x: rank_of(x.get("k")) or 999)
    return [{**x, "o": i + 1} if rank_of(x.get("k")) else x for i, x in enumerate(xs)]


def circuit_norm(s) -> str:
    """'AckAndBrunt' = 'Ack & Brunt' → 'ackandbrunt'"""
    return re.sub(r"[^a-z0-9]", "", str(s).lower().replace("&", "and"))


def circuit_entry(raw, table: dict) -> dict:
    hit = table.get(circuit_norm(raw))
    if isinstance(hit, list) and len(hit) >= 3:
        return {"name": hit[0], "k": hit[1], "g": hit[2]}
    return {"name": _CAMEL.sub(" ", str(raw)).strip(), "k": "", "g": 0}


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
        if not force and _cache["fail"] is not None and time.time() - _cache["fail_at"] < FAIL_WAIT:
            raise _cache["fail"]  # 방금 실패했으면 잠깐 기다렸다가 (창이 멈춘 것처럼 보이지 않게)
        first = _cache["url"]
    order = [first] + [i for i in range(len(WORLDSTATE_URLS)) if i != first]
    last: Exception | None = None
    for i in order:
        try:
            raw = _get(WORLDSTATE_URLS[i], timeout=15)
            ws = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(ws, dict) or not ("Time" in ws or "Sorties" in ws or "ActiveMissions" in ws):
                raise ValueError("월드 상태 형식이 아님")
            break
        except Exception as e:  # noqa: BLE001 - 다음 주소로
            last = e
    else:
        with _lock:
            _cache["fail"], _cache["fail_at"] = last, time.time()
        raise last
    with _lock:
        _cache["ws"], _cache["ws_at"], _cache["url"], _cache["fail"] = ws, time.time(), i, None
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
        _refresh_tiers()  # 티어도 같은 곳에서 (일정을 새로 받을 때만)
    elif not _tiers_file().is_file():
        _refresh_tiers()  # 업데이트 직후 (일정은 받아 둔 게 있는데 티어는 없음)
    rows = []
    for line in text.splitlines():
        parts = line.strip().split(",")
        if len(parts) >= 2 and parts[0].isdigit():
            rows.append((int(parts[0]), parts[1].strip()))
    rows.sort()
    with _lock:
        _cache["arbys"], _cache["arbys_at"] = rows, time.time()
    return rows


def _tiers_file() -> Path:
    return paths.cache_dir() / "arbyTiers.js"


def parse_tiers(text: str) -> dict[str, str]:
    """browse.wf 의 arbyTiers.js (window.arbyTiers = {SolNode106: "S", ...}) → {노드: 티어}"""
    return {m.group(1): m.group(2) for m in _TIER_RE.finditer(text or "")}


def _refresh_tiers() -> None:
    try:
        text = _get(ARBY_TIERS_URL, timeout=30).decode("utf-8")
    except (OSError, ValueError):
        return
    if len(parse_tiers(text)) >= 10:  # 이상한 걸 받았으면 저장하지 않음
        try:
            _tiers_file().write_text(text, encoding="utf-8")
        except OSError:
            pass
        with _lock:
            _cache.pop("tiers", None)


def arby_tiers() -> dict[str, str]:
    """중재 노드 → 티어. 받아 둔 것이 없거나 이상하면 내장 목록"""
    with _lock:
        if _cache.get("tiers"):
            return _cache["tiers"]
    tiers: dict[str, str] = {}
    try:
        tiers = parse_tiers(_tiers_file().read_text(encoding="utf-8"))
    except OSError:
        pass
    if len(tiers) < 10:
        try:
            tiers = json.loads((paths.DATA_DIR / "arby_tiers.json").read_text(encoding="utf-8"))["tiers"]
        except (OSError, ValueError, KeyError):
            tiers = {}
    with _lock:
        _cache["tiers"] = tiers
    return tiers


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


def _inv_rewards(reward) -> list[dict]:
    """침공 보상 → [{name, n, u}] (u = 게임 내부 이름 소문자 — 무기 부품이면 컬렉션과 맞춰 마스터 표시)"""
    out = []
    for c in (reward.get("countedItems") or []) if isinstance(reward, dict) else []:
        if not isinstance(c, dict):
            continue
        t = str(c.get("ItemType") or "")
        n = c.get("ItemCount")
        out.append({"name": item_name(t), "n": 1 if n is None else n, "u": t.lower()})
    return out


def _cq_name(cq: dict, box: str, tag) -> dict:
    """아르키메디아 편차·위험·개인 변수 → {name, desc} (worldtext.json conquest, 모르는 것은 영어 낱말로)"""
    tag = str(tag or "")
    hit = (cq.get(box) or {}).get((cq.get("alias") or {}).get(tag, tag))
    if isinstance(hit, list) and len(hit) >= 2:
        return {"name": hit[0], "desc": hit[1]}
    return {"name": _CAMEL.sub(" ", tag).replace("_", " ").strip(), "desc": ""}


_ARCHONS = {"amar": "집정관 아마르", "nira": "집정관 나이라", "boreal": "집정관 보리얼"}  # 게임 공식 한국어


def _archon_ko(name: str) -> str:
    low = name.lower()
    for k, v in _ARCHONS.items():
        if k in low:
            return v
    return name.replace("Archon ", "집정관 ")


CAL_SEASON = {"CST_WINTER": "겨울", "CST_SPRING": "봄", "CST_SUMMER": "여름", "CST_FALL": "가을"}
_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)  # 1999년 (윤년 아님)


def cal_date(day) -> str:
    """달력 날짜(1999년 1월 1일 = 1) → '1월 3일'"""
    if not isinstance(day, int) or isinstance(day, bool) or day < 1:
        return ""
    for m, n in enumerate(_MONTH_DAYS, 1):
        if day <= n:
            return f"{m}월 {day}일"
        day -= n
    return ""


def calendar_parse(ws: dict, table: dict, now_ms: int) -> dict | None:
    """1999 달력 (KnownCalendarSeasons, 매주 월요일 바뀜): 날마다 과제 c · 보상 r(둘 중 하나) · 강화 u(셋 중 하나) · 생일 p
    — Edge Function world centry 아래 calParse 와 같은 규칙. 내 진행도·고른 것은 공식 자료에 없음"""
    arr = lambda v: v if isinstance(v, list) else []  # noqa: E731
    txt = lambda v: v if isinstance(v, str) else ""  # noqa: E731
    for s in arr(ws.get("KnownCalendarSeasons")):
        if not isinstance(s, dict):
            continue
        exp = ms(s.get("Expiry"))
        if exp and exp < now_ms:
            continue
        days = []
        for dd in arr(s.get("Days")):
            if not isinstance(dd, dict):
                continue
            ev = []
            for e in arr(dd.get("events")):
                if not isinstance(e, dict):
                    continue
                t = txt(e.get("type"))
                if t == "CET_CHALLENGE":
                    tail = txt(e.get("challenge")).rsplit("/", 1)[-1]
                    hit = (table.get("c") or {}).get(tail)
                    name, desc = (hit[0], hit[1]) if isinstance(hit, list) and len(hit) >= 2 else \
                        (_CAMEL.sub(" ", tail.removeprefix("Calendar")).strip(), "")
                    ev.append({"t": "c", "name": name, "desc": desc})
                elif t == "CET_REWARD":
                    p = txt(e.get("reward"))
                    hit = (table.get("r") or {}).get(p)
                    ev.append({"t": "r", "name": hit if isinstance(hit, str) else _CAMEL.sub(" ", p.rsplit("/", 1)[-1]).strip(), "desc": ""})
                elif t == "CET_UPGRADE":
                    tail = txt(e.get("upgrade")).rsplit("/", 1)[-1]
                    hit = (table.get("u") or {}).get(tail)
                    ev.append({"t": "u", "name": hit if isinstance(hit, str) else _CAMEL.sub(" ", tail).strip(), "desc": ""})
                elif t == "CET_PLOT":
                    c = txt(e.get("dialogueConvo"))
                    hit = (table.get("p") or {}).get(c)
                    ev.append({"t": "p", "name": hit if isinstance(hit, str) else _CAMEL.sub(" ", c.removesuffix("Convo")).strip(), "desc": ""})
            day = dd.get("day")
            if isinstance(day, float) and day.is_integer():  # JSON 3.0 = JS 3
                day = int(day)
            if ev and isinstance(day, int) and not isinstance(day, bool):
                days.append({"day": day, "date": cal_date(day), "ev": ev})
        days.sort(key=lambda x: x["day"])
        season = txt(s.get("Season"))
        return {"season": CAL_SEASON.get(season, season), "activation": ms(s.get("Activation")), "expiry": exp, "days": days}
    return None


def parse(ws: dict, arb_rows: list[tuple[int, str]] | None = None, now: float | None = None,
          tiers: dict[str, str] | None = None) -> dict:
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
            # u = 게임 내부 이름(소문자, StoreItems 뺀 것) — 컬렉션과 맞춰 '마스터 안 함' 표시 (PC server baro_marks, 휴대폰 baroMark)
            "items": [{"name": item_name(i.get("ItemType", "")), "ducats": i.get("PrimePrice"),
                       "credits": i.get("RegularPrice"), "u": str(i.get("ItemType", "")).lower().replace("/storeitems/", "/")}
                      for i in (t.get("Manifest") or [])] if active else [],
        }
        break

    arb = {"current": None, "next": [], "best": []}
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
                        "start": start * 1000, "expiry": (start + 3600) * 1000,
                        "tier": (tiers.get(nid) or "F") if tiers is not None else None}
            arb["current"] = arb_entry(idx)
            arb["next"] = [arb_entry(i) for i in range(idx + 1, min(idx + 6, len(arb_rows)))]
            if tiers is not None:  # 다음 S·A 티어 (위 목록 뒤로, 48시간 안에서 3개까지)
                arb["best"] = [arb_entry(i) for i in range(idx + 6, min(idx + 49, len(arb_rows)))
                               if (tiers.get(arb_rows[i][1]) or "F")[0] in "SA"][:3]

    # 두비리 순환로 이번 주 보상: 일반 = 워프레임 3, 강철의 길 = 인카논 제네시스 5 (월요일 0시 UTC 에 바뀜)
    circuit = None
    for c in ws.get("EndlessXpSchedule") or []:
        if not isinstance(c, dict):
            continue
        exp = ms(c.get("Expiry"))
        if exp and exp < now_ms:
            continue
        cats = {}
        for x in c.get("CategoryChoices") or []:
            if isinstance(x, dict) and isinstance(x.get("Choices"), list):
                cats[x.get("Category")] = x["Choices"]
        t = circuit_names()
        circuit = {"activation": ms(c.get("Activation")), "expiry": exp,
                   "normal": [circuit_entry(n, t) for n in cats.get("EXC_NORMAL", [])],
                   "hard": [circuit_entry(n, t) for n in cats.get("EXC_HARD", [])]}
        break
    # 아이돌론의 평원 낮·밤 = 시터스 현상금이 끝나는 때 (마지막 50분이 밤, 한 바퀴 150분) — 오브 협곡·캠비온 퇴적지는 화면이 계산
    cetus = None
    for s in ws.get("SyndicateMissions") or []:
        if isinstance(s, dict) and s.get("Tag") == "CetusSyndicate" and ms(s.get("Expiry")):
            cetus = {"expiry": ms(s.get("Expiry"))}
            break

    # 침공: 끝난 것은 뺌. pct = 공격 쪽 진행 % (warframestat 과 같은 식, 인페스티드 공격이면 방어 쪽만 보상)
    invasions = []
    for i in ws.get("Invasions") or []:
        if not isinstance(i, dict) or i.get("Completed"):
            continue
        goal, cnt = i.get("Goal"), i.get("Count")
        if not isinstance(goal, (int, float)) or not isinstance(cnt, (int, float)) or goal <= 0 or abs(cnt) >= goal:
            continue
        att = str(i.get("Faction") or "")
        inf = att == "FC_INFESTATION"
        pct = (1 + cnt / goal) * (100 if inf else 50)
        invasions.append({"node": node(str(i.get("Node") or ""))["name"], "att": faction(att),
                          "def": faction(str(i.get("DefenderFaction") or "")), "inf": inf,
                          "pct": max(0, min(100, math.floor(pct + 0.5))),
                          "attR": _inv_rewards(i.get("AttackerReward")), "defR": _inv_rewards(i.get("DefenderReward"))})

    # 나이트웨이브 과제: 일일 → 주간 → 엘리트 주간 (진행도는 공식 자료에 없음)
    nightwave = None
    si = ws.get("SeasonInfo")
    if isinstance(si, dict):
        table = d.get("nightwave") or {}
        items = []
        for c in si.get("ActiveChallenges") or []:
            if not isinstance(c, dict):
                continue
            exp = ms(c.get("Expiry"))
            if exp and exp < now_ms:
                continue
            path = str(c.get("Challenge") or "")
            tail = path.rsplit("/", 1)[-1]
            kind = "d" if c.get("Daily") else "e" if "/WeeklyHard/" in path else "w"
            hit = table.get(tail)
            if isinstance(hit, list) and len(hit) >= 3:
                name, desc, st = hit[0], hit[1], hit[2]
            else:
                name, desc, st = _CAMEL.sub(" ", re.sub(r"^Season(Daily|WeeklyHard|Weekly)", "", tail)).strip(), "", 0
            items.append({"kind": kind, "name": name, "desc": desc, "standing": st, "expiry": exp})
        items.sort(key=lambda x: ("dwe".index(x["kind"]), x["expiry"] or 0))
        nightwave = {"season": si.get("Season"), "expiry": ms(si.get("Expiry")), "items": items}

    # 아르키메디아: 심층(CT_LAB)·템포럴(CT_HEX) — 미션마다 편차·위험(엘리트에서 더해지는 위험은 hard), 개인 변수
    archimedea = []
    cq = d.get("conquest") or {}
    for c in ws.get("Conquests") or []:
        if not isinstance(c, dict):
            continue
        exp = ms(c.get("Expiry"))
        if exp and exp < now_ms:
            continue
        box = {"CT_LAB": "lab", "CT_HEX": "hex"}.get(c.get("Type"))
        if not box:
            continue
        missions = []
        for m in c.get("Missions") or []:
            if not isinstance(m, dict):
                continue
            diffs = {x.get("type"): x for x in m.get("difficulties") or [] if isinstance(x, dict)}
            nm, hd = diffs.get("CD_NORMAL") or {}, diffs.get("CD_HARD") or {}
            risks = [str(r) for r in nm.get("risks") or []]
            extra = [str(r) for r in hd.get("risks") or [] if str(r) not in risks]
            missions.append({"mission": mission(str(m.get("missionType") or "")), "faction": faction(str(m.get("faction") or "")),
                             "dev": _cq_name(cq, box, nm.get("deviation") or hd.get("deviation")),
                             "risks": [_cq_name(cq, "risk", r) for r in risks], "hard": [_cq_name(cq, "risk", r) for r in extra]})
        archimedea.append({"kind": box, "expiry": exp, "missions": missions,
                           "vars": [_cq_name(cq, "pers", v) for v in c.get("Variables") or []]})
    archimedea.sort(key=lambda a: a["kind"] != "lab")

    calendar = calendar_parse(ws, d.get("calendar") or {}, now_ms)

    return {"time": (ws.get("Time") or int(now)) * 1000, "fissures": fissures, "alerts": alerts,
            "arbitration": arb, "sortie": sortie, "archon": archon, "baro": baro, "circuit": circuit, "cetus": cetus,
            "invasions": invasions, "nightwave": nightwave, "archimedea": archimedea, "calendar": calendar}


def get(force: bool = False) -> dict:
    """화면용 월드 상태. 실패하면 마지막으로 받은 것 + 오류 문구."""
    error = detail = None
    try:
        ws, at = worldstate(force)
    except Exception as e:  # noqa: BLE001
        error = f"월드 상태를 새로 받지 못했습니다. {net.describe(e)}"
        detail = f"{type(e).__name__}: {e}"[:300]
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
    try:
        tiers = arby_tiers()
    except Exception:  # noqa: BLE001 - 티어는 덤
        tiers = None
    res = parse(ws, rows, tiers=tiers)
    if vendor_source:
        try:
            v = vendor_source(int(time.time() * 1000))
            if v:
                res["vendors"] = v
        except Exception:  # noqa: BLE001 - 위키 값은 덤
            pass
    if acrithis_source:
        try:
            a = acrithis_source(int(time.time() * 1000))
            if a:
                res["acrithis"] = a
        except Exception:  # noqa: BLE001 - 위키 값은 덤
            pass
    if descendia_source:
        try:
            ds = descendia_source(int(time.time() * 1000))
            if ds:
                res["descendia"] = ds
        except Exception:  # noqa: BLE001 - 위키 값은 덤
            pass
    res.update(ok=True, fetchedAt=int(at * 1000), error=error, arbysOk=bool(rows),
               detail=detail if error else None, stale=time.time() - at > 20 * 60)
    return res
