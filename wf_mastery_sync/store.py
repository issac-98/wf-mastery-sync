"""내 체크 기록 (보유·프라임 보유·헬민스 흡수·랭크40 확인).

%APPDATA%\\wf-mastery-sync\\collection.json 에 저장한다. 마스터리 완료는 프로필에서 계산하므로 저장하지 않는다.
항목마다 바꾼 시각 "t"(ms)를 남긴다 — 여러 PC의 체크를 맞출 때 더 나중에 바꾼 쪽을 쓰려고.
체크를 다 끄면 항목을 지우지 않고 {"t": ...}만 남긴다 (끈 것도 다른 PC로 전해지게).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import paths

FIELDS = ("owned", "primeOwned", "helminth", "rank40")
_lock = threading.Lock()
on_change: list = []  # 바뀌면 부를 함수들 (클라우드 동기화)


def _now() -> int:
    return int(time.time() * 1000)


def _changed() -> None:
    for fn in list(on_change):
        try:
            fn()
        except Exception:  # noqa: BLE001 - 알림 실패가 저장을 막으면 안 됨
            pass


def _file() -> Path:
    return paths.user_dir() / "collection.json"


def load() -> dict[str, dict]:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return {k: v for k, v in data.get("flags", {}).items() if isinstance(v, dict)}
    except (OSError, ValueError):
        return {}


def _save(flags: dict[str, dict]) -> None:
    f = _file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": 1, "flags": flags}, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(f)


def set_flag(key: str, field: str, value: bool) -> dict:
    if field not in FIELDS:
        raise ValueError(f"알 수 없는 항목: {field}")
    with _lock:
        flags = load()
        entry = flags.setdefault(key, {})
        if value:
            entry[field] = True
        else:
            entry.pop(field, None)
        entry["t"] = _now()
        _save(flags)
        out = {k: v for k, v in flags.get(key, {}).items() if k != "t"}
    _changed()
    return out


def merge(updates: dict[str, dict]) -> int:
    """여러 항목을 한 번에 켠다 (가져오기용). 켜진 칸 수를 돌려준다."""
    count = 0
    with _lock:
        flags = load()
        for key, fields in updates.items():
            entry = flags.setdefault(key, {})
            for field, value in fields.items():
                if field in FIELDS and value and not entry.get(field):
                    entry[field] = True
                    entry["t"] = _now()
                    count += 1
        _save(flags)
    if count:
        _changed()
    return count


def merge_flags(a: dict[str, dict], b: dict[str, dict]) -> dict[str, dict]:
    """두 PC의 체크 합치기: 항목마다 더 나중에 바꾼 쪽. 시각이 같으면(예전 기록) 켜진 칸을 모두 켬."""
    out = {}
    for key in set(a) | set(b):
        x, y = a.get(key), b.get(key)
        if x is None or y is None:
            out[key] = dict(x or y)
            continue
        tx, ty = int(x.get("t") or 0), int(y.get("t") or 0)
        if tx != ty:
            out[key] = dict(x if tx > ty else y)
        else:
            out[key] = {**{f: True for f in FIELDS if x.get(f) or y.get(f)}, **({"t": tx} if tx else {})}
    return out


def merge_remote(remote: dict[str, dict] | None) -> tuple[dict[str, dict], bool]:
    """(동기화) 다른 PC에서 온 체크와 합쳐 저장. (합친 것, 이 PC 것이 바뀌었는지). 알림은 보내지 않음."""
    with _lock:
        local = load()
        merged = merge_flags(local, {k: v for k, v in (remote or {}).items() if isinstance(v, dict)})
        changed = merged != local
        if changed:
            _save(merged)
        return merged, changed


# ---------------------------------------------------------------- 엑셀에서 가져오기

def import_excel(path: Path) -> dict:
    """예전 엑셀 체크리스트(무기·워프레임)에서 'O' 표시를 가져온다."""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    updates: dict[str, dict] = {}
    sheets = 0
    try:
        for ws in wb.worksheets:
            rows = ws.iter_rows(min_row=1, max_row=min(ws.max_row or 0, 2000), values_only=True)
            header, idx = None, {}
            for row in rows:
                if header is None:
                    if row and "영문명" in [str(c).strip() if c else "" for c in row]:
                        header = [str(c).strip() if c else "" for c in row]
                        idx = {h: i for i, h in enumerate(header) if h}
                        sheets += 1
                    continue
                en = row[idx["영문명"]] if idx["영문명"] < len(row) else None
                if not en:
                    continue
                key = str(en).strip().lower()

                def is_o(col: str) -> bool:
                    i = idx.get(col)
                    return i is not None and i < len(row) and str(row[i] or "").strip().upper() == "O"

                fields = {}
                if is_o("보유") or is_o("워프레임 보유"):
                    fields["owned"] = True
                if is_o("프라임 보유"):
                    fields["primeOwned"] = True
                if is_o("헬민스 흡수"):
                    fields["helminth"] = True
                if is_o("마스터리 완료"):
                    fields["masteredMark"] = True
                if fields:
                    updates.setdefault(key, {}).update(fields)
    finally:
        wb.close()
    return {"sheets": sheets, "updates": updates}
