"""코다·테넷 무기 상인 이번 순환 보너스 원소·% (위키 Coda Weapons·Tenet Weapons 의 '사용자 제보' 표)
+ 두비리 아크리티스 이번 주 상품 (위키 Acrithis/Current Offerings) — 한 번의 요청으로 같이 받음.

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
            "&titles=Coda_Weapons%7CTenet_Weapons%7CAcrithis/Current_Offerings&format=json&formatversion=2")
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
        waiting = v is None or any(x["rev"] < x["start"] for x in v.values()) or not (a and a["start"] <= a["obs"] < a["expiry"])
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
