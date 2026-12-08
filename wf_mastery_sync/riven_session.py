"""리벤 탭의 상태: 고른 무기, 목표 옵션, 피할 마이너스, 마지막 판정, 게임 위 판정 창.

저장: %APPDATA%\\wf-mastery-sync\\riven.json
"""
from __future__ import annotations

import json
import threading
import time

from . import ocr, paths, riven, riven_plan
from .library import load_curated

_names: dict[str, str] | None = None
_alias: dict[str, list[str]] | None = None


def ko_names() -> dict[str, str]:
    """영문 무기 이름 → 한국어 이름"""
    global _names
    if _names is None:
        _names = {it["en"]: it.get("ko") or it["en"] for it in load_curated()["items"] if it["slot"] != "warframe"}
    return _names


def aliases() -> dict[str, list[str]]:
    """영문 무기 이름 → 예전 한글 표기들 (찾기용)"""
    global _alias
    if _alias is None:
        _alias = {it["en"]: it.get("alias", []) for it in load_curated()["items"] if it.get("alias")}
    return _alias


def weapon_list() -> list[dict]:
    ko, al = ko_names(), aliases()
    return [{"name": w["name"], "ko": ko.get(w["name"], w["name"]), "alias": al.get(w["name"], []), "wtype": w["wtype"],
             "riven": w["riven"]} for w in riven.weapons()]


def info(name: str) -> dict | None:
    w = riven.weapon(name)
    if not w:
        return None
    rec = riven.recommend(w)
    return {"weapon": {**w, "ko": ko_names().get(w["name"], w["name"])}, "recommend": rec,
            "options": riven.stat_options(w["riven"]), "splices": riven.splice_targets(w["riven"])}


def evaluate(g: dict, targets: list[str], avoid: list[str], need: int, splice: str = "", want: list[str] | None = None) -> dict:
    """판정 결과(g)에 목표 표시와 한 줄 평가를 붙인다. splice = 접합 목표 옵션 (두 재료가 같이 나오면 알림),
    want = 원하는 마이너스 (고르면 마이너스가 그중 하나로 붙어야 목표 달성)."""
    if not g.get("ok"):
        return g
    hit = 0
    bad = []
    want = list(want or [])
    want_hit = False
    for r in g["rows"]:
        if r.get("error"):
            continue
        r["target"] = (not r["curse"]) and r["tag"] in targets
        r["wanted"] = r["curse"] and r["tag"] in want
        r["unwanted"] = r["curse"] and r["tag"] in avoid and not r["wanted"]
        want_hit = want_hit or r["wanted"]
        hit += 1 if r["target"] else 0
        if r["unwanted"]:
            bad.append(r["label"])
    need = max(1, min(need or len(targets) or 1, 3)) if targets else 0
    g["hits"], g["need"] = hit, need
    grades = [r["grade"] for r in g["rows"] if not r.get("error") and not r["curse"]]
    best = sum(1 for x in grades if x in ("최상옵", "상옵"))
    if not targets:
        g["goal"] = False
        g["verdict"] = f"좋은 옵션 {len(grades)}개 중 상옵 이상 {best}개" + (f" · 피할 마이너스: {', '.join(bad)}" if bad else "")
    elif g.get("outOfRange"):
        g["goal"] = False
        g["verdict"] = "숫자가 나올 수 있는 범위를 벗어났습니다. 옵션·숫자·랭크를 다시 확인해 주세요."
    elif hit >= need and not bad and (want_hit or not want):
        g["goal"] = True
        g["verdict"] = f"목표 달성! (목표 옵션 {hit}개)" + (" · 수치도 좋습니다" if best == len(grades) else "")
    else:
        g["goal"] = False
        parts = [f"목표 옵션 {hit}/{need}"]
        if bad:
            parts.append(f"피할 마이너스: {', '.join(bad)}")
        if want and not want_hit:
            parts.append("원하는 마이너스 없음")
        g["verdict"] = " · ".join(parts)
    if splice:
        for s in g.get("splices") or []:
            s["target"] = s["tag"] == splice
        sp = next((s for s in g.get("splices") or [] if s["tag"] == splice), None)
        have = next((r for r in g["rows"] if r.get("tag") == splice and not r.get("error") and not r["curse"]), None)
        msg = (f"접합 목표! {sp['fromLabels'][0]} + {sp['fromLabels'][1]} → {sp['label']} {sp['text']} ({sp['grade']})" if sp
               else f"접합 목표 옵션({have['label']})이 이미 있습니다" if have else "")
        g["spliceGoal"] = bool(msg)
        if msg:
            g["goal"] = True
            g["verdict"] = msg + (f" · {g['verdict']}" if g.get("verdict") else "")
    return g


