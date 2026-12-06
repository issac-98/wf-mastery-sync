"""아너리아(칭호) 체크리스트 (data/honoria.json, tools/build_honoria.py).

- 자동 체크: 게임 동기화(공식 프로필)의 도전 과제 진행도·MR 로 확실한 것만.
    mr 이 있으면 MR ≥ mr, need 가 있으면 ch 중 하나라도 진행도 ≥ need. need 가 없으면(목표를 모름) 자동 체크 안 함.
    휴대폰 docs/app.js honAuto 와 같은 규칙.
- 직접 체크: 컬렉션 체크(store, collection.json)에 열쇠 'honoria:<id>' 의 owned 로 — 여러 PC·휴대폰과 그대로 맞춰짐
  (예전 버전도 모르는 열쇠를 지우지 않음).
- 상점에서 사는 것(로스·헌하우 등)은 공식 프로필에 안 나와서 직접 체크만 된다.
"""
from __future__ import annotations

import json

from . import paths

PREFIX = "honoria:"
_items: list[dict] | None = None


def load() -> list[dict]:
    global _items
    if _items is None:
        try:
            _items = json.loads((paths.DATA_DIR / "honoria.json").read_text(encoding="utf-8"))["items"]
        except (OSError, ValueError, KeyError):
            _items = []
    return _items


def progress(challenges: dict | None) -> dict[str, int]:
    """프로필의 도전 과제 진행도 중 아너리아에 쓰는 것만 (휴대폰용 snapshot.hon)"""
    names = {c for it in load() for c in it.get("ch", [])}
    return {k: int(v) for k, v in (challenges or {}).items() if k in names and isinstance(v, (int, float))}


def auto(it: dict, hon: dict, mr) -> bool:
    if it.get("mr"):
        return isinstance(mr, (int, float)) and mr >= it["mr"]
    need = it.get("need")
    return bool(need) and any(int(hon.get(c) or 0) >= need for c in it.get("ch", []))


def rows(flags: dict[str, dict], hon: dict | None, mr, hide_founder: bool = False) -> list[dict]:
    hon = hon or {}
    out = []
    for it in load():
        key = PREFIX + it["id"]
        ps = [int(hon[c]) for c in it.get("ch", []) if c in hon]
        out.append({**it, "key": key, "auto": auto(it, hon, mr), "owned": bool(flags.get(key, {}).get("owned")),
                    "prog": max(ps) if ps else None, "founder": bool(it.get("founder")) and hide_founder})
    return out


def done_keys(hrows: list[dict]) -> set[str]:
    return {r["key"] for r in hrows if r["auto"] or r["owned"]}


def summary(hrows: list[dict]) -> dict:
    shown = [r for r in hrows if not r.get("founder")]
    return {"total": len(shown), "done": sum(1 for r in shown if r["auto"] or r["owned"])}
