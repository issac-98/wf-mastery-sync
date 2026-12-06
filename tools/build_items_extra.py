"""컬렉션의 동반자·동반자 무기·아크윙·아크윙 총기·아크윙 근접 목록 → wf_mastery_sync/data/items_extra.json

이름은 게임 공식 한국어 (warframe-public-export-plus 의 dict.ko.json).
사용법: python tools/build_items_extra.py <export-plus 폴더> <WFCD json 폴더>
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "items_extra.json"

SLOT_OF = {"Pets": "companion", "Sentinels": "companion", "SentinelWeapons": "companion_weapon",
           "Archwing": "archwing", "Arch-Gun": "archweapon", "Arch-Melee": "archmelee"}  # 게임처럼 아크윙 총기·근접 따로 (2.27.2)
KIND = [  # uniqueName 조각 → 종류
    ("/SentinelPowersuits/", "센티널"), ("PredatorKubrowPet", "프레데사이트"), ("InfestedCatbrowPet", "불파필라"),
    ("ChargerKubrowPet", "헬민스 차저"), ("/KubrowPet/", "쿠브로"), ("/CatbrowPet/", "카밧"), ("/MoaPets/", "MOA"),
    ("/ZanukaPets/", "하운드"), ("/Powersuits/Archwing/", "아크윙"),
]
FILE_KIND = {"Arch-Gun": "아크건", "Arch-Melee": "아크 근접"}
WEAPON_KIND = [("/ZanukaPets/", "하운드 무기"), ("/MoaPets/", "MOA 무기"), ("/SentinelWeapons/", "센티널 무기")]


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> None:
    pe, wf = Path(sys.argv[1]), Path(sys.argv[2])
    ko = load(pe / "dict.ko.json")
    names = {}
    for f in ("ExportSentinels.json", "ExportWeapons.json", "ExportWarframes.json", "ExportResources.json", "ExportUpgrades.json"):
        for u, v in load(pe / f).items():
            if isinstance(v, dict) and v.get("name") and v["name"] in ko:
                names.setdefault(u, ko[v["name"]])
    out = []
    for f, slot in SLOT_OF.items():
        for it in load(wf / f"{f}.json"):
            if not it.get("masterable") or not it.get("name"):
                continue
            u, en = it["uniqueName"], it["name"]
            if slot == "companion_weapon":
                kind = next((k for frag, k in WEAPON_KIND if frag in u), "동반자 무기")
            else:
                kind = FILE_KIND.get(f) or next((k for frag, k in KIND if frag in u), "")
            cat = "프라임" if en.endswith(" Prime") or en.startswith("Prime ") else "쿠바" if en.startswith("Kuva ") else "일반"
            ko_name = re.sub(r"^<[^>]+>\s*", "", names.get(u) or en)  # 게임 표기 앞의 '<ARCHWING>' 같은 태그 빼기
            out.append({"slot": slot, "ko": ko_name, "en": en, "category": cat, "family": "기본", "wtype": kind,
                        "mr": it.get("masteryReq"), "koSource": "게임 공식" if u in names else ""})
    out.sort(key=lambda x: (x["slot"], x["ko"]))
    OUT.write_text(json.dumps({"curatedAt": date.today().isoformat(), "items": out}, ensure_ascii=False, indent=0),
                   encoding="utf-8")
    from collections import Counter
    print(Counter(x["slot"] for x in out), "공식 이름 없음:", [x["en"] for x in out if not x["koSource"]])


if __name__ == "__main__":
    main()
