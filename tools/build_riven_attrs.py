"""워프레임 마켓 리벤 옵션의 한국어 이름·종류 → wf_mastery_sync/data/riven_attrs.json (리벤 시세 화면, 빌드의 리벤 추천 옵션이 씀).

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
        # [이름, 단위, 이 무기 종류에만 (쉼표로: melee·zaw·rifle·shotgun·pistol·archgun·kitgun, 빈칸 = 모두), +만/−만 되는 옵션]
        attrs[x["slug"]] = [name, x.get("unit") or "", ",".join(x.get("exclusiveTo") or []),
                            "+" if x.get("positiveOnly") else "-" if x.get("negativeOnly") else ""]
    OUT.write_text(json.dumps({"_": "워프레임 마켓 리벤 옵션 [한국어 이름, 단위(percent·multiply·seconds·빈칸), 이 무기 종류에만(쉼표, 빈칸 = 모두), "
                                    "+만·−만] — tools/build_riven_attrs.py",
                               "attrs": dict(sorted(attrs.items()))}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(attrs), "개 →", OUT)


if __name__ == "__main__":
    main()
