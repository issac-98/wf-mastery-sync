"""모드·아케인·자원 도감 — 얻는 곳 정리 (설계 design/2026-12-10-mod-arcane-codex.md, 자원은 2.33.0)

tools/build_codex.py 가 이 함수들로 data/codex.json(목록 + 얻는 곳 상위 5곳)·data/codex_src.json(전체 얻는 곳)을 만든다.
화면(PC data/web/codex.js ↔ 휴대폰 docs/app.js)은 만들어진 파일을 그대로 그린다.

얻는 곳 한 줄 = {w: 장소, k: mission|enemy|bounty|shop|quest|relic|other, c: 확률(%)|None, x?: 설명·가격, e?: 1(이벤트 때만), u?: [적 이름…]}
- 순서: 이벤트 아닌 드롭(확률 높은 순) → 상점 → 이벤트. 미션(로테이션당)·적(한 마리당)·현상금(단계당) 확률은 그냥 같은 숫자로 비교.
- 같은 확률·같은 세력의 적이 3종 이상이면 '그리니어 적 4종' 한 줄로 묶음 (u = 이름들, 모두 같은 곳에서 나오면 x 도).
"""
from __future__ import annotations

import re

from . import acquisition

# ---------------------------------------------------------------- 종류 (게임 표기: Shotgun 산탄총, Claws 클로, Zaw 조우, Kitgun 키트건 — 2.34.0)

MOD_TYPES = {"Warframe Mod": "warframe", "Primary Mod": "primary", "Shotgun Mod": "shotgun", "Secondary Mod": "secondary",
             "Melee Mod": "melee", "Stance Mod": "stance", "Companion Mod": "companion", "Archwing Mod": "archwing",
             "Arch-Gun Mod": "archgun", "Arch-Melee Mod": "archmelee", "Parazon Mod": "parazon", "K-Drive Mod": "kdrive",
             "Necramech Mod": "necramech", "Railjack Mod": "railjack", "Plexus Mod": "plexus", "Posture Mod": "posture",
             "Peculiar Mod": "peculiar", "Tektolyst Artifact Mod": "tektolyst"}
ARC_TYPES = {"Warframe Arcane": "warframe", "Arcane": "warframe", "Primary Arcane": "primary", "Bow Arcane": "primary",
             "Shotgun Arcane": "primary", "Secondary Arcane": "secondary", "Melee Arcane": "melee",
             "Operator Arcane": "operator", "Amp Arcane": "amp", "Zaw Arcane": "zaw", "Kitgun Arcane": "kitgun"}
GROUPS = {
    "mods": [["warframe", "워프레임"], ["primary", "주무기"], ["shotgun", "산탄총"], ["secondary", "보조무기"], ["melee", "근접"],
             ["stance", "스탠스"], ["companion", "동반자"], ["archwing", "아크윙"], ["archgun", "아크윙 총기"],
             ["archmelee", "아크윙 근접"], ["parazon", "파라존"], ["kdrive", "K-드라이브"], ["necramech", "네크라메크"],
             ["railjack", "레일잭"], ["plexus", "플렉서스"], ["posture", "클로 스탠스"], ["peculiar", "페큘리어"], ["tektolyst", "텍톨리스트 유물"]],
    "arcanes": [["warframe", "워프레임"], ["primary", "주무기"], ["secondary", "보조무기"], ["melee", "근접"],
                ["operator", "오퍼레이터"], ["amp", "앰프"], ["zaw", "조우"], ["kitgun", "키트건"]],
    "res": [["basic", "일반 자원"], ["railjack", "레일잭 자원"], ["gem", "광석·보석"], ["plant", "식물·버섯"],
            ["region", "지역 자원"], ["shard", "집정관 샤드"]],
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
    if not name or re.fullmatch(r"[A-Za-z]+setmod", name, re.I) or "Riven" in name or name.startswith("Flawed ") \
            or "SampleAntique" in (m.get("uniqueName") or ""):  # 텍톨리스트 유물 자리 채우기(게임에 없음)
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
     lambda m: (f"디센디아 {m[1].replace(' and ', '·').replace(' Triple', '')} 아케인 보상" + (" (강철의 길)" if m[2] else ""), "mission")),
    (r"(Deep|Temporal) Archimedea (Silver|Gold|Legendary) Rewards",
     lambda m: (f"{'심층' if m[1] == 'Deep' else '템포럴'} 아르키메디아 {({'Silver': '은', 'Gold': '금', 'Legendary': '전설'})[m[2]]} 보상", "mission")),
    (r"Entrati Netracell Coffer( \(.*\))?", lambda m: ("네트라셀 보상 상자", "mission")),
]


# 게임 자료(export-plus)에 아직 없는 새 적 (업데이트 45, 위키 2026-12-16) → (세력, 나오는 곳). 게임 공식 한국어가 없어서 영어 그대로,
# 자료에 생기면(enemy_ko 가 세력을 붙이면) 이 표는 세력을 덮지 않고 나오는 곳만 더함
ENEMY_NEW = [(r"Drowner \w+", "Fornax Drowners", "Fornax"), (r"Sump \w+", "Sump Dazannah", "페리타")]
ENEMY_WHERE = {"Kuva Bailiff": "쿠바 요새"}  # 이미 아는 적이지만 나오는 곳이 한 곳뿐인 것


