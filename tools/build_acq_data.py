"""'얻는 법' 보충 자료 만들기 → wf_mastery_sync/data/acq_extra.json

드롭 테이블(WFCD drop-data)에 없는 것들을 게임 데이터 추출본에서 채운다.
  - 상점: 두비리 아크리티스·테신의 동굴, 나이트웨이브 크레드, 칼의 주둔지 치퍼, 홀바니아, 에르고 글래스트 …
  - 신디케이트 평판 상점 (등급·평판)
  - 퀘스트 보상
  - 공식 한국어 이름: 미션 종류·행성·노드·적·신디케이트·등급·화폐

사용법:
  python tools/build_acq_data.py <warframe-public-export-plus 폴더> <WFCD json 폴더(Primary.json …, all.slim.json)>
  (warframe-public-export-plus: npm 패키지 또는 github.com/calamity-inc/warframe-public-export-plus, MIT)
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "acq_extra.json"
FILES = ["Primary", "Secondary", "Melee", "Misc", "Warframes", "Archwing", "Arch-Gun", "Arch-Melee", "Pets", "Sentinels", "SentinelWeapons"]

FACTION_KO = {"Grineer": "그리니어", "Corpus": "코퍼스", "Infested": "인페스티드", "Corrupted": "오로킨 (타락자)",
              "Sentient": "센티언트", "Stalker": "스토커", "Narmer": "나르메르", "Murmur": "속삭임", "Scaldra": "스칼드라",
              "Techrot": "테크로트", "Tenno": "텐노", "Duviri": "두비리", "Orokin": "오로킨", "Wild": "야생 동물",
              "Anarch": "아나크", "Tau": "타우"}

# 적 경로 → 어디서 나오는지 (위에서부터 먼저 맞는 것)
ENEMY_WHERE = [
    ("/Grineer/DeathSquad/", "그리니어 암살자 · 그러스트래그 삼총사",
     "그리니어 보스를 잡아 죽음의 표식이 붙으면 그리니어 미션에 나타납니다. '그러스트래그 삼총사 비컨'으로 부를 수도 있습니다."),
    ("/Corpus/AladVPet/", "코퍼스 암살자",
     "코퍼스 보스를 잡아 죽음의 표식이 붙으면 코퍼스 미션에 나타납니다."),
    ("/Acolytes/", "어콜라이트", "이벤트 때 아무 미션에 나타납니다."),
    ("/Stalker", "스토커", "보스를 잡아 스토커의 표식이 붙으면 아무 미션에 나타납니다."),
    ("/RailJack/", "레일잭", "레일잭 미션(프록시마)의 적입니다."),
    ("/Railjack/", "레일잭", "레일잭 미션(프록시마)의 적입니다."),
    ("/Ghouls/", "그리니어 구울", "시터스 '구울 퍼지' 현상금 기간에 나옵니다."),
    ("/Disruption/", "교란 미션", "교란 미션에서 나오는 데몰리셔입니다."),
    ("/SpecialEvents/", "이벤트", "이벤트·나이트웨이브 기간에만 나옵니다."),
    ("/NokkoColony/", "포르투나 놋코", "포르투나 놋코 의뢰에서 나옵니다."),
    ("/GrineerRoyalGuard/", "쿠바 요새", "쿠바 요새·쿠바 리치 미션에서 나옵니다."),
    ("/Kuva", "쿠바", "쿠바 요새·쿠바 리치 관련 미션에서 나옵니다."),
    ("/InfestedMicroplanet/", "데이모스", "데이모스 캠비온 드리프트에서 나옵니다."),
    ("/Narmer/", "나르메르", "나르메르 현상금·미션에서 나옵니다."),
    ("/Sentients/", "센티언트", ""),
    ("/Vip/", "보스", ""),
    ("/Tau/", "타우", ""),
]

# 상점(VendorManifest) 이름. 없으면 지역 + 화폐로 보여 준다.
VENDOR_KO = {
    "Duviri/AcrithisKullervoShopManifest": "두비리 · 아크리티스 상점 (쿨레르보의 기록)",
    "Duviri/AcrithisVendorManifest": "두비리 · 아크리티스 상점 (주마다 바뀜)",
    "Duviri/DrifterWeaponsVendorManifest": "두비리 · 테신의 동굴",
    "Kahl/ChipperVendorManifest": "칼의 주둔지 · 치퍼 상점",
    "Hubs/PerrinSequenceWeaponVendorManifest": "릴레이 · 에르고 글래스트 (주마다 바뀜)",
    "Hubs/HunhowVendorManifest": "헌하우 상점",
    "Hubs/AspirantZorbaVendorManifest": "지망생 조르바 상점",
    "Hubs/TeshinHardModeVendorManifest": "테신 · 강철의 길 상점",
    "Deimos/OtakLastWishManifest": "데이모스 · 오탁 상점",
    "Ostron/FiveFatesVendorManifest": "시터스 · 코우메이 상점",
    "Solaris/NightcapVendorManifest": "포르투나 · 나이트캡 상점",
    "TheHex/HexScaldranWeaponsVendorManifest": "홀바니아 · 헥스 무기 상점",
    "TheHex/InfestedLichWeaponVendorManifest": "홀바니아 · 코다 무기 상점 (주마다 바뀜)",
    "GameModes/AscensionVendorManifest": "상승 미션 상점",
}
REGION_KO = {"Duviri": "두비리", "Deimos": "데이모스", "Ostron": "시터스", "Solaris": "포르투나", "Zariman": "자리만",
             "TheHex": "홀바니아", "Kahl": "칼의 주둔지", "EntratiLabs": "해부의 성역", "Hubs": "릴레이",
             "GameModes": "게임 모드", "Tau": "타우"}
RAILJACK_REGIONS = {"Earth Proxima", "Venus Proxima", "Saturn Proxima", "Neptune Proxima", "Pluto Proxima", "Veil Proxima"}


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> None:
    pe = Path(sys.argv[1])
    wf = Path(sys.argv[2])
    en, ko = load(pe / "dict.en.json"), load(pe / "dict.ko.json")
    tr = lambda key: ko.get(key) or en.get(key) or ""  # noqa: E731
    en2ko: dict[str, str] = {}
    for k, v in en.items():
        if k in ko and v and len(v) < 60:
            en2ko.setdefault(v.lower(), ko[k])

    # ---------------------------------------------------------------- 이름 표
    missions = {}
    for mt in load(pe / "ExportMissionTypes.json").values():  # 게임의 미션 종류 이름이 먼저
        if mt.get("name") and en.get(mt["name"]) and mt["name"] in ko:
            missions.setdefault(en[mt["name"]].lower(), ko[mt["name"]])
    for k, v in en.items():
        if k.startswith("/Lotus/Language/Missions/MissionName_") and k in ko and v:
            missions.setdefault(v.lower(), ko[k])
    regions, nodes = {}, {}
    for node in load(pe / "ExportRegions.json").values():
        if node.get("systemName"):
            regions[en.get(node["systemName"], "").lower()] = tr(node["systemName"])
        if node.get("name"):
            nodes[en.get(node["name"], "").lower()] = tr(node["name"])
    regions.pop("", None)
    nodes.pop("", None)
    for r in RAILJACK_REGIONS:
        regions.setdefault(r.lower(), en2ko.get(r.lower(), r))

    syn = load(pe / "ExportSyndicates.json")
    syndicates = {}
    for tag, s in syn.items():
        name = en.get(s.get("name", ""), "")
        if not name or name == "Nightwave":
            continue
        ranks = {en.get(t["name"], "").lower(): tr(t["name"]) for t in s.get("titles", []) if t.get("name")}
        syndicates[name.lower()] = {"ko": tr(s["name"]), "ranks": ranks}
    syndicates["entrati"]["ranks"].update({k.lower(): v for k, v in syndicates["entrati"]["ranks"].items()})
    syndicates.setdefault("necraloid", syndicates.get("necraloid", {}))

    # 적: 이름 → (한국어, 세력, 어디서)
    enemies = {}
    for path, a in load(pe / "ExportEnemies.json")["avatars"].items():
        n = en.get(a.get("name", ""), "")
        if not n or n.lower() in enemies:
            continue
        where = next(((label, note) for frag, label, note in ENEMY_WHERE if frag in path), None)
        enemies[n.lower()] = {"ko": tr(a["name"]), "faction": FACTION_KO.get(a.get("faction", ""), a.get("faction", "")),
                              **({"tag": where[0], "note": where[1]} if where else {})}

    # ---------------------------------------------------------------- 아이템 ↔ 설계도·부품
    sys.path.insert(0, str(ROOT))
    from wf_mastery_sync.catalog_update import MISC_KEEP  # 카탈로그와 같은 범위 (자원·장식 등은 빼고)
    items = []
    for f in FILES:
        for it in load(wf / f"{f}.json"):
            if not (it.get("uniqueName") and it.get("name")):
                continue
            if f == "Misc" and it["uniqueName"] not in MISC_KEEP:
                continue
            if f == "Warframes" and "/Powersuits/" not in it["uniqueName"]:
                continue
            if f in ("Pets", "Sentinels", "SentinelWeapons", "Archwing", "Arch-Gun", "Arch-Melee") and not it.get("masterable"):
                continue
            items.append(it)
    # 아이템 한국어 이름 (부품 이름이 그 아이템 것인지 볼 때)
    item_ko = {}
    for f in ("ExportWeapons.json", "ExportWarframes.json", "ExportSentinels.json"):
        for u, w in load(pe / f).items():
            if w.get("name"):
                item_ko[u] = tr(w["name"])
    rec = load(pe / "ExportRecipes.json")
    by_result = defaultdict(list)
    for bp, r in rec.items():
        by_result[r["resultType"]].append(bp)
    resources = load(pe / "ExportResources.json")

    def part_name(path: str) -> str:
        r = resources.get(path) or {}
        return tr(r.get("name", "")) if r.get("name") else ""

    target: dict[str, tuple[str, str, str]] = {}  # 경로 → (아이템 이름 소문자, 역할, 부품 이름)
    item_paths = {it["uniqueName"] for it in items}
    for it in items:  # 1) 아이템 자신과 설계도 먼저 (다른 무기의 재료로 들어가는 무기가 그 무기 것으로 잡히지 않게)
        u, key = it["uniqueName"], it["name"].lower()
        target[u] = (key, "완제품", "")
        for bp in by_result.get(u, []):
            target.setdefault(bp, (key, "설계도", ""))
    for it in items:  # 2) 부품 (무기 통째는 부품이 아님)
        u, key = it["uniqueName"], it["name"].lower()
        words = [w for w in re.split(r"[\s&]+", item_ko.get(u, "")) if len(w) >= 2]
        for bp in by_result.get(u, []):
            for ing in rec[bp].get("ingredients", []):
                t = ing["ItemType"]
                if t in item_paths:
                    continue
                pn = part_name(t)
                if pn and words and not any(w in pn for w in words):  # 예: 크로마 설계도에 든 '볼트 뉴로옵틱스'는 크로마 부품이 아님
                    continue
                if "/MiscItems/" in t or "/Gameplay/" in t:  # 자원(컨트롤 모듈 등)은 부품이 아님
                    continue
                if t in by_result or "/WeaponParts/" in t or "/WarframeRecipes/" in t or "Component" in t:
                    target.setdefault(t, (key, "부품", part_name(t)))
                    for pbp in by_result.get(t, []):
                        target.setdefault(pbp, (key, "부품 설계도", part_name(t)))

    # 다른 무기를 재료로 쓰는 무기 (예: 아크브롱코 ← 브롱코). 재료 무기를 팔면 안 된다고 알려 줄 때 쓴다.
    needs: dict[str, list[dict]] = defaultdict(list)
    names = {it["uniqueName"]: it["name"] for it in items}

    def main_recipe(path: str):
        """아이템을 만드는 설계도 (퀘스트·강화판 설계도보다 보통 설계도 먼저)"""
        bps = sorted(by_result.get(path, []), key=lambda b: ("Upgraded" in b or "Quest" in b, b))
        return rec[bps[0]] if bps else None

    def counted(r) -> list[tuple[str, int]]:
        """재료 목록 (같은 재료가 두 줄로 들어 있으면 합친다: 아크브롱코 = 브롱코 ×2)"""
        tot: dict[str, int] = {}
        for ing in r.get("ingredients", []):
            tot[ing["ItemType"]] = tot.get(ing["ItemType"], 0) + int(ing.get("ItemCount", 1))
        return list(tot.items())

    for it in items:
        r = main_recipe(it["uniqueName"])
        for t, n in counted(r) if r else []:
            if t in names and t != it["uniqueName"]:
                needs[it["name"]].append({"name": names[t], "count": n})

    # 제작 재료: 설계도 크레딧·시간 + 부품(개수, 부품을 만드는 재료) + 자원
    all_names: dict[str, str] = {}
    for f in ("ExportResources.json", "ExportWeapons.json", "ExportWarframes.json", "ExportSentinels.json", "ExportGear.json"):
        for u, v in load(pe / f).items():
            if isinstance(v, dict) and v.get("name"):
                all_names[u] = tr(v["name"])
    recipes = {}
    for it in items:
        u = it["uniqueName"]
        if "/KubrowPet/" in u or "/CatbrowPet/" in u:  # 알·유전자 코드로 부화 (품종은 무작위)
            continue
        r = main_recipe(u)
        if not r or not r.get("ingredients"):
            continue
        me = re.sub(r"^<[^>]+>\s*", "", item_ko.get(u, "") or "")
        parts = []
        for t, n in counted(r):
            ko_name = re.sub(r"^<[^>]+>\s*", "", all_names.get(t, "")) or en.get(t, "") or t.rsplit("/", 1)[-1]
            short = ko_name[len(me):].strip() if me and ko_name.startswith(me + " ") else ko_name
            x = {"ko": short, "n": n}
            if t in names:  # 다른 무기·워프레임이 재료
                x["item"] = names[t].lower()
            else:
                en_name = en.get((resources.get(t) or {}).get("name", ""), "")
                if en_name:
                    x["en"] = en_name
                sub = main_recipe(t) if "/Recipes/" in t else None  # 부품만 (필드론 같은 자원 제작법은 빼기)
                if sub and sub.get("ingredients"):  # 부품을 만드는 재료 (프라임 부품은 완성품으로 나와서 없음)
                    x["sub"] = [[re.sub(r"^<[^>]+>\s*", "", all_names.get(t2, "")) or t2.rsplit("/", 1)[-1], n2]
                                for t2, n2 in counted(sub)]
                    if sub.get("buildPrice"):
                        x["subCredits"] = sub["buildPrice"]
            parts.append(x)
        recipes[it["name"].lower()] = {"credits": r.get("buildPrice") or 0, "time": r.get("buildTime") or 0, "parts": parts}

    def norm(store: str) -> str:
        return store.replace("/Lotus/StoreItems/", "/Lotus/")

    bundles = load(pe / "ExportBundles.json")

    def resolve(store: str):
        p = norm(store)
        if p in target:
            return [target[p]]
        b = bundles.get(store) or bundles.get(p) or {}
        return [target[norm(c["typeName"])] for c in b.get("components", []) if norm(c["typeName"]) in target]

    def money(it: dict) -> str:
        parts = []
        for pr in it.get("itemPrices") or []:
            parts.append(f"{tr((resources.get(pr['ItemType']) or {}).get('name', '')) or pr['ItemType'].rsplit('/', 1)[-1]} {pr['ItemCount']:,}개")
        for key, label in (("credits", "크레딧"), ("platinum", "플래티넘")):
            val = it.get(key)
            if isinstance(val, dict):  # {minValue, maxValue}
                lo, hi = val.get("minValue", 0), val.get("maxValue", 0)
                parts.append(f"{label} {lo:,}" + (f"~{hi:,}" if hi != lo else ""))
            elif val:
                parts.append(f"{label} {val:,}")
        s = it.get("syndicate")
        if s:
            sy = syn.get(s.get("tag"), {})
            title = next((t for t in sy.get("titles", []) if t.get("level") == s.get("minRank")), None)
            need = f"{tr(sy.get('name', ''))} {tr(title['name']) if title else s.get('minRank')} 등급 이상"
            parts.append(need + (f" · 평판 {s['standingCost']:,}" if s.get("standingCost") else ""))
        return ", ".join(parts)

    offers: dict[str, list[dict]] = defaultdict(list)

    def add(key: str, entry: dict) -> None:
        if not any(e["where"] == entry["where"] and e["what"] == entry["what"] for e in offers[key]):
            offers[key].append(entry)

    for vk, v in load(pe / "ExportVendors.json").items():
        short = vk.split("/VendorManifests/", 1)[-1]
        if short.startswith("Events/RadioLegion"):
            where = "나이트웨이브 크레드 상점 (노라 나이트)"
        elif short in VENDOR_KO:
            where = VENDOR_KO[short]
        elif short.startswith("Events/"):
            where = "이벤트 상점 (이벤트 기간에만)"
        else:
            where = f"{REGION_KO.get(short.split('/')[0], short.split('/')[0])} 상점"
        for it in v["items"]:
            for key, role, pname in resolve(it["storeItem"]):
                add(key, {"where": where, "what": pname or role, "price": money(it), "kind": "shop",
                          "rotating": bool(v.get("isDynamic")) or not it.get("alwaysOffered", True)})

    for tag, s in syn.items():
        if tag.startswith("RadioLegion"):
            continue
        for f in s.get("favours", []):
            for key, role, pname in resolve(f["storeItem"]):
                title = next((t for t in s.get("titles", []) if t.get("level") == f.get("requiredLevel")), None)
                if tag == "LibrarySyndicate":
                    where, price = "세팔론 시마리스 (처음 얻은 뒤 다시 살 때)", f"평판 {f.get('standingCost', 0):,}"
                else:
                    where = f"{tr(s['name'])} 평판 상점"
                    price = (f"{tr(title['name'])} 등급 이상 · " if title else "") + f"평판 {f.get('standingCost', 0):,}"
                add(key, {"where": where, "what": pname or role, "price": price, "kind": "syndicate"})

    # 클랜 도장 연구 (연구가 끝난 클랜에서 크레딧으로 설계도 복제)
    for path, r in load(pe / "ExportDojoRecipes.json")["research"].items():
        for key, role, pname in resolve(path):
            if role in ("설계도", "부품 설계도"):
                add(key, {"where": "클랜 도장 연구", "what": pname or role,
                          "price": f"복제 크레딧 {r['replicatePrice']:,}" if r.get("replicatePrice") else "", "kind": "dojo"})

    # 퀘스트 보상 (퀘스트 진행 중 받는 아이템·메일 첨부)
    for qk, q in load(pe / "ExportKeys.json").items():
        if not q.get("chainStages") or not q.get("name"):
            continue
        text = json.dumps(q["chainStages"])
        for path in set(re.findall(r'"(/Lotus/[^"]+)"', text)):
            for key, role, pname in resolve(path):
                add(key, {"where": f"퀘스트 '{tr(q['name'])}' 보상", "what": pname or role, "price": "", "kind": "quest"})

    quests = {en.get(q["name"], "").lower(): tr(q["name"]) for q in load(pe / "ExportKeys.json").values()
              if q.get("chainStages") and q.get("name")}
    quests.pop("", None)
    keep = {it["name"].lower() for it in items}
    # 마켓 설계도 가격 (게임 데이터: creditsCost, 마켓에 없으면 excludeFromMarket). 0 = 마켓에서 안 팜
    market = {}
    for it in items:
        bps = by_result.get(it["uniqueName"], [])
        for bp in bps:
            r = rec[bp]
            if r.get("creditsCost") and not r.get("excludeFromMarket"):
                market[it["name"].lower()] = r["creditsCost"]
                break
        else:
            if bps:
                market[it["name"].lower()] = 0
    # 동반자 기본 무기: 무기 경로 → 그 무기를 주는 동반자 이름 (센티널·옥실러스·하운드)
    weapons = load(pe / "ExportWeapons.json")
    default_weapon = {}
    for u, sv in load(pe / "ExportSentinels.json").items():
        w = sv.get("defaultWeapon")
        if not w or not sv.get("name") or w not in item_paths:
            continue
        m = re.search(r"ZanukaPet([A-Z])PowerSuit$", u)
        if m:  # 하운드는 모델(머리)마다 무기가 정해져 있다
            head = weapons.get(f"/Lotus/Types/Friendly/Pets/ZanukaPets/ZanukaPetParts/ZanukaPetPartHead{m.group(1)}") or {}
            default_weapon[w] = {"owner": tr(head.get("name", "")), "kind": "hound"}
        else:
            default_weapon[w] = {"owner": tr(sv["name"]), "kind": "prime" if "Prime" in u else "sentinel"}
    out = {
        "source": f"warframe-public-export-plus (MIT, Calamity Inc.) · {pe.name}",
        "missions": missions, "regions": regions, "nodes": nodes, "syndicates": syndicates, "quests": quests,
        "enemies": {k: v for k, v in enemies.items() if v["ko"]},
        "phrases": {k: v for k, v in en2ko.items() if k in PHRASES},
        "offers": {k: v for k, v in sorted(offers.items()) if k in keep},
        "ingredients": dict(sorted(needs.items())),
        "market": market,
        "defaultWeapon": default_weapon,
        "recipes": recipes,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"상점·퀘스트 정보가 있는 아이템 {len(out['offers'])}개, 미션 {len(missions)}, 노드 {len(nodes)}, 적 {len(out['enemies'])}"
          f" → {OUT} ({OUT.stat().st_size // 1024}KB)")


# 드롭 장소 이름 중 공식 한국어로 바꿀 것 (영문 그대로 → 한국어)
PHRASES = {
    "granum void", "jordas golem", "mutalist alad v", "lephantis", "councilor vay hek", "galleon of ghouls", "kuva fortress",
    "plague star", "railjack", "the descendia", "the perita rebellion", "follie's hunt", "the circuit", "conclave",
}

if __name__ == "__main__":
    main()
