"""(개발용) 월드 탭과 리벤 계산에 쓰는 내장 데이터를 만든다.

- data/world.json : 노드·미션·세력·균열 티어·소티 변형·보스·아이템 이름 (한국어 우선, 없으면 영어)
                    출처: WFCD/warframe-worldstate-data
- data/riven.json : 무기 종류별 리벤 옵션 기본값과 무기별 스탯 (추천용)
                    출처: WFCD/warframe-items (Mods.json, Primary/Secondary/Melee.json)

사용법: python tools/build_world_data.py [미리 받아 둔 폴더]
  폴더 구조: <폴더>/wsd/{,ko/}{solNodes,missionTypes,factionsData,fissureModifiers,sortieData,languages}.json
             <폴더>/{Mods,Primary,Secondary,Melee}.json
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "wf_mastery_sync" / "data"
WSD = "https://raw.githubusercontent.com/WFCD/warframe-worldstate-data/master/data/{}"
ITEMS = "https://raw.githubusercontent.com/WFCD/warframe-items/master/data/json/{}.json"
HANGUL = lambda s: any("가" <= ch <= "힣" for ch in str(s))  # noqa: E731

# 번역이 영어로 남아 있는 것 보충
MISSION_KO = {"Disruption": "교란", "Void Flood": "보이드 범람", "Void Cascade": "보이드 캐스케이드",
              "Infested Salvage": "감염체 인양", "Ascension": "승천", "Alchemy": "연금술",
              "Legacyte Harvest": "레거사이트 수확", "Skirmish": "교전", "Volatile": "휘발성",
              "Orphix": "오르픽스", "Mirror Defense": "미러 방어", "Conjunction Survival": "합동 생존",
              "Unknown": "알 수 없음", "Extermination (Archwing)": "섬멸 (아크윙)", "Dark Sector Disruption": "다크 섹터 교란"}
TIER_KO = {"VoidT1": "리스", "VoidT2": "메소", "VoidT3": "네오", "VoidT4": "액시", "VoidT5": "레퀴엠", "VoidT6": "옴니아"}
LANG_PREFIXES = ("/lotus/storeitems/", "/lotus/types/", "/lotus/upgrades/", "/lotus/weapons/", "/lotus/powersuits/")


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "wf-mastery-sync-build"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read().decode("utf-8"))


def _wsd(src: Path | None, name: str, ko: bool):
    rel = f"ko/{name}.json" if ko else f"{name}.json"
    if src:
        return json.loads((src / "wsd" / rel).read_text(encoding="utf-8"))
    return _get(WSD.format(rel))


def _items(src: Path | None, name: str):
    if src:
        return json.loads((src / f"{name}.json").read_text(encoding="utf-8"))
    return _get(ITEMS.format(name))


def pick(ko_val, en_val):
    return ko_val if ko_val and HANGUL(ko_val) else (en_val or ko_val)


def _official_missions() -> dict:
    """게임의 공식 한국어 미션 이름 (영문 소문자 → 한국어). data/acq_extra.json (tools/build_acq_data.py) 기준"""
    try:
        m = json.loads((OUT_DIR / "acq_extra.json").read_text(encoding="utf-8")).get("missions", {})
    except (OSError, ValueError):
        m = {}
    sys.path.insert(0, str(OUT_DIR.parent.parent))
    from wf_mastery_sync.acquisition import MISSIONS  # 게임 데이터 표기와 다른 것 보충
    return {**m, **{k.lower(): v for k, v in MISSIONS.items()}}


def build_world(src: Path | None) -> dict:
    official = _official_missions()

    def mission_ko(en_type: str, fallback: str) -> str:
        return official.get(str(en_type or "").lower()) or MISSION_KO.get(fallback, fallback)

    nodes_ko, nodes_en = _wsd(src, "solNodes", True), _wsd(src, "solNodes", False)
    nodes = {}
    for k in set(nodes_en) | set(nodes_ko):
        ko, en = nodes_ko.get(k, {}), nodes_en.get(k, {})
        mtype = pick(ko.get("type"), en.get("type"))
        nodes[k] = {"name": pick(ko.get("value"), en.get("value")) or k,
                    "enemy": pick(ko.get("enemy"), en.get("enemy")) or "",
                    "type": mission_ko(en.get("type"), mtype) or ""}
    mt_ko, mt_en = _wsd(src, "missionTypes", True), _wsd(src, "missionTypes", False)
    missions = {}
    for k in set(mt_en) | set(mt_ko):
        v = pick(mt_ko.get(k, {}).get("value"), mt_en.get(k, {}).get("value"))
        missions[k] = mission_ko(mt_en.get(k, {}).get("value"), v)
    fa_ko, fa_en = _wsd(src, "factionsData", True), _wsd(src, "factionsData", False)
    factions = {k: pick(fa_ko.get(k, {}).get("value"), fa_en.get(k, {}).get("value")) for k in set(fa_en) | set(fa_ko)}
    so_ko, so_en = _wsd(src, "sortieData", True), _wsd(src, "sortieData", False)
    modifiers = {k: pick(so_ko["modifierTypes"].get(k), v) for k, v in so_en["modifierTypes"].items()}
    mod_desc = {k: pick(so_ko.get("modifierDescriptions", {}).get(k), v) for k, v in so_en.get("modifierDescriptions", {}).items()}
    bosses = {}
    for k, v in so_en["bosses"].items():
        kv = so_ko["bosses"].get(k, {})
        bosses[k] = {"name": pick(kv.get("name"), v.get("name")), "faction": pick(kv.get("faction"), v.get("faction"))}
    la_ko, la_en = _wsd(src, "languages", True), _wsd(src, "languages", False)
    lang = {}
    for k in set(la_en) | set(la_ko):
        kl = k.lower()
        if not kl.startswith(LANG_PREFIXES):
            continue
        v = pick(la_ko.get(k, {}).get("value"), la_en.get(k, {}).get("value"))
        if v:
            lang[kl] = v
    return {"nodes": nodes, "missions": missions, "factions": factions, "tiers": TIER_KO,
            "modifiers": modifiers, "modifierDesc": mod_desc, "bosses": bosses, "lang": lang}


RIVEN_TYPES = {
    "/Lotus/Upgrades/Mods/Randomized/LotusRifleRandomModRare": "rifle",
    "/Lotus/Upgrades/Mods/Randomized/LotusShotgunRandomModRare": "shotgun",
    "/Lotus/Upgrades/Mods/Randomized/LotusPistolRandomModRare": "pistol",
    "/Lotus/Upgrades/Mods/Randomized/PlayerMeleeWeaponRandomModRare": "melee",
}
WEAPON_TYPE_TO_RIVEN = {"Rifle": "rifle", "Bow": "rifle", "Sniper": "rifle", "Launcher": "rifle", "Shotgun": "shotgun",
                        "Pistol": "pistol", "Dual Pistols": "pistol", "Throwing": "pistol", "Melee": "melee"}


def build_riven(src: Path | None) -> dict:
    stats: dict[str, dict] = {}
    for m in _items(src, "Mods"):
        rtype = RIVEN_TYPES.get(m.get("uniqueName", ""))
        if not rtype or not m.get("upgradeEntries"):
            continue
        table = {}
        for e in m["upgradeEntries"]:
            uv = e["upgradeValues"][0]
            loc = uv["locTag"]
            pct = "%" in loc.replace("|val|", "").split()[0] if loc.startswith("|") else "%" in loc
            label = loc.split(" ", 1)[1] if " " in loc else loc
            label = label.replace("<DT_", "").split(">")[-1]
            table[e["tag"]] = {"value": uv["value"], "pct": bool(pct), "en": label.strip(),
                               "reverse": bool(uv.get("reverseValueSymbol")) or e["tag"] == "WeaponAmmoEfficiency"}  # 자료는 음수, 화면은 +
        stats[rtype] = table
    weapons = []
    for f in ("Primary", "Secondary", "Melee"):
        for it in _items(src, f):
            rtype = WEAPON_TYPE_TO_RIVEN.get(it.get("type", ""))
            if not rtype or not it.get("masterable"):
                continue
            dmg = {k: round(v, 2) for k, v in (it.get("damage") or {}).items() if v and k != "total"}
            attack = (it.get("attacks") or [{}])[0]
            weapons.append({
                "name": it["name"], "wtype": it.get("type"), "riven": rtype,
                "cc": it.get("criticalChance"), "cd": it.get("criticalMultiplier"), "sc": it.get("procChance"),
                "fr": it.get("fireRate"), "mag": it.get("magazineSize"), "reload": it.get("reloadTime"),
                "trigger": it.get("trigger"), "shot": attack.get("shot_type"), "multishot": it.get("multishot"),
                "dispo": it.get("omegaAttenuation"), "dmg": dmg, "tags": it.get("tags") or [],
            })
    return {"stats": stats, "weapons": weapons}


def official_names(pe: Path) -> int:
    """world.json 아이템 이름 중 영어로 남은 것을 게임 공식 한국어로 (warframe-public-export-plus 의 dict.ko.json).
    사용법: python tools/build_world_data.py --official <export-plus 폴더>"""
    load = lambda n: json.loads((pe / n).read_text(encoding="utf-8"))  # noqa: E731
    ko = load("dict.ko.json")
    names = {}
    for f in ("ExportResources.json", "ExportWeapons.json", "ExportWarframes.json", "ExportUpgrades.json", "ExportRecipes.json",
              "ExportCustoms.json", "ExportGear.json", "ExportSentinels.json", "ExportFlavour.json", "ExportKeys.json"):
        try:
            data = load(f)
        except OSError:
            continue
        for u, v in data.items():
            if isinstance(v, dict) and v.get("name") in ko:
                names[u.lower()] = ko[v["name"]]
    recipes = load("ExportRecipes.json")
    p = OUT_DIR / "world.json"
    world = json.loads(p.read_text(encoding="utf-8"))
    n = 0
    for k, v in world["lang"].items():
        if not v.isascii():
            continue  # 이미 한국어
        path = k.replace("/storeitems/", "/")
        ko_name = names.get(path)
        if not ko_name and path.endswith("blueprint"):  # 설계도 → 만들어지는 아이템 이름 + 설계도
            r = next((r for u, r in recipes.items() if u.lower() == path), None)
            if r and names.get(r["resultType"].lower()):
                ko_name = names[r["resultType"].lower()] + " 설계도"
        if ko_name:
            world["lang"][k] = ko_name
            n += 1
    p.write_text(json.dumps(world, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return n


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--official":
        print("공식 한국어로 바꾼 이름:", official_names(Path(sys.argv[2])))
        return
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    world = build_world(src)
    (OUT_DIR / "world.json").write_text(json.dumps(world, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    riven = build_riven(src)
    (OUT_DIR / "riven.json").write_text(json.dumps(riven, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("world:", {k: len(v) for k, v in world.items()})
    print("riven:", {k: len(v) for k, v in riven["stats"].items()}, "weapons", len(riven["weapons"]))


if __name__ == "__main__":
    main()