def _new_enemy(raw: str):
    for pat, fac, where in ENEMY_NEW:
        if re.fullmatch(pat, raw):
            return fac, where
    return None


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
    if kind == "enemy":
        raw = acquisition._HTML.sub("", place_en).strip()
        new = _new_enemy(raw)
        if new and not _faction(w):
            out["w"] = f"{w} ({new[0]} 적)"
        where = new[1] if new else ENEMY_WHERE.get(raw)
        if where:
            out["x"] = f"{where}에서 나옵니다"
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


def drop_name(item: str) -> tuple[str, int]:
    """드롭표 물건 이름 → (영문 소문자 이름, 개수). 자원은 '3X Cetus Wisp' 처럼 개수가 앞에 붙음"""
    m = re.fullmatch(r"(\d[\d,]*)X (.+)", (item or "").strip())
    return (m.group(2).lower(), int(m.group(1).replace(",", ""))) if m else ((item or "").strip().lower(), 1)


def summarize(drops: list[dict], shop: list[dict]) -> list[dict]:
    """drops = 드롭표 항목 [{place, item, rarity, chance}], shop = [{w, x[, e]}] → 정리된 줄 목록"""
    best: dict[str, dict] = {}
    for d in drops:
        ln = line(d["place"], d.get("chance"), d.get("rarity"))
        n = drop_name(d.get("item", ""))[1]
        if n > 1:
            ln["x"] = (ln["x"] + " · " if ln.get("x") else "") + f"{n:,}개"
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
            wh = {x.get("x") for x in g}
            out.append({"w": f"{fac + ' ' if fac else ''}적 {len(g)}종", "k": "enemy", "c": c,
                        **({"x": wh.pop()} if len(wh) == 1 and None not in wh else {}), "u": names})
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


def _top5(lines: list[dict]) -> list[dict]:
    """codex.json 의 상위 5곳. 묶은 적 줄은 n(수)을 붙이고, 이름 u 는 전체 목록(codex_src.json, 6곳 이상)이 없을 때만 남김"""
    keep_u = len(lines) <= 5
    return [{kk: v for kk, v in x.items() if kk != "u" or keep_u} | ({"n": len(x["u"])} if "u" in x else {}) for x in lines[:5]]


# 게임 자료에 아직 얻는 곳이 없는 새 모드 (위키 2026-12-16). 자료에 하나라도 생기면 자료를 씀 (build_codex)
_SYN = {"hexis": "아비터즈 오브 헥시스", "perrin": "페린 시퀀스", "veil": "레드 베일"}
MANUAL = {
    "Rakhali's Charge": ["perrin", "veil"], "Redline Barrage": ["hexis", "perrin"],
    "Undying Rampage": ["hexis", "perrin"], "Blazing Glory": ["hexis", "veil"],
    "Kinbound Gunslinger": "옥빛의 그림자: 성좌들", "Kinbound Hornet Strike": "옥빛의 그림자: 성좌들",
}


def manual_src(name_en: str) -> list[dict]:
    """상점 줄 (summarize 의 shop 인자 모양) — 증강 모드는 신디케이트 랭크 5, 평판 25,000"""
    v = MANUAL.get(name_en)
    return [{"w": f"{_SYN[k]} 상점 (랭크 5)", "x": "평판 25,000"} for k in v] if isinstance(v, list) else []


def manual_lines(name_en: str) -> list[dict]:
    """퀘스트 보상 줄 (summarize 결과 모양)"""
    v = MANUAL.get(name_en)
    return [{"w": f"퀘스트 '{v}' 보상으로 받습니다", "k": "quest", "c": 100.0}] if isinstance(v, str) else []


def row(m: dict, ko: dict, lines: list[dict], slug: str) -> dict:
    """codex.json 한 줄 (src 는 상위 5곳, 적 이름 목록 u 는 빼고 — 전체는 codex_src.json)"""
    k = ko.get(m["uniqueName"]) or {}
    out = {"n": m["name"], "k": k.get("name") or m["name"], "g": group_of(m), "r": RARITY.get(m.get("rarity") or "", ""),
           "m": int(m.get("fusionLimit") or max(len(m.get("levelStats") or []) - 1, 0)), "s": stat_text(k)}  # 아케인은 levelStats 수로
    if not is_arcane(m):
        out["p"] = (m.get("polarity") or "")[:3]
        out["d"] = int(m.get("baseDrain") or 0)
    out.update({"t": slug, "src": _top5(lines),
                "ns": len(lines), "h": special(m["name"], lines, group_of(m))})
    return out


# ---------------------------------------------------------------- 자원 (2.33.0)

