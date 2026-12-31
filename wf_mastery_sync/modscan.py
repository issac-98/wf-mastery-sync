"""게임의 모드 설정 화면을 읽어 빌드에 넣을 모드·아케인을 찾는다.

- 장착 칸만 읽는다: 화면 제목·탭 아래부터 아래쪽 모드 목록의 '모두 표시 / 검색' 줄 위까지.
  (그 줄을 못 찾으면 화면 높이의 55% 위쪽)
- 그 영역은 한 번 더 크게 키워서 읽는다 (작은 카드 글자가 더 잘 읽힘).
- 줄마다, 그리고 바로 아래 줄과 이어 붙인 글자(이름이 두 줄로 나뉜 카드)로 이름을 찾는다.
- 글자가 조금 틀려도 찾는다: 한글은 자모(ㄱ·ㅏ…)로 쪼개서 비교하고, 비슷하게 생긴 자모(ㅅ/ㅊ, ㄴ/ㄷ/ㄹ/ㅌ…)는 반만 틀린 것으로 본다.
- F9(또는 몇 초 뒤 자동)로 찍는다. 게임 파일·메모리는 건드리지 않는다.
"""
from __future__ import annotations

import base64
import io
import json
import re
import threading
import time

from . import ocr
from .library import load_curated
from .share import mod_data

TOP_RATIO = 0.55       # '모두 표시/검색' 줄을 못 찾으면 화면 높이의 이 위쪽을 장착 칸으로 본다
TOP_SKIP = 0.12        # 화면 맨 위 (제목·구성 탭)는 뺀다
LEFT_SKIP = 0.25       # 왼쪽 능력치 칸은 뺀다
WAIT_SECONDS = 120     # F9를 기다리는 시간
ZOOM = 2.0             # 장착 칸을 다시 읽을 때 키우는 배율
BAND_WIDTH = 3200      # 장착 칸을 위·가운데·아래로 나눠 읽을 때의 화면 폭 (한 번에 읽으면 한 줄을 통째로 놓칠 때가 있음)

_N = re.compile(r"[\s·:()\[\]<>.,'\"\-_/0-9+%~|`!?;=*#@&^$•・∙「」『』〔〕\u3000-\u303f\u4e00-\u9fff\uf900-\ufaff]")  # 한자 = 글자 깨짐
_ANCHOR = re.compile(r"모두\s*표시|검색|show\s*all|search", re.I)
ARC_GROUP = {"warframe": "warframe", "primary": "primary", "shotgun": "primary", "secondary": "secondary",
             "melee": "melee", "stance": "melee"}


def norm(s: str) -> str:
    return _N.sub("", str(s or "")).lower()


# ---------------------------------------------------------------- 비슷한 이름 찾기
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ",
         "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
_SIM: set[tuple[str, str]] = set()
for _g in ("ㄱㅋㄲ", "ㄴㄷㄹㅌㄸ", "ㅂㅍㅃ", "ㅅㅈㅊㅆㅉ", "ㅁㅇ", "ㅏㅑ", "ㅓㅕ", "ㅗㅛ", "ㅜㅠㅡ", "ㅐㅔㅒㅖ", "il1|"):
    for _a in _g:
        for _b in _g:
            if _a != _b:
                _SIM.add((_a, _b))


