"""워프레임 마켓(warframe.market) 주소 자료 만들기: 영문 이름(소문자) → 마켓 slug.

사용법: python tools/build_market.py            (인터넷에서 마켓 아이템 목록을 한 번 받음)
        python tools/build_market.py items.json (미리 받아 둔 https://api.warframe.market/v2/items 파일)
결과:   wf_mastery_sync/data/market.json  — 우리 컬렉션에 있는 것만 (세트 = '<이름> set', 부품 = 부품 영문 이름)
새 프라임이 나오면 build_mobile.py 전에 한 번 다시 실행.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wf_mastery_sync import library, paths  # noqa: E402
from wf_mastery_sync.catalog import Catalog  # noqa: E402

API = "https://api.warframe.market/v2/items"


def load_items(arg: str | None) -> list[dict]:
    if arg:
        return json.loads(Path(arg).read_text(encoding="utf-8"))["data"]
    req = urllib.request.Request(API, headers={"User-Agent": "wf-mastery-sync (friends tool)", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))["data"]


def wanted_names(cat: Catalog) -> set[str]:
    """컬렉션 항목 이름과 그 부품 이름 (워프레임은 프라임도)."""
    names: set[str] = set()
    for r in library.build(cat, None, {}):
        if r["slot"] == "exalted":
            continue
        for part in library.detail(cat, r).values():
            en = part.get("en") or ""
            if en:
                names.add(en.lower())
                names.add(en.lower() + " set")
            for p in part.get("parts") or []:
                if p.get("en"):
                    names.add(p["en"].lower())
    return names


def main() -> None:
    items = load_items(sys.argv[1] if len(sys.argv) > 1 else None)
    want = wanted_names(Catalog.load())
    out = {}
    for it in items:
        name = ((it.get("i18n") or {}).get("en") or {}).get("name", "").strip().lower()
        if name in want and it.get("slug"):
            out[name] = it["slug"]
    dst = paths.DATA_DIR / "market.json"
    dst.write_text(json.dumps({"_": "warframe.market 주소 (tools/build_market.py). 영문 이름 소문자 → slug",
                               "slugs": dict(sorted(out.items()))}, ensure_ascii=False, indent=0), encoding="utf-8")
    sets = sum(1 for k in out if k.endswith(" set"))
    print(f"{len(out)}개 (세트 {sets}개) → {dst}")


if __name__ == "__main__":
    main()
