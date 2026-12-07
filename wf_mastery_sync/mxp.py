"""마스터리 XP 합계 · 다음 MR까지 · 쉽게 채울 수 있는 것 추천.

계산 규칙 (휴대폰 docs/app.js mxpCalc·mxpAdj40·mxpRec 와 같게 — 한쪽을 바꾸면 다른 쪽도):
- 장비: 공식 프로필의 장비별 누적 경험치(XPInfo) → 랭크 = floor(√(경험치 / 단위)), 최대 랭크까지.
  단위 1000(워프레임·동반자·아크윙·K-드라이브·플렉서스·네크라메크)은 랭크당 200, 단위 500(무기·앰프·킷건·자우)은 100.
  랭크 40 장비(쿠바·테넷·코다·파라세시스·네크라메크)의 31~40 은 포르마로 올려서 경험치로 알 수 없음 → 30까지만 세고,
  컬렉션의 '40 찍음' 체크가 있으면 화면에서 더함(adjust40). 자료 data/mxp.json 의 x (tools/build_mxp.py).
- 노드 해금(스타 차트): 프로필 Missions 의 노드 처음 완료 = 노드 마스터리(정션 1,000), Tier 1(강철의 길)이면 같은 양 한 번 더.
- 인트린직(레일잭·드리프터): 랭크당 1,500 (프로필 PlayerSkills 의 LPS_…, 10까지).
- MR n 까지 누적: n ≤ 30 이면 2,500 × n², 그 위(전설)는 2,250,000 + 147,500 × (n − 30).
내 계정(MR 36, 2026-11-27 기록)으로 3,135,000 ≤ 합계 < 3,282,500 확인.
"""
from __future__ import annotations

import json
import math
import re

from . import paths

FRAME_PREFIX = ("/lotus/powersuits/", "/lotus/types/sentinels/", "/lotus/types/friendly/pets/",
                "/lotus/types/vehicles/hoverboard/", "/lotus/types/game/crewship/railjack/defaultharness")
NO_MASTERY = ("/kavat/khorakavatpowersuit", "/kavat/khoraprimekavatpowersuit")  # 베나리 (워프레임 경로지만 마스터리 없음)
CREWSHIP = "/lotus/types/game/crewship/"  # 플렉서스(defaultharness) 말고는 마스터리 없음
INTRINSIC_XP = 1500
INTRINSIC_MAX = 10
FRAME_SLOTS = {"warframe", "companion", "archwing", "kdrive"}  # 랭크당 200
# 얻기는 쉬워도 랭크 올리기 어려운 것 (추천을 따로 묶음) — 휴대폰 MXP_HARD 와 같게
HARD = {"archwing": "아크윙 미션에서만 경험치", "archweapon": "아크윙 미션에서 경험치 (지상은 아크건 배치기)",
        "archmelee": "아크윙 미션에서만 경험치", "kdrive": "K-드라이브 트릭·레이스로만 경험치"}

_data: dict | None = None


