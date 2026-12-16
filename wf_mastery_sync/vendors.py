"""코다·테넷 무기 상인 이번 순환 보너스 원소·% (위키 Coda Weapons·Tenet Weapons 의 '사용자 제보' 표)
+ 두비리 아크리티스 이번 주 상품 (위키 Acrithis/Current Offerings) + 디센디아 층별 보상 (위키 The Descendia) — 한 번의 요청으로 같이 받음.

- 보너스는 게임 서버가 순환마다 무작위로 정하고 공식으로는 로그인해야 받는 상점 정보에만 있어서 (안 씀),
  위키 사람들이 4일마다 고쳐 올리는 표를 읽는다: https://wiki.warframe.com/api.php (공개, 몇 시간 안에 고쳐짐)
- 일정·묶음 = 화면 vdNow (PC extra.js ↔ 휴대폰 docs/app.js) 와 같음 (위키 타이머: 코다 2025-03-18, 테넷 2025-04-18 부터 4일마다).
- 이번 순환이 시작된 뒤에 고친 글일 때만 값을 씀 (그 전 글이면 items 가 빔 = 아직 제보 없음).
- 같은 규칙: Edge Function world 의 vdParse (월드 정보 `vendors` — 알림은 PC alerts.py ↔ push/rules.js ↔ Notify.kt 가 이것만 봄).
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request

from . import __version__, net

WIKI_URL = ("https://wiki.warframe.com/api.php?action=query&prop=revisions&rvprop=content%7Ctimestamp&rvslots=main"
            "&titles=Coda_Weapons%7CTenet_Weapons%7CAcrithis/Current_Offerings%7CThe_Descendia&format=json&formatversion=2")
VD_DAYS = 4 * 86400_000
CODA_START = 1742256000000   # 2025-03-18 00:00 UTC
TENET_START = 1744934400000  # 2025-04-18 00:00 UTC
CODA_SETS = [  # 위키 Batch A · Batch B (화면 CODA_SETS 와 같게)
    ["coda hema", "dual coda torxica", "coda motovore", "coda sporothrix", "coda catabolyst", "coda mire", "coda pox"],
    ["coda bassocyst", "coda tysis", "coda caustacyst", "coda synapse", "coda hirudo", "coda pathocyst", "coda bubonico"],
]
TENET_ALL = ["tenet agendus", "tenet exec", "tenet livia", "tenet grigori", "tenet ferrox"]
NAME_KO = {  # 컬렉션 한국어 이름 (알림 문구용)
    "coda hema": "코다 헤마", "dual coda torxica": "듀얼 코다 톡시카", "coda motovore": "코다 모토보어", "coda sporothrix": "코다 스포로트릭스",
    "coda catabolyst": "코다 카타볼리스트", "coda mire": "코다 마이어", "coda pox": "코다 폭스", "coda bassocyst": "코다 바소시스트",
    "coda tysis": "코다 타이시스", "coda caustacyst": "코다 커스타시스트", "coda synapse": "코다 시냅스", "coda hirudo": "코다 히루도",
    "coda pathocyst": "코다 패소시스트", "coda bubonico": "코다 뷰보니코", "tenet agendus": "테넷 아젠더스", "tenet exec": "테넷 엑제크",
    "tenet livia": "테넷 리비아", "tenet grigori": "테넷 그리고리", "tenet ferrox": "테넷 페록스",
}
ELEMENT_KO = {"impact": "충격", "puncture": "관통", "slash": "베기", "heat": "화염", "cold": "냉기", "electricity": "전기", "toxin": "독성",
              "blast": "폭발", "corrosive": "부식", "gas": "가스", "magnetic": "자성", "radiation": "방사능", "viral": "바이러스"}
PAGES = (("coda", "Coda Weapons", CODA_START), ("tenet", "Tenet Weapons", TENET_START))
_ROW = re.compile(r"<tr>[ \t\r\n]*<td>([^<]*)</td>[ \t\r\n]*<td>([^<]*)</td>[ \t\r\n]*<td>([^<]*)</td>[ \t\r\n]*</tr>")
_TS = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z")
# 두비리 아크리티스 이번 주 상품 5개 (위키 Acrithis/Current Offerings — 사람들이 매주 '관찰 날짜'와 함께 고침, 월요일 00:00 UTC 바뀜)
WEEK = 7 * 86400_000
ACRITHIS_TITLE = "Acrithis/Current Offerings"
ACRITHIS_START = 1450656000000  # 2015-12-21 (월) 00:00 UTC — 위키 타이머
ACRITHIS_ITEMS = {  # 위키 이름 → (게임 한국어, 파토스 고정쇠 값, 카탈리스트·리액터 = 화면 강조)
    "Orokin Reactor": ("오로킨 리액터 설계도", 20, True), "Orokin Catalyst": ("오로킨 카탈리스트 설계도", 20, True),
    "Exilus Warframe Adapter": ("엑실러스 워프레임 어댑터", 20, False), "Exilus Weapon Adapter": ("엑실러스 웨폰 어댑터", 20, False),
    "Primary Arcane Adapter": ("주무기 아케인 어댑터", 25, False), "Secondary Arcane Adapter": ("보조 무기 아케인 어댑터", 25, False),
    "Forma": ("포르마 설계도", 10, False), "Melee Riven Mod": ("근접 무기 리벤 모드", 15, False), "Pistol Riven Mod": ("보조 무기 리벤 모드", 15, False),
    "Rifle Riven Mod": ("소총 리벤 모드", 15, False), "Kitgun Riven Mod": ("키트건 리벤 모드", 15, False), "Zaw Riven Mod": ("조우 리벤 모드", 15, False),
    "Shotgun Riven Mod": ("산탄총 리벤 모드", 15, False), "Companion Weapon Riven Mod": ("동반자 무기 리벤 모드", 20, False),
    "10,000 Kuva": ("쿠바 10,000", 10, False),
}
MONTHS = {m: i + 1 for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                                           "November", "December"])}
_AC_OBS = re.compile(r"\{\{#vardefine:AcrithisObserved\|([A-Za-z]+) ([0-9]{1,2}), ([0-9]{4})\}\}")
_AC_ITEM = re.compile(r"\{\{#vardefine:AcrithisItem([1-5])\|([^{}|]*)\}\}")
# 디센디아 이번 주 층별 보상 (위키 The Descendia 의 '이번 주 미션' 표 — 사람들이 매주 월요일 채움, 보상이 있는 층만)
DESC_TITLE = "The Descendia"
DESC_FLOORS = (2, 4, 6, 9, 11, 13, 16, 18, 20, 21)
DESC_KO = {  # 위키 보상 글(틀 벗긴 것) → 게임 공식 한국어 (export-plus dict.ko · 도감 codex.json)
    "Vosfor": "보스퍼", "Ignia": "이그니아", "Maphica": "마피카", "Endo": "엔도", "Steel Essence": "스틸 에센스",
    "10,000 Credits Cache": "10,000 크레딧 캐시", "Forma Blueprint": "포르마 설계도", "Omni Forma Blueprint": "옴니 포르마 설계도",
    "Orokin Catalyst Blueprint": "오로킨 카탈리스트 설계도", "Orokin Reactor Blueprint": "오로킨 리액터 설계도",
    "Crimson Archon Shard": "적색 집정관 샤드", "Azure Archon Shard": "청색 집정관 샤드", "Amber Archon Shard": "황색 집정관 샤드",
    "Primary Arcane Adapter": "주무기 아케인 어댑터", "Secondary Arcane Adapter": "보조 무기 아케인 어댑터",
    "Melee Arcane Adapter": "근접 아케인 어댑터", "Amp Arcane Adapter": "앰프 아케인 어댑터",
    "Melee Riven Mod": "근접 무기 리벤 모드", "Pistol Riven Mod": "보조 무기 리벤 모드", "Rifle Riven Mod": "소총 리벤 모드",
    "Shotgun Riven Mod": "산탄총 리벤 모드", "Zaw Riven Mod": "조우 리벤 모드", "Kitgun Riven Mod": "키트건 리벤 모드",
    "3 Day Affinity Booster": "3일 숙련도 부스터", "3 Day Resource Drop Chance Booster": "3일 자원 드롭 확률 부스터",
    "3 Day Mod Drop Chance Booster": "3일 모드 드롭 확률 부스터",
    "Eidolon Madurai Lens Blueprint": "아이돌론 마두라이 렌즈 설계도", "Eidolon Vazarin Lens Blueprint": "아이돌론 바자린 렌즈 설계도",
    "Eidolon Zenurik Lens Blueprint": "아이돌론 제누릭 렌즈 설계도", "Eidolon Naramon Lens Blueprint": "아이돌론 나라몬 렌즈 설계도",
    "Eidolon Unairu Lens Blueprint": "아이돌론 유나이루 렌즈 설계도", "Eidolon Lens Blueprint": "아이돌론 렌즈 설계도",
    "Arcane Acceleration": "아케인 액셀러레이션", "Arcane Aegis": "아케인 이지스", "Arcane Agility": "아케인 어질리티",
    "Arcane Arachne": "아케인 아라크네", "Arcane Avenger": "아케인 어벤저", "Arcane Awakening": "아케인 어웨이크닝",
    "Arcane Consequence": "아케인 콘시퀀스", "Arcane Deflection": "아케인 디플렉션", "Arcane Eruption": "아케인 이럽션",
    "Arcane Fury": "아케인 퓨리", "Arcane Healing": "아케인 힐링", "Arcane Ice": "아케인 아이스", "Arcane Momentum": "아케인 모멘텀",
    "Arcane Nullifier": "아케인 널리파이어", "Arcane Phantasm": "아케인 판타즘", "Arcane Precision": "아케인 프리시젼",
    "Arcane Pulse": "아케인 펄스", "Arcane Rage": "아케인 레이지", "Arcane Resistance": "아케인 레지스턴스",
    "Arcane Strike": "아케인 스트라이크", "Arcane Tempo": "아케인 템포", "Arcane Trickery": "아케인 트리커리",
    "Arcane Ultimatum": "아케인 얼티메이텀", "Arcane Velocity": "아케인 벨로시티", "Arcane Victory": "아케인 빅토리",
    "Arcane Warmth": "아케인 웜스", "Arcane Guardian": "아케인 가디언",
    "Primary Bulwark": "프라이머리 불워크", "Primary Debilitate": "프라이머리 디빌리테이트", "Primary Overcharge": "프라이머리 오버차지",
    "Arcane Concentration": "아케인 컨센트레이션", "Arcane Expertise": "아케인 엑스퍼티즈", "Arcane Persistence": "아케인 퍼시스턴스",
    "Arcane Circumvent": "아케인 서컴벤트", "Secondary Irradiate": "세컨더리 이레디에이트", "Melee Careen": "밀리 커린",
}
DESC_GOOD = {"Orokin Catalyst Blueprint", "Orokin Reactor Blueprint", "Omni Forma Blueprint",
             "Crimson Archon Shard", "Azure Archon Shard", "Amber Archon Shard"}
_DS_WEEK = re.compile(r"===[ \t]*This Week's Missions[ \t]*\(([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})\)[ \t]*===")
TTL = 30 * 60      # 초 — 이번 순환 값을 다 받았으면
TTL_WAIT = 10 * 60  # 아직 제보가 없으면 더 자주
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "api": None}


def cycle(start: int, now: int, step: int = VD_DAYS) -> tuple[int, int, int]:
    i = (now - start) // step
    return i, start + i * step, start + (i + 1) * step


def iso_ms(s) -> int:
    m = _TS.fullmatch(s) if isinstance(s, str) else None
    if not m:
        return 0
    from calendar import timegm
    y, mo, d, h, mi, se = (int(x) for x in m.groups())
    if not (1 <= mo <= 12 and 1 <= d <= 31 and h < 24 and mi < 60 and se < 60):
        return 0
    return timegm((y, mo, d, h, mi, se, 0, 0, 0)) * 1000


def _name(cell: str) -> str:
    m = re.match(r"^[ \t\r\n]*\{\{[ \t]*Weapon[ \t]*\|([^|}]*)", cell)
    s = re.sub(r"[ \t\r\n]+", " ", m.group(1) if m else cell).strip(" ")
    return re.sub(r"[A-Z]", lambda c: c.group(0).lower(), s)


def _element(cell: str) -> str:
    m = re.search(r"\{\{[ \t]*D[ \t]*\|[ \t]*([A-Za-z]+)", cell)
    return ELEMENT_KO.get(m.group(1).lower(), "") if m else ""


def _pct(cell: str) -> float:
    m = re.search(r"\|[ \t]*([0-9]{1,3}(?:\.[0-9]{1,2})?)[ \t]*\}\}", cell)
    p = float(m.group(1)) if m else 0.0
    return p if 0 < p <= 100 else 0.0


def _page(api, title: str) -> tuple[int, str | None]:
    """api.php 결과에서 한 페이지 → (고친 시각 ms, 글)"""
    pages = (api.get("query") or {}).get("pages") if isinstance(api, dict) and isinstance(api.get("query"), dict) else None
    pages = [p for p in pages if isinstance(p, dict)] if isinstance(pages, list) else []
    page = next((p for p in pages if p.get("title") == title), None)
    revs = page.get("revisions") if page else None
    rev = revs[0] if isinstance(revs, list) and revs and isinstance(revs[0], dict) else {}
    main = (rev.get("slots") or {}).get("main") if isinstance(rev.get("slots"), dict) else None
    text = main.get("content") if isinstance(main, dict) else None
    return iso_ms(rev.get("timestamp")), text if isinstance(text, str) else None


def parse(api, now: int) -> dict:
    """api.php 결과 → {coda: {start, expiry, rev, items: [{k, name, el, pct}]}, tenet: {…}} (items = 이번 순환 묶음 순서)"""
    out: dict = {}
    for kind, title, start in PAGES:
        i, s, e = cycle(start, now)
        cur = CODA_SETS[i % 2] if kind == "coda" else TENET_ALL
        ts, text = _page(api, title)
        items: list = []
        if ts >= s and text is not None:
            found: dict = {}
            for m in _ROW.finditer(text):
                k = _name(m.group(1))
                if k not in cur or k in found:
                    continue
                el, pct = _element(m.group(2)), _pct(m.group(3))
                if el and pct:
                    found[k] = {"k": k, "name": NAME_KO.get(k, k), "el": el, "pct": pct}
            items = [found[k] for k in cur if k in found]
        out[kind] = {"start": s, "expiry": e, "rev": ts, "items": items}
    return out


def acrithis_parse(api, now: int) -> dict:
    """api.php 결과 → {start, expiry, obs(관찰 날짜 ms), items: [{k, name, cost, good}]} (관찰 날짜가 이번 주일 때만 items)"""
    i, s, e = cycle(ACRITHIS_START, now, WEEK)
    _ts, text = _page(api, ACRITHIS_TITLE)
    obs, items = 0, []
    if text is not None:
        m = _AC_OBS.search(text)
        if m and m.group(1) in MONTHS and 1 <= int(m.group(2)) <= 31:
            from calendar import timegm
            obs = timegm((int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)), 0, 0, 0, 0, 0, 0)) * 1000
        if s <= obs < e:
            slots: dict = {}
            for m in _AC_ITEM.finditer(text):
                slots.setdefault(m.group(1), m.group(2).strip(" "))
            for n in "12345":
                k = slots.get(n)
                if k in ACRITHIS_ITEMS and all(x["k"] != k for x in items):
                    ko, cost, good = ACRITHIS_ITEMS[k]
                    items.append({"k": k, "name": ko, "cost": cost, "good": good})
    return {"start": s, "expiry": e, "obs": obs, "items": items}


def _ds_tpl(m) -> str:
    p = m.group(1).split("|")
    return p[1] if len(p) > 1 else p[0]


def _ds_reward(cell: str) -> dict | None:
    """'50x {{Resource|Vosfor}}' → {name: '보스퍼', n: 50, good} (빈칸·'-'는 None, 모르는 이름은 영어 그대로)"""
    s = re.sub(r"\{\{([^{}]*)\}\}", _ds_tpl, cell)
    s = re.sub(r"[ \t\r\n]+", " ", re.sub(r"''+", "", s)).strip(" ")[:80]
    if s in ("", "-"):
        return None
    k, n = s, 1
    if k not in DESC_KO:
        m = re.fullmatch(r"([0-9][0-9,]{0,9})x? (.+)", s)
        if m and m.group(2) in DESC_KO:
            k, n = m.group(2), int(m.group(1).replace(",", ""))
    return {"name": DESC_KO.get(k, k), "n": n, "good": k in DESC_GOOD}


def descendia_parse(api, now: int) -> dict:
    """api.php 결과 → {start, expiry, obs(표 날짜 ms), floors: [{f: 층, n: 일반 보상, s: 강철의 길 보상}]} (표 날짜가 이번 주일 때만)"""
    i, s, e = cycle(ACRITHIS_START, now, WEEK)
    _ts, text = _page(api, DESC_TITLE)
    obs, floors = 0, []
    m = _DS_WEEK.search(text) if text is not None else None
    if m and 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(2)) <= 31:
        from calendar import timegm
        obs = timegm((int(m.group(3)), int(m.group(1)), int(m.group(2)), 0, 0, 0, 0, 0, 0)) * 1000
    if m and s <= obs < e:
        rows, cur = [], None
        for line in text[m.end():].split("\n"):
            if line.startswith("|}"):
                break
            if line.startswith("|-"):
                cur = []
                rows.append(cur)
            elif line.startswith("|") and cur is not None:
                cur.append(line[1:])
        seen = set()
        for r in rows:
            f = re.sub(r"[' ]", "", r[0]) if r else ""
            if len(r) < 6 or not re.fullmatch(r"[0-9]{1,2}", f) or int(f) not in DESC_FLOORS or int(f) in seen:
                continue
            seen.add(int(f))
            floors.append({"f": int(f), "n": _ds_reward(r[4]), "s": _ds_reward(r[5])})
        floors.sort(key=lambda x: x["f"])
    return {"start": s, "expiry": e, "obs": obs, "floors": floors}


def _fetch() -> dict:
    req = urllib.request.Request(WIKI_URL, headers={"User-Agent": f"wf-mastery-sync/{__version__} (friends tool)", "Accept": "application/json"})
    with net.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def current(now: int | None = None) -> dict | None:
    """월드 정보에 붙일 `vendors` (위키를 30분 — 제보 전이면 10분 — 에 한 번, 못 받으면 마지막 것).
    동시에 부르면 받는 중인 것을 기다림 (켠 직후 첫 월드에 빈 값이 나가지 않게)"""
    now = now or int(time.time() * 1000)
    with _lock:
        api, at = _cache["api"], _cache["at"]
        v = parse(api, now) if api else None
        a = acrithis_parse(api, now) if api else None
        ds = descendia_parse(api, now) if api else None
        waiting = (v is None or any(x["rev"] < x["start"] for x in v.values()) or not (a and a["start"] <= a["obs"] < a["expiry"])
                   or not (ds and ds["floors"]))
        if time.time() - at >= (TTL_WAIT if waiting else TTL):
            _cache["at"] = time.time()  # 실패해도 잠깐은 다시 안 부름
            try:
                api = _fetch()
                _cache["api"] = api
                v = parse(api, now)
            except Exception:  # noqa: BLE001 - 위키 값은 덤
                pass
    return v


def acrithis_now(now: int | None = None) -> dict | None:
    """월드 정보에 붙일 `acrithis` (current 와 같은 위키 응답을 씀 — 위키를 더 부르지 않음)"""
    now = now or int(time.time() * 1000)
    current(now)
    with _lock:
        api = _cache["api"]
    return acrithis_parse(api, now) if api else None


def descendia_now(now: int | None = None) -> dict | None:
    """월드 정보에 붙일 `descendia` (같은 위키 응답)"""
    now = now or int(time.time() * 1000)
    current(now)
    with _lock:
        api = _cache["api"]
    return descendia_parse(api, now) if api else None
