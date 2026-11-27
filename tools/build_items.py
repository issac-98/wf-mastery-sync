"""(개발용) 엑셀 체크리스트 두 개에서 프로그램 내장 항목 목록(data/items.json)을 만든다.

사용법: python tools/build_items.py <무기 체크리스트.xlsx> <워프레임 체크리스트.xlsx>
- 한글명·분류·등급 같은 '설명' 정보만 가져온다. 보유/마스터리 같은 개인 체크 값은 가져오지 않는다.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from openpyxl import load_workbook

OUT = Path(__file__).resolve().parent.parent / "wf_mastery_sync" / "data" / "items.json"
WEAPON_SHEETS = {"주무기": "primary", "보조무기": "secondary", "근접무기": "melee"}
WEAPON_COLS = {"무기명": "ko", "영문명": "en", "분류": "category", "세부 계열": "family", "인카논": "incarnon",
               "무기 유형": "wtype", "MR": "mr", "등급": "tier", "등급 근거": "tierSource", "한글명 표기": "koSource"}
FRAME_COLS = {"워프레임": "ko", "영문명": "en", "플레이 특징": "desc"}


def _rows(ws, colmap):
    header_row = next(r for r in range(1, 6) if any(c.value == "영문명" for c in ws[r]))
    idx = {str(c.value).strip(): c.column for c in ws[header_row] if c.value}
    for r in range(header_row + 1, ws.max_row + 1):
        en = ws.cell(r, idx["영문명"]).value
        if not en:
            continue
        row = {}
        for head, key in colmap.items():
            if head in idx:
                v = ws.cell(r, idx[head]).value
                if isinstance(v, float) and v.is_integer():
                    v = int(v)
                if v not in (None, ""):
                    row[key] = str(v).strip() if not isinstance(v, int) else v
        yield row


def main() -> None:
    weapons_xlsx, frames_xlsx = Path(sys.argv[1]), Path(sys.argv[2])
    items = []
    wb = load_workbook(weapons_xlsx)
    for sheet, slot in WEAPON_SHEETS.items():
        for row in _rows(wb[sheet], WEAPON_COLS):
            items.append({"slot": slot, **row})
    wb = load_workbook(frames_xlsx)
    for row in _rows(wb.worksheets[0], FRAME_COLS):
        items.append({"slot": "warframe", **row})
    data = {"curatedAt": date.today().isoformat(), "items": items}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    counts = {}
    for it in items:
        counts[it["slot"]] = counts.get(it["slot"], 0) + 1
    print(f"{len(items)}개 저장 {counts}: {OUT}")


if __name__ == "__main__":
    main()
