"""워프레임 마켓(warframe.market) 바로 열기.

- 아이템 이름(영문) → 마켓 주소: 세트가 있으면 세트, 없으면 설계도·아이템 페이지. 못 찾으면 이름으로 찾기.
- 리벤: 무기 이름 → 리벤 경매 검색 페이지.
- 마켓의 아이템 목록(공개 API)은 하루 동안 저장해 두고 쓴다.
- 시세: 사용자가 [시세 보기]를 누를 때만, 세트·부품마다 /v2/orders/item/<slug>/top (지금 접속 중인 사람의 주문) 한 번씩.
  0.35초 간격, 10분 기억. 휴대폰은 같은 일을 Supabase Edge Function `market-price`가 대신 한다.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request

from . import __version__, net, paths

SITE = "https://warframe.market/ko"
API_ITEMS = ("https://api.warframe.market/v2/items", "https://api.warframe.market/v1/items")
API_RIVENS = ("https://api.warframe.market/v2/riven/weapons", "https://api.warframe.market/v1/riven/items")
TTL = 24 * 3600
_lock = threading.Lock()
_mem: dict[str, tuple[float, dict]] = {}


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": f"wf-mastery-sync/{__version__}", "Accept": "application/json",
                                               "Language": "en"})
    with net.urlopen(req, timeout=15) as r:  # 고정 https 주소
        return json.loads(r.read().decode("utf-8"))


def parse_index(data: dict) -> dict[str, str]:
    """마켓 API 응답(v2 또는 v1) → {영문 이름 소문자: 주소용 이름}"""
    out: dict[str, str] = {}
    rows = data.get("data")
    if rows is None:
        payload = data.get("payload") or {}
        rows = payload.get("items") or []
    for r in rows if isinstance(rows, list) else []:
        slug = r.get("slug") or r.get("url_name")
        name = ((r.get("i18n") or {}).get("en") or {}).get("name") or r.get("item_name") or r.get("name")
        if slug and name:
            out.setdefault(name.strip().lower(), slug)
    return out


def _index(kind: str) -> dict[str, str]:
    urls = API_ITEMS if kind == "items" else API_RIVENS
    with _lock:
        hit = _mem.get(kind)
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
        f = paths.cache_dir() / f"market_{kind}.json"
        try:
            saved = json.loads(f.read_text(encoding="utf-8"))
            if time.time() - saved.get("at", 0) < TTL and saved.get("index"):
                _mem[kind] = (saved["at"], saved["index"])
                return saved["index"]
        except (OSError, ValueError):
            saved = None
        for url in urls:
            try:
                idx = parse_index(_get(url))
            except Exception:  # noqa: BLE001 - 인터넷이 안 되면 검색 페이지로
                continue
            if idx:
                _mem[kind] = (time.time(), idx)
                try:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(json.dumps({"at": time.time(), "index": idx}, ensure_ascii=False), encoding="utf-8")
                except OSError:
                    pass
                return idx
        return (saved or {}).get("index") or {}


def _guess_slug(name: str) -> str:
    s = name.lower().replace("&", "and")
    s = re.sub(r"[’'\".]", "", s)
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def item_url(en: str, index: dict[str, str] | None = None) -> tuple[str, bool]:
    """(주소, 마켓에서 찾았는지)"""
    idx = _index("items") if index is None else index
    n = (en or "").strip().lower()
    for cand in (f"{n} set", f"{n} blueprint", n):
        if cand in idx:
            return f"{SITE}/items/{idx[cand]}", True
    if not n:
        return SITE, False
    return f"{SITE}/items/{_guess_slug(en)}_set" if not idx and n.endswith(" prime") else SITE, False


API_TOP = "https://api.warframe.market/v2/orders/item/{}/top"
PRICE_TTL = 10 * 60
_prices: dict[str, tuple[float, dict]] = {}
_price_lock = threading.Lock()


def parse_top(data: dict) -> dict:
    """/top 응답 → {sell: 가장 싼 판매가, buy: 가장 비싼 구매가} (플래티넘, 없으면 None)"""
    d = data.get("data") or {}
    sells = [o["platinum"] for o in d.get("sell") or [] if isinstance(o.get("platinum"), (int, float))]
    buys = [o["platinum"] for o in d.get("buy") or [] if isinstance(o.get("platinum"), (int, float))]
    return {"sell": min(sells) if sells else None, "buy": max(buys) if buys else None}


def slug_of(en: str, index: dict[str, str]) -> tuple[str, str] | None:
    """(영문 이름, slug) — 세트가 있으면 세트"""
    n = (en or "").strip().lower()
    for cand in (f"{n} set", n, f"{n} blueprint"):
        if cand in index:
            return cand, index[cand]
    return None


def prices(names: list[str], index: dict[str, str] | None = None, fetch=None) -> list[dict]:
    """아이템(+부품) 영문 이름들 → [{en, slug, url, sell, buy}] (마켓에 없는 것은 뺌)"""
    idx = _index("items") if index is None else index
    fetch = fetch or (lambda slug: parse_top(_get(API_TOP.format(slug))))
    out, seen, called = [], set(), 0
    for en in names[:12]:
        hit = slug_of(en, idx)
        if not hit or hit[1] in seen:
            continue
        name, slug = hit
        seen.add(slug)
        with _price_lock:
            cached = _prices.get(slug)
            if cached and time.time() - cached[0] < PRICE_TTL:
                p = cached[1]
            else:
                if called:
                    time.sleep(0.35)  # 마켓 서버 부담 줄이기
                called += 1
                try:
                    p = fetch(slug)
                except Exception:  # noqa: BLE001 - 하나 실패해도 나머지는 보여 줌
                    p = {"sell": None, "buy": None, "error": True}
                else:
                    _prices[slug] = (time.time(), p)
        out.append({"en": name, "slug": slug, "url": f"{SITE}/items/{slug}", **p})
    return out


def prices_by_slug(slugs: list[str], fetch=None) -> dict[str, dict]:
    """slug 들 → {slug: {sell, buy}} (성유물 보상 창, 4개까지 · 10분 기억 · 0.35초 간격)"""
    fetch = fetch or (lambda slug: parse_top(_get(API_TOP.format(slug))))
    out, called = {}, 0
    for slug in list(dict.fromkeys(s for s in slugs if s))[:4]:
        with _price_lock:
            cached = _prices.get(slug)
            if cached and time.time() - cached[0] < PRICE_TTL:
                out[slug] = cached[1]
                continue
            if called:
                time.sleep(0.35)
            called += 1
            try:
                p = fetch(slug)
            except Exception:  # noqa: BLE001
                continue
            _prices[slug] = (time.time(), p)
            out[slug] = p
    return out


def riven_url(weapon_en: str, index: dict[str, str] | None = None) -> tuple[str, bool]:
    idx = _index("rivens") if index is None else index
    slug = idx.get((weapon_en or "").strip().lower())
    if slug:
        q = urllib.parse.urlencode({"type": "riven", "weapon_url_name": slug, "sort_by": "price_asc"})
        return f"{SITE}/auctions/search?{q}", True
    return f"{SITE}/auctions", False


# ---------------------------------------------------------------- 리벤 시세 (2.20.0)
# [리벤 시세]를 누를 때만 /v1/auctions/search (그 무기 리벤 경매, 싼 순) 한 번. 10분 기억.
# 휴대폰은 Edge Function market-price 의 ?riven= 이 같은 일을 한다 (정리 규칙 parse_auctions 와 같게 — 한쪽을 바꾸면 다른 쪽도).
API_AUCTIONS = "https://api.warframe.market/v1/auctions/search?type=riven&sort_by=price_asc&weapon_url_name={}"
RIVEN_PREFIX = ("kuva ", "tenet ", "coda ", "dual coda ", "prisma ", "dex ", "mk1-", "rakta ", "sancti ", "secura ", "synoid ",
                "telos ", "vaykor ", "carmine ", "ceti ", "mara ")
RIVEN_SUFFIX = (" prime", " vandal", " wraith")
ONLINE = ("ingame", "online")
_rivens: dict[str, tuple[float, dict]] = {}


def riven_slug(name: str, index: dict[str, str]) -> str | None:
    """무기 영문 이름 → 리벤 경매 slug. 변형(프라임·쿠바·테넷·반달 등)은 리벤을 같이 쓰는 기본 무기로"""
    n = (name or "").strip().lower()
    if not n:
        return None
    cands = [n]
    base = n
    for s in RIVEN_SUFFIX:
        if base.endswith(s):
            base = base[: -len(s)]
    cands.append(base)
    for p in RIVEN_PREFIX:
        if base.startswith(p):
            cands.append(base[len(p):])
    for c in cands:
        if c in index:
            return index[c]
    return None


def parse_auctions(data: dict, n: int = 5) -> dict:
    """경매 목록 → {total, online, min, median, minAll, minUnrolled, list:[가장 싼 n개 (접속 중 먼저)]}. 가격 = 즉시 구매가 (없으면 시작가)"""
    rows = []
    for a in ((data.get("payload") or {}).get("auctions") or []):
        if not isinstance(a, dict) or a.get("closed") or a.get("private") or a.get("visible") is False:
            continue
        price = a.get("buyout_price") if isinstance(a.get("buyout_price"), (int, float)) else a.get("starting_price")
        if not isinstance(price, (int, float)):
            continue
        it, ow = a.get("item") or {}, a.get("owner") or {}
        rows.append({
            "price": int(price), "bid": a.get("buyout_price") is None, "rerolls": int(it.get("re_rolls") or 0),
            "mr": it.get("mastery_level"), "rank": it.get("mod_rank"), "polarity": it.get("polarity") or "", "name": it.get("name") or "",
            "attrs": [{"s": x.get("url_name", ""), "v": x.get("value"), "pos": bool(x.get("positive"))}
                      for x in it.get("attributes") or [] if isinstance(x, dict)],
            "seller": ow.get("ingame_name") or "", "status": ow.get("status") or "offline", "id": a.get("id") or "",
        })
    rows.sort(key=lambda r: (r["price"], r["id"]))
    on = [r for r in rows if r["status"] in ONLINE]
    ps = [r["price"] for r in on]
    unrolled = [r["price"] for r in rows if r["rerolls"] == 0]
    return {"total": len(rows), "online": len(on), "min": ps[0] if ps else None,
            "median": ps[(len(ps) - 1) // 2] if ps else None, "minAll": rows[0]["price"] if rows else None,
            "minUnrolled": unrolled[0] if unrolled else None, "list": (on + [r for r in rows if r["status"] not in ONLINE])[:n]}


def _riven_attr_names() -> dict:
    try:
        return json.loads((paths.DATA_DIR / "riven_attrs.json").read_text(encoding="utf-8"))["attrs"]
    except (OSError, ValueError, KeyError):
        return {}


def riven_prices(name: str, index: dict[str, str] | None = None, fetch=None) -> dict:
    """무기 영문 이름 → {ok, slug, url, ...parse_auctions}"""
    idx = _index("rivens") if index is None else index
    slug = riven_slug(name, idx)
    if not slug:
        return {"ok": False, "message": "이 무기는 마켓에 리벤 경매가 없습니다."}
    fetch = fetch or (lambda s: _get(API_AUCTIONS.format(urllib.parse.quote(s))))
    with _price_lock:
        hit = _rivens.get(slug)
        if hit and time.time() - hit[0] < PRICE_TTL:
            res = hit[1]
        else:
            res = parse_auctions(fetch(slug))
            _rivens[slug] = (time.time(), res)
    names = _riven_attr_names()
    res = {**res, "list": [{**r, "attrs": [{**a, "n": names.get(a["s"], [a["s"], ""])[0], "u": names.get(a["s"], ["", ""])[1]}
                                           for a in r["attrs"]]} for r in res["list"]]}
    q = urllib.parse.urlencode({"type": "riven", "weapon_url_name": slug, "sort_by": "price_asc"})
    return {"ok": True, "slug": slug, "url": f"{SITE}/auctions/search?{q}", "auctionUrl": f"{SITE}/auction/", **res}
