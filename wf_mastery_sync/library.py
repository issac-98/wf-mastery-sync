"""화면에 보여 줄 목록 만들기: 내장 목록(한글명·분류·등급) + 카탈로그 + 프로필 경험치 + 내 체크 기록."""
from __future__ import annotations

import json

from . import mastery, paths
from .catalog import Catalog
from .profile import Profile

# 2.34.0 조립 장비 칸: amp 앰프(프리즘) · kitgun 키트건(약실) · zaw 조우(타격부) · kdrive K-드라이브(덱) · necramech 네크라메크
SLOTS = ("warframe", "primary", "secondary", "melee", "companion", "companion_weapon", "archwing", "archweapon", "archmelee",
         "amp", "kitgun", "zaw", "kdrive", "necramech", "exalted")
WFCD_SLOT = {"Primary": "primary", "Secondary": "secondary", "Melee": "melee", "Warframes": "warframe",
             "Pets": "companion", "Sentinels": "companion", "SentinelWeapons": "companion_weapon",
             "Archwing": "archwing", "Arch-Gun": "archweapon", "Arch-Melee": "archmelee",
             "Amps": "amp", "Kitguns": "kitgun", "Zaws": "zaw", "K-Drives": "kdrive", "Necramechs": "necramech"}
IMAGE_URL = "https://cdn.warframestat.us/img/{}"


_curated: dict | None = None
_exalted: list | None = None


