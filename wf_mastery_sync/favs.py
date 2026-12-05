"""빌드·글 즐겨찾기 (2.20.0).

{글 id: {"on": bool, "t": ms}} — 끈 것도 t 와 함께 남겨 두고(다른 기기에 '껐음'을 알리려고), 글마다 t 가 더 나중 것이 이김.
같은 규칙: 휴대폰 docs/app.js 의 favMerge. 여러 PC에서 쓰기를 켰으면 내 저장 공간(user_data.favs)으로 PC·휴대폰이 맞춘다.
"""
from __future__ import annotations

import json
import re
import threading
import time

from . import paths

MAX = 500                      # 기록 수 (넘으면 오래된 '끈 것'부터 지움)
OFF_KEEP = 90 * 86400_000      # 끈 기록 보관 기간
_UUID = re.compile(r"^[0-9a-f-]{36}$", re.I)
_lock = threading.Lock()
on_change: list = []           # 바뀌면 부를 함수들 (클라우드 맞추기)


def now_ms() -> int:
    return int(time.time() * 1000)


def clean(d, now: int | None = None) -> dict:
    now = now or now_ms()
    out: dict[str, dict] = {}
    if isinstance(d, dict):
        for k, v in d.items():
            if not isinstance(k, str) or not _UUID.match(k) or not isinstance(v, dict):
                continue
            try:
                t = max(0, int(v.get("t") or 0))
            except (TypeError, ValueError):
                t = 0
            on = v.get("on") is True
            if not on and now - t > OFF_KEEP:
                continue
            out[k.lower()] = {"on": on, "t": t}
    if len(out) > MAX:  # 켠 것 먼저, 그다음 최근 것
        keep = sorted(out.items(), key=lambda kv: (not kv[1]["on"], -kv[1]["t"], kv[0]))[:MAX]
        out = dict(keep)
    return out


def merge(a, b, now: int | None = None) -> dict:
    a, b = clean(a, now), clean(b, now)
    out = dict(a)
    for k, y in b.items():
        x = out.get(k)
        if x is None or y["t"] > x["t"]:
            out[k] = y
        elif y["t"] == x["t"] and y["on"] and not x["on"]:
            out[k] = y
    return clean(out, now)


def _file():
    return paths.user_dir() / "favs.json"


def load() -> dict:
    try:
        return clean(json.loads(_file().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    f = _file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def ids() -> list[str]:
    """켠 것 (최근에 켠 것부터)"""
    return [k for k, v in sorted(load().items(), key=lambda kv: -kv[1]["t"]) if v["on"]]


def set_fav(post_id: str, on: bool) -> list[str]:
    post_id = str(post_id or "").lower()
    if not _UUID.match(post_id):
        raise ValueError("글 번호가 올바르지 않습니다")
    with _lock:
        d = load()
        d[post_id] = {"on": bool(on), "t": max(now_ms(), d.get(post_id, {}).get("t", 0) + 1)}
        _save(clean(d))
    for fn in list(on_change):
        try:
            fn()
        except Exception:  # noqa: BLE001 - 맞추기 알림 실패가 저장을 막으면 안 됨
            pass
    return ids()


def merge_remote(remote) -> dict:
    """(동기화) 서버 것과 합쳐 저장. 합친 것"""
    with _lock:
        local = load()
        m = merge(local, remote) if isinstance(remote, dict) else local
        if m != local:
            _save(m)
        return m
