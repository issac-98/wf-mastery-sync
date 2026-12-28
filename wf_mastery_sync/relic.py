"""성유물 보상 화면 읽기: 보상 카드(1~4명) 이름을 읽어 시세·두캇·마스터 필요를 보여 준다.

- 게임 화면을 찍어서 글자만 읽는다 (ocr.py). 게임 파일·메모리·입력은 건드리지 않는다.
- 이름 표 = data/relics.json (tools/build_relics.py: 게임 공식 한국어 이름 + 영문 이름, 두캇, 마켓 slug, 컬렉션 열쇠).
- 카드 나누기: 화면 가운데 띠의 낱말을 왼쪽부터 늘어놓고, 이어진 낱말 묶음마다 이름 표와 맞춰 본 점수의 합이
  가장 큰 나누기를 고른다 → 사람 수(카드 1~4장)나 UI 크기를 미리 몰라도 된다. 두 줄로 꺾인 이름도 x 가 겹쳐서 한 묶음.
- 잘 안 읽히면 창의 [신고] → 찍은 화면·읽은 글자·맞춘 결과가 버그 신고로 (읽는 범위·고칠 표를 다음 버전에서 고침).
"""
from __future__ import annotations

import json
import re
import threading
import time
from difflib import SequenceMatcher
from functools import lru_cache

from . import ocr, paths

MAX_CARDS = 4
MIN_SCORE = 0.62     # 이보다 낮게 맞으면 카드로 안 침
# 화면에서 읽는 띠 (화면 비율): WFInfo 기준 1920×1080 보상 칸 = 가운데 너비 968, 위 316 ~ 높이 235 → 넉넉하게
BAND = (0.18, 0.24, 0.82, 0.66)


# 한국어 OCR 이 한글 자모를 비슷한 한자·기호로 읽는 것 (예: 스트링 → '人 리')
_LOOK = str.maketrans({"人": "ㅅ", "入": "ㅅ", "一": "ㅡ", "工": "ㅗ", "口": "ㅁ", "ロ": "ㅁ", "己": "ㄹ", "乙": "ㄹ",
                       "L": "l", "|": "l"})


# 한글 사이에 섞인 영문·숫자 = 자모를 잘못 읽은 것 (애 → '0H'·'OH': ㅇ → O·0, ㅐ → H)
_MIX = str.maketrans({"O": "ㅇ", "0": "ㅇ", "o": "ㅇ", "H": "ㅐ"})


_HANGUL = re.compile(r"[ㄱ-ㅣ]")


def _norm(s: str) -> str:
    s = (s or "").translate(_LOOK)
    if re.search(r"[가-힣]", s):
        s = s.translate(_MIX)
    return re.sub(r"[^0-9a-z가-힣ㄱ-ㅣ]", "", s.lower())


_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_JONG = " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"


