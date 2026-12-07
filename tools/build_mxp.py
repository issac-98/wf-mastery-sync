"""마스터리 XP 계산 자료 data/mxp.json 만들기 (PC mxp.py · 휴대폰 docs/app.js mxpCalc 가 같이 씀).

사용법: python tools/build_mxp.py <export-plus 폴더>   (ExportRegions.json · ExportWeapons.json · ExportSyndicates.json · dict.ko.json 이 있는 곳)
        그다음 python tools/build_mobile.py (휴대폰 docs/data/mxp.json 으로 복사)

결과
  x: {게임 내부 이름(소문자): [최대 랭크, 경험치 단위] 또는 0(마스터리 없음)}
     — 내장 무기 목록(weapons_catalog.json) 중 기본 규칙(mxp.default_spec)과 다른 것만.
       목록에 없는 앰프·킷건·K-드라이브·플렉서스 등은 기본 규칙으로 계산.
  k: {K-드라이브 덱 내부 이름(소문자): ["이름", 쉬움 단계, "얻는 법"]} — 컬렉션에 없어서 '랭크 올리기 어려운 것' 추천에 따로 넣음.
     벤트키드 상점(ExportSyndicates), 피버스파인은 상점에 없어서 FEVERSPINE (위키 2026-12-07: 캄비온 드리프트 K-드라이브 레이스).
  p: ["행성", …] — 노드 진행도를 보여 줄 순서 (스타 차트 진행 순, 맨 뒤 교차점)
  n: {노드 태그: [마스터리, "노드 이름", "행성"]} — 처음 완료하면 마스터리를 주는 노드만.
     정션은 게임 자료에 0으로 나와 있지만 실제로 1,000 (위키 Junction·Mastery Rank, 2026-12-07 확인:
     노드 14,569 + 정션 13,000 = 27,569, 강철의 길도 같은 양).
새 노드·장비가 나오면 다시 만든다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wf_mastery_sync import mxp, paths  # noqa: E402

JUNCTION_XP = 1000
PLANET_ORDER = [0, 1, 2, 3, 15, 9, 4, 12, 5, 6, 7, 8, 11, 10, 16]  # 스타 차트 진행 순 (ExportRegions systemIndex: 수성 … 데이모스)
FEVERSPINE = "/lotus/types/vehicles/hoverboard/hoverboardparts/partcomponents/hoverboardinfestedb/hoverboardinfestedbdeck"


def kdrives(src: Path, ko: dict) -> dict:
    weapons = json.loads((src / "ExportWeapons.json").read_text(encoding="utf-8"))
    synd = json.loads((src / "ExportSyndicates.json").read_text(encoding="utf-8"))
    vk = synd.get("VentKidsSyndicate") or {}
    vk_name = ko.get(vk.get("name", ""), "") or "벤트키드"
    shop = {}
    for f in vk.get("favours") or []:
        t = str(f.get("storeItem", "")).replace("/StoreItems", "").lower()
        if t.endswith("deckblueprint"):
            lvl, cost = int(f.get("requiredLevel") or 0), int(f.get("standingCost") or 0)
            shop[t[: -len("blueprint")]] = f"{vk_name} 상점" + (f" 랭크 {lvl}" if lvl else "") + f" (평판 {cost:,})"
    drift = ko.get("/Lotus/Language/InfestedMicroplanet/SolarMapDeimosLandscapeName", "캄비온 드리프트")
    out = {}
    for u, v in weapons.items():
        lu = u.lower()
        if not (lu.startswith("/lotus/types/vehicles/hoverboard/") and lu.endswith("deck")):
            continue
        name = ko.get(v.get("name", ""), "") or u.rsplit("/", 1)[1]
        if lu in shop:
            out[lu] = [name, 3, shop[lu]]
        elif lu == FEVERSPINE:
            out[lu] = [name, 4, f"{drift} K-드라이브 레이스 (매일 바뀜)"]
        else:
            out[lu] = [name, 0, ""]  # 얻는 법을 모름 → 경험치가 있을 때만 추천
    return dict(sorted(out.items()))


def main(src: Path) -> None:
    regions = json.loads((src / "ExportRegions.json").read_text(encoding="utf-8"))
    ko = json.loads((src / "dict.ko.json").read_text(encoding="utf-8"))
    nodes = {}
    by_index: dict[int, str] = {}
    for tag, r in regions.items():
        exp = int(r.get("masteryExp") or 0)
        junction = r.get("missionType") == "MT_JUNCTION"
        if junction:
            exp = JUNCTION_XP
        if exp <= 0:
            continue
        if not junction:
            by_index.setdefault(int(r.get("systemIndex", 99)), ko.get(r.get("systemName", ""), ""))
        nodes[tag] = [exp, ko.get(r.get("name", ""), tag), "교차점" if junction else ko.get(r.get("systemName", ""), "")]

    cat = json.loads(paths.BUNDLED_CATALOG.read_text(encoding="utf-8"))["items"]
    x: dict = {}
    for it in cat:
        u = it["uniqueName"].lower()
        if not it.get("masterable"):
            x[u] = 0
            continue
        spec = [int(it.get("maxRank") or 30), int(it.get("xpUnit") or 500)]
        if spec != mxp.default_spec(u):
            x[u] = spec
    k = kdrives(src, ko)
    order = [by_index[i] for i in PLANET_ORDER if i in by_index] + sorted(v for i, v in by_index.items() if i not in PLANET_ORDER)
    out = {"k": k, "p": order + ["교차점"], "n": dict(sorted(nodes.items())), "x": dict(sorted(x.items()))}
    dest = paths.DATA_DIR / "mxp.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"노드 {len(nodes)}개 (마스터리 {sum(v[0] for v in nodes.values()):,}), 예외 장비 {len(x)}개, K-드라이브 {len(k)}개 → {dest}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
