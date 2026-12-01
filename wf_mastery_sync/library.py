"""화면에 보여 줄 목록 만들기: 내장 목록(한글명·분류·등급) + 카탈로그 + 프로필 경험치 + 내 체크 기록."""
from __future__ import annotations

import json

from . import mastery, paths
from .catalog import Catalog
from .profile import Profile

SLOTS = ("warframe", "primary", "secondary", "melee", "companion", "companion_weapon", "archwing", "archweapon")
WFCD_SLOT = {"Primary": "primary", "Secondary": "secondary", "Melee": "melee", "Warframes": "warframe",
             "Pets": "companion", "Sentinels": "companion", "SentinelWeapons": "companion_weapon",
             "Archwing": "archwing", "Arch-Gun": "archweapon", "Arch-Melee": "archweapon"}
IMAGE_URL = "https://cdn.warframestat.us/img/{}"


_curated: dict | None = None


def load_curated() -> dict:
    """워프레임·무기 (items.json) + 동반자·동반자 무기·아크윙·아크윙 무기 (items_extra.json, 공식 한국어 이름)"""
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
    link_ingredients(out)
    return out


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


def summary(rows: list[dict]) -> dict:
    out = {s: {"total": 0, "mastered": 0, "owned": 0} for s in SLOTS}
    for r in rows:
        s = out.setdefault(r["slot"], {"total": 0, "mastered": 0, "owned": 0})
        if r["slot"] == "warframe":
            for part in (r["base"], r.get("prime")):
                if part and part["exists"]:
                    s["total"] += 1
                    s["mastered"] += part["status"] == "mastered"
        elif r.get("status") not in ("excluded",):
            s["total"] += 1
            s["mastered"] += r.get("status") == "mastered"
        s["owned"] += bool(r.get("owned"))
    return out


def detail(catalog: Catalog, row: dict) -> dict:
    """항목 하나의 얻는 법. 워프레임은 기본·프라임 둘 다."""
    def one(en: str) -> dict:
        acq = catalog.how_to_get(en) or {"how": ["정보가 없어요. 위키를 확인하세요."], "parts": [], "direct": []}
        entry = catalog.find(en)
        from . import acquisition
        recipe = acquisition.extra().get("recipes", {}).get(en.strip().lower())
        return {"en": en, "wiki": (entry.info or {}).get("wiki") if entry else None, **acq, "recipe": recipe}

    if row["slot"] == "warframe":
        res = {"base": one(row["en"])}
        if row.get("prime"):
            res["prime"] = one(f"{row['en']} Prime")
        return res
    return {"base": one(row["en"])}
