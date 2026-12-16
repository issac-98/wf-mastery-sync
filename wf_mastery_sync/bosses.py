"""히든 보스(하드모드 보스) · 어콜레이드 글리프 (2.40.0, data/bosses.json — 위키 보고 직접 씀).

- 글리프 체크: 컬렉션 체크(store, collection.json)에 열쇠 'glyph:<보스>:<워프레임>' 의 owned — 여러 PC·휴대폰과 그대로 맞춰짐.
- 게임 기록: 보스마다 아너리아(글리프 6개 모으기, `hon`)의 도전 과제 진행도 = 모은 글리프 수 (어느 워프레임인지는 안 나옴).
- 화면(모은 수·글리프 표시)은 PC data/web/codex.js ↔ 휴대폰 docs/app.js 의 '히든 보스' 블록 (글자 그대로 같음).
"""
from __future__ import annotations

import json

from . import paths

PREFIX = "glyph:"
_items: list[dict] | None = None


def load() -> list[dict]:
    global _items
    if _items is None:
        try:
            _items = json.loads((paths.DATA_DIR / "bosses.json").read_text(encoding="utf-8"))["bosses"]
        except (OSError, ValueError, KeyError):
            _items = []
    return _items


def view(flags: dict[str, dict], hon_rows: list[dict]) -> dict:
    """/api/bosses: {bosses, owned: {체크한 글리프 열쇠: True}, prog: {보스 id: 게임 기록 글리프 수 | None}}"""
    prog = {r["id"]: r.get("prog") for r in hon_rows}
    return {"bosses": load(),
            "owned": {k: True for k, v in flags.items() if k.startswith(PREFIX) and v.get("owned")},
            "prog": {b["id"]: prog.get(b["hon"]) for b in load()}}
