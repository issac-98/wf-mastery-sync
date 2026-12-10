"""모드·아케인 도감 자료 → wf_mastery_sync/data/codex.json (목록 + 얻는 곳 상위 5곳) · codex_src.json (전체 얻는 곳)

사용법: python tools/build_codex.py <WFCD 폴더> <export-plus 폴더> [market items.json]
  WFCD 폴더: @wfcd/items 패키지의 data/json (Mods.json, Arcanes.json, i18n/ko.json) + 같은 폴더에 all.slim.json
             (https://raw.githubusercontent.com/WFCD/warframe-drop-data/gh-pages/data/all.slim.json)
  export-plus 폴더: ExportVendors.json, ExportSyndicates.json, ExportResources.json, dict.ko.json
  market items.json: https://api.warframe.market/v2/items 를 받아 둔 것 (없으면 인터넷에서 한 번 받음)
새 모드·아케인이 나오면 다시 실행하고 그다음 build_mobile.py.
규칙은 wf_mastery_sync/codex.py (설계 design/2026-12-10-mod-arcane-codex.md).
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from wf_mastery_sync import codex, paths  # noqa: E402
from build_market import load_items  # noqa: E402

OUT, OUT_SRC = paths.DATA_DIR / "codex.json", paths.DATA_DIR / "codex_src.json"

# 상점 이름 (매니페스트 경로 끝 두 칸 또는 끝 한 칸). 게임 공식 이름을 다 찾지 못한 것은 뜻으로 옮김
VENDORS = {
    "IronwakeFlawedModVendorManifest": "아이언 웨이크 팔라디노 상점",
    "EliteAlertVendorManifest": "중재 명예 상점",
    "Deimos/ConservationRewardsManifest": "데이모스 손 상점 (동물 보호)",
    "Solaris/ConservationRewardsManifest": "포르투나 동물 보호 상점",
    "Ostron/ConservationRewardsManifest": "시터스 동물 보호 상점",
    "OtakLastWishManifest": "오탁 상점",
    "AscensionVendorManifest": "어센션 상점",
    "ChipperVendorManifest": "치퍼 상점",
    "NightcapVendorManifest": "나이트캡 상점",
    "HunhowVendorManifest": "헌하우 상점",
    "ArchimedeanVoidEclipseManifest": "자리만 이클립스 상점",
    "Nova1999ConquestShopManifest": "1999 심층 아르키메디아 상점",
    "TriadPityVendorManifest": "타우 상점",
    "TriadExchangeVendorManifest": "타우 교환 상점",
    "FiveFatesVendorManifest": "다섯 운명 상점",
    "AspirantZorbaVendorManifest": "지망생 조르바",
    "TeshinHardModeVendorManifest": "테신 강철의 길 명예 상점",
    "AcrithisVendorManifest": "아크리시스 상점",
}
EVENT_VENDORS = {"AmbulasEventVendorManifest", "DeimosHalloweenVendorManifest", "DuviriMurmurInvasionVendorManifest",
                 "DuviriMurmurPostEventVendorManifest", "EntratiEventVendorManifest", "FortunaValentinesVendorManifest",
                 "JadeShadowsEventVendorManifest", "JadeShadowsEventClanManifest", "MechSurvivalVendorManifest",
                 "RoadToTauEventVendorManifest", "ScarletSpearManifest", "ShadowgrapherEventVendorManifest",
                 "WaterFightVendorManifest", "TriadEventVendorManifest"}
EVENT_SYNDICATES = {"EventSyndicate"}


def load(folder: Path, name: str):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def shops(ve: dict, sy: dict, res: dict, ko: dict, wanted: set[str]) -> tuple[dict[str, list[dict]], Counter]:
    """uniqueName → [{w, x[, e]}]. 이름을 모르는 상점은 세어서 돌려줌"""
    out: dict[str, list[dict]] = defaultdict(list)
    unknown: Counter = Counter()

    def res_name(t: str) -> str:
        r = res.get(t) or {}
        return ko.get(r.get("name", ""), "") or t.rsplit("/", 1)[-1]

    def price(it: dict) -> str:
        parts = [f"{res_name(p['ItemType'])} {p['ItemCount']:,}" for p in it.get("itemPrices") or []]
        if it.get("credits"):
            parts.append(f"크레딧 {it['credits']:,}")
        return " + ".join(parts)

    nw = [k for k in ve if re.search(r"RadioLegionIntermission(\d+)VendorManifest$", k)]
    nw_now = max(nw, key=lambda k: int(re.search(r"(\d+)VendorManifest$", k).group(1))) if nw else ""
    for vk, v in ve.items():
        leaf, two = vk.rsplit("/", 1)[-1], "/".join(vk.rsplit("/", 2)[-2:])
        if "RadioLegion" in leaf:
            if vk != nw_now:
                continue  # 지난 나이트웨이브 시즌
            name, ev = "나이트웨이브 크레딧 상점", False
        elif leaf in EVENT_VENDORS:
            name, ev = "기간 한정 이벤트 상점", True
        else:
            name, ev = VENDORS.get(two) or VENDORS.get(leaf), False
        for it in v.get("items", []):
            t = it.get("storeItem", "").replace("/StoreItems", "")
            if t not in wanted:
                continue
            if not name:
                unknown[two] += 1
                continue
            s = {"w": name, "x": price(it)}
            if ev:
                s["e"] = 1
            if s not in out[t]:
                out[t].append(s)
    for sk, v in sy.items():
        sname = ko.get(v.get("name", ""), "") or sk
        for f in v.get("favours", []):
            t = f.get("storeItem", "").replace("/StoreItems", "")
            if t not in wanted:
                continue
            lvl = f.get("requiredLevel")
            s = {"w": f"{sname} 상점" + (f" (랭크 {lvl})" if lvl else ""),
                 "x": " + ".join(([f"평판 {f['standingCost']:,}"] if f.get("standingCost") else [])
                                 + ([f"크레딧 {f['creditsCost']:,}"] if f.get("creditsCost") else []))}
            if sk in EVENT_SYNDICATES:
                s["e"] = 1
            if s not in out[t]:
                out[t].append(s)
    return out, unknown


def main(wfcd: Path, export: Path, market_file: str | None) -> None:
    items = [m for m in load(wfcd, "Mods.json") + load(wfcd, "Arcanes.json") if codex.include(m)]
    ko = load(wfcd / "i18n", "ko.json")
    drops = load(wfcd, "all.slim.json")
    ve, sy = load(export, "ExportVendors.json"), load(export, "ExportSyndicates.json")
    res, dko = load(export, "ExportResources.json"), load(export, "dict.ko.json")

    # 같은 이름은 최대 랭크가 큰 것 하나
    best: dict[str, dict] = {}
    for m in items:
        old = best.get(m["name"])
        if old is None or int(m.get("fusionLimit") or 0) > int(old.get("fusionLimit") or 0):
            best[m["name"]] = m
    by_item: dict[str, list[dict]] = defaultdict(list)
    for d in drops:
        by_item[d["item"].lower()].append(d)
    shop, unknown = shops(ve, sy, res, dko, {m["uniqueName"] for m in best.values()})
    slugs = {x.get("i18n", {}).get("en", {}).get("name", "").lower(): x["slug"] for x in load_items(market_file)}

    rows = {"mods": [], "arcanes": []}
    full: dict[str, list[dict]] = {}
    english_left: Counter = Counter()
    for m in best.values():
        lines = codex.summarize(by_item.get(m["name"].lower(), []), shop.get(m["uniqueName"], []))
        for x in lines:
            if re.search(r"[A-Za-z]{4,}", re.sub(r"\([^)]*\)", "", x["w"])) and x["k"] != "relic":
                english_left[x["w"]] += 1
        slug = slugs.get(m["name"].lower(), "") if m.get("tradable") else ""
        r = codex.row(m, ko, lines, slug)
        rows["mods" if not codex.is_arcane(m) else "arcanes"].append(r)
        if len(lines) > 5:
            full[m["name"].lower()] = lines
    order = {g: i for kind in codex.GROUPS.values() for i, (g, _) in enumerate(kind)}
    for kind in rows:
        rows[kind].sort(key=lambda r: (order.get(r["g"], 99), r["k"]))
    out = {"_": "tools/build_codex.py 가 만듦 (WFCD 목록·공식 드롭표·export-plus 상점). 규칙 wf_mastery_sync/codex.py",
           "groups": codex.GROUPS, **rows}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    OUT_SRC.write_text(json.dumps(full, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    hs = Counter(r["h"] for k in rows for r in rows[k])
    print(f"모드 {len(rows['mods'])}개, 아케인 {len(rows['arcanes'])}개, 얻는 곳 없음·바로·이벤트 {dict(hs)}")
    print(f"codex.json {OUT.stat().st_size // 1024}KB, codex_src.json {OUT_SRC.stat().st_size // 1024}KB")
    if unknown:
        print("이름을 모르는 상점 (VENDORS 에 넣기):", dict(unknown))
    print(f"영어로 남은 장소 {len(english_left)}곳, 많은 순:", [w for w, _ in english_left.most_common(20)])


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else None)
