"""'얻는 법' 데이터 만들기.

재료
- WFCD warframe-items: 마켓 설계도 가격(bpCost), 플래티넘 가격(marketCost), 프라임/볼트 여부, 위키 주소
- WFCD warframe-drop-data(all.slim.json): 공식 드롭 테이블 — 부품별 미션·적·성유물·상점과 확률
- data/acq_extra.json (tools/build_acq_data.py, 게임 데이터 추출본):
  드롭 테이블에 없는 상점·평판 상점·퀘스트 보상, 그리고 미션·행성·노드·적·신디케이트의 공식 한국어 이름

결과(이름 소문자 → dict)
  how:    요약 문장 목록 (한국어)
  parts:  [{name, en, sources: [{where, chance, rarity, kind, available?}]}]
  direct: 완제품·설계도를 받는 곳 (상점 등) — rarity 칸에 가격
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

from . import paths

# ---------------------------------------------------------------- 공식 한국어 이름 (게임 데이터) + 예비

_extra: dict | None = None


def extra() -> dict:
    global _extra
    if _extra is None:
        try:
            _extra = json.loads((paths.DATA_DIR / "acq_extra.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _extra = {}
        for k in ("missions", "regions", "nodes", "syndicates", "enemies", "phrases", "offers", "quests", "market", "dropnames"):
            _extra.setdefault(k, {})
    return _extra


PLANETS = {
    "Mercury": "수성", "Venus": "금성", "Earth": "지구", "Lua": "루아", "Mars": "화성", "Deimos": "데이모스",
    "Phobos": "포보스", "Ceres": "세레스", "Jupiter": "목성", "Europa": "유로파", "Saturn": "토성",
    "Uranus": "천왕성", "Neptune": "해왕성", "Pluto": "명왕성", "Sedna": "세드나", "Eris": "에리스",
    "Void": "보이드", "Kuva Fortress": "쿠바 요새", "Zariman": "자리만", "Duviri": "두비리",
    "Hollvania": "홀바니아", "Höllvania": "홀바니아",
    "Fornax": "포르낙스", "Perita": "페리타",  # 업데이트 45 타우 (WFCD i18n 게임 한국어)
}
RAILJACK_REGIONS = {"earth proxima", "venus proxima", "saturn proxima", "neptune proxima", "pluto proxima", "veil proxima"}
RAILJACK_TYPES = {"skirmish", "volatile", "orphix", "railjack"}
# 게임 데이터에 없거나 드롭 테이블 표기가 다른 미션 이름
MISSIONS = {
    "Elite Sanctuary Onslaught": "엘리트 생츄어리 맹습", "Sanctuary Onslaught": "생츄어리 맹습",
    "Caches": "파괴공작 (저장고)", "Mirror Defense": "거울상 방어", "Conjunction Survival": "회합 생존",
    "Infested Salvage": "인페스티드 인양", "Void Flood": "보이드 홍수", "Void Cascade": "보이드 범람",
    "Void Armageddon": "보이드 대격전", "Legacyte Harvest": "레가사이트 수확", "Shrine Defense": "신사 방어",
    "Netracells": "네트라셀", "Escort": "호위", "Assault": "맹공", "Ascension": "상승", "Skirmish": "접전",
    "Volatile": "격변", "Orphix": "오르픽스",
    "Racket": "갈취", "Mayhem": "난동",  # 업데이트 45 (WFCD i18n 게임 한국어)
}
BOUNTIES = {  # 'Level 50 - 55 Zariman Bounty' 의 가운데 이름
    "Zariman": "자리만 현상금", "WF1999": "홀바니아 현상금", "Entrati Lab": "해부의 성역 현상금", "Cetus": "시터스 현상금",
    "Ostron": "시터스 현상금", "Solaris": "오브 협곡 현상금", "Orb Vallis": "오브 협곡 현상금", "Cambion Drift": "캠비온 드리프트 현상금",
    "Deimos": "캠비온 드리프트 현상금", "Entrati": "캠비온 드리프트 현상금", "Isolation Vault": "데이모스 격리 금고",
    "Arcana Isolation Vault": "데이모스 아르카나 격리 금고", "Plague Star": "플레이그 스타 (이벤트)", "Ghoul": "구울 퍼지 현상금",
}
PLACES = {  # 미션처럼 생기지 않은 드롭 장소
    "Granum Void": "그라눔 보이드", "Extended Granum Void": "그라눔 보이드 (연장)", "Nightmare Granum Void": "그라눔 보이드 (악몽)",
    "Jordas Golem Assassinate": "조르다스 골렘 암살 (에리스)", "Mutalist Alad V Assassinate": "뮤탈리스트 알라드 V 암살 (에리스)",
    "Orokin Derelict Assassinate": "레펜티스 암살 (오로킨 폐함선)",
    "Fomorian Sabotage": "포모리안 파괴공작 (발로르 포모리안이 나타났을 때)", "Vay Hek Frequency Triangulator": "베이 헥 주파수 삼각측량기",
    "Galleon Of Ghouls": "구울들의 갤리온 (이벤트)", "Dark Refractory": "다크 리프랙토리 (데이모스)",
    "Operation: Orphix Venom": "오르픽스 베놈 작전 (이벤트)", "Duviri Murmur Invasion Rewards": "두비리 속삭임 침공 (이벤트)",
    "The Xoris": "교착 프로토콜 퀘스트 (조리스 미션)", "Conclave": "콘클레이브",
}
# 드롭표 장소 중 모양이 따로인 것 (도감 codex.line 도 같이 씀)
PLACE_FIX = [
    (r"Derelict Vault", lambda m: ("오로킨 유적 금고", "mission")),
    (r"Cephalon Simaris", lambda m: ("세팔론 시마리스 상점", "shop")),
    (r"Arbitrations, Rotation ([ABC])", lambda m: (f"중재, 로테이션 {m[1]}", "mission")),
    (r"Nightmare Mode Rewards, Rotation ([ABC])", lambda m: (f"악몽 미션 보상, 로테이션 {m[1]}", "mission")),
    (r"Duviri Static Undercroft Portal( \(Steel Path\))?", lambda m: ("두비리 언더크로프트 포털" + (" (강철의 길)" if m[1] else ""), "mission")),
    (r"Orb Vallis - (.+) Enemies", lambda m: (f"오브 협곡 {ORB_AREAS.get(m[1], m[1])} 근처의 적 처치", "enemy")),
    (r"The Descendia: (.+) Arcane Rewards( \(Steel Path\))?",
     lambda m: (f"디센디아 {m[1].replace(' and ', '·').replace(' Triple', '')} 아케인 보상" + (" (강철의 길)" if m[2] else ""), "mission")),
    (r"(Deep|Temporal) Archimedea (Silver|Gold|Legendary) Rewards",
     lambda m: (f"{'심층' if m[1] == 'Deep' else '템포럴'} 아르키메디아 {({'Silver': '은', 'Gold': '금', 'Legendary': '전설'})[m[2]]} 보상", "mission")),
    (r"Entrati Netracell Coffer( \(.*\))?", lambda m: ("네트라셀 보상 상자", "mission")),
    # 2.40.1 — 컬렉션 '얻는 법'에 영어로 남던 것
    (r"Duviri Murmur Invasion Rewards( \(Steel Path\))?(?:, Rotation ([ABC]))?",
     lambda m: ("두비리 속삭임 침공 (이벤트" + (", 강철의 길" if m[1] else "") + ")" + (f", 로테이션 {m[2]}" if m[2] else ""), "mission")),
    (r"Kuva Lich Agor Rok(?: \(Level (\d+) - (\d+)\))?",
     lambda m: ("쿠바 리치 처치 (레벨 20 이상 그리니어 미션에 나타나는 내 쿠바 리치)", "enemy")),
    (r"Phorid Assassination", lambda m: ("포리드 암살 (인페스티드 침공 미션)", "mission")),
    (r"Orokin Storage Container", lambda m: ("오로킨 저장고 부수기 (오로킨 유적·보이드 타일 미션)", "other")),
    (r"Void Fissure Corrupted Enemy", lambda m: ("보이드 균열 미션의 타락한 적 처치", "enemy")),
    (r"(Eidolon \w+) \(Capture\)", lambda m: (f"{enemy_ko(m[1]).split(' 처치')[0]} 포획 (지구 아이돌론 평원, 밤)", "enemy")),
    (r"Duviri Circuit", lambda m: ("두비리 순환로", "mission")),
    (r"Duviri Full Experience", lambda m: ("두비리 경험 (이야기 모드)", "mission")),
    (r"Sister Of Parvos \(Ascension Mode( Steel Path)?\)", lambda m: ("파르보스 시스터즈 처치 (상승 미션" + (", 강철의 길" if m[1] else "") + ")", "enemy")),
    (r"Necramech \(Tier (\d)\)", lambda m: (f"네크라메크 처치 ({m[1]}단계)", "enemy")),
    (r"Kubrow", lambda m: ("쿠브로 처치 (지구 등 야생 쿠브로)", "enemy")),
    (r"Kavat", lambda m: ("카밧 처치 (오로킨 폐함선 등 야생 카밧)", "enemy")),
    (r"(Fornax|Perita)/(Survival|Spy|Assassination|Racket|Mayhem|Void Cascade)(?:, Rotation ([ABC]))?",
     lambda m: (f"{PLANETS[m[1]]} ({mission_ko(m[2])})" + (f", 로테이션 {m[3]}" if m[3] else ""), "mission")),
]
ORB_AREAS = {"Spaceport": "우주항", "Enrichment Labs": "농축 연구소", "Temple of Profit": "이윤의 사원"}

# 잡아야 하는 적이 어디서 나오는지 (위키 2026-12-17) — 영문 소문자 이름 → 나오는 곳. 이름 뒤 괄호에 그대로 붙임
ENEMY_PLACE = {
    "captain vor": "수성 Tolstoj 암살", "janus captain vor": "강철의 길 수성 Tolstoj 히든 보스",
    "lt lech kril": "화성 War·세레스 Exta 암살", "councilor vay hek": "지구 Oro 암살", "vay hek terra frame": "지구 Oro 암살",
    "propaganda drone": "지구 Oro 암살 · 베이 헥이 부름", "orbital strike drone": "지구 Oro 암살 · 베이 헥이 부름",
    "tyl regor": "천왕성 Titania 암살", "kela de thaym": "세드나 Merrow 암살", "general sargas ruk": "토성 Tethys 암살",
    "alad v": "목성 Themisto 암살", "mutalist alad v": "에리스 뮤탈리스트 알라드 V 암살 · 좌표 필요",
    "ambulas": "명왕성 Hades 암살", "the sergeant": "포보스 Iliad 암살",
    "raptor": "유로파 Naamah 암살", "the raptor": "유로파 Naamah 암살", "raptor mt": "유로파 Naamah 암살",
    "raptor rv": "유로파 Naamah 암살", "raptor ns": "유로파 Naamah 암살",
    "the hyena pack": "해왕성 Psamathe 암살", "hyena th": "해왕성 Psamathe 암살", "hyena ng": "해왕성 Psamathe 암살",
    "hyena pb": "해왕성 Psamathe 암살", "hyena ln2": "해왕성 Psamathe 암살",
    "jordas golem": "에리스 조르다스 골렘 암살 · 좌표 필요", "j3 jordas golem": "에리스 조르다스 골렘 암살 · 좌표 필요",
    "lephantis": "오로킨 폐함선 레펜티스 암살 · 좌표 필요", "phorid": "인페스티드 침공 미션",
    "kuva jester": "쿠바 요새 쿠바 사이펀·쿠바 생존", "profit-taker orb": "오브 협곡 프로핏-테이커 현상금",
    "exploiter orb": "오브 협곡 익스플로이터 오브 현상금",
    "coolant raknoid": "오브 협곡", "scyto raknoid": "오브 협곡", "mite raknoid": "오브 협곡", "thermic raknoid": "오브 협곡",
    "kyta raknoid": "오브 협곡",
    "tusk carabus": "지구 아이돌론 평원 현상금", "plains commander": "지구 아이돌론 평원 현상금",
    "recon commander": "지구 아이돌론 평원 현상금", "aerial commander": "지구 아이돌론 평원 현상금",
    "tusk command dargyn": "지구 아이돌론 평원 현상금",
    "corrupted vor": "보이드 레벨 40 이상 미션 · Aten·Mithra·Mot 등", "zealoid prelate": "데이모스 Exequias 암살",
    "legacyte": "홀바니아 레가사이트 수확",
    "eidolon teralyst": "지구 아이돌론 평원 밤", "eidolon gantulyst": "지구 아이돌론 평원 밤",
    "eidolon hydrolyst": "지구 아이돌론 평원 밤", "eidolon vomvalyst": "지구 아이돌론 평원 밤",
    "vomvalyst": "지구 아이돌론 평원 밤",
    "symbilyst": "베일 프록시마 레일잭 머렉스·집정관 사냥", "aerolyst": "오르픽스 미션·머렉스·집정관 사냥",
    "ortholyst": "센티언트가 끼어드는 그리니어 갤리온·코퍼스 함선 미션",
    "summulyst": "오르픽스 미션 · 해왕성·명왕성·베일·금성 프록시마", "choralyst": "오르픽스 미션 · 해왕성·명왕성·베일·금성 프록시마",
    "typholyst": "퀘스트 '새로운 전쟁'·'옛 평화', 페리타 반란", "brachiolyst": "베일 프록시마 레일잭 머렉스·오르픽스 미션",
    "conculyst": "루아·베일 프록시마 레일잭 머렉스·집정관 사냥", "battalyst": "루아·베일 프록시마 레일잭 머렉스·집정관 사냥",
    "oculyst": "루아·천왕성", "decaying conculyst": "보이드·옥타비아의 찬가", "decaying battalyst": "보이드·옥타비아의 찬가",
    "archimedean itzam": "타우 페리타", "profit-taker": "오브 협곡 프로핏-테이커 현상금",
    "archon amar": "주간 집정관 사냥", "archon nira": "주간 집정관 사냥", "archon boreal": "주간 집정관 사냥",
}
ENEMY_PLACE_RE = [  # 이름 모양으로 (페리타 반란 = 퀘스트 '옛 평화' 뒤 타우)
    (r"(anarch|dax anarch|prime grineer) .+|commandeered .+|caliban's .+|(veyor |stratal )?dactolyst", "타우 페리타 반란"),
]
# 적 세력 표기: 자료의 영어 세력 → 게임 표기, 뜻 없는 것은 뺌 (도감 codex.fix_faction 과 같은 표)
FACTION_KO = {"Infestation": "인페스티드", "MITW": "속삭임", "TENNO": "텐노", "Orokin Empire": "오로킨", "OrokinEmpire": "오로킨"}
FACTION_DROP = {"Garuda", "Ash", "Dummy", "Neutral", "Prey"}


def enemy_place(name: str) -> str | None:
    n = name.strip().lower()
    if n in ENEMY_PLACE:
        return ENEMY_PLACE[n]
    return next((w for pat, w in ENEMY_PLACE_RE if re.fullmatch(pat, n)), None)
NPC = {"Hok": "호크", "Father": "아버지", "Loid": "로이드", "Chipper": "치퍼", "Cavalero": "카발레로", "Hunhow": "헌하우",
       "Smokefinger": "스모크핑거", "Rude Zuud": "루드 주드", "Ticker": "티커", "Little Duck": "리틀 덕", "Son": "아들",
       "Bird 3": "새 3호", "Nightcap": "나이트캡", "Eudico": "유디코", "Legs": "레그스"}
RANK_KO = {"neutral": "중립"}
QUEST_KO = {"the glassmaker": "글래스메이커"}  # 나이트웨이브 이야기 (게임 표기 '글래스메이커')  # 신디케이트 랭크 0 (게임 자료 ranks 에 없음)
SYNDICATE_ALIAS = {"kahl's garrison": "garrison", "ostron": "ostron", "necraloid": "necraloid", "the holdfasts": "the holdfasts"}
UNLOCK = {  # 'Cephalon Simaris, Unlock through …'
    "Daily Tribute": ("일일 출석 보상(로그인 마일스톤)으로 받습니다", "tribute"),
    "Teshin's Cave": ("두비리 테신의 동굴에서 파토스 고정쇠로 삽니다", "shop"),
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
_PLACE = re.compile(r"^(?P<where>[^/(]+?) \((?P<type>[^)]*)\)(?:, Rotation (?P<rot>\w))?(?:, (?P<extra>.+))?$")
_BOUNTY = re.compile(r"Level\s+(\d+)\s*-\s*(\d+)\s+(.+?)(?:\s+Bounty)?$")
_CIRCUIT = re.compile(r"^Duviri/Endless: Tier (\d+) \((Normal|Steel Path|Hard)\)(?:, Rotation (\w))?$")
_VOIDSTORM = re.compile(r"^Void Storm \((.+)\)$")


def _relic_ko(tier: str, code: str) -> str:
    return f"{RELIC_TIERS.get(tier, tier)} {code} 성유물"


def _region(name: str) -> str:
    return extra()["regions"].get(name.lower()) or PLANETS.get(name, name)


NODES_KO = {"albrecht's laboratories": "알브레히트의 연구실"}  # 게임 한국어 (자료 nodes 에 없는 것)


def _node(name: str) -> str:
    return extra()["nodes"].get(name.lower()) or NODES_KO.get(name.lower(), name)


def mission_ko(name: str) -> str:
    return MISSIONS.get(name) or extra()["missions"].get(name.lower()) or name


def enemy_ko(name: str) -> str:
    """적 이름 + 어떤 적인지 + 어디서 나오는지 (나오는 곳을 아는 적은 괄호에 나오는 곳)"""
    e = extra()["enemies"].get(name.lower())
    place = enemy_place(name)
    if not e:
        name = extra()["dropnames"].get(name.lower(), name)
        return f"{name} 처치" + (f" ({place})" if place else "")
    if place:
        return f"{e['ko']} 처치 ({place})"
    fac = e.get("faction") or ""
    fac = "" if fac in FACTION_DROP else FACTION_KO.get(fac, fac)
    e = {**e, "faction": fac}
    label = e.get("tag") or (f"{e['faction']} 적" if e.get("faction") else "")
    text = f"{e['ko']} 처치" + (f" ({label})" if label else "")
    if e.get("note"):
        text += f" — {e['note']}"
    elif e.get("faction") and not e.get("tag"):
        text += f" — {e['faction']} 미션에서 나옵니다"
    return text


def _shop(who: str, rank: str) -> str:
    m = re.match(r"^(.+?)\s*\((.+)\)$", who)
    org, npc = (m.group(1), m.group(2)) if m else (who, "")
    syn = extra()["syndicates"].get(SYNDICATE_ALIAS.get(org.lower(), org.lower()))
    org_ko = syn["ko"] if syn else org
    ranks = (syn or {}).get("ranks", {})
    rk = rank.lower()  # 드롭표는 'Clearance Modus', 게임 자료는 'clearance: modus'
    rank_ko = ranks.get(rk) or {k.replace(":", ""): v for k, v in ranks.items()}.get(rk) or RANK_KO.get(rk, rank)
    if org.lower() == "kahl's garrison":
        org_ko = "칼의 주둔지"
    npc_ko = NPC.get(npc, npc)
    return f"{org_ko}{' · ' + npc_ko if npc_ko else ''} 상점 ({rank_ko} 등급)"


def place_ko(place: str) -> tuple[str, str]:
    """드롭 장소를 한국어로. (설명, 종류) 종류: relic / mission / bounty / shop / enemy / quest / tribute / other"""
    p = re.sub(r"\s+", " ", _HTML.sub("", place)).strip()
    for pat, fn in PLACE_FIX:
        m = re.fullmatch(pat, p)
        if m:
            return fn(m)
    m = _RELIC.match(p)
    if m:
        return _relic_ko(m.group(1), m.group(2)), "relic"
    m = _CIRCUIT.match(p)
    if m:
        return (f"두비리 순환로 {m.group(1)}단계 ({'일반' if m.group(2) == 'Normal' else '강철의 길'})"
                + (f", 로테이션 {m.group(3)}" if m.group(3) else "")), "mission"
    m = _VOIDSTORM.match(p)
    if m:
        return f"레일잭 · 보이드 폭풍 ({_region(m.group(1) + ' Proxima') if 'Proxima' not in m.group(1) else _region(m.group(1))})", "mission"
    m = _MISSION.match(p)
    if m:
        planet, node, mtype = m["planet"], m["node"], m["type"]
        b = _BOUNTY.search(mtype)
        if b:
            text = f"{_region(planet)}/{_node(node)} {BOUNTIES.get(b.group(3), '현상금')} (레벨 {b.group(1)}-{b.group(2)})"
            kind = "bounty"
        else:
            rj = planet.lower() in RAILJACK_REGIONS or mtype.lower() in RAILJACK_TYPES
            spot = "" if node == mtype else f"/{_node(node)}"  # 타우 포르낙스는 노드 이름 = 미션 종류 ('Fornax/Spy (Spy)')
            text = f"{'레일잭 · ' if rj else ''}{_region(planet)}{spot} ({mission_ko(mtype)})"
            kind = "mission"
        if m["rot"]:
            text += f", 로테이션 {m['rot']}"
        if m["extra"]:
            text += f", {m['extra'].replace('Stage', '단계')}"
        return text, kind
    m = _PLACE.match(p)
    if m and "Bounty" in m["type"] or (m and _BOUNTY.search(m["type"])):
        b = _BOUNTY.search(m["type"])
        where = m["where"]
        region = {"Zariman Ten Zero": "자리만", "Höllvania": "홀바니아", "Hollvania": "홀바니아"}.get(where, _region(where))
        name = BOUNTIES.get(b.group(3)) if b else "현상금"
        text = (f"{name or region + ' 현상금'} (레벨 {b.group(1)}-{b.group(2)})" if b else f"{region} 현상금")
        if m["rot"]:
            text += f", 로테이션 {m['rot']}"
        return text, "bounty"
    if p in PLACES:
        return PLACES[p], "mission"
    m = re.match(r"^Nokko: .+?(?P<sp> \(Steel Path\))?(?:, Rotation (?P<rot>\w))?$", p)
    if m:
        return (f"포르투나 놋코 의뢰{' (강철의 길)' if m['sp'] else ''}"
                + (f", 로테이션 {m['rot']}" if m["rot"] else "")), "bounty"
    if "," in p and "/" not in p:
        who, rank = [x.strip() for x in p.split(",", 1)]
        base = who.split(" (")[0]
        if rank.startswith("Rotation "):
            where = PLACES.get(who) or extra()["dropnames"].get(who.lower()) or mission_ko(who)
            return f"{where}, 로테이션 {rank.split()[-1]}", "mission"
        if rank.startswith("Unlock through "):
            what = rank[len("Unlock through "):]
            text, kind = UNLOCK.get(what, (f"퀘스트 '{extra()['quests'].get(what.lower(), what)}' 보상으로 받습니다", "quest"))
            return f"{text} (잃어버리면 세팔론 시마리스에게 설계도를 다시 살 수 있습니다)", kind
        if rank.startswith("Complete ") or rank.startswith("Defeat "):
            q = re.sub(r"\s*\(Quest\)$", "", rank.split(" ", 1)[1]).strip()
            qk = extra()["quests"].get(q.lower()) or QUEST_KO.get(q.lower(), q)
            if who == "Cephalon Simaris":
                return f"퀘스트 '{qk}' 보상으로 받습니다 (잃어버리면 세팔론 시마리스에게 다시 살 수 있습니다)", "quest"
            return f"퀘스트 '{qk}' 보상 ({who})", "quest"
        if rank.lower() in (extra()["syndicates"].get(base.lower()) or {}).get("ranks", {}):  # 'Conclave, Mistral' = 콘클레이브 랭크 상점
            return _shop(who, rank), "shop"
        if base in PLACES or mission_ko(base) != base:
            return f"{PLACES.get(base) or mission_ko(base)}, {rank}", "mission"
        return _shop(who, rank), "shop"
    if "/" in p:
        return p, "other"
    if p in MISSIONS or p.lower() in extra()["missions"]:
        return mission_ko(p), "mission"
    if p.startswith("The Descendia: "):
        return f"디센디아: {enemy_ko(p[15:])}", "enemy"
    if p.lower() not in extra()["enemies"] and not enemy_place(p):
        d = dropname(p)
        if d:
            return d
    return enemy_ko(p), "enemy"


def dropname(p: str) -> tuple[str, str] | None:
    """규칙으로 못 바꾼 장소 → 게임 공식 한국어 이름 (acq_extra.json dropnames, tools/build_dropnames.py)"""
    names = extra()["dropnames"]
    m = re.fullmatch(r"(.+?)(?:, Rotation (\w))?", p)
    base, rot = m[1], m[2]
    if base.lower() in names:
        ko = names[base.lower()]
        if rot:
            return f"{ko}, 로테이션 {rot}", "mission"
        if re.search(r"저장고|보관고|상자|용기|캐니스터|포드|보물고|팍$|드럼|포메이션|신호|비컨", ko):
            return f"{ko} 부수기·열기", "other"
        return f"{ko} 처치", "enemy"
    m = re.fullmatch(r"(.+?) Storage Container", base)
    if m and m[1].lower() in names:
        return f"{names[m[1].lower()]} 부수기", "other"
    return None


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
    # 지금 미션에서 나오는 성유물 (= 볼트되지 않은 성유물)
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
        where, _, note = where.partition(" — ")  # 적 설명은 짧은 이름과 따로 (표에서 작게 보여 준다)
        if where not in others or (e.get("chance") or 0) > (others[where]["chance"] or 0):
            others[where] = {"where": where, "chance": e.get("chance"),
                             "rarity": RARITY.get(e.get("rarity"), e.get("rarity")), "kind": kind, **({"note": note} if note else {})}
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


# 드롭 테이블·게임 데이터로 알 수 없는 것 중 확실한 것만 직접 적는다.
MARKET_CREDITS = ["마켓에서 크레딧으로 살 수 있습니다."]
OVERRIDES = {
    "excalibur prime": ["파운더 팩 전용이라 지금은 얻을 수 없습니다 (거래도 안 됨)."],
    "lato prime": ["파운더 팩 전용이라 지금은 얻을 수 없습니다 (거래도 안 됨)."],
    "skana prime": ["파운더 팩 전용이라 지금은 얻을 수 없습니다 (거래도 안 됨)."],
    "mote prism": ["퀘스트 '내면의 전쟁'을 마친 뒤 시터스의 퀼(온코)에게서 무료로 받는 연습용 앰프입니다."],
    "feverspine": ["캠비온 퇴적지 K-드라이브 레이스 보상 (매일 바뀜)."],
    "excalibur umbra": ["퀘스트 '희생' 완료 보상입니다."],
    "skiajati": ["퀘스트 '희생'에서 엑스칼리버 엄브라와 함께 받습니다."],
    "cinta": ["두비리 자유 탐험에서 에니그마(수수께끼 퍼즐)를 풀면 설계도·부품이 나옵니다. 두비리 패러독스 퀘스트를 끝낸 뒤 할 수 있습니다."],
    "zylok": ["콘클레이브(테신) 평판으로 삽니다."],
    "garuda talons": ["가루다에 딸린 무기라 따로 얻지 않습니다 (마스터리 대상 아님)."],
    "garuda prime talons": ["가루다 프라임에 딸린 무기라 따로 얻지 않습니다 (마스터리 대상 아님)."],
    "braton": MARKET_CREDITS, "lato": MARKET_CREDITS,
    "lex": MARKET_CREDITS, "strun": MARKET_CREDITS, "aklato": MARKET_CREDITS, "sicarus": MARKET_CREDITS,
}


INFESTED_PET = ("데이모스 네크랄리스크의 아들에게서 항원·돌연변이원 설계도를 평판으로 사서 만들고, 인큐베이터에서 "
                "항원 + 돌연변이원으로 부화시킵니다. 재료는 데이모스(캠비온 드리프트)에서 모읍니다. 조합은 위키를 확인하세요.")
PET_NOTES = [  # uniqueName 조각 → 설명 (설계도로 만들지 않는 동반자)
    ("PredatorKubrowPet", INFESTED_PET),
    ("InfestedCatbrowPet", INFESTED_PET),
    ("ChargerKubrowPet", "헬민스 차저는 쿠브로 알을 헬민스로 감염시켜 얻습니다. 순서는 위키를 확인하세요."),
    ("/KubrowPet/", "쿠브로 알을 인큐베이터에서 부화시킵니다 (품종은 무작위). 알은 지구 미션의 쿠브로 굴에서 나옵니다. "
                    "인큐베이터 파워 코어(마켓 설계도)가 필요합니다."),
    ("/CatbrowPet/", "카밧 유전자 코드 10개를 인큐베이터에 넣어 부화시킵니다 (품종은 무작위). 유전자 코드는 오로킨 폐함선 미션의 "
                     "카밧을 스캔해서 모읍니다. 인큐베이터 파워 코어(마켓 설계도)가 필요합니다."),
    ("/MoaPets/", "포르투나 솔라리스 연합(레그스)에게서 MOA 부품(모델·코어·자이로·브래킷) 설계도를 사서 만들고 레그스에게서 조립합니다. "
                  "마스터리는 '모델' 기준입니다."),
    ("/ZanukaPets/", "파르보스 시스터즈를 처치(또는 개종)하면 그 시스터의 하운드 부품을 얻어 조립합니다. 마스터리는 '모델' 기준입니다."),
]


def josa(word: str, pair: str) -> str:
    """받침에 맞는 조사 ('을/를', '은/는', '이/가'). 한글이 아니면 '을(를)'"""
    a, b = pair.split("/")
    c = (word or " ").strip()[-1:] or " "
    if "가" <= c <= "힣":
        return a if (ord(c) - 0xAC00) % 28 else b
    return f"{a}({b})"


def _default_weapon(unique: str) -> list[str]:
    d = extra().get("defaultWeapon", {}).get(unique)
    if not d or not d.get("owner"):
        return []
    o = d["owner"]
    if d["kind"] == "hound":
        return [f"{o}{josa(o, '을/를')} 조립하면 그 하운드의 무기로 함께 받습니다. 하운드 부품은 파르보스 시스터즈를 처치(또는 개종)하면 나옵니다."]
    if d["kind"] == "prime":
        return [f"{o}{josa(o, '을/를')} 만들면 기본 무기로 함께 받습니다. {o} 부품은 보이드 성유물에서 나옵니다."]
    return [f"{o}{josa(o, '을/를')} 만들면 기본 무기로 함께 받습니다."]


def _special(name: str, has_offers: bool, unique: str = "") -> list[str]:
    n = name
    if n.lower() in OVERRIDES:
        return OVERRIDES[n.lower()]
    if "Vasca" in n and "Kavat" in n:
        return ["바스카 카밧은 일반 카밧과 얻는 방법이 다릅니다. 위키를 확인하세요."]
    dw = _default_weapon(unique)
    if dw and not n.startswith("Prisma "):
        return dw
    if "Weapon" not in unique.rsplit("/", 1)[-1]:  # 동반자 무기에는 동반자 설명을 붙이지 않는다
        for frag, note in PET_NOTES:
            if frag in unique:
                return [note]
    if n.startswith("Kuva "):
        return ["쿠바 리치를 처치(개종)하면 그 리치가 쓰던 무기를 얻습니다. 원하는 무기를 든 리치가 나올 때까지 리치를 만들어야 합니다."]
    if has_offers:
        return []
    if n.startswith("Tenet "):
        return ["파르보스 시스터즈 처치 보상, 또는 릴레이의 에르고 글래스트 상점(코럽티드 홀로키, 주마다 바뀜)에서 얻습니다."]
    if n.startswith("Coda ") or " Coda " in n:
        return ["1999의 테크로트 코다 처치 보상 또는 홀바니아 코다 무기 상점(주마다 바뀜)에서 얻습니다."]
    if n.startswith("Prisma "):
        return ["보이드 상인 바로 키티어가 가끔 들고 옵니다 (두캇 + 크레딧). 거래로도 살 수 있습니다."]
    if n.endswith(" Wraith"):
        return ["침공(Invasion) 보상으로 부품이 나옵니다. 시기마다 달라서 위키를 확인하세요. 거래도 가능합니다."]
    if n.endswith(" Vandal"):
        return ["이벤트·침공 보상 또는 바로 키티어 판매 — 무기마다 다릅니다. 위키를 확인하세요."]
    if n.startswith("Dex "):
        return ["워프레임 기념일(3월) 로그인 보상으로 받습니다."]
    if n.startswith("Mara "):
        return ["보이드 상인 바로 키티어가 가끔 들고 옵니다."]
    if n.lower().startswith("mk1-"):
        return ["마켓에서 크레딧으로 바로 살 수 있습니다."]
    return []


def offers_for(name: str) -> list[dict]:
    off = extra()["offers"]
    key = name.lower()
    if key in off:
        return off[key]
    if " & " in key:  # 'Orion & Sirius' ↔ 'Sirius & Orion'
        a, b = key.split(" & ", 1)
        return off.get(f"{b} & {a}", [])
    return []


def _offer_lines(offers: list[dict]) -> list[str]:
    """상점·평판·퀘스트를 곳마다 한 줄로: '두비리 · 아크리티스 상점: 설계도 (쿨레르보의 파멸 12개), 부품 3개 (각 …)'"""
    by: dict[str, list[dict]] = defaultdict(list)
    for o in offers:
        by[o["where"]].append(o)
    lines = []
    for where, lst in by.items():
        if lst[0]["kind"] == "quest":
            lines.append(where.replace(" 보상", "") + " 보상으로 받습니다" + (f" ({lst[0]['what']})" if lst[0]["what"] != "완제품" else ""))
            continue
        bits, parts = [], [o for o in lst if o["what"] not in ("설계도", "완제품")]
        for o in lst:
            if o["what"] in ("설계도", "완제품"):
                bits.append(f"{o['what']}" + (f" ({o['price']})" if o["price"] else ""))
        if len(parts) == 1:
            bits.append(f"{parts[0]['what']}" + (f" ({parts[0]['price']})" if parts[0]["price"] else ""))
        elif parts:
            prices = {o["price"] for o in parts}
            if len(prices) == 1:
                bits.append(f"부품 {len(parts)}개 (각 {parts[0]['price']})" if parts[0]["price"] else f"부품 {len(parts)}개")
            else:
                bits += [f"{o['what']} ({o['price']})" for o in parts]
        rot = any(o.get("rotating") for o in lst)
        lines.append(f"{where}: {', '.join(bits)}" + (" · 항상 있지는 않습니다" if rot and "바뀜" not in where else ""))
    return lines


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
                  if not s["where"].startswith("콘클레이브")]
        offers = offers_for(name)
        for o in offers:
            direct.append({"where": f"{o['where']} — {o['what']}", "chance": None, "rarity": o["price"] or "보상",
                           "kind": {"syndicate": "shop", "dojo": "shop"}.get(o["kind"], o["kind"])})

        how: list[str] = []
        is_prime = bool(it.get("isPrime")) or name.endswith(" Prime")
        relic_srcs = [s for p in parts for s in p["sources"] if s["kind"] == "relic"]
        if is_prime and relic_srcs:
            if any(s["available"] for s in relic_srcs):
                how.append("프라임: 보이드 성유물을 열어서 부품을 모읍니다. 지금 미션에서 나오는 성유물이 있습니다.")
            else:
                how.append("프라임(볼트됨): 지금은 성유물이 미션에서 안 나옵니다. 거래(플래티넘)나 프라임 리서전스(바르지아)로 구하세요.")
        bp, plat = it.get("bpCost"), it.get("marketCost")
        market = extra()["market"]
        if market:  # 게임 데이터: 마켓에서 파는 설계도 가격 (0 이면 마켓에서 안 팜). WFCD bpCost 는 도장 복제 비용이 섞여 있다
            bp = market.get(key) or None
        dojo = [o for o in offers if o["kind"] == "dojo"]
        lab = _dojo_lab(it) if (dojo or not market) else None  # 도장 표시는 게임 데이터의 연구 목록 기준 (실험실 이름만 WFCD)
        drops_any = False
        if lab or dojo:
            price = next((o["price"].replace("복제 크레딧", "크레딧") for o in dojo if o["what"] == "설계도" and o["price"]), "")
            how.append(f"클랜 도장 {lab or '연구실'}에서 연구한 뒤 설계도를 복제합니다" + (f" ({price})" if price else "")
                       + ". 클랜에 연구가 끝나 있어야 합니다.")
        elif bp and not drops_any:
            how.append(f"마켓에서 설계도 구매: {bp:,} 크레딧")
        unlock = [s for s in _sources(by_item.get(name, []) + [e for p in part_of.get(name, []) for e in by_item[p[1]]], available)
                  if s["kind"] in ("tribute", "quest") or "테신의 동굴" in s["where"]]
        shops = [o for o in offers if not o["where"].startswith("세팔론 시마리스") and o["kind"] != "dojo"]
        for s in unlock[:1]:  # 처음 얻는 곳 (상점·퀘스트 줄과 겹치면 뺀다)
            if s["kind"] == "tribute" or (s["kind"] == "quest" and not any(o["kind"] == "quest" for o in offers)) \
                    or (s["kind"] == "shop" and not shops):
                how.append(s["where"])
        how += _offer_lines([o for o in offers if not o["where"].startswith("세팔론 시마리스") and o["kind"] != "dojo"]
                            or [o for o in offers if o["kind"] != "dojo"])[:4]
        drop_direct = [s for s in direct if s["chance"] is not None and s["kind"] not in ("tribute", "quest")]
        if drop_direct and not offers:
            top = ", ".join(s["where"] for s in drop_direct[:3])
            how.append(f"완제품/설계도를 받는 곳: {top}" + (" 외" if len(drop_direct) > 3 else ""))
        farm_kinds = ("mission", "bounty", "enemy", "other")
        farm = lambda p: [s for s in p["sources"] if s["kind"] in farm_kinds and "(콘클레이브)" not in s["where"]]  # noqa: E731  콘클레이브 보상은 요약에서 뺌
        non_relic_parts = [p for p in parts if farm(p)]
        if non_relic_parts and not is_prime:
            places, notes = [], []
            for p in non_relic_parts:
                for s in farm(p)[:2]:
                    w, note = s["where"], s.get("note", "")  # 적 설명은 요약 끝에 한 번만
                    w = re.sub(r", 로테이션 \w$", "", w).replace(" (강철의 길)", "")  # 요약에서는 로테이션·난이도를 빼고 한 번만
                    if w not in places:
                        places.append(w)
                    if note and note not in notes:
                        notes.append(note)
            how.append("부품 파밍: " + ", ".join(places[:3]) + (" 등" if len(places) > 3 else ""))
            how += notes[:1]
        how += _special(name, bool(offers), it.get("uniqueName", ""))
        if plat:
            how.append(f"또는 마켓에서 완제품 구매: {plat} 플래티넘")
        if not how:  # 설계도만 상점에서 파는 것 (앰프 프리즘·키트건 약실·K-드라이브 덱 등)
            for p in parts:
                for s in [s for s in p["sources"] if s["kind"] == "shop"][:2]:
                    how.append(f"{s['where'].replace(' (Neutral 등급)', '')}: {p['name']}")
        if not how:
            how.append("드롭 테이블·상점에 없는 방법(퀘스트·이벤트·한정 보상 등)으로 얻습니다. 위키를 확인하세요.")
        out[key] = {"how": how, "parts": parts, "direct": direct}
    return out
