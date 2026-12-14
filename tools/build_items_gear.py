"""컬렉션의 조립 장비(앰프·키트건·조우·K-드라이브·네크라메크) 줄 → wf_mastery_sync/data/items_extra.json (2.34.0)

마스터리는 부품 하나로 셈: 앰프 = 프리즘(+ 드리프터 시로코), 키트건 = 약실, 조우 = 타격부, K-드라이브 = 덱.
어느 것이 그 부품인지는 wf_mastery_sync/catalog_update.gear_kind 와 같은 규칙 (카탈로그 slot 과 컬렉션 slot 이 맞아야 함).
이름은 게임 공식 한국어 (WFCD i18n ko). items_extra.json 의 다른 줄(동반자·아크윙)은 그대로 두고 이 칸들만 새로 씀.
사용법: python tools/build_items_gear.py <WFCD json 폴더>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wf_mastery_sync.catalog_update import gear_kind  # noqa: E402
from wf_mastery_sync.library import WFCD_SLOT  # noqa: E402

OUT = ROOT / "wf_mastery_sync" / "data" / "items_extra.json"
GEAR_SLOTS = {"amp", "kitgun", "zaw", "kdrive", "necramech"}
ORDER = ["amp", "kitgun", "zaw", "kdrive", "necramech"]


def wtype(slot: str, u: str) -> str:
    if slot == "amp":
        return "드리프터" if "/Operator/" in u else "연습용" if "Training" in u else "센티언트" if "/Sentients/" in u else "코퍼스"
    if slot == "kitgun":
        return "감염체" if "/Infested/" in u else "솔라리스"
    if slot == "zaw":
        return "감염체" if "Infested" in u else "오스트론"
    return {"kdrive": "덱", "necramech": "네크라메크"}[slot]


def main() -> None:
    wf = Path(sys.argv[1])
    ko = json.loads((wf / "i18n" / "ko.json").read_text(encoding="utf-8"))
    rows, seen = [], set()
    for f in ("Misc", "Primary", "Secondary", "Melee", "Warframes"):
        for it in json.loads((wf / f"{f}.json").read_text(encoding="utf-8")):
            kind = gear_kind(f, it)
            slot = WFCD_SLOT.get(kind or "")
            if slot not in GEAR_SLOTS or "PvPVariant" in it["uniqueName"] or it["name"].lower() in seen:
                continue
            seen.add(it["name"].lower())
            name_ko = (ko.get(it["uniqueName"]) or {}).get("name")
            rows.append({"slot": slot, "ko": name_ko or it["name"], "en": it["name"], "category": "일반", "family": "기본",
                         "wtype": wtype(slot, it["uniqueName"]), "mr": it.get("masteryReq") or 0,
                         "koSource": "게임 공식 한국어 (WFCD i18n)" if name_ko else ""})
    rows.sort(key=lambda x: (ORDER.index(x["slot"]), x["ko"]))
    data = json.loads(OUT.read_text(encoding="utf-8"))
    data["items"] = [it for it in data["items"] if it["slot"] not in GEAR_SLOTS] + rows
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    from collections import Counter
    print(Counter(x["slot"] for x in rows), "공식 이름 없음:", [x["en"] for x in rows if not x["koSource"]])


if __name__ == "__main__":
    main()
