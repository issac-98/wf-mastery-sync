"""성유물 추천 자료 (월드 탭 '성유물 추천', 2.35.0, 설계 design/2026-12-14-relic-picks-teshin.md).

WFInfo(warframestat 이 올려 두는 것) 두 가지를 받아 화면(extra.js rpPicks)에 그대로 넘긴다:
- filtered_items: 성유물마다 부품 6개(rare1·uncommon1·2·common1·2·3)와 볼트 여부
- prices: 프라임 부품 하루 거래 평균값(custom_avg) — 마켓 /top 은 부품마다 불러야 해서 안 씀
휴대폰은 같은 주소를 직접 부른다 (CORS *). 1시간 기억, 못 받으면 예전 것(stale).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request

from . import net, paths

URL_RELICS = "https://api.warframestat.us/wfinfo/filtered_items"
URL_PRICES = "https://api.warframestat.us/wfinfo/prices"
TTL = 3600

_cache: dict = {}
_lock = threading.Lock()


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "wf-mastery-sync", "Accept": "application/json"})
    with net.urlopen(req, timeout=30) as resp:
        return resp.read()


def _parts() -> list:
    try:
        return json.loads((paths.DATA_DIR / "relics.json").read_text(encoding="utf-8"))["parts"]
    except (OSError, ValueError, KeyError):
        return []


def _fresh(fetch) -> dict:
    rel = json.loads(fetch(URL_RELICS))
    relics = rel.get("relics") if isinstance(rel, dict) else None
    if not isinstance(relics, dict) or not all(isinstance(v, dict) for v in relics.values()) or not relics:
        raise ValueError("성유물 자료 모양이 이상합니다")
    try:
        prices = json.loads(fetch(URL_PRICES))
        if not isinstance(prices, list):
            prices = None
    except Exception:  # noqa: BLE001 - 시세만 못 받으면 성유물은 보여 줌
        prices = None
    return {"ok": True, "relics": relics, "prices": prices, "parts": _parts()}


def data(fetch=None, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    with _lock:
        hit = _cache.get("v")
        if hit and now - hit[0] < TTL:
            return hit[1]
        try:
            v = _fresh(fetch or _get)
        except Exception as e:  # noqa: BLE001 - 인터넷·WFInfo 문제
            if hit:
                return {**hit[1], "stale": True}
            return {"ok": False, "message": "성유물 정보를 받지 못했습니다. 잠시 뒤 다시 해 주세요.", "detail": net.describe(e)}
        _cache["v"] = (now, v)
        return v