# '행성별 보기' 장소 (스타 차트 순 → 특수 지역 → 오픈월드 → 레일잭)
PLACES = [["mercury", "수성"], ["venus", "금성"], ["earth", "지구"], ["lua", "루아"], ["mars", "화성"], ["phobos", "포보스"],
          ["ceres", "세레스"], ["jupiter", "목성"], ["europa", "유로파"], ["saturn", "토성"], ["uranus", "천왕성"],
          ["neptune", "해왕성"], ["pluto", "명왕성"], ["sedna", "세드나"], ["eris", "에리스"], ["void", "보이드"],
          ["deimos", "데이모스"], ["kuva", "쿠바 요새"], ["zariman", "자리만"], ["duviri", "두비리"], ["poe", "아이돌론의 평원"],
          ["vallis", "오브 협곡"], ["cambion", "캠비온 퇴적지"], ["albrecht", "알브레히트의 연구실"], ["hollvania", "1999 (홀바니아)"],
          ["tau", "다크 리프랙토리"], ["railjack", "레일잭"]]
# 지역 이름 (그 앞뒤의 행성 이름 '지구 내 …', '… (지구)', '금성, 포르투나 아래의 …' 은 같이 지움 — 오픈월드 자원이 행성 칸에 섞이지 않게)
_REGIONS = [("poe", "지구", "아이돌론의 평원|시터스"), ("vallis", "금성", "포르투나 아래의 지하 광산|오브 협곡|포르투나|지하 광산"),
            ("cambion", "데이모스", "캠비온 퇴적지|네크랄리스크"), ("albrecht", "데이모스", "알브레히트의 연구실"),
            ("kuva", "", "쿠바 요새"), ("zariman", "", "자리만"), ("duviri", "", "두비리"), ("hollvania", "", "1999|홀바니아"),
            ("tau", "", "다크 리프랙토리")]
_PLANET = {ko: i for i, ko in PLACES[:17]}


def res_places(text: str) -> list[str]:
    """게임 공식 한국어 '획득 가능 장소' 글 → 장소 열쇠 (PLACES 순서)"""
    t = text or ""
    if "레일잭" in t or "프록시마" in t:  # 프록시마의 행성 이름은 그 행성 미션이 아님
        return ["railjack"]
    got = set()
    for key, planet, words in _REGIONS:
        pre = rf"(?:{planet}\s*(?:,|내|의)?\s*)?" if planet else ""
        post = rf"(?:\s*\({planet}\))?" if planet else ""
        t, n = re.subn(rf"{pre}(?:{words}){post}", " ", t)
        if n:
            got.add(key)
    t = re.sub(r"그라넘 보이드|보이드 균열", " ", t)  # 보이드 행성이 아님
    got.update(i for ko, i in _PLANET.items() if ko in t)
    return [i for i, _ in PLACES if i in got]


def res_drop_ok(place: str) -> bool:
    """자원 얻는 곳에서 뺄 드롭표 줄 — 콘클레이브(PvP) 보상은 자원을 모으러 가는 곳이 아니라서"""
    return "Conclave" not in (place or "")


def res_loc(desc: str) -> str:
    """공식 한국어 설명에서 '획득 가능 장소:' 뒤 글"""
    m = re.search(r"획득 가능 장소\s*[:：]\s*(.+)", desc or "", re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def res_group(m: dict) -> str:
    u = m.get("uniqueName") or ""
    if "/ArchonCrystal" in u:
        return "shard"
    if "/RailjackMiscItems/" in u:
        return "railjack"
    if m.get("type") == "Gem":
        return "gem"
    if m.get("type") == "Plant" or "/MushroomJournal/" in u:
        return "plant"
    if "/Items/MiscItems/" in u or "/Items/Research/" in u:
        return "basic"
    return "region"


def res_include(m: dict, loc: str, has_src: bool) -> bool:
    """자원 후보 (WFCD Resources.json 전부 + Misc.json 의 Resource·Misc) 중 도감에 넣을 것.
    Misc 는 공식 '획득 가능 장소'가 있거나 집정관 샤드만 (음악·장식·위젯 빼기), 이름이 한 낱말로 붙은 내부 이름은 뺌"""
    name = m.get("name") or ""
    if not name or re.fullmatch(r"[A-Z][a-z]{11,}", name):
        return False
    if m.get("type") == "Misc":
        return bool(loc) or "/ArchonCrystal" in (m.get("uniqueName") or "")
    return bool(loc) or has_src


def res_row(m: dict, ko: dict, lines: list[dict], slug: str, loc: str) -> dict:
    """codex.json 자원 한 줄 — s = 공식 '획득 가능 장소' 글, pl = 장소 열쇠"""
    k = ko.get(m["uniqueName"]) or {}
    out = {"n": m["name"], "k": k.get("name") or m["name"], "g": res_group(m), "r": "", "m": 0, "s": loc[:140]}
    pl = res_places(loc)
    if pl:
        out["pl"] = pl
    out.update({"t": slug, "src": _top5(lines),
                "ns": len(lines), "h": "" if lines or loc else "none"})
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
    row = next((r for r in d["mods"] + d["arcanes"] + d.get("res", []) if r["n"].lower() == key), None)
    return row["src"] if row else []