def jamo(s: str) -> str:
    """한글 글자를 자모로 쪼갠다 ('컨' → 'ㅋㅓㄴ'). 한글이 아니면 그대로."""
    out = []
    for ch in s:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172:
            out.append(_CHO[c // 588] + _JUNG[(c % 588) // 28] + _JONG[c % 28])
        else:
            out.append(ch)
    return "".join(out)


def _dist(a: str, b: str, cap: float) -> float:
    """틀린 정도 (넣기·빼기 1, 바꾸기 1, 비슷한 자모로 바꾸기 0.5). cap 넘으면 cap+1"""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = [float(j) for j in range(len(b) + 1)]
    for i, ca in enumerate(a, 1):
        cur = [float(i)] + [0.0] * len(b)
        best = cur[0]
        for j, cb in enumerate(b, 1):
            sub = 0.0 if ca == cb else (0.5 if (ca, cb) in _SIM else 1.0)
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + sub)
            cur[j] = v
            if v < best:
                best = v
        if best > cap:
            return cap + 1
        prev = cur
    return prev[-1]


_lev = _dist  # 예전 이름


class _Index:
    def __init__(self, groups: list[str] | None) -> None:
        data = mod_data()
        self.exact: dict[str, dict] = {}
        self.fuzzy: list[tuple[str, dict]] = []
        arc_groups = {ARC_GROUP.get(g, g) for g in groups} if groups else None
        entries = [{**m, "kind": "mod"} for m in data["mods"] if not groups or m["g"] in groups]
        entries += [{"n": a["n"], "k": a["k"], "g": a["g"], "kind": "arcane"} for a in data["arcanes"]
                    if not arc_groups or a["g"] in arc_groups]
        for m in entries:
            for name in (m["k"], m["n"]):
                k = norm(name)
                if len(k) >= 2 and k not in self.exact:
                    self.exact[k] = m
                    if len(k) >= 4:
                        self.fuzzy.append((jamo(k), m))


_cache: dict[tuple, _Index] = {}


def _index(groups: list[str] | None) -> _Index:
    key = tuple(sorted(groups)) if groups else ()
    if key not in _cache:
        _cache[key] = _Index(groups)
    return _cache[key]


def _match(text: str, idx: _Index) -> dict | None:
    c = norm(text)
    if len(c) < 2:
        return None
    if c in idx.exact:
        return idx.exact[c]
    if len(c) < 4:
        return None
    cj = jamo(c)
    cap = max(1.0, 0.22 * len(cj))
    best, best_d, second_d = None, cap + 1, cap + 1
    for kj, m in idx.fuzzy:
        if abs(len(kj) - len(cj)) > cap:
            continue
        d = _dist(cj, kj, cap)
        if d < best_d:
            if best is None or best["n"] != m["n"]:
                second_d = best_d
            best, best_d = m, d
        elif d < second_d and best is not None and best["n"] != m["n"]:
            second_d = d
    if best is None or best_d > cap:
        return None
    if second_d - best_d < 0.5:  # 비슷한 이름이 둘이면 고르지 않는다
        return None
    return best


def _match_prefix(text: str, idx: _Index) -> dict | None:
    """두 줄 이름의 윗줄만 읽혔을 때 ('프라임드 히티드' + 깨진 아랫줄 → 프라임드 히티드 차지). 뒤가 더 있는 이름 중 하나로만 정해질 때."""
    c = norm(text)
    if len(c) < 5:
        return None
    cj = jamo(c)
    cap = max(1.0, 0.2 * len(cj))
    best, best_d, second_d = None, cap + 1, cap + 1
    for kj, m in idx.fuzzy:
        if len(kj) < len(cj) + 3:
            continue
        d = min(_dist(cj, kj[:len(cj) + e], cap) for e in (-2, -1, 0, 1, 2))
        if d < best_d:
            if best is None or best["n"] != m["n"]:
                second_d = best_d
            best, best_d = m, d
        elif d < second_d and best is not None and best["n"] != m["n"]:
            second_d = d
    if best is None or best_d > cap or second_d - best_d < 1.0:
        return None
    return best


_TITLE = re.compile(r"(?:업그레이드|upgrade)\s*/\s*(.+?)(?:\[|$)", re.I)
_RIVEN = re.compile(r"\b([A-Z][a-zA-Z]{1,9}-[a-zA-Z]{3,16})\b")  # 리벤 이름 (예: 'Cari-satitis', 'Visi-critacan')
RIVEN = {"n": "Riven Mod", "k": "리벤 모드", "g": "riven", "kind": "mod", "m": 8}
SIDE_X = 0.8  # 무기 화면: 이보다 오른쪽 칸(아케인 아래) = 엑실러스
_LATIN = re.compile(r"[^a-z0-9]+")


BUILD_SLOTS = ("warframe", "primary", "secondary", "melee")
ALL_BUILD_SLOTS = BUILD_SLOTS + ("companion", "companion_weapon", "archwing", "archweapon")  # 동반자·아크 (서버 설정 v11)


def find_item(text: str, slots: tuple = BUILD_SLOTS) -> dict | None:
    """화면 글자에서 워프레임·무기 이름 (가장 긴 것). 영문 이름은 낱말 단위로만 ('chubbo' 안의 'bo'는 무기 Bo가 아님)"""
    n = norm(text)
    words = " " + _LATIN.sub(" ", str(text or "").lower()) + " "
    best = None
    for it in load_curated()["items"]:
        if it["slot"] not in slots:  # 빌드 대상만
            continue
        for name in [it.get("ko", ""), it["en"], *it.get("alias", [])]:
            k = norm(name)
            if len(k) < 2:
                continue
            if re.search(r"[a-z]", k):
                hit = (" " + _LATIN.sub(" ", name.lower()).strip() + " ") in words
            else:
                hit = k in n
            if hit and (best is None or len(k) > best[0]):
                best = (len(k), it)
    return best[1] if best else None


def _find_truncated(text: str) -> dict | None:
    """'AVEKS KHIL 쿠바 뉴코...' 처럼 이름이 잘린 제목: 잘린 앞부분으로 끝나는 이름 (하나로 정해질 때만)"""
    head = re.split(r"\.{2,}|…", text)[0]
    t = norm(head)
    if len(t) < 3:
        return None
    hits = {}
    for it in load_curated()["items"]:
        if it["slot"] not in ("warframe", "primary", "secondary", "melee"):
            continue
        for name in [it.get("ko", ""), it["en"], *it.get("alias", [])]:
            k = norm(name)
            for n in range(len(k) - 1, max(2, len(k) // 2) - 1, -1):  # 이름 앞부분이 제목 끝에 붙어 있으면
                if t.endswith(k[:n]):
                    if n > hits.get(it["en"], (0, None))[0]:
                        hits[it["en"]] = (n, it)
                    break
    if not hits:
        return None
    ranked = sorted(hits.values(), key=lambda h: -h[0])
    if len(ranked) > 1 and ranked[1][0] == ranked[0][0]:
        return None  # 둘 이상이면 고르지 않음
    return ranked[0][1]


def find_title_item(lines: list[dict], height: int) -> dict | None:
    """'업그레이드/로키 프라임 [30]' 제목에서 먼저 찾고, 없으면 화면 위쪽 글자 전체에서"""
    top = [ln for ln in lines if ln["y"] < height * TOP_SKIP]
    for ln in top:
        m = _TITLE.search(ln["text"])
        if m:
            full = re.split(r"\.{2,}|…", m.group(1))[0] if re.search(r"\.{2,}|…", m.group(1)) else m.group(1)
            it = _find_truncated(m.group(1)) if full != m.group(1) else None
            it = it or find_item(full)
            if it:
                return it
    return find_item(" ".join(ln["text"] for ln in top))


# ---------------------------------------------------------------- 화면에서 찾기
def equip_box(lines: list[dict], width: int, height: int) -> tuple[float, float, float, float]:
    """장착 칸이 있는 영역 (x0, y0, x1, y1): 제목·탭 아래 ~ 아래쪽 모드 목록의 '모두 표시/검색' 줄 위"""
    ys = [ln["y"] for ln in lines if _ANCHOR.search(ln["text"]) and height * 0.3 < ln["y"] < height * 0.85]
    y1 = min(ys) - 4 if ys else height * TOP_RATIO
    # 왼쪽 능력치 칸의 숫자(오른쪽 정렬)가 화면 1/4 선을 넘어오는 경우가 있어서, 그 오른쪽 끝 다음부터
    right = [ln["x"] + ln["w"] for ln in lines
             if height * TOP_SKIP < ln["y"] < y1 and ln["x"] < width * 0.3 and width * 0.2 < ln["x"] + ln["w"] < width * 0.3]
    x0 = max(width * LEFT_SKIP, (max(right) + width * 0.005) if right else 0)
    return (x0, height * TOP_SKIP, float(width), y1)


def _inside(ln: dict, box) -> bool:
    cx, cy = ln["x"] + ln["w"] / 2, ln["y"] + ln["h"] / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def _parse_one(lines: list[dict], width: int, idx: _Index, found: dict, riven: bool = False) -> None:
    lines = sorted(lines, key=lambda ln: (ln["y"], ln["x"]))
    used: set[int] = set()

    def add(m: dict, ln: dict) -> None:
        if m["n"] not in found:
            found[m["n"]] = {"n": m["n"], "k": m["k"], "g": m["g"], "m": m.get("m"), "kind": m["kind"],
                             "x": ln["x"], "y": ln["y"], "top": True}

    if riven:
        for i, ln in enumerate(lines):
            rv = _RIVEN.search(ln["text"])
            if rv and "Riven Mod" not in found:
                add({**RIVEN, "k": f"리벤 모드 ({rv.group(1)})"}, ln)
                used.add(i)

    for i, ln in enumerate(lines):
        if i in used:
            continue
        cx = ln["x"] + ln["w"] / 2
        # 카드 이름이 두 줄로 나뉜 경우를 먼저 본다 ("프라임드" + "컨티뉴어티" → 프라임드 컨티뉴어티, '컨티뉴어티'만 따로 잡지 않게)
        for j in range(i + 1, min(i + 8, len(lines))):
            other = lines[j]
            if j in used:
                continue
            ocx = other["x"] + other["w"] / 2
            if abs(ocx - cx) < width * 0.05 and 0 < other["y"] - ln["y"] < max(ln["h"], 12) * 2.6:
                m = _match(ln["text"] + other["text"], idx)
                if m:
                    add(m, ln)
                    used.update((i, j))
                break
        if i in used:
            continue
        m = _match(ln["text"], idx)
        if m:
            add(m, ln)
            used.add(i)
    for i, ln in enumerate(lines):  # 마지막으로: 두 줄 이름의 윗줄만 제대로 읽힌 것
        if i not in used:
            m = _match_prefix(ln["text"], idx)
            if m and m["n"] not in found:
                add(m, ln)
                used.add(i)


def parse(lines: list[dict] | list[list[dict]], width: int, height: int, groups: list[str] | None = None,
          box=None) -> dict:
    """OCR 줄(또는 여러 번 읽은 줄 묶음들)에서 장착 칸의 모드·아케인을 찾는다."""
    sets = lines if lines and isinstance(lines[0], list) else [lines]
    every = [ln for s in sets for ln in s]
    box = box or equip_box(every, width, height)
    idx = _index(groups)
    found: dict[str, dict] = {}
    riven = not groups or any(g in ("primary", "shotgun", "secondary", "melee", "riven") for g in groups)
    for s in sets:  # 한 묶음씩 (다른 묶음의 같은 줄끼리 두 줄 이름으로 잘못 붙지 않게)
        _parse_one([ln for ln in s if _inside(ln, box)], width, idx, found, riven)
    row = max(height * 0.04, 1)
    items = sorted(found.values(), key=lambda f: (round(f["y"] / row), f["x"]))
    rows = sorted({round(f["y"] / row) for f in items if f["kind"] == "mod"})
    for f in items:  # 몇 번째 줄인지 (맨 윗줄 = 오라·엑실러스)
        f["row"] = rows.index(round(f["y"] / row)) if f["kind"] == "mod" else 0
        f["side"] = f["kind"] == "mod" and f["x"] >= width * SIDE_X  # 무기 화면 오른쪽 칸 (엑실러스)
    mods = [f for f in items if f["kind"] == "mod"]
    arcanes = [f for f in items if f["kind"] == "arcane"][:2]
    item = find_title_item(every, height)
    return {"mods": mods, "arcanes": arcanes, "box": [round(v) for v in box],
            "item": {"key": item["en"].strip().lower(), "ko": item.get("ko") or item["en"], "en": item["en"],
                     "slot": item["slot"]} if item else None}


def read_equip(img, box) -> list[list[dict]]:
    """장착 칸만 다시 읽기: 통째로 한 번 + 반 높이씩 겹치는 세 띠 (띠끼리 겹쳐서 카드가 잘려도 다른 띠에 온전히 들어감)"""
    sets = ocr.read_box(img, box, ZOOM)
    h = box[3] - box[1]
    for i in range(3):
        y = box[1] + h * i / 4
        sets += ocr.read_box(img, (box[0], y, box[2], min(box[3], y + h / 2)), BAND_WIDTH / img.width)
    return sets


class BuildScan:
    """빌드 편집 화면의 '게임 화면에서 모드 읽기'"""

    def __init__(self, hotkeys=None) -> None:
        self.hotkeys = hotkeys
        self.lock = threading.Lock()
        self.state = "idle"     # idle / waiting / reading / done / error
        self.message = ""
        self.result: dict | None = None
        self.groups: list[str] | None = None
        self.until = 0.0
        self._hk = None
        self.shot: str | None = None  # 마지막으로 찍은 화면 (글에 넣을 수 있게 줄인 JPEG data URL)

    def status(self) -> dict:
        if self.state == "waiting" and time.time() > self.until:
            self.cancel("시간이 지나서 멈췄습니다. 다시 눌러 주세요.")
        return {"state": self.state, "message": self.message, "result": self.result,
                "remaining": max(0, int(self.until - time.time())) if self.state == "waiting" else 0,
                "shot": bool(self.shot) and self.state == "done",
                "hotkey": bool(self.hotkeys and self.hotkeys.ok)}

    def start(self, groups: list[str] | None) -> dict:
        ok, why = ocr.available()
        if not ok:
            self.state, self.message = "error", why
            return self.status()
        with self.lock:
            self._release()
            self.groups = groups or None
            self.result = None
            self.state, self.until = "waiting", time.time() + WAIT_SECONDS
            self.message = "게임으로 가서 모드 설정 화면을 띄운 뒤 F9를 누르세요."
            if self.hotkeys:
                self._hk = self.hotkeys.push(self._on_key)
        if not (self.hotkeys and self.hotkeys.ok):
            self.message = "F9 단축키를 쓸 수 없습니다. [5초 뒤 읽기]를 누르고 5초 안에 게임 화면으로 바꿔 주세요."
        return self.status()

    def later(self, groups: list[str] | None, delay: float = 5) -> dict:
        ok, why = ocr.available()
        if not ok:
            self.state, self.message = "error", why
            return self.status()
        with self.lock:
            self._release()
            self.groups = groups or None
            self.result = None
            self.state, self.until = "waiting", time.time() + delay + 2
            self.message = f"{int(delay)}초 뒤에 화면을 읽습니다. 지금 게임 화면으로 바꿔 주세요."

        def run():
            time.sleep(delay)
            if self.state == "waiting":
                self._read()
        threading.Thread(target=run, daemon=True).start()
        return self.status()

    def cancel(self, message: str = "") -> dict:
        with self.lock:
            self._release()
            self.state, self.message = "idle", message
        return self.status()

    def _release(self) -> None:
        if self.hotkeys and self._hk is not None:
            self.hotkeys.pop(self._hk)
            self._hk = None

    def _on_key(self) -> None:
        with self.lock:
            if self.state != "waiting":
                return
            self._release()
        self._read()

    def _read(self) -> None:
        self.state, self.message = "reading", "화면을 읽는 중…"
        try:
            scr = ocr.read_screen(both=True, keep=True)
            w, h = scr["width"], scr["height"]
            sets = [scr["lines"]] + ([scr["alt"]] if scr.get("alt") else [])
            box = equip_box([ln for s in sets for ln in s], w, h)
            if scr.get("image") is not None:
                try:  # 장착 칸만 크게 키워서 더
                    extra = read_equip(scr["image"], box)
                    sets += extra
                    _debug(box, extra)
                except ocr.OcrError:
                    pass
            res = parse(sets, w, h, self.groups, box)
            self.shot = jpeg_data_url(scr["image"]) if scr.get("image") is not None else None
        except ocr.OcrError as e:
            self.state, self.message = "error", str(e)
            return
        self.result = res
        n, a = len(res["mods"]), len(res["arcanes"])
        self.state = "done"
        self.message = (f"장착 칸에서 모드 {n}개" + (f", 아케인 {a}개" if a else "") + "를 찾았습니다. 넣을 것을 확인해 주세요."
                        if n or a else "모드를 찾지 못했습니다. 게임의 모드 설정 화면이 보일 때 다시 해 주세요.")


def jpeg_data_url(img, max_w: int = 1600, limit: int = 680_000) -> str | None:
    """화면 캡처 → 글에 넣을 크기의 JPEG (data URL). 너무 크면 화질·크기를 줄인다."""
    try:
        im = img.convert("RGB")
        for width, quality in ((max_w, 82), (max_w, 70), (1280, 70), (1024, 65)):
            cur = im if im.width <= width else im.resize((width, round(im.height * width / im.width)))
            buf = io.BytesIO()
            cur.save(buf, "JPEG", quality=quality, optimize=True)
            data = base64.b64encode(buf.getvalue()).decode("ascii")
            if len(data) <= limit:
                return "data:image/jpeg;base64," + data
    except Exception:  # noqa: BLE001 - 이미지는 덤이라 실패해도 읽기 결과는 그대로
        return None
    return None


def _debug(box, extra) -> None:
    try:
        (ocr.debug_dir() / "last_scan.json").write_text(
            json.dumps({"box": [round(v) for v in box], "zoom": ZOOM, "sets": extra}, ensure_ascii=False, indent=1),
            encoding="utf-8")
    except OSError:
        pass
