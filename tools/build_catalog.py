"""(개발용) 프로그램에 내장할 무기·워프레임 목록과 얻는 법 데이터를 새로 만든다.

사용법:
    python tools/build_catalog.py            # 인터넷에서 내려받아 생성
    python tools/build_catalog.py <폴더>     # 미리 받아둔 Primary/Secondary/Melee/Misc/Warframes.json, all.slim.json 사용

결과: wf_mastery_sync/data/weapons_catalog.json  (배포 전에 갱신해 두면 친구들도 최신 목록으로 시작한다)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wf_mastery_sync import paths  # noqa: E402
from wf_mastery_sync.catalog_update import update  # noqa: E402


def main() -> None:
    src_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    count, out = update(paths.BUNDLED_CATALOG, src_dir)
    print(f"{count}개 항목 저장: {out}")


if __name__ == "__main__":
    main()
