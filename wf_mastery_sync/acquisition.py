"""'얻는 법' 데이터 만들기.

재료
- WFCD warframe-items: 마켓 설계도 가격(bpCost), 플래티넘 가격(marketCost), 프라임/볼트 여부, 위키 주소
- WFCD warframe-drop-data(all.slim.json): 공식 드롭 테이블 — 부품별 미션·적·렐릭·상점과 확률

결과(이름 소문자 → dict)
  how:   요약 문장 목록 (한국어)
  parts: [{name, en, sources: [{where, chance, rarity, kind, available?}], more}]
"""
from __future__ import annotations

import re
from collections import defaultdict

# ---------------------------------------------------------------- 번역표

PLANETS = {
    "Mercury": "수성", "Venus": "금성", "Earth": "지구", "Lua": "루아", "Mars": "화성", "Deimos": "데이모스",
    "Phobos": "포보스", "Ceres": "세레스", "Jupiter": "목성", "Europa": "유로파", "Saturn": "토성",
    "Uranus": "천왕성", "Neptune": "해왕성", "Pluto": "명왕성", "Sedna": "세드나", "Eris": "에리스",
    "Void": "보이드", "Kuva Fortress": "쿠바 요새", "Zariman": "자리만", "Duviri": "두비리",
    "Hollvania": "횔바니아", "Höllvania": "횔바니아", "Sanctuary": "성역", "Veil": "베일 프록시마",
    "Earth Proxima": "지구 프록시마", "Venus Proxima": "금성 프록시마", "Saturn Proxima": "토성 프록시마",
    "Neptune Proxima": "해왕성 프록시마", "Pluto Proxima": "명왕성 프록시마",
}
MISSIONS = {
    "Survival": "생존", "Defense": "방어", "Mobile Defense": "이동 방어", "Interception": "감청",
    "Excavation": "발굴", "Disruption": "교란", "Spy": "첩보", "Rescue": "구출", "Capture": "생포",
    "Sabotage": "사보타주", "Exterminate": "섬멸", "Assassination": "암살", "Defection": "탈주",
    "Hijack": "하이재킹", "Infested Salvage": "감염체 인양", "Skirmish": "교전", "Caches": "보급품 상자",
    "Orphix": "오르픽스", "Alchemy": "연금술", "Void Flood": "보이드 범람", "Void Cascade": "보이드 캐스케이드",
    "Void Armageddon": "보이드 아마겟돈", "Mirror Defense": "미러 방어", "Assault": "강습",
    "Conjunction Survival": "합동 생존", "Volatile": "휘발성", "Arena": "아레나", "Pursuit": "추적",
    "Rush": "돌진", "Sanctuary Onslaught": "성역 맹공", "Elite Sanctuary Onslaught": "엘리트 성역 맹공",
    "Netracells": "네트라셀", "Ascension": "승천", "Legacyte Harvest": "레거사이트 수확", "Escort": "호위",
    "Shrine Defense": "성소 방어",
}
RARITY = {"Common": "흔함", "Uncommon": "드묾", "Rare": "희귀", "Legendary": "전설", "Very Common": "매우 흔함"}
RELIC_TIERS = {"Lith": "리스", "Meso": "메소", "Neo": "네오", "Axi": "액시", "Requiem": "레퀴엠", "Vanguard": "뱅가드"}

