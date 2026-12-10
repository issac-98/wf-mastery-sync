"""모드·아케인 도감 — 얻는 곳 정리 (설계 design/2026-12-10-mod-arcane-codex.md)

tools/build_codex.py 가 이 함수들로 data/codex.json(목록 + 얻는 곳 상위 5곳)·data/codex_src.json(전체 얻는 곳)을 만든다.
화면(PC data/web/codex.js ↔ 휴대폰 docs/app.js)은 만들어진 파일을 그대로 그린다.

얻는 곳 한 줄 = {w: 장소, k: mission|enemy|bounty|shop|quest|relic|other, c: 확률(%)|None, x?: 설명·가격, e?: 1(이벤트 때만), u?: [적 이름…]}
- 순서: 이벤트 아닌 드롭(확률 높은 순) → 상점 → 이벤트. 미션(로테이션당)·적(한 마리당)·현상금(단계당) 확률은 그냥 같은 숫자로 비교.
- 같은 확률·같은 세력의 적이 3종 이상이면 '그리니어 적 4종' 한 줄로 묶음 (u = 이름들).
"""
from __future__ import annotations

import re

from . import acquisition

# ---------------------------------------------------------------- 종류 (게임 표기)

MOD_TYPES = {"Warframe Mod": "warframe", "Primary Mod": "primary", "Shotgun Mod": "shotgun", "Secondary Mod": "secondary",
             "Melee Mod": "melee", "Stance Mod": "stance", "Companion Mod": "companion", "Archwing Mod": "archwing",
             "Arch-Gun Mod": "archgun", "Arch-Melee Mod": "archmelee", "Parazon Mod": "parazon", "K-Drive Mod": "kdrive",
             "Necramech Mod": "necramech", "Railjack Mod": "railjack", "Plexus Mod": "plexus", "Posture Mod": "posture",
             "Peculiar Mod": "peculiar", "Tektolyst Artifact Mod": "tektolyst"}
ARC_TYPES = {"Warframe Arcane": "warframe", "Arcane": "warframe", "Primary Arcane": "primary", "Bow Arcane": "primary",
             "Shotgun Arcane": "primary", "Secondary Arcane": "secondary", "Melee Arcane": "melee",
             "Operator Arcane": "operator", "Amp Arcane": "amp", "Zaw Arcane": "zaw", "Kitgun Arcane": "kitgun"}
GROUPS = {
    "mods": [["warframe", "워프레임"], ["primary", "주무기"], ["shotgun", "샷건"], ["secondary", "보조무기"], ["melee", "근접"],
             ["stance", "스탠스"], ["companion", "동반자"], ["archwing", "아크윙"], ["archgun", "아크윙 총기"],
             ["archmelee", "아크윙 근접"], ["parazon", "파라존"], ["kdrive", "K-드라이브"], ["necramech", "네크라메크"],
             ["railjack", "레일잭"], ["plexus", "플렉서스"], ["posture", "자세"], ["peculiar", "특수"], ["tektolyst", "텍톨리스트"]],
    "arcanes": [["warframe", "워프레임"], ["primary", "주무기"], ["secondary", "보조무기"], ["melee", "근접"],
                ["operator", "오퍼레이터"], ["amp", "앰프"], ["zaw", "자우"], ["kitgun", "킷건"]],
}
RARITY = {"Common": "c", "Uncommon": "u", "Rare": "r", "Legendary": "l", "Peculiar": "p", "Amalgam": "l"}

# 드롭표에 있어도 지금은 할 수 없는 곳 (기간 한정 이벤트) — 드롭표 장소를 훑어 정함 (2026-12-10)
EVENT_RE = re.compile(r"Plague Star|Ghoul|Galleon Of Ghouls|^Operation[: ]|Operational Supply|Razorback|Void-Signal"
                      r"|Thermia|Scarlet Spear|Orphix", re.I)


def include(m: dict) -> bool:
    """WFCD 항목을 도감에 넣을지 (포커스 노드·세트 보너스 내부 항목·리벤 자리·초보자용 중복은 뺌)"""
    name = m.get("name") or ""
    if m.get("type") not in MOD_TYPES and m.get("type") not in ARC_TYPES:
        return False
    if not name or re.fullmatch(r"[A-Za-z]+setmod", name, re.I) or "Riven" in name or name.startswith("Flawed "):
        return False
    return "/Beginner/" not in (m.get("uniqueName") or "")