def data() -> dict:
    global _data
    if _data is None:
        try:
            _data = json.loads((paths.DATA_DIR / "mxp.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _data = {}
        _data.setdefault("n", {})
        _data.setdefault("x", {})
        _data.setdefault("k", {})
        _data.setdefault("p", [])
    return _data


def default_spec(u: str):
    """무기 목록에 없는 장비: [최대 랭크, 단위], 마스터리가 없으면 0"""
    if any(s in u for s in NO_MASTERY):
        return 0
    if u.startswith(FRAME_PREFIX):
        return [30, 1000]
    if u.startswith(CREWSHIP):
        return 0
    return [30, 500]


def threshold(n: int) -> int:
    n = max(0, int(n))
    return 2500 * n * n if n <= 30 else 2_250_000 + 147_500 * (n - 30)


def calc(xp: dict[str, int], missions: dict[str, int] | None, skills: dict[str, int] | None) -> dict:
    """snapshot.mxp: eq 장비 · sc 노드 해금 · sp 강철의 길 · ir 인트린직 · il 남은 인트린직 랭크 · nl/sl 안 깬 노드(일반/강철의 길)
    · kd K-드라이브 덱 랭크 {내부 이름: 랭크} (경험치가 있는 것만, 2.28.1~ — 없으면 예전 기록이라 K-드라이브 추천을 안 함)"""
    d = data()
    eq = 0
    kd = {}
    for u, v in (xp or {}).items():
        spec = d["x"].get(u)
        if spec is None:
            spec = default_spec(u)
        if not spec or not v or v <= 0:
            continue
        mx, unit = spec
        rank = min(int(math.sqrt(v / unit)), mx, 30)
        eq += rank * unit // 5
        if u in d["k"]:
            kd[u] = rank
    ms = missions or {}
    sc = sp = 0
    nl, sl = [], []
    for tag, (exp, _name, _planet) in d["n"].items():
        if tag in ms:
            sc += exp
            if ms[tag] == 1:
                sp += exp
            else:
                sl.append(tag)
        else:
            nl.append(tag)
            sl.append(tag)
    ranks = [min(max(int(v), 0), INTRINSIC_MAX) for k, v in (skills or {}).items() if k.startswith("LPS_")]
    il = (len(ranks) * INTRINSIC_MAX - sum(ranks)) if ranks else 0
    return {"eq": eq, "sc": sc, "sp": sp, "ir": sum(ranks) * INTRINSIC_XP, "il": il, "nl": nl, "sl": sl, "kd": kd}


def kdrive_cands(m: dict | None) -> list[dict]:
    """K-드라이브 덱 (컬렉션에 없음) → recommend 의 cands. snapshot 에 kd 가 없으면(예전 기록) 빈 목록"""
    kd = (m or {}).get("kd")
    if not isinstance(kd, dict):
        return []
    out = []
    for u, (name, tier, how) in data()["k"].items():
        rank = int(kd.get(u) or 0)
        out.append({"key": "kdrive:" + u.rsplit("/", 1)[1], "name": name, "slot": "kdrive",
                    "code": "m" if rank >= 30 else "p" if u in kd else "n", "rank": rank, "max": 30, "mr": None,
                    "owned": False, "ez": [tier, how] if tier else None})
    return out


def node_view(m: dict | None) -> list[dict]:
    """행성마다 노드 진행도 (휴대폰 mxpNodes 와 같게): [{planet, total, done, steel, left, sleft, nodes: [[이름, 깸, 강철의 길 깸]]}]
    — 행성은 mxp.json p 순서, 노드는 n 순서. left/sleft = 안 깬 노드 마스터리"""
    if not m or not isinstance(m.get("nl"), list) or not isinstance(m.get("sl"), list):
        return []
    d = data()
    nl, sl = set(m["nl"]), set(m["sl"])
    by: dict[str, dict] = {}
    for tag, (exp, name, planet) in d["n"].items():
        g = by.setdefault(planet, {"planet": planet, "total": 0, "done": 0, "steel": 0, "left": 0, "sleft": 0, "nodes": []})
        dn, st = tag not in nl, tag not in sl
        g["total"] += 1
        g["done"] += dn
        g["steel"] += st
        g["left"] += 0 if dn else exp
        g["sleft"] += 0 if st else exp
        g["nodes"].append([name, dn, st])
    order = d["p"]
    return sorted(by.values(), key=lambda g: order.index(g["planet"]) if g["planet"] in order else len(order))


def node_keys(m: dict | None) -> set[str]:
    """친구 통계 완료 목록에 넣는 깬 노드: 'node:<태그>' · 강철의 길 'steel:<태그>' (휴대폰 stNodeKeys)"""
    if not m or not isinstance(m.get("nl"), list) or not isinstance(m.get("sl"), list):
        return set()
    nl, sl = set(m["nl"]), set(m["sl"])
    out = set()
    for tag in data()["n"]:
        if tag not in nl:
            out.add("node:" + tag)
        if tag not in sl:
            out.add("steel:" + tag)
    return out


def adjust40(items: dict, flags: dict, max_of: dict) -> int:
    """'40 찍음' 체크한 랭크 40 무기: 30까지만 센 것에 남은 랭크 × 100 (snapshot.items 의 랭크 기준)"""
    add = 0
    for key, f in (flags or {}).items():
        if not (f or {}).get("rank40") or max_of.get(key) != 40:
            continue
        it = items.get(key)
        rank = it[1] if isinstance(it, list) and len(it) > 1 and isinstance(it[1], int) else 0
        add += (40 - min(rank, 30)) * 100
    return add


def summary(m: dict | None, mr, adj: int = 0) -> dict | None:
    if not m or not isinstance(mr, int):
        return None
    total = int(m.get("eq", 0)) + int(m.get("sc", 0)) + int(m.get("sp", 0)) + int(m.get("ir", 0)) + adj
    cur, nxt = threshold(mr), threshold(mr + 1)
    d = data()["n"]
    return {"mr": mr, "total": total, "cur": cur, "next": nxt, "need": max(0, nxt - total),
            "pct": max(0, min(100, round((total - cur) * 100 / (nxt - cur)))) if nxt > cur else 100,
            "parts": {"eq": int(m.get("eq", 0)) + adj, "sc": int(m.get("sc", 0)), "sp": int(m.get("sp", 0)), "ir": int(m.get("ir", 0))},
            "nodes": {"left": len(m.get("nl", [])), "xp": sum(d[t][0] for t in m.get("nl", []) if t in d)},
            "steel": {"left": len(m.get("sl", [])), "xp": sum(d[t][0] for t in m.get("sl", []) if t in d)},
            "intr": {"left": int(m.get("il", 0)), "xp": int(m.get("il", 0)) * INTRINSIC_XP}}


def label(mr: int) -> str:
    return f"전설 {mr - 30}" if mr > 30 else f"MR {mr}"


# ---------------------------------------------------------------- 쉽게 얻는 것

_SHOP = re.compile(r"^([^:]*상점)[^:]*:")
_HARD = ("이벤트", "항상 있지는 않습니다", "주마다", "바로 키티어", "나이트웨이브", "침공")


def ease(how: list[str] | None):
    """얻는 법 문장(acquisition how) → [쉬움 단계, 짧은 설명] (1 크레딧 설계도 · 2 도장 연구 · 3 상점·퀘스트 · 4 부품 파밍 · 5 성유물),
    어려운 것(볼트된 성유물·이벤트·바로 키티어·리치 등)은 None. build_mobile.py 가 휴대폰 items.json 의 ez 로 넣음."""
    lines = [h for h in (how or []) if isinstance(h, str) and not h.startswith("또는 마켓에서 완제품")]
    for h in lines:
        if h.startswith(("마켓에서 설계도 구매", "마켓에서 크레딧으로")):
            return [1, h.split(" (")[0] if h.startswith("마켓에서 설계도") else "마켓에서 크레딧으로 구매"]
    for h in lines:
        if h.startswith("클랜 도장"):
            return [2, "클랜 도장 연구"]
    for h in lines:
        if any(w in h for w in _HARD):
            continue
        m = _SHOP.match(h)
        if m:
            return [3, m.group(1).strip()]
        if h.startswith("퀘스트 '") and "보상" in h:
            return [3, h.split(" 보상")[0] + " 보상"]
    for h in lines:
        if h.startswith("부품 파밍:"):
            where = h.split(":", 1)[1].strip().split(", ")
            return [4, "파밍: " + ", ".join(where[:2])]
    for h in lines:
        if h.startswith("프라임:") and ("지금 미션에서 나오는 성유물" in h or "지금 미션에서 나오는 렐릭" in h):  # 렐릭 = 2.28.0 까지 표기
            return [5, "성유물 (지금 나오는 것)"]
    return None


def recommend(cands: list[dict], my_mr) -> dict:
    """cands: [{key, name, slot, code(m·p·n·c·x·u), rank, max, mr, owned, ez}] (워프레임은 기본·프라임 따로)
    → lv: 레벨만 올리면 되는 것 (경험치가 있거나 보유) · get: 쉽게 얻는 것 (단계 순)
      · hard: 그중 랭크 올리기 어려운 것(HARD: 아크윙·아크윙 총기·아크윙 근접·K-드라이브)만 따로 (가진 것 먼저, 그다음 단계 순)"""
    lv, get, hard = [], [], []
    for c in cands:
        if c.get("code") not in ("p", "n"):
            continue
        per = 200 if c.get("slot") in FRAME_SLOTS else 100
        cap = min(int(c.get("max") or 30), 30)
        rank = int(c.get("rank") or 0)
        gain = (cap - rank) * per
        if gain <= 0:
            continue
        row = {"key": c["key"], "name": c["name"], "slot": c.get("slot"), "gain": gain, "rank": rank, "cap": cap}
        why = HARD.get(c.get("slot"))
        if c["code"] == "p" or c.get("owned"):
            if why:
                hard.append({**row, "tier": 0, "how": "", "why": why})
            else:
                lv.append(row)
        elif c.get("ez") and (not isinstance(c.get("mr"), int) or not isinstance(my_mr, int) or c["mr"] <= my_mr):
            if why:
                hard.append({**row, "tier": c["ez"][0], "how": c["ez"][1], "why": why})
            else:
                get.append({**row, "tier": c["ez"][0], "how": c["ez"][1]})
    lv.sort(key=lambda r: (r["cap"] - r["rank"], -r["gain"], r["key"]))
    get.sort(key=lambda r: (r["tier"], -r["gain"], r["key"]))
    hard.sort(key=lambda r: (r["tier"], r["cap"] - r["rank"], -r["gain"], r["key"]))
    return {"lv": lv, "get": get, "hard": hard}
