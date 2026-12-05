"""워프레임 고유 무기(익절티드 무기: 익절티드 블레이드, 발키르 탈론즈, 아르테미스 보우 …) 목록 → wf_mastery_sync/data/exalted.json

익절 무기는 워프레임 랭크를 따라가서 따로 숙련도(마스터리)가 없다. 컬렉션의 '익절 무기' 탭과 빌드 글에 쓴다.
이름은 게임 공식 한국어 (warframe-public-export-plus 의 dict.ko.json), 어느 워프레임 것인지는 WFCD Warframes.json 의 exalted.

사용법: python tools/build_exalted.py <export-plus 폴더> <WFCD json 폴더>
  export-plus 폴더: ExportWeapons.json, ExportWarframes.json, dict.ko.json
  WFCD 폴더: Warframes.json, Misc.json
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "exalted.json"

# 모드 종류 (위키 확인: Glory·Noctua·Balefire Charger·Dex Pixia = 권총 모드, Neutralizer = 소총·저격 모드, Garuda Talons = 클로 스탠스 가능)
#  - POWER_WEAPON_LITE 표시는 믿지 않음: 섀도우 클론·윕클로·섀터드 래쉬·랜드슬라이드 피스트 모두 자기 근접 모드 칸이 있음
#    (위키 'moddable Pseudo-Exalted', 2026-12-05 확인 — FORCE_GROUP). 모르는 새 LITE 무기만 '장착한 근접 무기 모드'로 둠.
#  - 네크라메크: 알퀘벡스 = 아크건 모드(자기 칸), 아이언브라이드 = 자기 칸 없이 본위도우에 낀 네크라메크 모드 → 빌드 글 대상에서 뺌
MELEE_HOLSTER = {"MELEE", "FIST", "STAFF"}
PRIMARY_HOLSTER = {"BOW", "SNIPER", "RIFLE"}
NECRAMECHS = {"Bonewidow", "Voidrig"}
WTYPE = {"melee": "근접", "primary": "주무기", "secondary": "권총"}
# 사용자 확인 (2026-12-03): 섀터드 래쉬는 모드를 낌 (근접), 템플의 리지는 WFCD 익절 목록에 없어서 직접 넣음 (주무기 소총 모드)
# 2026-12-05: 같은 종류(윕클로·랜드슬라이드·섀도우 클론)도 근접 모드, 알퀘벡스는 아크건 모드 (위키)
FORCE_GROUP = {n: "melee" for n in ("Shattered Lash", "Shattered Lash Prime", "Whipclaw", "Whipclaw Prime",
                                    "Landslide Fists", "Landslide Fists Prime", "Shadow Clones", "Shadow Clones Prime")}
FORCE_GROUP["Arquebex"] = "archgun"
FORCE_WTYPE = {"Whipclaw": "채찍", "Whipclaw Prime": "채찍", "Landslide Fists": "너클·클로", "Landslide Fists Prime": "너클·클로",
               "Shadow Clones": "근접", "Shadow Clones Prime": "근접", "Arquebex": "아크건"}
EXTRA = [{"en": "Lizzie", "ko": "리지", "frame": "Temple", "frameFull": "Temple", "frameKo": "템플", "variant": "기본",
          "group": "primary", "stance": False, "wtype": "소총", "note": "", "image": ""}]
HOLSTER_KO = {"BOW": "활", "SNIPER": "저격총", "FIST": "너클·클로", "STAFF": "스태프", "ARM_MOUNTED": "권총", "SMG": "기관단총"}


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def base_frame(name: str) -> tuple[str, str]:
    """'Excalibur Prime' → ('Excalibur', '프라임'), 'Excalibur Umbra' → ('Excalibur', '움브라')"""
    for suf, ko in ((" Prime", "프라임"), (" Umbra", "움브라")):
        if name.endswith(suf):
            return name[: -len(suf)], ko
    return name, "기본"


def main() -> None:
    pe, wf = Path(sys.argv[1]), Path(sys.argv[2])
    ko = load(pe / "dict.ko.json")
    ew = load(pe / "ExportWeapons.json")
    ewf = load(pe / "ExportWarframes.json")
    misc = {m["uniqueName"]: m for m in load(wf / "Misc.json")}
    frame_ko = {}
    for u, v in ewf.items():
        if isinstance(v, dict) and v.get("name") in ko:
            frame_ko.setdefault(u, ko[v["name"]])
    out, seen = [], set()
    for f in load(wf / "Warframes.json"):
        for u in f.get("exalted") or []:
            m, p = misc.get(u), ew.get(u)
            if not m or not p or m.get("type") != "Exalted Weapon" or m["name"] in seen:
                continue  # 무기가 아닌 것(네크라메크 기본 무기 등)·이름 없는 것
            seen.add(m["name"])
            tags = set(p.get("compatibilityTags") or [])
            holster = p.get("holsterCategory") or ""
            base, variant = base_frame(f["name"])
            if base in NECRAMECHS:
                group, note = "", f"{frame_ko.get(f['uniqueName'], base)}에 낀 네크라메크 모드를 따라갑니다"
            elif "POWER_WEAPON_LITE" in tags:
                group, note = "", "장착한 근접 무기의 모드를 따라갑니다"
            elif holster in MELEE_HOLSTER:
                group, note = "melee", ""
            elif holster in PRIMARY_HOLSTER:
                group, note = "primary", ""
            else:
                group, note = "secondary", ""
            if m["name"] in FORCE_GROUP:
                group, note = FORCE_GROUP[m["name"]], ""
            wtype = HOLSTER_KO.get(holster) or WTYPE.get(group) or "익절 무기"
            if group == "melee" and holster == "MELEE":
                wtype = "근접"
            wtype = FORCE_WTYPE.get(m["name"], wtype)
            out.append({
                "en": m["name"], "ko": ko.get(p.get("name", ""), m["name"]),
                "frame": base, "frameFull": f["name"], "frameKo": frame_ko.get(f["uniqueName"], f["name"]), "variant": variant,
                "group": group, "stance": any("STANCE" in t for t in tags), "wtype": wtype, "note": note,
                "image": m.get("imageName") or "",
            })
    out += [e for e in EXTRA if e["en"] not in seen]
    out.sort(key=lambda x: (x["frame"], x["variant"] != "기본", x["en"]))
    OUT.write_text(json.dumps({"curatedAt": date.today().isoformat(), "items": out}, ensure_ascii=False, indent=0),
                   encoding="utf-8")
    print(len(out), "개:", ", ".join(f"{x['ko']}({x['group'] or '-'})" for x in out))


if __name__ == "__main__":
    main()
