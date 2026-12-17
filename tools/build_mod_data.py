"""빌드 공유 화면용 모드·아케인·집정관(아르콘) 샤드 목록 만들기 → wf_mastery_sync/data/mods.json

사용법: python tools/build_mod_data.py <@wfcd/items 패키지의 data/json 폴더>
  (npm pack @wfcd/items 로 받은 tgz를 풀면 package/data/json 에 Mods.json, Arcanes.json, i18n/ko.json 이 있다)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "mods.json"

MOD_GROUPS = {"Warframe Mod": "warframe", "Primary Mod": "primary", "Shotgun Mod": "shotgun",
              "Secondary Mod": "secondary", "Melee Mod": "melee", "Stance Mod": "stance",
              # 동반자·아크 (2026-12-03): 동반자 무기는 주무기·산탄총 모드를 씀
              "Companion Mod": "companion", "Archwing Mod": "archwing", "Arch-Gun Mod": "archgun", "Arch-Melee Mod": "archmelee"}
ARCANE_GROUPS = {"Warframe Arcane": "warframe", "Arcane": "warframe", "Primary Arcane": "primary",
                 "Bow Arcane": "primary", "Shotgun Arcane": "primary", "Secondary Arcane": "secondary",
                 "Melee Arcane": "melee"}
GENERIC = {"warframe", "aura", "rifle", "assault rifle", "sniper", "bow", "primary", "shotgun", "pistol", "melee",
           "thrown melee", "companion", "archwing", "archgun", "archmelee", ""}
RARITY = {"Common": "c", "Uncommon": "u", "Rare": "r", "Legendary": "l", "Peculiar": "p"}

# 집정관 샤드 (색 이름은 게임 공식 한국어, 효과는 위키·WFCD 기준으로 옮김). [보통, 타우포지드]
SHARDS = {
    "colors": [
        {"id": "red", "name": "적색", "hex": "#d6453d"},
        {"id": "yellow", "name": "황색", "hex": "#e3a72f"},
        {"id": "blue", "name": "청색", "hex": "#3d7fd6"},
        {"id": "green", "name": "녹색", "hex": "#3aa76d"},
        {"id": "purple", "name": "자색", "hex": "#9358d6"},
        {"id": "orange", "name": "황옥색", "hex": "#e0782f"},
    ],
    "stats": {
        "red": [
            {"id": "strength", "name": "어빌리티 위력", "v": ["+10%", "+15%"]},
            {"id": "duration", "name": "어빌리티 지속 시간", "v": ["+10%", "+15%"]},
            {"id": "melee_cd", "name": "근접 치명타 피해", "v": ["+25%", "+37.5%"]},
            {"id": "primary_sc", "name": "주무기 상태이상 확률", "v": ["+25%", "+37.5%"]},
            {"id": "secondary_cc", "name": "보조무기 치명타 확률", "v": ["+25%", "+37.5%"]},
        ],
        "yellow": [
            {"id": "casting", "name": "시전 속도", "v": ["+25%", "+37.5%"]},
            {"id": "initial_energy", "name": "시작 에너지", "v": ["+30%", "+45%"]},
            {"id": "energy_orb", "name": "에너지 오브 효과", "v": ["+50%", "+75%"]},
            {"id": "health_orb", "name": "체력 오브 효과", "v": ["+100%", "+150%"]},
            {"id": "parkour", "name": "파쿠르 속도", "v": ["+15%", "+22.5%"]},
        ],
        "blue": [
            {"id": "health", "name": "체력", "v": ["+150", "+225"]},
            {"id": "shield", "name": "실드", "v": ["+150", "+225"]},
            {"id": "armor", "name": "방어력", "v": ["+150", "+225"]},
            {"id": "energy", "name": "최대 에너지", "v": ["+50", "+75"]},
            {"id": "regen", "name": "초당 체력 재생", "v": ["+5", "+7.5"]},
        ],
        "green": [
            {"id": "toxin_dmg", "name": "독 상태이상 피해", "v": ["+30%", "+45%"]},
            {"id": "toxin_heal", "name": "독 상태이상 피해마다 체력 회복", "v": ["+2", "+3"]},
            {"id": "corrosive_ability", "name": "부식 상태 적에게 어빌리티 피해", "v": ["+10%", "+15%"]},
            {"id": "corrosive_stack", "name": "부식 최대 중첩", "v": ["+2", "+3"]},
        ],
        "purple": [
            {"id": "electric_ability", "name": "전기 상태 적에게 어빌리티 피해", "v": ["+10%", "+15%"]},
            {"id": "primary_electric", "name": "주무기 전기 피해 (빨강·파랑·보라 샤드마다 추가)", "v": ["+30%", "+45%"]},
            {"id": "melee_cd_energy", "name": "근접 치명타 피해 (최대 에너지 500 이상이면 2배)", "v": ["+25%", "+37.5%"]},
            {"id": "orb_swap", "name": "체력·에너지 오브가 서로 회복", "v": ["+20%", "+30%"]},
        ],
        "orange": [
            {"id": "radiation_ability", "name": "방사능 상태 적에게 어빌리티 피해", "v": ["+10%", "+15%"]},
            {"id": "heat_cc", "name": "열 상태 적 처치마다 보조무기 치명타 확률", "v": ["+1%", "+1.5%"]},
            {"id": "blast_heal", "name": "폭발 피해로 처치 시 체력", "v": ["+2", "+2"]},
            {"id": "blast_shield", "name": "폭발 피해로 처치 시 실드 재생", "v": ["+5", "+7.5"]},
        ],
    },
}


def stat_text(ko_entry: dict | None) -> str:
    if not ko_entry:
        return ""
    levels = ko_entry.get("levelStats") or []
    if not levels:
        return ""
    text = " / ".join(levels[-1].get("stats") or [])
    text = re.sub(r"<[^>]*>", "", text.replace("\\n", " ").replace("\n", " "))  # 게임 안 아이콘 표시(<DT_...>) 빼기
    return re.sub(r"\s+", " ", text).strip()[:140]


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "wfcd" / "npm" / "package" / "data" / "json"
    mods = json.loads((src / "Mods.json").read_text(encoding="utf-8"))
    arcanes = json.loads((src / "Arcanes.json").read_text(encoding="utf-8"))
    ko = json.loads((src / "i18n" / "ko.json").read_text(encoding="utf-8"))

    best: dict[tuple[str, str], dict] = {}
    for m in mods:
        g = MOD_GROUPS.get(m.get("type", ""))
        name = m.get("name", "")
        if not g or not name or "Riven" in name or name.startswith("Flawed ") or "/Beginner/" in m["uniqueName"]:
            continue
        compat = (m.get("compatName") or "").strip()
        entry = {
            "n": name,
            "k": (ko.get(m["uniqueName"]) or {}).get("name") or name,
            "g": g,
            "r": RARITY.get(m.get("rarity", ""), ""),
            "p": (m.get("polarity") or "")[:3],
            "m": int(m.get("fusionLimit") or 0),
            "d": int(m.get("baseDrain") or 0),  # 소모량 (랭크마다 +1, 오라·스탠스는 음수 = 수용량을 늘려 줌)
            "s": stat_text(ko.get(m["uniqueName"])),
        }
        if m.get("isUtility"):
            entry["x"] = 1  # 엑실러스 칸에 넣을 수 있음
        if compat.lower() not in GENERIC:
            entry["c"] = compat  # 특정 워프레임·무기 전용(증강 모드 등)
        if compat.upper() == "AURA":
            entry["a"] = 1  # 오라
        key = (g, name)
        if key not in best or entry["m"] > best[key]["m"]:
            best[key] = entry
    mod_list = sorted(best.values(), key=lambda e: (e["g"], "c" in e, e["k"]))

    arc_list = []
    seen = set()
    for a in arcanes:
        g = ARCANE_GROUPS.get(a.get("type", ""))
        if not g or a["name"] in seen:
            continue
        seen.add(a["name"])
        arc_list.append({"n": a["name"].replace(" Secondary Arcane", "").replace(" Primary Arcane", ""),
                         "k": (ko.get(a["uniqueName"]) or {}).get("name") or a["name"], "g": g,
                         "s": stat_text(ko.get(a["uniqueName"]))})
    arc_list.sort(key=lambda e: (e["g"], e["k"]))

    # WFCD 목록에서 빠진 것(나이트웨이브 증강 등)은 예전 줄을 그대로 남김 — 빌드 글에 이미 쓰여 있어서 (2.33.1 부터 손으로, 2.40.1 부터 자동)
    try:
        old = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    for key, lst in (("mods", mod_list), ("arcanes", arc_list)):
        have = {m["n"] for m in lst}
        lst += [m for m in old.get(key, []) if m["n"] not in have]
    out = {"source": "WFCD/warframe-items (@wfcd/items) Mods.json·Arcanes.json·i18n/ko.json",
           "mods": mod_list, "arcanes": arc_list, "shards": SHARDS}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"모드 {len(mod_list)}개, 아케인 {len(arc_list)}개 → {OUT} ({OUT.stat().st_size // 1024}KB)")


if __name__ == "__main__":
    main()