def group_of(m: dict) -> str:
    return MOD_TYPES.get(m.get("type")) or ARC_TYPES.get(m.get("type")) or ""


def is_arcane(m: dict) -> bool:
    return m.get("type") in ARC_TYPES


def stat_text(ko_entry: dict | None) -> str:
    """최대 랭크 효과 (tools/build_mod_data.py 와 같은 방법)"""
    levels = (ko_entry or {}).get("levelStats") or []
    if not levels:
        return ""
    seen, out = set(), []
    for st in levels[-1].get("stats") or []:  # 같은 줄이 두 번 있는 아케인이 있음 ('+1 아케인 부활') → 처음 것만
        keep = [x for x in (y.strip() for y in re.split(r"\\n|\n", st)) if x and x not in seen]
        seen.update(keep)
        if keep:
            out.append(" ".join(keep))
    text = " / ".join(out)
    text = re.sub(r"<[^>]*>", "", text)
    return re.sub(r"\s+", " ", text).strip()[:140]


# ---------------------------------------------------------------- 얻는 곳

# 드롭표 장소 중 place_ko 가 적('처치')으로 잘못 보거나 영어로 남기는 것 (정규식, 처음 맞는 것) → (한국어, 종류)
PLACE_FIX = [
    (r"Derelict Vault", lambda m: ("오로킨 유적 금고", "mission")),
    (r"Cephalon Simaris", lambda m: ("세팔론 시마리스 상점", "shop")),
    (r"Arbitrations, Rotation ([ABC])", lambda m: (f"중재, 로테이션 {m[1]}", "mission")),
    (r"Nightmare Mode Rewards, Rotation ([ABC])", lambda m: (f"악몽 미션 보상, 로테이션 {m[1]}", "mission")),
    (r"Duviri Static Undercroft Portal( \(Steel Path\))?", lambda m: ("두비리 언더크로프트 포털" + (" (강철의 길)" if m[1] else ""), "mission")),
    (r"Orb Vallis - (.+) Enemies", lambda m: (f"오브 협곡 {m[1]} 구역의 적", "enemy")),
    (r"(Eidolon \w+) \(Capture\)", lambda m: (f"{m[1]} 포획", "enemy")),
    (r"The Descendia: (.+) Arcane Rewards( \(Steel Path\))?",
     lambda m: (f"디센디아 {m[1].replace(' and ', '·')} 아케인 보상" + (" (강철의 길)" if m[2] else ""), "mission")),
]


def _fix_place(raw: str):
    for pat, fn in PLACE_FIX:
        m = re.fullmatch(pat, raw)
        if m:
            return fn(m)
    return None


def line(place_en: str, chance, rarity: str | None = None) -> dict:
    text, kind = _fix_place(acquisition._HTML.sub("", place_en).strip()) or acquisition.place_ko(place_en)
    w, _, note = text.partition(" — ")
    w = fix_faction(w)
    c = acquisition._num(chance)
    out = {"w": w, "k": kind, "c": c if c is not None and c == c and kind != "shop" else None}  # NaN 은 모름으로, 상점은 확률 없음
    if note and kind != "enemy":  # 적 설명('그리니어 미션에서 나옵니다')은 이름의 '(그리니어 적)'과 같아서 뺌
        out["x"] = note
    if EVENT_RE.search(acquisition._HTML.sub("", place_en)):
        out["e"] = 1
    return out


# 적 세력 표기: 자료의 영어 세력 → 게임 표기, 뜻 없는 것('Dummy' 등)은 뺌
FACTION_KO = {"Infestation": "인페스티드", "MITW": "속삭임", "TENNO": "텐노"}
FACTION_DROP = {"Garuda", "Ash", "Dummy", "Neutral"}


def fix_faction(w: str) -> str:
    m = re.search(r" \(([^()]+) 적\)$", w)
    if not m:
        return w
    if m.group(1) in FACTION_DROP:
        return w[:m.start()]
    return w[:m.start()] + f" ({FACTION_KO.get(m.group(1), m.group(1))} 적)"


def _faction(w: str) -> str:
    m = re.search(r"\(([^()]+) 적\)$", w)
    return m.group(1) if m else ""


def _enemy_name(w: str) -> str:
    return re.sub(r" 처치 \([^()]+\)$", "", w)