# 부품 이름 (긴 것부터 맞춘다)
PARTS = {
    "Neuroptics Blueprint": "뉴로옵틱스 설계도", "Chassis Blueprint": "섀시 설계도", "Systems Blueprint": "시스템 설계도",
    "Day Aspect Blueprint": "낮 형상 설계도", "Night Aspect Blueprint": "밤 형상 설계도",
    "Day Neuroptics Blueprint": "낮 뉴로옵틱스 설계도", "Day Chassis Blueprint": "낮 섀시 설계도",
    "Day Systems Blueprint": "낮 시스템 설계도", "Night Neuroptics Blueprint": "밤 뉴로옵틱스 설계도",
    "Night Chassis Blueprint": "밤 섀시 설계도", "Night Systems Blueprint": "밤 시스템 설계도",
    "Neuroptics": "뉴로옵틱스", "Chassis": "섀시", "Systems": "시스템",
    "Barrel Blueprint": "총열 설계도", "Receiver Blueprint": "리시버 설계도", "Stock Blueprint": "개머리판 설계도",
    "Blade Blueprint": "블레이드 설계도", "Handle Blueprint": "손잡이 설계도", "Grip Blueprint": "그립 설계도",
    "String Blueprint": "시위 설계도", "Gauntlet Blueprint": "건틀릿 설계도", "Casing Blueprint": "케이싱 설계도",
    "Capsule Blueprint": "캡슐 설계도", "Weapon Pod Blueprint": "무기 포드 설계도", "Engine Blueprint": "엔진 설계도",
    "Barrel": "총열", "Receiver": "리시버", "Stock": "개머리판", "Blade": "블레이드", "Blades": "블레이드",
    "Handle": "손잡이", "Hilt": "자루", "Guard": "가드", "Link": "링크", "Grip": "그립", "String": "시위",
    "Upper Limb": "위쪽 림", "Lower Limb": "아래쪽 림", "Head": "헤드", "Ornament": "장식", "Pouch": "파우치",
    "Stars": "표창", "Disc": "디스크", "Gauntlet": "건틀릿", "Left Gauntlet": "왼쪽 건틀릿",
    "Right Gauntlet": "오른쪽 건틀릿", "Boot": "부츠", "Chain": "체인", "Core": "코어", "Motor": "모터",
    "Subcortex": "서브코텍스", "Jaw": "턱", "Rivet": "리벳", "Sheath": "칼집", "Carapace": "갑각",
    "Cerebrum": "대뇌", "Band": "밴드", "Buckle": "버클",
    "Blueprint": "설계도",
}
_PART_KEYS = sorted(PARTS, key=len, reverse=True)

_HTML = re.compile(r"<[^>]+>")
_RELIC = re.compile(r"^(Lith|Meso|Neo|Axi|Requiem|Vanguard)\s+(\S+)\s+Relic(?:\s+\((\w+)\))?$")
_MISSION = re.compile(r"^(?P<planet>[^/]+)/(?P<node>.+?) \((?P<type>[^)]*)\)(?:, Rotation (?P<rot>\w))?(?:, (?P<extra>.+))?$")
_BOUNTY = re.compile(r"Level (\d+) - (\d+) (.+?) Bounty")


def _relic_ko(tier: str, code: str) -> str:
    return f"{RELIC_TIERS.get(tier, tier)} {code} 렐릭"


def place_ko(place: str) -> tuple[str, str]:
    """드롭 장소를 한국어로. (설명, 종류) 종류: relic / mission / bounty / shop / enemy / other"""
    p = _HTML.sub("", place).strip()
    m = _RELIC.match(p)
    if m:
        return _relic_ko(m.group(1), m.group(2)), "relic"
    m = _MISSION.match(p)
    if m:
        planet = PLANETS.get(m["planet"], m["planet"])
        mtype = m["type"]
        b = _BOUNTY.search(mtype)
        if b:
            text = f"{planet}/{m['node']} 현상금 (레벨 {b.group(1)}-{b.group(2)})"
            kind = "bounty"
        else:
            text = f"{planet}/{m['node']} ({MISSIONS.get(mtype, mtype)})"
            kind = "mission"
        if m["rot"]:
            text += f", 로테이션 {m['rot']}"
        if m["extra"]:
            text += f", {m['extra']}"
        return text, kind
    if "," in p and "/" not in p:
        who, rank = [x.strip() for x in p.split(",", 1)]
        who_ko = MISSIONS.get(who, who)
        if rank.startswith("Rotation "):
            return f"{who_ko}, 로테이션 {rank.split()[-1]}", "mission"
        if rank.startswith("Complete "):
            return f"퀘스트 '{rank[9:]}' 완료 보상 ({who})", "quest"
        return f"{who} 상점 ({rank} 등급)", "shop"
    if "/" in p:
        return p, "other"
    return f"적 처치: {p}", "enemy"


def part_ko(item_name: str, part_en: str) -> str | None:
    for key in _PART_KEYS:
        if part_en == key:
            return PARTS[key]
    return None


# ---------------------------------------------------------------- 만들기

