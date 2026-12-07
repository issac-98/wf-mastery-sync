"""마스터리 XP 계산 자료 data/mxp.json 만들기 (PC mxp.py · 휴대폰 docs/app.js mxpCalc 가 같이 씀).

사용법: python tools/build_mxp.py <export-plus 폴더>   (ExportRegions.json · dict.ko.json 이 있는 곳)
        그다음 python tools/build_mobile.py (휴대폰 docs/data/mxp.json 으로 복사)

결과
  x: {게임 내부 이름(소문자): [최대 랭크, 경험치 단위] 또는 0(마스터리 없음)}
     — 내장 무기 목록(weapons_catalog.json) 중 기본 규칙(mxp.default_spec)과 다른 것만.
       목록에 없는 앰프·킷건·K-드라이브·플렉서스 등은 기본 규칙으로 계산.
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


def main(src: Path) -> None:
    regions = json.loads((src / "ExportRegions.json").read_text(encoding="utf-8"))
    ko = json.loads((src / "dict.ko.json").read_text(encoding="utf-8"))
    nodes = {}
    for tag, r in regions.items():
        exp = int(r.get("masteryExp") or 0)
        junction = r.get("missionType") == "MT_JUNCTION"
        if junction:
            exp = JUNCTION_XP
        if exp <= 0:
            continue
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
    out = {"n": dict(sorted(nodes.items())), "x": dict(sorted(x.items()))}
    dest = paths.DATA_DIR / "mxp.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"노드 {len(nodes)}개 (마스터리 {sum(v[0] for v in nodes.values()):,}), 예외 장비 {len(x)}개 → {dest}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