def _found(res: dict) -> int:
    """판정 결과에서 읽은 옵션 줄 수 (+ 범위에 맞은 줄 수)"""
    n = 0
    for g in res.get("groups") or []:
        rows = [r for r in g.get("rows", []) if not r.get("error")]
        n += len(rows) * 2 + sum(1 for r in rows if not r.get("warn"))
    return n


class RivenSession:
    def __init__(self, hotkeys=None) -> None:
        self.hotkeys = hotkeys
        self.lock = threading.RLock()
        self.cfg = self._load()
        self.last: dict | None = None
        self.overlay = None
        self.reading = False
        self.reporter = None   # (글) -> (알림 글, 오류?) — 서버가 넣어 줌 (판정 창 [신고])
        self.notice: tuple[str, bool] | None = None  # 판정 창 아래 한 줄 (신고 결과)

    # ------------------------------------------------------------------ 설정
    @staticmethod
    def _file():
        return paths.user_dir() / "riven.json"

    def _load(self) -> dict:
        try:
            d = json.loads(self._file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d.setdefault("weapon", "")
        d.setdefault("targets", [])
        d.setdefault("avoid", [])
        d.setdefault("want", [])  # 원하는 마이너스 (리벤 탭 '괜찮은 마이너스'에서 고름)
        d.setdefault("need", 0)
        d.setdefault("splice", "")
        d.setdefault("pos", None)
        d.setdefault("grade", 40)  # 순환 계산 등급 (40 중옵 이상 · 70 상옵 이상 · 90 최상옵)
        d.setdefault("cycles", 0)  # 순환 계산: 이 리벤을 지금까지 돌린 횟수
        return d

    def _save(self) -> None:
        try:
            self._file().write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def state(self) -> dict:
        ok, why = ocr.available()
        w = self.cfg["weapon"]
        return {"weapon": w, "weaponKo": ko_names().get(w, w) if w else "", "targets": self.cfg["targets"],
                "avoid": self.cfg["avoid"], "want": self.cfg["want"], "need": self.cfg["need"], "splice": self.cfg["splice"], "last": self.last,
                "grade": self.cfg["grade"], "cycles": self.cfg["cycles"],
                "overlay": bool(self.overlay and self.overlay.running),
                "hotkey": bool(self.overlay and self.overlay.hotkey_ok),
                "ocr": {"ok": ok, "message": why}, "reading": self.reading}

    def configure(self, body: dict) -> dict:
        with self.lock:
            if "weapon" in body:
                name = str(body["weapon"] or "")
                w = riven.weapon(name) if name else None
                if name and not w:
                    raise ValueError("리벤을 쓸 수 없는 무기입니다")
                new = w["name"] if w else ""
                if new != self.cfg["weapon"]:
                    self.cfg["weapon"] = new
                    if "targets" not in body:
                        self.cfg["targets"] = []
                    if "avoid" not in body and w:
                        self.cfg["avoid"] = [x["tag"] for x in riven.recommend(w)["badNeg"]]
                    if "want" not in body:
                        self.cfg["want"] = []
                    if "splice" not in body:
                        self.cfg["splice"] = ""
                    if "cycles" not in body:
                        self.cfg["cycles"] = 0
                    self.last = None
            if "targets" in body:
                self.cfg["targets"] = [str(t) for t in body["targets"]][:6]
            if "avoid" in body:
                self.cfg["avoid"] = [str(t) for t in body["avoid"]][:20]
                if "want" not in body:
                    self.cfg["want"] = [t for t in self.cfg["want"] if t not in self.cfg["avoid"]]
            if "want" in body:
                self.cfg["want"] = [str(t) for t in body["want"]][:20]
                self.cfg["avoid"] = [t for t in self.cfg["avoid"] if t not in self.cfg["want"]]
            if "need" in body:
                self.cfg["need"] = max(0, min(3, int(body["need"] or 0)))
            if "splice" in body:
                w = riven.weapon(self.cfg["weapon"]) if self.cfg["weapon"] else None
                tag = str(body["splice"] or "")
                ok = w and any(t["tag"] == tag for t in riven.splice_targets(w["riven"]))
                self.cfg["splice"] = tag if ok else ""
            if "grade" in body:
                g = int(body["grade"] or 40)
                self.cfg["grade"] = g if g in (40, 70, 90) else 40
            if "cycles" in body:
                self.cfg["cycles"] = max(0, min(99999, int(body["cycles"] or 0)))
            self._save()
        self._push()
        return self.state()

    def plan(self) -> dict:
        """순환 계산 (평균 순환 횟수·쿠바 + 잠금·접합 전략)"""
        c = self.cfg
        return riven_plan.plan(c["weapon"], c["targets"], c["need"], c["avoid"], c["splice"], c["grade"], c["cycles"],
                               c["want"])

    # ------------------------------------------------------------------ 판정
    def grade(self, lines: list[dict], rank=None, weapon: str | None = None) -> dict:
        w = riven.weapon(weapon or self.cfg["weapon"])
        if not w:
            return {"ok": False, "message": "먼저 무기를 골라 주세요."}
        g = riven.grade(w["riven"], lines, None if rank in (None, "", "auto") else int(rank))
        g["splices"] = riven.splices(w["riven"], g)
        return evaluate(g, self.cfg["targets"], self.cfg["avoid"], self.cfg["need"], self.cfg.get("splice", ""), self.cfg["want"])

    def read_screen(self) -> dict:
        """화면을 읽어 리벤 옵션을 찾고 판정한다 (F9 / 읽기 버튼)."""
        with self.lock:
            if self.reading:
                return {"ok": False, "message": "이미 읽는 중입니다."}
            self.reading = True
        self.notice = None
        self._push(status="화면 읽는 중…")
        try:
            mask = [self.overlay.geom] if self.overlay and self.overlay.geom else None
            scr = ocr.read_screen(mask, both=True)
            res = self._interpret(scr)
            if scr.get("alt"):  # 원본으로 읽은 쪽이 리벤 옵션을 더 많이 찾으면 그쪽을 쓴다
                res2 = self._interpret({**scr, "lines": scr["alt"]})
                if _found(res2) > _found(res):
                    res = res2
        except ocr.OcrError as e:
            res = {"ok": False, "error": True, "message": str(e), "groups": [], "at": time.time()}
        finally:
            self.reading = False
        self.last = res
        self._push()
        return res

    def _interpret(self, scr: dict) -> dict:
        text = " ".join(ln["text"] for ln in scr["lines"])
        w = riven.weapon(self.cfg["weapon"]) if self.cfg["weapon"] else None
        guessed = False
        if not w:
            w = riven.find_weapon_in_text(text)
            guessed = bool(w)
            if w:
                self.configure({"weapon": w["name"]})
        if not w:
            return {"ok": False, "error": True, "groups": [], "at": time.time(), "lineCount": len(scr["lines"]),
                    "message": "무기를 알 수 없습니다. 리벤 탭에서 무기를 먼저 골라 주세요."}
        found = riven.parse_screen(w["riven"], scr["lines"], scr["width"])
        groups = []
        for grp in found:
            if len(grp["lines"]) < 2:
                continue
            g = self.grade(grp["lines"], None, w["name"])
            g["lines"] = grp["lines"]
            groups.append(g)
        if not groups:
            return {"ok": False, "error": True, "groups": [], "at": time.time(), "lineCount": len(scr["lines"]),
                    "message": "화면에서 리벤 옵션을 찾지 못했습니다. 리벤 순환 화면이 보일 때 눌러 주세요."}
        return {"ok": True, "groups": groups[-2:], "at": time.time(), "weaponGuessed": guessed,
                "lineCount": len(scr["lines"])}

    # ------------------------------------------------------------------ 게임 위 창
    def _payload(self, status: str | None = None) -> dict:
        w = self.cfg["weapon"]
        labels = []
        if w:
            rt = riven.weapon(w)["riven"]
            labels = [riven.label(t, rt) for t in self.cfg["targets"]]
            sp = next((t for t in riven.splice_targets(rt) if t["tag"] == self.cfg.get("splice")), None)
            if sp:  # 판정 창 위쪽 '목표' 줄에 접합 목표와 재료도
                labels.append(f"접합 {sp['label']} ({' / '.join('+'.join(r) for r in sp['recipes'])})")
            if self.cfg.get("want"):
                labels.append("마이너스 " + "·".join(riven.label(t, rt) for t in self.cfg["want"]))
        last = self.last or {}
        p = {"weapon": ko_names().get(w, w) if w else "", "targetsText": ", ".join(labels), "pos": self.cfg.get("pos")}
        if self.notice:
            p["notice"], p["noticeError"] = self.notice
        if status:
            p["status"] = status
        elif last and not last.get("ok"):
            p.update(status=last.get("message"), error=True)
        p["groups"] = [] if status else (last.get("groups") or [])
        return p

    def report_note(self) -> str:
        """판정 창 [신고]의 글: 무기 + 마지막으로 읽은 옵션 줄 (읽은 화면 사진·기록 파일은 diag 가 붙임)"""
        w = self.cfg["weapon"]
        out = [f"리벤 읽기가 이상합니다 (판정 창에서 신고): {ko_names().get(w, w) if w else '무기 안 고름'}"]
        last = self.last or {}
        if not last:
            out.append("아직 읽은 결과 없음")
        elif not last.get("ok"):
            out.append(f"읽기 결과: {last.get('message', '')}")
        for i, g in enumerate(last.get("groups") or []):
            out.append(f"[리벤 {i + 1}] " + " / ".join(str(ln.get("text", "")) for ln in g.get("lines") or []))
        return "\n".join(out)[:1500]

    def report(self) -> None:
        """판정 창 [신고] → 커뮤니티 '버그 신고' (안 되면 신고용 파일)"""
        if not self.reporter:
            return
        self.notice = ("버그 신고를 올리는 중…", False)
        self._push()
        try:
            self.notice = self.reporter(self.report_note())
        except Exception as e:  # noqa: BLE001 - 신고 실패가 판정 창을 멈추면 안 됨
            self.notice = (f"신고하지 못했습니다: {e}", True)
        self._push()

    def _push(self, status: str | None = None) -> None:
        if self.overlay and self.overlay.running:
            self.overlay.update(self._payload(status))

    def open_overlay(self) -> dict:
        from .overlay import Overlay
        from .winutil import set_dpi_aware
        set_dpi_aware()
        if not (self.overlay and self.overlay.running):
            self.overlay = Overlay(on_read=self.read_screen, on_close=self._closed, hotkeys=self.hotkeys,
                                   on_report=self.report if self.reporter else None)
        self.overlay.start(self._payload())
        return self.state()

    def _closed(self, pos) -> None:
        self.cfg["pos"] = list(pos)
        self._save()

    def close_overlay(self) -> dict:
        if self.overlay:
            self.overlay.stop()
        return self.state()