def summarize(drops: list[dict], shop: list[dict]) -> list[dict]:
    """drops = 드롭표 항목 [{place, item, rarity, chance}], shop = [{w, x[, e]}] → 정리된 줄 목록"""
    best: dict[str, dict] = {}
    for d in drops:
        ln = line(d["place"], d.get("chance"), d.get("rarity"))
        old = best.get(ln["w"])
        if old is None or (ln["c"] or 0) > (old["c"] or 0):
            best[ln["w"]] = ln
    lines = list(best.values())
    # 같은 확률·같은 세력의 적 3종 이상 → 한 줄
    groups: dict[tuple, list[dict]] = {}
    for ln in lines:
        if ln["k"] == "enemy" and not ln.get("e"):
            groups.setdefault((ln["c"], _faction(ln["w"])), []).append(ln)
    out = [ln for ln in lines if not (ln["k"] == "enemy" and not ln.get("e")
                                      and len(groups[(ln["c"], _faction(ln["w"]))]) >= 3)]
    for (c, fac), g in groups.items():
        if len(g) >= 3:
            names = sorted(_enemy_name(x["w"]) for x in g)
            out.append({"w": f"{fac + ' ' if fac else ''}적 {len(g)}종", "k": "enemy", "c": c, "u": names})
    shops = [{"w": s["w"], "k": "shop", "c": None, **({"x": s["x"]} if s.get("x") else {}), **({"e": 1} if s.get("e") else {})}
             for s in shop]
    sold = {s["w"] for s in shops}
    out = [x for x in out if not (x["k"] == "shop" and x["w"] in sold)]  # 드롭표에도 상점으로 적힌 것(시마리스)은 상점표 줄로
    now = sorted((x for x in out if not x.get("e")), key=lambda x: (-(x["c"] or 0), x["w"]))
    ev = sorted((x for x in out if x.get("e")), key=lambda x: (-(x["c"] or 0), x["w"]))
    ev_shop = [s for s in shops if s.get("e")][:1]  # 이벤트 상점은 이벤트마다 가격만 달라서 한 줄 (가격은 처음 것)
    return now + [s for s in shops if not s.get("e")] + ev + ev_shop


def special(name_en: str, lines: list[dict], group: str = "") -> str:
    """'' | 'baro'(바로 키티어가 가끔 가져옴) | 'pet'(동반자와 함께 얻음 — 기본 모드) | 'none'(알려진 얻는 곳 없음) | 'event'(이벤트 때만)"""
    if not lines:
        if name_en.startswith(("Primed ", "Amalgam ")):
            return "baro"
        return "pet" if group == "companion" else "none"
    return "event" if all(x.get("e") for x in lines) else ""


def row(m: dict, ko: dict, lines: list[dict], slug: str) -> dict:
    """codex.json 한 줄 (src 는 상위 5곳, 적 이름 목록 u 는 빼고 — 전체는 codex_src.json)"""
    k = ko.get(m["uniqueName"]) or {}
    out = {"n": m["name"], "k": k.get("name") or m["name"], "g": group_of(m), "r": RARITY.get(m.get("rarity") or "", ""),
           "m": int(m.get("fusionLimit") or max(len(m.get("levelStats") or []) - 1, 0)), "s": stat_text(k)}  # 아케인은 levelStats 수로
    if not is_arcane(m):
        out["p"] = (m.get("polarity") or "")[:3]
        out["d"] = int(m.get("baseDrain") or 0)
    out.update({"t": slug, "src": [{kk: v for kk, v in x.items() if kk != "u"} | ({"n": len(x["u"])} if "u" in x else {})
                                   for x in lines[:5]],
                "ns": len(lines), "h": special(m["name"], lines, group_of(m))})
    return out


# ---------------------------------------------------------------- PC 서버가 돌려주는 것 (파일을 한 번 읽어 기억)

_files: dict[str, dict] = {}


def _load(name: str) -> dict:
    if name not in _files:
        from . import paths
        import json
        _files[name] = json.loads((paths.DATA_DIR / name).read_text(encoding="utf-8"))
    return _files[name]


def data() -> dict:
    """/api/codex — codex.json 그대로"""
    return _load("codex.json")


def full_sources(name_en: str) -> list[dict]:
    """/api/codex/src — 한 항목의 전체 얻는 곳 (5곳 이하면 codex.json 의 src 가 전부라 그대로)"""
    key = (name_en or "").strip().lower()
    got = _load("codex_src.json").get(key)
    if got is not None:
        return got
    d = data()
    row = next((r for r in d["mods"] + d["arcanes"] if r["n"].lower() == key), None)
    return row["src"] if row else []
