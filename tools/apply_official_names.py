"""내장 목록(data/items.json)의 한글 이름을 게임 공식 한국어 이름으로 맞춘다.

사용법: python tools/apply_official_names.py <@wfcd/items 패키지의 data/json/i18n/ko.json>
  - 영문 이름 → 카탈로그의 내부 ID → 공식 한국어 이름
  - 바뀐 항목은 예전 이름을 alias 에 남겨서 예전 표기로도 찾을 수 있게 한다
  - build_items.py 로 엑셀에서 목록을 다시 만든 뒤에도 이걸 한 번 돌리면 된다
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wf_mastery_sync.catalog import Catalog  # noqa: E402


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "wfcd" / "npm" / "package" / "data" / "json" / "i18n" / "ko.json"
    ko = json.loads(src.read_text(encoding="utf-8"))
    cat = Catalog.load()
    p = ROOT / "wf_mastery_sync" / "data" / "items.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    changed = []
    for it in data["items"]:
        e = cat.find(it["en"])
        official = next(((ko.get(u) or {}).get("name") for u in (e.unique_names if e else []) if (ko.get(u) or {}).get("name")), None)
        if official and official != it["ko"]:
            it.setdefault("alias", [])
            if it["ko"] not in it["alias"]:
                it["alias"].append(it["ko"])
            changed.append((it["en"], it["ko"], official))
            it["ko"] = official
            it["koSource"] = "게임 공식 한국어 (WFCD i18n)"
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for en, old, new in changed:
        print(f"{en}: {old} → {new}")
    print(f"{len(changed)}개 바꿈")


if __name__ == "__main__":
    main()