def _index_drops(drops: list[dict]):
    by_item: dict[str, list[dict]] = defaultdict(list)
    for e in drops:
        by_item[e["item"]].append(e)
    # 지금 미션에서 나오는 렐릭 (= 볼트되지 않은 렐릭)
    available = set()
    for e in drops:
        m = _RELIC.match(e["item"])
        if m and not _RELIC.match(_HTML.sub("", e["place"])):
            available.add(f"{m.group(1)} {m.group(2)}")
    return by_item, available


def _num(v) -> float | None:
    try:
        return round(float(str(v).rstrip("%")), 2)
    except (TypeError, ValueError):
        return None


def _sources(entries: list[dict], available: set[str]) -> list[dict]:
    relics: dict[str, dict] = {}
    others: dict[str, dict] = {}
    for e in entries:
        e = {**e, "chance": _num(e.get("chance"))}
        p = _HTML.sub("", e["place"]).strip()
        m = _RELIC.match(p)
        if m:
            key = f"{m.group(1)} {m.group(2)}"
            refine = m.group(3) or "Intact"
            if refine == "Intact" or key not in relics:
                relics[key] = {"where": _relic_ko(m.group(1), m.group(2)), "chance": e.get("chance"),
                               "rarity": RARITY.get(e.get("rarity"), e.get("rarity")), "kind": "relic",
                               "available": key in available}
            continue
        where, kind = place_ko(p)
        if where not in others or (e.get("chance") or 0) > (others[where]["chance"] or 0):
            others[where] = {"where": where, "chance": e.get("chance"),
                             "rarity": RARITY.get(e.get("rarity"), e.get("rarity")), "kind": kind}
    rel = sorted(relics.values(), key=lambda s: (not s["available"], -(s["chance"] or 0)))
    oth = sorted(others.values(), key=lambda s: -(s["chance"] or 0))
    return oth + rel


LABS = {"Chemical": "화학 연구실", "Bio": "생체 연구실", "Energy": "에너지 연구실", "Tenno": "텐노 연구실",
        "Orokin": "오로킨 연구실", "Ventkids": "벤트키즈", "Railjack": "도크"}


def _dojo_lab(item: dict) -> str | None:
    for c in item.get("components") or []:
        u = c.get("uniqueName", "")
        if "/ClanTech/" in u:
            seg = u.split("/ClanTech/", 1)[1].split("/", 1)[0]
            return LABS.get(seg, "연구실")
    return None


# 드롭 테이블·WFCD로 알 수 없는 것 중 확실한 것만 직접 적는다.
OVERRIDES = {
    "excalibur prime": ["파운더 팩 전용이라 지금은 얻을 수 없어요 (거래도 안 됨)."],
    "lato prime": ["파운더 팩 전용이라 지금은 얻을 수 없어요 (거래도 안 됨)."],
    "skana prime": ["파운더 팩 전용이라 지금은 얻을 수 없어요 (거래도 안 됨)."],
    "excalibur umbra": ["퀘스트 '희생(The Sacrifice)' 완료 보상이에요."],
    "garuda talons": ["가루다에 딸린 무기라 따로 얻지 않아요 (마스터리 대상 아님)."],
    "garuda prime talons": ["가루다 프라임에 딸린 무기라 따로 얻지 않아요 (마스터리 대상 아님)."],
    "braton": ["마켓에서 크레딧으로 설계도를 살 수 있어요."],
    "lato": ["마켓에서 크레딧으로 설계도를 살 수 있어요."],
    "skana": ["마켓에서 크레딧으로 설계도를 살 수 있어요."],
}


