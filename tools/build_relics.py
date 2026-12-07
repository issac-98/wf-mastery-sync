"""성유물 보상 화면 읽기용 자료 data/relics.json 을 만든다 (새 프라임이 나오면 다시).

  python tools/build_relics.py <WFCD 'all' json 폴더(Relics.json·Components.json·Warframes.json …, i18n/ko.json)> <warframe-public-export-plus 폴더>

- 성유물에서 나오는 것 = WFCD Relics.json 의 rewards (영문 이름·warframe.market slug)
- 두캇 = WFCD Components.json 의 ducats (없으면 export-plus primeSellingPrice)
- 한국어 이름 = 게임 공식 표기 (export-plus dict.en.json ↔ dict.ko.json, 설계도는 '|ITEM| 설계도')
  예: Ash Prime Chassis Blueprint → 애쉬 프라임 섀시 설계도, Boar Prime Stock → 보어 프라임 스톡
- 부모 = 컬렉션 열쇠 (워프레임 프라임은 기본 워프레임 열쇠 + 프라임 표시) → '마스터 안 함' 표시용
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "wf_mastery_sync" / "data" / "relics.json"


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def main(wfcd: Path, ep: Path) -> None:
    relics = load(wfcd / "Relics.json")
    comps = {c["uniqueName"]: c for c in load(wfcd / "Components.json")}
    names: dict[str, str] = {}
    for f in ("Warframes", "Primary", "Secondary", "Melee", "Archwing", "Arch-Gun", "Arch-Melee", "Sentinels",
              "SentinelWeapons", "Pets", "Misc"):
        p = wfcd / f"{f}.json"
        if p.is_file():
            for it in load(p):
                if it.get("uniqueName") and it.get("name"):
                    names[it["uniqueName"]] = it["name"]
    res = load(ep / "ExportResources.json")
    en_d, ko_d = load(ep / "dict.en.json"), load(ep / "dict.ko.json")
    rev: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for k, v in en_d.items():
        if k in ko_d and isinstance(v, str) and len(v) < 60:
            rev[v.strip().lower()][ko_d[k].strip()] += 3 if ("CraftingComponent" in k or "/Items/" in k) else 1
    bp_fmt = ko_d.get("/Lotus/Language/Items/BlueprintAndItem", "|ITEM| 설계도")

    def ko_of(en: str) -> str | None:
        c = rev.get(en.strip().lower())
        return c.most_common(1)[0][0] if c else None

    items = {it["en"].strip().lower(): it for f in ("items.json", "items_extra.json")
             for it in load(ROOT / "wf_mastery_sync" / "data" / f)["items"]}

    def item_ko(pen: str) -> str | None:
        """부모 이름: 게임 사전 → 컬렉션 이름 (워프레임 프라임은 '<이름> 프라임')"""
        ko = ko_of(pen)
        if ko:
            return ko
        low = pen.lower()
        if low in items and items[low].get("ko"):
            return items[low]["ko"]
        if low.endswith(" prime") and items.get(low[:-6], {}).get("ko"):
            return items[low[:-6]]["ko"] + " 프라임"
        return None

    def parent(u: str, en: str) -> tuple[str, int]:
        c = comps.get(u) or comps.get(u.replace("Blueprint", "Component")) or {}
        pu = (c.get("parentUniqueNames") or [""])[0]
        pen = names.get(pu) or ""
        if not pen:
            return "", 0
        low = pen.lower()
        if low.endswith(" prime") and items.get(low[:-6], {}).get("slot") == "warframe":
            return low[:-6], 1
        return (low, 0) if low in items else ("", 0)

    out, miss, later = {}, [], []
    part_ko: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)  # 부품 영문 → 한국어 (배운 것)
    for rel in relics:
        for rw in rel.get("rewards") or []:
            it = rw.get("item") or {}
            u, en = it.get("uniqueName", ""), (it.get("name") or "").strip()
            if not u or not en or u in out:
                continue
            ko = ko_of(en)
            if not ko and en.endswith(" Blueprint"):
                base = ko_of(en[: -len(" Blueprint")])
                ko = bp_fmt.replace("|ITEM|", base) if base else None
            if not ko and en.lower().startswith("1200x "):
                base = ko_of(en[6:])
                ko = f"1200X {base}" if base else None
            pen = names.get(((comps.get(u) or comps.get(u.replace("Blueprint", "Component")) or {}).get("parentUniqueNames") or [""])[0], "")
            pko = item_ko(pen) if pen else None
            if ko and pen and pko and en.startswith(pen + " ") and ko.startswith(pko + " "):
                part_ko[en[len(pen) + 1:]][ko[len(pko) + 1:]] += 1
            if not ko:
                later.append((u, en, pen, pko))
                ko = en
            c = comps.get(u) or comps.get(u.replace("Blueprint", "Component")) or {}
            duc = c.get("ducats") or (res.get(u) or res.get(u.replace("Blueprint", "Component")) or {}).get("primeSellingPrice") or 0
            slug = (it.get("warframeMarket") or {}).get("urlName") or ""
            key, prime = parent(u, en)
            out[u] = [ko, en, int(duc), slug, key, prime]
    for u, en, pen, pko in later:  # 게임 사전에 아직 없는 새 프라임: 부모 이름 + 배운 부품 이름
        part = en[len(pen) + 1:] if pen and en.startswith(pen + " ") else ""
        if pko and en == pen + " Blueprint":
            out[u][0] = bp_fmt.replace("|ITEM|", pko)
        elif pko and part in part_ko:
            out[u][0] = f"{pko} {part_ko[part].most_common(1)[0][0]}"
        else:
            miss.append(en)
    rows = sorted(out.values(), key=lambda r: r[1])
    OUT.write_text(json.dumps({"_": "성유물 보상 이름·두캇·마켓 slug·컬렉션 열쇠 (tools/build_relics.py, WFCD warframe-items + "
                                    "warframe-public-export-plus) — [한국어, 영문, 두캇, slug, 열쇠, 워프레임 프라임 1]",
                               "parts": rows}, ensure_ascii=False, separators=(",", ":")).replace("],[", "],\n["),
                   encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"{len(rows)}개 → {OUT}")
    if miss:
        print("한국어 이름 못 찾음:", ", ".join(miss))
    print("열쇠 없음:", ", ".join(r[1] for r in rows if not r[4])[:800])


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
