"""워프레임 마켓 리벤 옵션의 한국어 이름 → wf_mastery_sync/data/riven_attrs.json (리벤 시세 화면이 씀).

사용법: python tools/build_riven_attrs.py   (새 리벤 옵션이 생기면 다시 실행하고 build_mobile.py)
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "riven_attrs.json"
URL = "https://api.warframe.market/v2/riven/attributes"


def main() -> None:
    req = urllib.request.Request(URL, headers={"User-Agent": "wf-mastery-sync tools", "Accept": "application/json", "Language": "ko"})
    with urllib.request.urlopen(req, timeout=20) as r:  # 고정 https 주소
        rows = json.loads(r.read().decode("utf-8"))["data"]
    attrs = {}
    for x in rows:
        i18n = x.get("i18n") or {}
        name = (i18n.get("ko") or i18n.get("en") or {}).get("name") or x["slug"]
        attrs[x["slug"]] = [name, x.get("unit") or ""]
    OUT.write_text(json.dumps({"_": "워프레임 마켓 리벤 옵션 한국어 이름 [이름, 단위(percent·multiply·seconds·빈칸)] — tools/build_riven_attrs.py",
                               "attrs": dict(sorted(attrs.items()))}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(attrs), "개 →", OUT)


if __name__ == "__main__":
    main()