def _special(name: str) -> list[str]:
    n = name
    if n.lower() in OVERRIDES:
        return OVERRIDES[n.lower()]
    if n.startswith("Kuva "):
        return ["쿠바 리치를 처치(개종)하면 그 리치가 쓰던 무기를 얻습니다. 원하는 무기를 든 리치가 나올 때까지 리치를 만들어야 해요."]
    if n.startswith("Tenet "):
        return ["파르보스 시스터즈 처치 보상, 또는 릴레이의 에르고 글라스트 상점(타락한 홀로키, 주마다 바뀜)에서 얻습니다. 무기마다 달라서 위키를 확인하세요."]
    if n.startswith("Coda ") or " Coda " in n:
        return ["1999 업데이트의 테크노사이트 코다 처치 보상 또는 횔바니아 상점(주마다 바뀜)에서 얻습니다. 위키를 확인하세요."]
    if n.startswith("Prisma "):
        return ["보이드 상인 바로 키티어가 가끔 들고 옵니다 (두캇 + 크레딧). 거래로도 살 수 있어요."]
    if n.endswith(" Wraith"):
        return ["침공(Invasion) 보상으로 부품이 나옵니다. 시기마다 달라서 위키를 확인하세요. 거래도 가능해요."]
    if n.endswith(" Vandal"):
        return ["이벤트·침공 보상 또는 바로 키티어 판매 — 무기마다 달라요. 위키를 확인하세요."]
    if n.startswith("Dex "):
        return ["워프레임 기념일(3월) 로그인 보상으로 받습니다."]
    if n.startswith("Mara "):
        return ["보이드 상인 바로 키티어가 가끔 들고 옵니다."]
    if n.lower().startswith("mk1-"):
        return ["마켓에서 크레딧으로 바로 살 수 있어요."]
    return []


def build(items: list[dict], drops: list[dict]) -> dict[str, dict]:
    """items: WFCD 아이템(무기·워프레임) 원본 목록."""
    by_item, available = _index_drops(drops)
    names = sorted({it["name"] for it in items}, key=len, reverse=True)
    # 드롭 아이템 이름 → (어느 아이템의, 어떤 부품)
    part_of: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for drop_item in by_item:
        for n in names:
            if drop_item.startswith(n + " "):
                rest = drop_item[len(n) + 1:]
                if rest in PARTS:
                    part_of[n].append((rest, drop_item))
                break  # 가장 긴 이름에만 붙인다 (예: Braton Prime > Braton)

    out: dict[str, dict] = {}
    for it in items:
        name = it["name"]
        key = name.lower()
        if key in out:
            continue
        parts = []
        for part_en, drop_item in sorted(part_of.get(name, []), key=lambda x: (x[0] != "Blueprint", x[0])):
            srcs = _sources(by_item[drop_item], available)
            parts.append({"name": PARTS[part_en], "en": drop_item, "sources": srcs})
        direct = [s for s in _sources(by_item.get(name, []), available)  # 완제품이 바로 나오는 곳 (신디케이트 상점 등)
                  if not s["where"].startswith("Conclave")]

        how: list[str] = []
        is_prime = bool(it.get("isPrime")) or name.endswith(" Prime")
        relic_srcs = [s for p in parts for s in p["sources"] if s["kind"] == "relic"]
        if is_prime and relic_srcs:
            if any(s["available"] for s in relic_srcs):
                how.append("프라임: 보이드 렐릭을 열어서 부품을 모읍니다. 지금 미션에서 나오는 렐릭이 있어요.")
            else:
                how.append("프라임(볼트됨): 지금은 렐릭이 미션에서 안 나와요. 거래(플래티넘)나 프라임 리서전스(바르지아)로 구하세요.")
        bp, plat = it.get("bpCost"), it.get("marketCost")
        lab = _dojo_lab(it)
        if lab:
            how.append(f"클랜 도장 {lab}에서 연구한 뒤 설계도 구매" + (f" ({bp:,} 크레딧)" if bp else "")
                       + ". 클랜에 연구가 끝나 있어야 해요.")
        elif bp:
            how.append(f"마켓에서 설계도 구매: {bp:,} 크레딧")
        if direct:
            top = ", ".join(s["where"] for s in direct[:3])
            how.append(f"완제품/설계도를 받는 곳: {top}" + (" 외" if len(direct) > 3 else ""))
        non_relic_parts = [p for p in parts if p["sources"] and p["sources"][0]["kind"] != "relic"]
        if non_relic_parts and not is_prime:
            places = []
            for p in non_relic_parts:
                for s in p["sources"][:2]:
                    if s["where"] not in places:
                        places.append(s["where"])
            how.append("부품 파밍: " + ", ".join(places[:3]) + (" 등" if len(places) > 3 else ""))
        how += _special(name)
        if plat:
            how.append(f"또는 마켓에서 완제품 구매: {plat} 플래티넘")
        if not how:
            how.append("클랜 도장 연구·퀘스트·상점 등 드롭 테이블에 없는 방법으로 얻어요. 위키를 확인하세요.")
        out[key] = {"how": how, "parts": parts, "direct": direct}
    return out
