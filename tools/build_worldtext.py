"""(개발용) 월드 탭 나이트웨이브 과제·아르키메디아 조건의 게임 공식 한국어 → data/worldtext.json

- nightwave : {과제 이름(경로 끝): [이름, 설명(|COUNT| 채움), 평판]}   출처: export-plus ExportNightwave.json + dict.ko.json
- conquest  : {"lab": {편차: [이름, 설명]}, "hex": {…}, "risk": {위험: […]}, "pers": {개인 변수: […]}, "alias": {월드 이름: 자료 이름}}
              출처: calamity-inc/wf.browse.oracle dicts/ko.json (/Lotus/Language/Conquest/…)
- factions  : world.json 에 없는(영어로 남은) 세력 이름

world.py data() 와 tools/build_mobile.py(→ Edge Function world names.json)가 world.json 위에 덮어 씀.
build_world_data.py 가 world.json 을 새로 만들어도 이 표는 남는다.

사용법: python tools/build_worldtext.py <export-plus 폴더> [oracle ko.json]
  (oracle 을 안 주면 GitHub 에서 받음) — 새 나이트웨이브 시즌·새 아르키메디아 조건이 나오면, 그다음 build_mobile
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "worldtext.json"
ORACLE = "https://oracle.browse.wf/dicts/ko.json"  # (예전 GitHub raw 주소는 2026-12 에 없어짐)
CQ = "/Lotus/Language/Conquest/"

# 게임 자료 이름 ↔ 월드 상태 이름이 다른 것 (browse.wf live.ts conquestVariableTagToLoc)
ALIAS = {"DullBlades": "ComboCountChance", "Undersupplied": "MaxAmmo"}
# 설명 속 |val| (browse.wf 와 같은 값)
VAL = {"ShieldDelay": "500", "TimeDilation": "50", "RangeDebuff": "50"}
# 한국어 자료에 아직 없는 개인 변수 (업데이트 44, 영어 설명을 옮김 — 공식 한국어가 생기면 그쪽이 먼저)
EXTRA_PERS = {
    "AnemicShields": ["빈약한 실드", "최대 실드와 오버실드가 500을 넘지 않습니다."],
    "AoeDebuff": ["낮은 위력", "범위 공격 무기의 폭발 반경이 고정됩니다."],
    "ChannelDrain": ["채널링 탐욕", "채널링 어빌리티를 쓰는 동안 최대 실드와 오버실드가 매초 줄어듭니다. 다 돌아오려면 10초 걸립니다."],
    "InfectedWounds": ["감염된 상처", "피해를 입을 때마다 독성 상태 이상 1중첩을 얻습니다."],
    "NoPets": ["동반자 금지", "동반자를 데려갈 수 없습니다."],
    "RangeDebuff": ["짧아진 범위", "어빌리티 범위가 50% 감소합니다."],
}
FACTIONS = {"FC_MITW": "속삭임", "FC_TECHROT": "테크병", "FC_SCALDRA": "스칼드라"}  # dict.ko Faction_MITW·1999/Faction_*


def clean(s: str, val: str | None = None) -> str:
    s = re.sub(r"<[^>]*>", "", str(s or ""))
    if val is not None:
        s = s.replace("|val|", val)
    return re.sub(r"\s+", " ", s).strip()


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 1
    ep = Path(argv[1])
    nw = json.loads((ep / "ExportNightwave.json").read_text(encoding="utf-8"))
    ko = json.loads((ep / "dict.ko.json").read_text(encoding="utf-8"))
    if len(argv) > 2:
        oracle = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
    else:
        with urllib.request.urlopen(urllib.request.Request(ORACLE, headers={"User-Agent": "wf-mastery-sync-build"}), timeout=60) as r:
            oracle = json.loads(r.read().decode("utf-8"))

    nightwave = {}
    for path, c in sorted(nw.get("challenges", {}).items()):
        name, desc = ko.get(c.get("name", "")), ko.get(c.get("description", ""))
        if not name:
            print("  나이트웨이브 이름 없음:", path)
            continue
        req = c.get("required")
        desc = clean(desc).replace("|COUNT|", f"{req:,}" if isinstance(req, int) else str(req or ""))
        nightwave[path.rsplit("/", 1)[-1]] = [clean(name), desc, int(c.get("standing") or 0)]

    conquest: dict = {"lab": {}, "hex": {}, "risk": {}, "pers": {}, "alias": ALIAS}
    for k, v in oracle.items():
        if not k.startswith(CQ) or k.endswith("_Desc") or k.endswith("_Status"):
            continue
        tag = k[len(CQ):]
        desc = oracle.get(k + "_Desc", "")
        for pre, box in (("MissionVariant_LabConquest_", "lab"), ("MissionVariant_HexConquest_", "hex"),
                         ("Condition_", "risk"), ("PersonalMod_", "pers")):
            if tag.startswith(pre):
                t = tag[len(pre):]
                conquest[box][t] = [clean(v), clean(desc, VAL.get(t, ""))]
    for t, v in EXTRA_PERS.items():
        conquest["pers"].setdefault(t, v)
    for box in ("lab", "hex", "risk", "pers"):
        conquest[box] = dict(sorted(conquest[box].items()))

    out = {"nightwave": nightwave, "conquest": conquest, "factions": FACTIONS}
    if OUT.exists():  # 1999 달력(tools/build_calendar.py)은 남김
        old = json.loads(OUT.read_text(encoding="utf-8"))
        if "calendar" in old:
            out["calendar"] = old["calendar"]
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{OUT.name}: 나이트웨이브 {len(nightwave)} · 심층 {len(conquest['lab'])} · 템포럴 {len(conquest['hex'])} · "
          f"위험 {len(conquest['risk'])} · 개인 {len(conquest['pers'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