def load_curated() -> dict:
    """워프레임·무기 (items.json) + 동반자·동반자 무기·아크윙·아크윙 총기·근접·조립 장비 (items_extra.json, 공식 한국어 이름)"""
    global _curated
    if _curated is None:
        data = json.loads((paths.DATA_DIR / "items.json").read_text(encoding="utf-8"))
        try:
            more = json.loads((paths.DATA_DIR / "items_extra.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            more = {"items": []}
        have = {it["en"].lower() for it in data["items"]}
        data["items"] = data["items"] + [it for it in more["items"] if it["en"].lower() not in have]
        _curated = data
    return _curated


def load_exalted() -> list[dict]:
    """워프레임 고유 무기 (exalted.json, tools/build_exalted.py). 숙련도가 없어서 목록·검색·빌드에만 쓴다."""
    global _exalted
    if _exalted is None:
        try:
            _exalted = json.loads((paths.DATA_DIR / "exalted.json").read_text(encoding="utf-8"))["items"]
        except (OSError, ValueError, KeyError):
            _exalted = []
    return _exalted


def _mastery(catalog: Catalog, en: str, profile: Profile | None, rank40_ok: bool) -> dict:
    entry = catalog.find(en)
    xp = profile.xp_for(entry.unique_names) if (profile and entry) else 0
    v = mastery.judge(entry, xp)
    status = {
        mastery.MASTERED: "mastered",
        mastery.CHECK_RANK40: "check40",
        mastery.EXCLUDED: "excluded",
        mastery.UNMATCHED: "unknown",
    }.get(v.status, "progress" if xp > 0 else "none")
    manual = False
    if rank40_ok and v.max_rank == 40 and status != "mastered":  # 내가 '40 찍음'으로 체크
        status, manual = "mastered", True
    rank = v.rank if status in ("progress", "none", "mastered", "check40") else None
    if status == "mastered":
        rank = v.max_rank
    info = entry.info if entry else {}
    return {
        "status": status, "xp": xp, "rank": rank, "maxRank": v.max_rank,
        "forma": v.forma, "manual40": manual,
        "image": IMAGE_URL.format(info["image"]) if info.get("image") else None,
        "wiki": info.get("wiki"), "vaulted": info.get("vaulted"), "exists": entry is not None,
    }


def build(catalog: Catalog, profile: Profile | None, flags: dict[str, dict]) -> list[dict]:
    curated = load_curated()
    out: list[dict] = []
    known = set()
    for it in curated["items"]:
        key = it["en"].strip().lower()
        known.add(key)
        f = flags.get(key, {})
        row = {**it, "key": key, "owned": bool(f.get("owned"))}
        if it["slot"] == "warframe":
            prime_en = f"{it['en']} Prime"
            row["base"] = _mastery(catalog, it["en"], profile, False)
            row["prime"] = _mastery(catalog, prime_en, profile, False) if catalog.find(prime_en) else None
            row["primeOwned"] = bool(f.get("primeOwned"))
            row["helminth"] = bool(f.get("helminth"))
            known.add(prime_en.lower())
        else:
            row.update(_mastery(catalog, it["en"], profile, bool(f.get("rank40"))))
            row["rank40Confirmed"] = bool(f.get("rank40"))
        out.append(row)

    # 목록을 만든 뒤에 나온 새 무기·워프레임 (영문명만 표시)
    since = curated.get("curatedAt", "")
    for entry in catalog.entries():
        slot = WFCD_SLOT.get(entry.slot)
        released = (entry.info or {}).get("released") or ""
        key = entry.name.lower()
        if not slot or not entry.masterable or key in known or not released or released <= since:
            continue
        if slot == "warframe" and entry.name.endswith(" Prime"):
            continue
        f = flags.get(key, {})
        row = {"slot": slot, "en": entry.name, "ko": entry.name, "key": key, "new": True,
               "category": "신규", "owned": bool(f.get("owned"))}
        if slot == "warframe":
            row["base"] = _mastery(catalog, entry.name, profile, False)
            prime_en = f"{entry.name} Prime"
            row["prime"] = _mastery(catalog, prime_en, profile, False) if catalog.find(prime_en) else None
            row["primeOwned"] = bool(f.get("primeOwned"))
            row["helminth"] = bool(f.get("helminth"))
        else:
            row.update(_mastery(catalog, entry.name, profile, bool(f.get("rank40"))))
            row["rank40Confirmed"] = bool(f.get("rank40"))
        out.append(row)
    add_exalted(out)
    link_companions(out)
    link_ingredients(out)
    return out


def add_exalted(rows: list[dict]) -> None:
    """'익절 무기' 탭: 워프레임 고유 무기. 숙련도가 없으니 status = "nomastery".
    무기 행에는 frame(워프레임 key·이름), 워프레임 행에는 exalted(고유 무기 key·이름) — 서로 바로 가기."""
    frames = {r["en"].lower(): r for r in rows if r["slot"] == "warframe"}
    have = {r["key"]: r for r in rows}
    for it in load_exalted():
        key = it["en"].strip().lower()
        fr = frames.get(it["frame"].lower())
        if key in have:  # 가루다 탈론즈처럼 숙련도가 있는 보통 무기: 그 행에 바로 가기만 붙인다
            old = have[key]
            if fr and not old.get("frame"):
                old["frame"] = {"key": fr["key"], "ko": fr.get("ko") or fr["en"], "en": it["frame"], "variant": it["variant"]}
                fr.setdefault("exalted", []).append({"key": key, "ko": old.get("ko") or it["ko"], "variant": it["variant"]})
            continue
        row = {"slot": "exalted", "key": key, "en": it["en"], "ko": it["ko"],
               "category": "프라임" if it["variant"] == "프라임" else "일반", "wtype": it["wtype"],
               "group": it["group"], "stance": bool(it.get("stance")), "note": it.get("note") or "",
               "frame": {"key": fr["key"] if fr else "", "ko": (fr.get("ko") or fr["en"]) if fr else it.get("frameKo") or it["frame"],
                         "en": it["frame"], "variant": it["variant"]},
               "status": "nomastery", "owned": False,
               "image": IMAGE_URL.format(it["image"]) if it.get("image") else None}
        rows.append(row)
        have[key] = row
        if fr:
            fr.setdefault("exalted", []).append({"key": key, "ko": it["ko"], "variant": it["variant"]})


# 센티널 → 기본 무기 (센티널마다 하나). MOA·하운드는 그 종류 무기 아무거나 낌
SENTINEL_WEAPON = {
    "carrier": "sweeper", "carrier prime": "sweeper prime", "dethcube": "deth machine rifle",
    "dethcube prime": "deth machine rifle prime", "diriga": "vulklok", "djinn": "stinger", "helios": "deconstructor",
    "helios prime": "deconstructor prime", "nautilus": "verglas", "nautilus prime": "verglas prime", "oxylus": "multron",
    "shade": "burst laser", "shade prime": "burst laser prime", "prisma shade": "prisma burst laser", "taxon": "artax",
    "wyrm": "laser rifle", "wyrm prime": "prime laser rifle",
}
PET_WEAPON_TYPE = {"MOA": "MOA 무기", "하운드": "하운드 무기"}


def link_companions(rows: list[dict]) -> None:
    """동반자 ↔ 동반자 무기 바로 가기 (빌드는 따로, 화면에서 서로 오가기). 동반자 행 pair = 무기들, 무기 행 pair = 쓰는 동반자들"""
    by = {r["key"]: r for r in rows}
    weapons = [r for r in rows if r["slot"] == "companion_weapon"]

    def tie(pet: dict, w: dict) -> None:
        pet.setdefault("pair", []).append({"key": w["key"], "ko": w.get("ko") or w["en"]})
        w.setdefault("pair", []).append({"key": pet["key"], "ko": pet.get("ko") or pet["en"]})

    for pet in (r for r in rows if r["slot"] == "companion"):
        w = by.get(SENTINEL_WEAPON.get(pet["key"], ""))
        if w and w["slot"] == "companion_weapon":
            tie(pet, w)
        elif pet.get("wtype") in PET_WEAPON_TYPE:
            for w in weapons:
                if w.get("wtype") == PET_WEAPON_TYPE[pet["wtype"]]:
                    tie(pet, w)


def link_ingredients(rows: list[dict]) -> None:
    """다른 무기를 재료로 쓰는 무기 (예: 아크브롱코 ← 브롱코).
    재료 무기 행에는 neededFor (그걸 쓰는 무기와 완료 여부), 만드는 무기 행에는 needs (필요한 무기와 보유 여부)."""
    from .acquisition import extra
    ing = extra().get("ingredients", {})
    by_en = {r["en"].lower(): r for r in rows if r.get("slot") != "warframe"}
    for parent_en, lst in ing.items():
        parent = by_en.get(parent_en.lower())
        if not parent:
            continue
        needs = []
        for x in lst:
            child = by_en.get(x["name"].lower())
            if not child:
                continue
            needs.append({"key": child["key"], "ko": child.get("ko") or child["en"], "count": x.get("count", 1),
                          "owned": bool(child.get("owned"))})
            child.setdefault("neededFor", []).append({
                "key": parent["key"], "ko": parent.get("ko") or parent["en"], "count": x.get("count", 1),
                "done": parent.get("status") == "mastered"})
        if needs:
            parent["needs"] = needs


def _spec(cat: Catalog, en: str):
    """마스터리 계산에 필요한 것만. 카탈로그에 없으면 None (= PC 'unknown')"""
    e = cat.find(en)
    if e is None:
        return None
    return [sorted({u.lower() for u in e.unique_names}), e.max_rank, getattr(e, "xp_unit", 500) or 500, 1 if e.masterable else 0]


def mastery_index(cat: Catalog, rows: list[dict]) -> dict:
    """PC server.mastery_snapshot 이 만드는 것과 같은 줄들 (익절 무기 빼고) = 휴대폰 docs/data/mastery.json (tools/build_mobile.py)"""
    out = {}
    for r in rows:
        if r["slot"] == "exalted":
            continue
        if r["slot"] == "warframe":
            w = {"b": _spec(cat, r["en"])}
            if r.get("prime") is not None:
                w["p"] = _spec(cat, f"{r['en']} Prime")
            out[r["key"]] = w
        else:
            out[r["key"]] = _spec(cat, r["en"])
    return out


def mastered_keys(rows: list[dict]) -> set[str]:
    keys = set()
    for r in rows:
        if r["slot"] == "warframe":
            if r["base"]["status"] == "mastered":
                keys.add(r["key"])
            if r.get("prime") and r["prime"]["status"] == "mastered":
                keys.add(r["key"] + " prime")
        elif r.get("status") == "mastered":
            keys.add(r["key"])
    return keys


# 파운더 팩 전용 (지금은 얻을 수 없음) — 설정 '파운더리 제외'(founderOff)면 컬렉션·친구 통계에서 뺀다
FOUNDER = ("excalibur prime", "lato prime", "skana prime")


def hide_founder(rows: list[dict]) -> list[dict]:
    """워프레임은 프라임 칸을 없애고(prime None), 무기는 행에 founder 표시 (빌드 고르기 등에서는 그대로 쓰게 남김)"""
    out = []
    for r in rows:
        if r["slot"] == "warframe" and r.get("prime") and f"{r['key']} prime" in FOUNDER:
            r = {**r, "prime": None, "primeOwned": False}
        elif r["slot"] != "warframe" and r["key"] in FOUNDER:
            r = {**r, "founder": True}
        out.append(r)
    return out


def summary(rows: list[dict]) -> dict:
    out = {s: {"total": 0, "mastered": 0, "owned": 0} for s in SLOTS}
    for r in rows:
        if r.get("founder"):
            continue
        s = out.setdefault(r["slot"], {"total": 0, "mastered": 0, "owned": 0})
        if r["slot"] == "exalted":  # 숙련도 없음: 개수만
            s["count"] = s.get("count", 0) + 1
            continue
        if r["slot"] == "warframe":
            for part in (r["base"], r.get("prime")):
                if part and part["exists"]:
                    s["total"] += 1
                    s["mastered"] += part["status"] == "mastered"
        elif r.get("status") not in ("excluded",):
            s["total"] += 1
            s["mastered"] += r.get("status") == "mastered"
        s["owned"] += bool(r.get("owned"))
        if r["slot"] == "warframe" and r.get("prime"):  # 워프레임은 기본·프라임을 따로 셈 (마스터리 합계도 따로)
            s["owned"] += bool(r.get("primeOwned"))
    return out


def detail(catalog: Catalog, row: dict) -> dict:
    """항목 하나의 얻는 법. 워프레임은 기본·프라임 둘 다."""
    def one(en: str) -> dict:
        acq = catalog.how_to_get(en) or {"how": ["정보가 없습니다. 위키를 확인하세요."], "parts": [], "direct": []}
        entry = catalog.find(en)
        from . import acquisition
        recipe = acquisition.extra().get("recipes", {}).get(en.strip().lower())
        return {"en": en, "wiki": (entry.info or {}).get("wiki") if entry else None, **acq, "recipe": recipe}

    if row["slot"] == "exalted":
        fr = row.get("frame") or {}
        how = f"{fr.get('ko') or fr.get('en')}{'' if fr.get('variant') in (None, '기본') else ' ' + fr['variant']}의 능력으로 꺼내 쓰는 무기입니다."
        return {"base": {"en": row["en"], "wiki": None, "how": [how], "parts": [], "direct": [], "recipe": None,
                         "market": False}}  # 능력으로 꺼내 쓰는 무기라 마켓에서 안 팖
    if row["slot"] == "warframe":
        res = {"base": one(row["en"])}
        if row.get("prime"):
            res["prime"] = one(f"{row['en']} Prime")
        return res
    return {"base": one(row["en"])}