def _jamo(s: str) -> str:
    """한글 글자를 자모로 풀기 (새/섀, 게/계처럼 한 획 틀린 글자도 거의 맞게)"""
    out = []
    for ch in s:
        o = ord(ch) - 0xAC00
        if 0 <= o < 11172:
            out.append(_CHO[o // 588] + _JUNG[o % 588 // 28] + (_JONG[o % 28] if o % 28 else ""))
        else:
            out.append(ch)
    return "".join(out)


def _key(s: str) -> str:
    return _jamo(_norm(s))


@lru_cache(maxsize=1)
def table() -> list[dict]:
    d = json.loads((paths.DATA_DIR / "relics.json").read_text(encoding="utf-8"))
    out = []
    for ko, en, duc, slug, key, prime in d["parts"]:
        out.append({"ko": ko, "en": en, "ducats": duc, "slug": slug, "key": key, "prime": bool(prime),
                    "n": [x for x in {_key(ko), _key(en)} if x]})
    return out


def _grams(s: str) -> set[str]:
    return {s[i:i + 3] for i in range(len(s) - 2)} or {s}


@lru_cache(maxsize=1)
def _index() -> tuple[dict, list]:
    """두 글자 묶음 → 후보 번호 (빨리 추리기)"""
    idx: dict[str, set[int]] = {}
    flat = []
    for i, p in enumerate(table()):
        for n in p["n"]:
            j = len(flat)
            flat.append((i, n))
            for g in _grams(n):
                idx.setdefault(g, set()).add(j)
    return idx, flat


@lru_cache(maxsize=1)
def _vocab() -> set[str]:
    out = set()
    for p in table():
        for name in (p["ko"], p["en"]):
            out.update(_key(w) for w in name.split() if _key(w))
    return out


def score(text: str, name: str) -> float:
    """읽은 글자(text, 자모)가 이름(name, 자모)인 정도 0~1 (같은 자모 수 × 2 / 두 길이 합)"""
    if not text or not name:
        return 0.0
    m = sum(b.size for b in SequenceMatcher(None, name, text, autojunk=False).get_matching_blocks())
    return 2 * m / (len(name) + len(text))


def match(text: str) -> tuple[dict | None, float]:
    """읽은 글자 → (가장 맞는 부품, 점수)"""
    t = _key(text)
    if len(t) < 3:
        return None, 0.0
    idx, flat = _index()
    hits: dict[int, int] = {}
    for g in _grams(t):
        for j in idx.get(g, ()):
            hits[j] = hits.get(j, 0) + 1
    best, bs = None, 0.0
    for j in sorted(hits, key=hits.get, reverse=True)[:40]:
        i, n = flat[j]
        s = score(t, n)
        if s > bs or (s == bs and best is not None and len(n) > max(len(x) for x in best["n"])):
            best, bs = table()[i], s
    return best, round(bs, 3)


def _holes(text: str) -> str:
    """읽은 글자 → 자모, 못 알아본 글자(한자·기호·영문 조각)는 '?' 하나로 (버리지 않고 '모르는 글자'로 둠)"""
    out = ""
    for ch in _jamo((text or "").translate(_LOOK)):
        if "ㄱ" <= ch <= "ㅣ":
            out += ch
        elif not ch.isspace() and not out.endswith("?"):
            out += "?"
    return out


def _cost(text: str, name: str) -> float:
    """읽은 글자(_holes)를 이름(자모)으로 고치는 값 — '?' 는 이름의 몇 글자든 싸게 대신한다 (0 = 똑같음)"""
    prev = [float(j) for j in range(len(name) + 1)]
    for a in text:
        hole = a == "?"
        cur = [prev[0] + (0.5 if hole else 1.0)]
        for j, b in enumerate(name, 1):
            if hole:
                cur.append(min(prev[j] + 0.5, prev[j - 1] + 0.3, cur[j - 1] + 0.3))
            else:
                cur.append(min(prev[j] + 1.0, prev[j - 1] + (a != b), cur[j - 1] + 1.0))
        prev = cur
    return prev[-1]


_PRIME = _jamo("프라임")


def _has_head(h: str) -> bool:
    """앞 이름 + '프라임'이 다 있는 읽기인지 ('-프라임 새시 설계도'·'새시 설계도'만 읽힌 것은 어느 워프레임인지 모름)"""
    n = len(_PRIME)
    return any(SequenceMatcher(None, h[i:i + n], _PRIME).ratio() >= 0.75 for i in range(3, len(h) - n + 1))


def vote(texts: list[str]) -> tuple[dict | None, float]:
    """같은 카드를 여러 번 읽은 글자들 → (모두에 가장 잘 맞는 부품, 점수). 앞 이름을 통째로 놓친 읽기는 뺀다."""
    reads = []
    for t in dict.fromkeys(texts):
        h = _holes(t)
        if _has_head(h):
            reads.append((t, h))
    if not reads:
        return None, 0.0
    idx, flat = _index()
    cand: set[int] = set()
    for t, _ in reads:
        hits: dict[int, int] = {}
        for g in _grams(_key(t)):
            for j in idx.get(g, ()):
                hits[j] = hits.get(j, 0) + 1
        cand.update(sorted(hits, key=hits.get, reverse=True)[:40])
    best, bc = None, 0.0
    for j in sorted(cand):
        i, n = flat[j]
        if not _HANGUL.search(n):
            continue
        c = sum(_cost(h, n) for _, h in reads) / len(n) ** 0.5
        if best is None or c < bc:
            best, bc = (i, n), c
    if best is None:
        return None, 0.0
    return table()[best[0]], round(max(score(_key(t), best[1]) for t, _ in reads), 3)


def head_sure(text: str, part: dict | None) -> bool:
    """앞 이름(프라임 앞)까지 맞는지 — '라우타 프라임 리시버'가 '바자 프라임 리시버'에 뒷부분만 맞은 것 가려내기 (표에 없는 새 프라임)"""
    ko = (part or {}).get("ko") or ""
    if " 프라임" not in ko or not re.search(r"[가-힣]", text or ""):
        return True
    head = _key(ko.split(" 프라임")[0])
    got = _key(text)[:len(head) + 2]
    m = sum(b.size for b in SequenceMatcher(None, head, got, autojunk=False).get_matching_blocks())
    return m / len(head) >= 0.75


@lru_cache(maxsize=4096)
def _word_ok(t: str) -> bool:
    """이름에 나올 만한 낱말인지 (위쪽 제목·숫자 같은 것 빼기)"""
    if not _norm(t) or _norm(t).isdigit():
        return False
    t = _key(t)
    voc = _vocab()
    if t in voc:
        return True
    if len(t) <= 3 and any(t in v for v in voc):  # 깨져서 한두 자모만 읽힌 조각
        return True
    if len(t) > 40:
        return False
    for v in voc:
        if abs(len(v) - len(t)) <= max(2, len(t) // 2):
            m = SequenceMatcher(None, t, v)
            if m.real_quick_ratio() >= 0.6 and m.quick_ratio() >= 0.6 and m.ratio() >= 0.6:
                return True
    return False


def words_in(lines: list[dict], width: int, height: int, band=BAND) -> list[dict]:
    x0, y0, x1, y1 = band[0] * width, band[1] * height, band[2] * width, band[3] * height
    out = []
    for ln in lines:
        for w in ln.get("words") or [{k: ln[k] for k in ("text", "x", "y", "w", "h")}]:
            cx, cy = w["x"] + w["w"] / 2, w["y"] + w["h"] / 2
            if x0 <= cx <= x1 and y0 <= cy <= y1 and _word_ok(w["text"]):
                out.append(w)
    return out


def _columns(words: list[dict]) -> list[list[dict]]:
    """x 가 겹치는 낱말끼리 한 기둥 (두 줄로 꺾인 이름) → 왼쪽부터"""
    cols: list[list] = []
    for w in sorted(words, key=lambda w: w["x"]):
        a, b = w["x"], w["x"] + w["w"]
        if cols and a < cols[-1][1] - 2:
            cols[-1][1] = max(cols[-1][1], b)
            cols[-1][2].append(w)
        else:
            cols.append([a, b, [w]])
    return [c[2] for c in cols]


def _text(ws: list[dict]) -> str:
    """낱말 → 줄 순서(위 → 아래, 왼 → 오른)로 이은 글"""
    ws = sorted(ws, key=lambda w: (w["y"], w["x"]))
    rows: list[list[dict]] = []
    for w in ws:
        if rows and abs(w["y"] - rows[-1][0]["y"]) < max(6, w["h"] * 0.6):
            rows[-1].append(w)
        else:
            rows.append([w])
    return " ".join(" ".join(x["text"] for x in sorted(r, key=lambda x: x["x"])) for r in rows)


def split_cards(words: list[dict]) -> list[dict]:
    """낱말 → 카드 [{part, score, text, x}] (왼쪽부터, 1~4장). 이어진 기둥 묶음마다 맞춰 본 점수 합이 가장 큰 나누기."""
    cols = _columns(words)
    n = len(cols)
    if not n:
        return []
    memo: dict[tuple[int, int], tuple] = {}

    def seg(i: int, j: int) -> tuple:
        if (i, j) not in memo:
            ws = [w for c in cols[i:j] for w in c]
            t = _text(ws)
            p, s = match(t)
            box = (min(w["x"] for w in ws), min(w["y"] for w in ws), max(w["x"] + w["w"] for w in ws), max(w["y"] + w["h"] for w in ws))
            memo[(i, j)] = (p, s, t, box, sorted(w["h"] for w in ws)[len(ws) // 2])
        return memo[(i, j)]

    # best[i][k] = cols[i:] 을 카드 k 장 이하로 나눴을 때 (점수, 나누기)
    span = 10
    best: list[dict] = [dict() for _ in range(n + 1)]
    for k in range(MAX_CARDS + 1):
        best[n][k] = (0.0, [])
    for i in range(n - 1, -1, -1):
        for k in range(MAX_CARDS + 1):
            cand = (best[i + 1][k][0], best[i + 1][k][1])  # 이 기둥은 버림 (잡글)
            if k:
                for j in range(i + 1, min(n, i + span) + 1):
                    p, s, t, *_ = seg(i, j)
                    if p is None or s < MIN_SCORE:
                        continue
                    # 맞은 정도 × 글자 수: 이름 일부만 카드로 떼어 내거나 잡글을 붙이면 손해
                    v = (s - 0.5) * len(_key(t)) + best[j][k - 1][0]
                    if v > cand[0]:
                        cand = (v, [(i, j)] + best[j][k - 1][1])
            best[i][k] = cand
    out = []
    for i, j in best[0][MAX_CARDS][1]:
        p, s, t, box, lh = seg(i, j)
        out.append({"part": p, "score": s, "text": t, "x": (box[0] + box[2]) / 2, "box": box, "lh": lh})
    return out


def name_rows(words: list[dict]) -> list[dict]:
    """이름 줄만 남기기: 이름 낱말이 가장 많은 줄 + 그 위아래로 붙은 줄 (꺾인 이름 2~3줄) — 위쪽 제목·소유 개수 같은 것 빼기"""
    if not words:
        return []
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: w["y"] + w["h"] / 2):
        c = w["y"] + w["h"] / 2
        if rows and abs(c - (rows[-1][-1]["y"] + rows[-1][-1]["h"] / 2)) < max(4, w["h"] * 0.5):
            rows[-1].append(w)
        else:
            rows.append([w])
    voc = _vocab()
    good = [sum(1 for w in r if _key(w["text"]) in voc) for r in rows]
    top = max(range(len(rows)), key=lambda i: (good[i], len(rows[i])))
    keep = {top}
    h = sorted(w["h"] for w in rows[top])[len(rows[top]) // 2]
    for step in (-1, 1):  # 위아래로 줄 간격(글자 높이의 2배 이내)이 이어지는 줄
        i = top
        while 0 <= i + step < len(rows):
            a, b = rows[i], rows[i + step]
            gap = abs((b[0]["y"] + b[0]["h"] / 2) - (a[0]["y"] + a[0]["h"] / 2))
            if gap > h * 2.0 or len(keep) >= 3:
                break
            i += step
            keep.add(i)
    return [w for i in sorted(keep) for w in rows[i]]


def parse_screen(lines: list[dict], width: int, height: int) -> list[dict]:
    return split_cards(name_rows(words_in(lines, width, height)))


# ---------------------------------------------------------------------- 읽기 + 결과 정리
def _found(cards: list[dict]) -> float:
    return sum(c["score"] for c in cards)


def read(img=None) -> dict:
    """화면을 찍어 보상 카드를 읽는다 → {ok, cards:[…], lines, size} (진단 파일도 남김)"""
    img = img if img is not None else ocr.capture()
    w, h = img.width, img.height
    box = (BAND[0] * w, BAND[1] * h, BAND[2] * w, BAND[3] * h)
    scale = 2.0 if h <= 1440 else 1.5
    reads = ocr.read_box(img, box, scale=scale, both=True)
    best, used = [], []
    for lines in reads:
        cards = parse_screen(lines, w, h)
        if _found(cards) > _found(best):
            best, used = cards, lines
    good = [c for c in best if c["score"] >= 0.97]
    if len(good) < len(best):
        inside = [x for ln in used for x in (ln.get("words") or [])
                  if any(c["box"][0] - 2 <= x["x"] <= c["box"][2] and c["box"][1] - 2 <= x["y"] <= c["box"][3] for c in good or best)]
        ink = ocr.ink_color(img, inside)
        for c, r in [(c, _reread(img, c, best, ink)) for c in best if c["score"] < 0.97]:
            if r:
                c.update(r, again=True)
    for c in best:
        c["sure"] = c["score"] >= 0.85 and head_sure(c["text"], c["part"])
    try:
        d = ocr.debug_dir()
        small = img.copy()
        small.thumbnail((1600, 1600))
        small.save(d / "last_capture.jpg", quality=80)
        (d / "last_ocr.json").write_text(json.dumps({"kind": "relic", "size": [w, h], "box": box,
                                                     "reads": reads, "cards": [{**c, "part": (c["part"] or {}).get("en")} for c in best]},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return {"ok": bool(best), "cards": best, "lineCount": len(used), "size": [w, h]}


def _with_broken(ws: list[dict], lines: list[dict]) -> list[dict]:
    """이름 줄에 나란히 있는 깨진 낱말도 넣기 ('하이드남℃但 프라임') — 앞부분은 맞게 읽혀서 어느 이름인지 고를 때 쓴다"""
    out = list(ws)
    for w in (w for ln in lines for w in (ln.get("words") or [])):
        if any(w is x for x in ws) or not re.search(r"[가-힣]", w["text"]):
            continue
        mid = w["y"] + w["h"] / 2
        if any(abs(mid - (x["y"] + x["h"] / 2)) < x["h"] * 0.5 and w["h"] < x["h"] * 2 for x in ws):
            out.append(w)
    return out


def _place(c: dict, cards: list[dict], lh: float) -> tuple[float, float]:
    """(카드 가운데 x, 카드 사이) — 첫 낱말을 놓친 카드는 읽은 글자의 가운데가 한쪽으로 치우쳐서, 잘 읽힌 카드에서 간격만큼 센 자리로 맞춘다"""
    xs = sorted(x["x"] for x in cards)
    gaps = sorted(b - a for a, b in zip(xs, xs[1:]))
    if not gaps:
        return c["x"], lh * 11  # 1장이면 글자 높이로 짐작
    pitch = gaps[len(gaps) // 2]
    good = [x["x"] for x in cards if x["score"] >= 0.97]
    if len(good) > 1:
        d = max(good) - min(good)
        pitch = d / max(1, round(d / pitch))
    if good:
        g = min(good, key=lambda x: abs(x - c["x"]))
        return g + round((c["x"] - g) / pitch) * pitch, pitch
    return c["x"], pitch


def _reread(img, c: dict, cards: list[dict], ink=None) -> dict | None:
    """덜 맞은 카드는 그 카드 이름 자리만 잘라 크게 다시 읽기 (짧은 낱말 '웜'·두 번째 줄을 통째로 놓치는 일이 있음).
    딱 맞게 읽힌 것이 없으면 글자색만 남긴 그림으로도 읽고, 읽은 것을 모두 모아 고른다(vote)."""
    lh = c.get("lh") or 20
    cx, pitch = _place(c, cards, lh)
    x0, y0, x1, y1 = c["box"]
    box = (min(x0, cx - pitch * 0.48), y0 - lh * 1.6, max(x1, cx + pitch * 0.48), y1 + lh * 2.2)
    best = {"part": c["part"], "score": c["score"], "text": c["text"]}
    texts = [c["text"]]
    for color in (None, ink) if ink else (None,):
        for sc in (4.0, 2.5):  # 크기에 따라 읽는 낱말이 달라짐 (3배에선 '웜'을 놓친 적 있음)
            try:
                reads = ocr.read_box(img, box, scale=sc, both=True, ink=color)
            except ocr.OcrError:
                return None
            for lines in reads:
                ws = name_rows([w for ln in lines for w in (ln.get("words") or []) if _word_ok(w["text"])])
                if not ws:
                    continue
                t = _text(ws)
                texts.append(_text(_with_broken(ws, lines)))
                p, s = match(t)
                if p and s > best["score"]:
                    best = {"part": p, "score": s, "text": t}
        if best["score"] >= 0.97:
            return best
    p, s = vote(texts)
    if p and s >= MIN_SCORE and p is not best["part"]:
        near = max(texts, key=lambda t: score(_key(t), _key(p["ko"])))
        best = {"part": p, "score": s, "text": near}
    best["reads"] = texts  # 신고 기록(last_ocr.json)에 남김
    return best


def card_view(c: dict, price: dict | None, need: dict | None) -> dict:
    p = c["part"] or {}
    return {"ko": p.get("ko", ""), "en": p.get("en", ""), "ducats": p.get("ducats", 0), "slug": p.get("slug", ""),
            "sell": (price or {}).get("sell"), "buy": (price or {}).get("buy"), "score": c["score"], "text": c["text"],
            "sure": c.get("sure", c["score"] >= 0.85), "need": need}


def best_pick(cards: list[dict]) -> int | None:
    """고를 것: 플래티넘 판매가가 가장 높은 것 (같으면 두캇) — 값이 하나도 없으면 두캇"""
    if not cards:
        return None
    key = lambda i: ((cards[i].get("sell") or 0), cards[i].get("ducats") or 0)  # noqa: E731
    i = max(range(len(cards)), key=key)
    return i if key(i) > (0, 0) else None


class RelicSession:
    """게임 위 '성유물 보상' 창 + F9 (리벤 판정 창과 같은 단축키를 나눠 씀 — 나중에 연 창이 받음)"""

    def __init__(self, hotkeys=None, prices=None, need=None) -> None:
        self.hotkeys = hotkeys
        self.prices = prices          # slug 목록 → {slug: {sell, buy}} (서버가 넣음, 마켓)
        self.need = need              # 부품 → {m: todo|prog|done, rank} | None (서버가 넣음, 내 컬렉션)
        self.reporter = None          # (글) -> (알림 글, 오류?) — 서버가 넣어 줌
        self.overlay = None
        self.last: dict | None = None
        self.notice: tuple[str, bool] | None = None
        self.reading = False
        self.lock = threading.Lock()
        self.pos = None

    def state(self) -> dict:
        ok, why = ocr.available()
        return {"overlay": bool(self.overlay and self.overlay.running), "hotkey": bool(self.overlay and self.overlay.hotkey_ok),
                "ocr": {"ok": ok, "message": why}, "last": self.last, "reading": self.reading}

    def read_screen(self) -> dict:
        with self.lock:
            if self.reading:
                return {"ok": False, "message": "이미 읽는 중입니다."}
            self.reading = True
        self.notice = None
        self._push(status="화면 읽는 중…")
        try:
            img = ocr.capture()
            if self.overlay and self.overlay.geom:  # 우리 창은 가리고
                from PIL import ImageDraw
                x, y, w, h = self.overlay.geom
                ImageDraw.Draw(img).rectangle([x - 4, y - 4, x + w + 4, y + h + 4], fill=(0, 0, 0))
            r = read(img)
            cards = r["cards"]
            prices = {}
            if cards and self.prices:
                try:
                    prices = self.prices([c["part"]["slug"] for c in cards if c["part"].get("slug")]) or {}
                except Exception:  # noqa: BLE001 - 시세를 못 받아도 이름·두캇은 보여 줌
                    prices = {}
            view = [card_view(c, prices.get(c["part"].get("slug")), self.need(c["part"]) if self.need else None) for c in cards]
            res = {"ok": bool(view), "cards": view, "best": best_pick(view), "at": time.time(), "lineCount": r["lineCount"],
                   "priceError": bool(cards) and not prices and any(c["part"].get("slug") for c in cards)}
            if not view:
                res["message"] = "보상 카드를 찾지 못했습니다. 보상을 고르는 화면이 보일 때 눌러 주세요."
        except ocr.OcrError as e:
            res = {"ok": False, "cards": [], "message": str(e), "at": time.time()}
        finally:
            self.reading = False
        self.last = res
        self._push()
        return res

    def report_note(self) -> str:
        out = ["성유물 보상 읽기가 이상합니다 (보상 창에서 신고)"]
        last = self.last or {}
        if not last:
            out.append("아직 읽은 결과 없음")
        elif not last.get("ok"):
            out.append(f"읽기 결과: {last.get('message', '')}")
        for i, c in enumerate(last.get("cards") or []):
            out.append(f"[카드 {i + 1}] 읽은 글자 '{c.get('text', '')}' → {c.get('ko') or '?'} ({c.get('score')})")
        out.append("(찍은 화면 = 사진, 읽은 글자 전부 = last_ocr.json)")
        return "\n".join(out)[:1500]

    def report(self) -> None:
        if not self.reporter:
            return
        self.notice = ("버그 신고를 올리는 중…", False)
        self._push()
        try:
            self.notice = self.reporter(self.report_note())
        except Exception as e:  # noqa: BLE001
            self.notice = (f"신고하지 못했습니다: {e}", True)
        self._push()

    def _payload(self, status: str | None = None) -> dict:
        p = {"pos": self.pos}
        if self.notice:
            p["notice"], p["noticeError"] = self.notice
        last = self.last or {}
        if status:
            p["status"] = status
        elif last and not last.get("ok"):
            p.update(status=last.get("message"), error=True)
        p["cards"] = [] if status else (last.get("cards") or [])
        p["best"] = None if status else last.get("best")
        p["priceError"] = bool(last.get("priceError")) and not status
        return p

    def _push(self, status: str | None = None) -> None:
        if self.overlay and self.overlay.running:
            self.overlay.update(self._payload(status))

    def open_overlay(self) -> dict:
        from .overlay import RelicOverlay
        from .winutil import set_dpi_aware
        set_dpi_aware()
        if not (self.overlay and self.overlay.running):
            self.overlay = RelicOverlay(on_read=self.read_screen, on_close=self._closed, hotkeys=self.hotkeys,
                                        on_report=self.report if self.reporter else None)
        self.overlay.start(self._payload())
        return self.state()

    def _closed(self, pos) -> None:
        self.pos = list(pos)

    def close_overlay(self) -> dict:
        if self.overlay:
            self.overlay.stop()
        return self.state()
