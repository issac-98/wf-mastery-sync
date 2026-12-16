"""앱 본체: 내 PC 안에서만 열리는 작은 웹 서버 + Edge 앱 창.

- 127.0.0.1(내 PC)에만 열리고, 실행할 때마다 바뀌는 토큰이 있어야 접근된다.
- 창을 닫으면(신호가 끊기면) 스스로 종료한다. 이미 켜져 있으면 창만 다시 띄운다.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import secrets
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, catalog_update, chores, eelog, library, login, paths, profile as prof, store, winutil, world
from . import alerts, bosses, cloudsync, codex, diag, favs, honoria, hotkey, market, modscan, mxp, net, notify, ocr, relic, relicpicks, riven_session, settings, share, stats, update, vendors
from .catalog import Catalog

WEB_DIR = paths.DATA_DIR / "web"
HOME_URL = "https://www.warframe.com/"
PING_TIMEOUT = 180       # 창에서 이 시간 동안 신호가 없으면 종료 (최소화 창은 1분에 한 번만 신호를 보낼 수 있음)
FIRST_PING_TIMEOUT = 240  # 처음 창이 뜨기까지 기다리는 시간
BYE_GRACE = 8             # 창이 닫혔다는 신호 뒤, 새로고침이면 이 안에 다시 신호가 온다


def _log_error(exc: BaseException) -> None:
    try:
        with paths.error_log().open("a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}] v{__version__}\n")
            f.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    except OSError:
        pass


class AppState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.catalog = self._load_catalog()
        self.profile: prof.Profile | None = None
        self.clip_baseline: str | None = None
        self.login: login.LoginWindow | None = None
        self.last_ping: float | None = None
        self.bye_at: float | None = None
        self.started = time.time()
        self.hotkeys = hotkey.HotkeyService()  # F9 (리벤 판정 창, 빌드 화면 읽기가 나눠 씀)
        self.riven = riven_session.RivenSession(self.hotkeys)
        self.riven.reporter = self.overlay_report  # 판정 창 [신고]
        self.scan = modscan.BuildScan(self.hotkeys)
        self.relic = relic.RelicSession(self.hotkeys, prices=market.prices_by_slug, need=self.relic_need)  # 성유물 보상 창
        self.relic.reporter = self.overlay_report
        self.cloud = cloudsync.get()  # 여러 PC 체크 맞추기 (계정 + 비밀번호일 때만)
        self.cloud.snapshot_provider = self.mastery_snapshot
        self.cloud.world_provider = world.get  # 휴대폰용 월드 (켜져 있는 PC가 받은 것을 올림)
        self.notifier = notify.get()  # 커뮤니티 알림 (새 댓글·채택·버그 신고)
        self.notifier.popup = self.show_popup
        self.focus_seq = 0  # 윈도우 알림을 누를 때마다 +1 → 창이 커뮤니티 알림을 연다
        self.quit_at: float | None = None

        state = prof.load_state()
        saved = str(state.get("account_id", "")).strip().lower()
        account = saved if eelog.is_valid_account_id(saved) else ""
        if not account:
            found = eelog.find_account_id()  # 이메일로 로그인한 PC면 게임 로그에 ID가 있다 (스팀 자동 로그인은 없음)
            if found:
                account = found[0]
        if account != saved:
            state["account_id"] = account
            prof.save_state(state)
        self.account_id = account
        self._load_last_profile()

    # ------------------------------------------------------------------ 데이터
    @staticmethod
    def _load_catalog() -> Catalog:
        try:
            return Catalog.load()
        except Exception as e:  # noqa: BLE001 - 업데이트한 목록이 깨졌으면 내장 목록
            _log_error(e)
            return Catalog.load(paths.BUNDLED_CATALOG)

    def _load_last_profile(self) -> None:
        self.profile = None
        cache = prof.last_cache(self.account_id) if self.account_id else None
        if cache:
            try:
                self.profile = prof.parse(cache.read_bytes())
            except prof.ProfileError:
                self.profile = None

    def rows(self) -> list[dict]:
        return library.build(self.catalog, self.profile, store.load())

    def view_rows(self) -> list[dict]:
        """화면용: '파운더리 제외'면 파운더 프라임을 빼거나 표시 (올리는 것·휴대폰용 결과는 rows() 그대로)"""
        rows = self.rows()
        return library.hide_founder(rows) if settings.load().get("founderOff") else rows

    def hon_rows(self, view: bool = True) -> list[dict]:
        """아너리아 체크리스트 (honoria.py) — view 면 '파운더리 제외'일 때 파운더 아너리아에 founder 표시"""
        p = self.profile
        return honoria.rows(store.load(), p.challenges if p else {}, p.mastery_rank if p else None,
                            view and bool(settings.load().get("founderOff")))

    def state(self) -> dict:
        st = prof.load_state()
        rows = self.view_rows()
        return {
            "version": __version__,
            "account": {"connected": bool(self.account_id),
                        "short": f"{self.account_id[:4]}…{self.account_id[-4:]}" if self.account_id else "",
                        "nickname": st.get("nickname", "")},
            "lastSync": st.get("last_sync"),
            "synced": self.profile is not None,
            "cooldown": prof.cooldown_remaining(),
            "catalog": {"date": self.catalog.generated_at[:10], "source": self.catalog.source},
            "summary": {**library.summary(rows), "honoria": honoria.summary(self.hon_rows())},
            "mxp": self.mxp_info(),
            "consoleCommand": prof.CONSOLE_COMMAND,
            "settings": settings.load(),
            "links": {"home": HOME_URL,
                      "profile": prof.profile_url(self.account_id) if self.account_id else None},
        }

    # ------------------------------------------------------------------ 계정
    def set_account(self, account_id: str) -> dict:
        with self.lock:
            st = prof.load_state()
            if account_id != st.get("account_id"):
                st.update(account_id=account_id, nickname="", last_sync=None, mastered_keys=None)
            prof.save_state(st)
            self.account_id = account_id
            self._load_last_profile()
        return {"ok": True, "message": "계정을 연결했습니다."}

    def login_start(self) -> dict:
        if self.login:
            self.login.stop()
        self.login = login.LoginWindow(lambda found: self.set_account(found))
        if not self.login.supported:
            return {"ok": False, "supported": False, "message": "Edge나 Chrome을 찾지 못했습니다. 아래 '다른 방법'을 써 주세요."}
        try:
            self.login.start()
        except OSError as e:
            _log_error(e)
            return {"ok": False, "supported": True, "message": f"로그인 창을 열지 못했습니다: {e}"}
        return {"ok": True, "supported": True}

    def login_status(self) -> dict:
        w = self.login
        return {"state": w.state if w else "idle", "message": w.message if w else "",
                "connected": bool(self.account_id)}

    # ------------------------------------------------------------------ 동기화
    def apply_profile(self, p: prof.Profile, source: str) -> dict:
        with self.lock:
            self.profile = p
            rows = self.rows()
            now_keys = library.mastered_keys(rows)
            st = prof.load_state()
            before = st.get("mastered_keys")
            names = {r["key"]: r.get("ko") or r["en"] for r in rows}
            for r in rows:
                if r["slot"] == "warframe":
                    names[r["key"] + " prime"] = f"{r.get('ko') or r['en']} 프라임"
            newly = sorted(now_keys - set(before or []))
            st.update(nickname=p.display_name, mastered_keys=sorted(now_keys))
            if source != "cache" or not st.get("last_sync"):  # 30분 안 재사용은 '받은 시각'을 바꾸지 않는다
                st["last_sync"] = {"time": time.time(), "mr": p.mastery_rank, "name": p.display_name, "source": source}
            prof.save_state(st)
        self.cloud.kick(1)  # 휴대폰에서도 새 결과가 보이게
        self.stats_kick(2)  # 친구 통계 (마스터 완료 목록)
        return {"ok": True, "first": before is None, "newly": [names.get(k, k) for k in newly],
                "mastered": len(now_keys), "source": source}

    # ------------------------------------------------------------------ 버그 신고 (메뉴·빌드·리벤 탭, 판정 창 [신고])
    def diag_report(self, note: str, mode: str = "post") -> dict:
        fail = world._cache.get("fail")
        ws_state = {"ok": world._cache.get("ws") is not None, "error": net.describe(fail) if fail else None,
                    "detail": f"{type(fail).__name__}: {fail}"[:300] if fail else None}
        note = str(note or "")[:2000]
        why = ""
        if mode == "post" and share.enabled():  # 커뮤니티 '버그 신고'에 바로 올리기
            try:
                return {"ok": True, "posted": True, **diag.post(note, ws_state)}
            except share.ShareError as e:
                why = str(e)  # 못 올리면 파일로
        try:
            res = diag.make(note, ws_state)
        except OSError as e:
            return {"ok": False, "message": f"파일을 만들지 못했습니다: {e}"}
        diag.reveal(res["path"])
        return {"ok": True, "posted": False, "postError": why, **res}

    def overlay_report(self, note: str) -> tuple[str, bool]:
        """판정 창 [신고] → (창에 보일 한 줄, 오류?)"""
        r = self.diag_report(note, "post")
        if not r.get("ok"):
            return r.get("message", "신고하지 못했습니다."), True
        if r.get("posted"):
            return f"커뮤니티 '버그 신고'에 올렸습니다 (사진 {r.get('images', 0)}장 · 기록 {r.get('files', 0)}개).", False
        return f"신고용 파일을 만들었습니다: {r.get('name', '')} (탐색기를 보세요)", bool(r.get("postError"))

    # ------------------------------------------------------------------ 친구 컬렉션 통계 (stats.py, 설정 v19)
    def stats_kick(self, delay: float = 3.0, force: bool = False) -> None:
        def run() -> None:
            try:
                with self.lock:
                    rows, hon = self.rows(), self.hon_rows(False)
                    nodes = mxp.node_keys((self.mastery_snapshot() or {}).get("mxp"))  # 깬 노드 (2.28.1)
                stats.upload(rows, library.mastered_keys(rows) | honoria.done_keys(hon) | nodes, force=force, hon=hon)
            except Exception as e:  # noqa: BLE001 - 통계 올리기는 덤
                _log_error(e)
        stats.kick(run, delay)

    def stats_view(self) -> dict:
        if not share.enabled():
            return {"ok": False, "message": "커뮤니티가 설정돼 있지 않습니다."}
        with self.lock:
            rows, hon = self.view_rows(), self.hon_rows()  # '파운더리 제외'면 비교 목록에서도 뺌
            nodes = mxp.node_keys((self.mastery_snapshot() or {}).get("mxp"))
        me = share.author_info() or {}
        try:
            ppl = stats.people(rows, me.get("name", ""), hon)
        except share.ShareError as e:
            return {"ok": False, "message": str(e)}
        if ppl is None:
            return {"ok": False, "old": True, "message": "만든 사람이 새 setup.sql을 실행해야 친구 통계를 볼 수 있습니다."}
        cat = stats.catalog(rows, hon)
        mine = sorted((library.mastered_keys(rows) | honoria.done_keys(hon) | nodes) & set(cat))
        return {"ok": True, "linked": bool(me), "people": ppl, "slots": stats.SLOTS, "items": cat, "mine": mine,
                "founderOff": bool(settings.load().get("founderOff"))}

    # 휴대폰에서 보기용 마스터리 결과 (게임 동기화한 그대로 — 내 체크는 따로 맞추므로 넣지 않음)
    STATUS_CODE = {"mastered": "m", "progress": "p", "none": "n", "check40": "c", "excluded": "x", "unknown": "u"}

    def mastery_snapshot(self) -> dict | None:
        st = prof.load_state()
        last = st.get("last_sync") or {}
        if self.profile is None or not last.get("time"):
            return None
        code = self.STATUS_CODE
        items = {}
        for r in library.build(self.catalog, self.profile, {}):
            if r["slot"] == "exalted":  # 익절 무기는 숙련도가 없음
                continue
            if r["slot"] == "warframe":
                part = lambda m: [code.get(m["status"], "u"), m.get("rank")] if m else None  # noqa: E731
                items[r["key"]] = [part(r["base"]), part(r.get("prime"))]
            else:
                items[r["key"]] = [code.get(r.get("status"), "u"), r.get("rank")]
        out = {"at": int(float(last["time"]) * 1000), "name": last.get("name") or st.get("nickname") or "",
               "mr": last.get("mr"), "items": items}
        hon = honoria.progress(self.profile.challenges)
        if hon:  # 아너리아 자동 체크용 도전 과제 진행도 (휴대폰 honAuto)
            out["hon"] = hon
        out["mxp"] = mxp.calc(self.profile.xp, self.profile.missions, self.profile.skills)  # 마스터리 XP (휴대폰 mxpCalc)
        return out

    def baro_alert_source(self) -> tuple:
        """바로 키티어 알림의 '마스터 안 한 것' (alerts.baro_todo): (게임 기록 snapshot, u → 열쇠 표) — 휴대폰 mastery.json 과 같은 표"""
        cat = self.catalog
        if getattr(self, "_baro_ux", (None, None))[0] is not cat:
            self._baro_ux = (cat, alerts.baro_index(library.mastery_index(cat, library.build(cat, None, {}))))
        return self.mastery_snapshot(), self._baro_ux[1]

    def relic_need(self, part: dict) -> dict | None:
        """성유물 보상 부품의 주인(워프레임·무기)을 내가 마스터했는지 {m: todo|prog|done, rank} (게임 동기화 전이면 None)"""
        key = part.get("key") if isinstance(part, dict) else None
        if not key or self.profile is None:
            return None
        with self.lock:
            r = next((r for r in self.view_rows() if r["key"] == key), None)
        if not r:
            return None
        m = r.get("prime") if part.get("prime") else r
        st = m.get("status") if isinstance(m, dict) else None
        if st not in ("mastered", "progress", "none", "check40"):
            return None
        return {"m": "done" if st in ("mastered", "check40") else "prog" if st == "progress" else "todo", "rank": m.get("rank")}

    def circuit_marks(self, w: dict) -> dict:
        """두비리 순환로 일반 워프레임에 내 마스터리 표시 (휴대폰 docs/app.js renderWorld 와 같은 규칙, 게임 동기화 전이면 표시 안 함)"""
        c = w.get("circuit") if isinstance(w, dict) else None
        if not isinstance(c, dict):
            return w
        rank = world.circuit_rank()
        c = {**c, "hard": world.rank_hard(c.get("hard") or [], rank.get)}  # 인카논 1~5순위
        w = {**w, "circuit": c}
        if not c.get("normal") or self.profile is None:
            return w
        rows = {r["key"]: r for r in self.view_rows() if r["slot"] == "warframe"}
        normal = []
        for x in c["normal"]:
            m = (rows.get(x.get("k")) or {}).get("base") if isinstance(x, dict) else None
            st = m.get("status") if isinstance(m, dict) else None
            if st in ("mastered", "progress", "none", "check40"):
                x = {**x, "m": "done" if st in ("mastered", "check40") else "prog" if st == "progress" else "todo", "rank": m.get("rank")}
            normal.append(x)
        return {**w, "circuit": {**c, "normal": normal}}

    def baro_marks(self, w: dict) -> dict:
        """바로 키티어 물건 중 컬렉션 항목에 내 마스터리 표시 (m: 'todo' 안 함 · 'prog' 랭크 중 · 'done' 완료, key·rank)
        — 휴대폰 docs/app.js baroMark 와 같은 규칙. 게임 동기화 전이면 표시 안 함 (모드·장식은 알 수 없어서 그대로)"""
        b = w.get("baro") if isinstance(w, dict) else None
        if not b or not b.get("items") or self.profile is None:
            return w
        by: dict[str, tuple] = {}
        for r in self.view_rows():
            if r["slot"] in ("exalted", "kdrive") or r.get("founder"):  # K-드라이브는 아래 kdrive_cands 로 (얻는 법이 mxp.json 에)
                continue
            ko = r.get("ko") or r["en"]
            parts = [(r["en"], r["base"], ko), (f"{r['en']} Prime", r.get("prime"), f"{ko} 프라임")] if r["slot"] == "warframe"                 else [(r["en"], r, ko)]
            for en, m, name in parts:
                e = self.catalog.find(en) if m else None
                for u in (e.unique_names if e else []):
                    by[u.lower()] = (r["key"], m, name)
        items = []
        for it in b["items"]:
            hit = by.get(str(it.get("u") or ""))
            if hit and hit[1].get("status") in ("mastered", "progress", "none", "check40"):
                st = hit[1]["status"]
                it = {**it, "name": hit[2], "key": hit[0], "m": "done" if st in ("mastered", "check40") else "prog" if st == "progress" else "todo",
                      "rank": hit[1].get("rank")}
            items.append(it)
        return {**w, "baro": {**b, "items": items}}

    def invasion_marks(self, w: dict) -> dict:
        """침공 보상 중 무기 설계도·부품에 내 마스터리 표시 (m·key·rank, 휴대폰 docs/app.js invMark 와 같은 규칙):
        이름의 마지막 낱말(배럴·설계도…)을 뺀 낱말 묶음 = 컬렉션 한국어 이름의 낱말 묶음 ('트윈 바이퍼즈 레이스 배럴' = '레이스 트윈 바이퍼즈').
        게임 동기화 전이면 표시 안 함"""
        inv = w.get("invasions") if isinstance(w, dict) else None
        if not inv or self.profile is None:
            return w
        by: dict[str, dict] = {}
        for r in self.view_rows():
            if r["slot"] in ("exalted", "warframe") or r.get("founder"):
                continue
            by[" ".join(sorted(str(r.get("ko") or r["en"]).split()))] = r

        def mark(x):
            if not isinstance(x, dict) or "/recipes/" not in str(x.get("u") or ""):
                return x
            r = by.get(" ".join(sorted(str(x.get("name") or "").split()[:-1])))
            st = r.get("status") if r else None
            if st not in ("mastered", "progress", "none", "check40"):
                return x
            return {**x, "key": r["key"], "m": "done" if st in ("mastered", "check40") else "prog" if st == "progress" else "todo",
                    "rank": r.get("rank")}
        out = [{**i, "attR": [mark(x) for x in i.get("attR") or []], "defR": [mark(x) for x in i.get("defR") or []]}
               if isinstance(i, dict) else i for i in inv]
        return {**w, "invasions": out}

    def mxp_info(self, full: bool = False) -> dict | None:
        """마스터리 XP 합계·다음 MR까지 (mxp.py). full 이면 행성별 노드 진행도·쉽게 채울 수 있는 것 추천까지"""
        snap = self.mastery_snapshot()
        if not snap or not isinstance(snap.get("mr"), int):
            return None
        flags = store.load()
        rows = self.view_rows()
        max_of = {r["key"]: r.get("maxRank") for r in rows if r["slot"] not in ("warframe", "exalted")}
        frame_keys = {r["key"] for r in rows if r["slot"] in mxp.FRAME_SLOTS}
        out = mxp.summary(snap["mxp"], snap["mr"], mxp.adjust40(snap["items"], flags, max_of, frame_keys))
        if not full or not out:
            return out
        code = self.STATUS_CODE
        cands = []
        for r in rows:
            if r["slot"] == "exalted" or r.get("founder"):
                continue
            if r["slot"] == "warframe":
                for part, en, nm, owned, key in ((r["base"], r["en"], r.get("ko") or r["en"], r.get("owned"), r["key"]),
                                                 (r.get("prime"), f"{r['en']} Prime", f"{r.get('ko') or r['en']} 프라임",
                                                  r.get("primeOwned"), r["key"] + ":prime")):
                    if part and part.get("exists"):
                        cands.append({"key": key, "name": nm, "slot": "warframe", "code": code.get(part["status"], "u"),
                                      "rank": part.get("rank"), "max": part.get("maxRank"), "mr": None, "owned": bool(owned),
                                      "ez": mxp.ease(self.catalog.how_to_get(en) or {}, r["key"])})
            else:
                cands.append({"key": r["key"], "name": r.get("ko") or r["en"], "slot": r["slot"], "code": code.get(r.get("status"), "u"),
                              "rank": r.get("rank"), "max": r.get("maxRank"), "mr": r.get("mr"), "owned": bool(r.get("owned")),
                              "ez": mxp.ease(self.catalog.how_to_get(r["en"]) or {}, r["key"])})
        cands += mxp.kdrive_cands(snap["mxp"])  # K-드라이브 덱 (컬렉션에 없음)
        return {**out, "rec": mxp.recommend(cands, snap["mr"]), "planets": mxp.node_view(snap["mxp"])}

    def sync(self) -> dict:
        if not self.account_id:
            return {"ok": False, "kind": "no_account", "message": "먼저 계정을 연결해 주세요."}
        remaining = prof.cooldown_remaining()
        if remaining > 0:
            cache = prof.last_cache(self.account_id)
            if cache and self.profile is not None:
                res = self.apply_profile(self.profile, "cache")
                res["cooldown"] = remaining
                return res
            return {"ok": False, "kind": "cooldown", "cooldown": remaining,
                    "message": f"서버 보호를 위해 {remaining // 60}분 {remaining % 60}초 뒤에 다시 할 수 있습니다."}
        try:
            p, _ = prof.fetch(self.account_id)
        except prof.ProfileError as e:
            can_browser = e.kind in (prof.NETWORK, prof.FORMAT, prof.OTHER) or e.status == 403
            return {"ok": False, "kind": e.kind, "message": str(e), "canBrowser": can_browser,
                    "profileUrl": prof.profile_url(self.account_id)}
        return self.apply_profile(p, "server")

    def sync_from_text(self, text: str) -> dict:
        if not self.account_id:
            return {"ok": False, "kind": "no_account", "message": "먼저 계정을 연결해 주세요."}
        try:
            p, _ = prof.save_browser_copy(text, self.account_id)
        except prof.ProfileError as e:
            return {"ok": False, "kind": e.kind, "message": str(e)}
        return self.apply_profile(p, "browser")

    # ------------------------------------------------------------------ 클립보드
    def clip_watch(self) -> dict:
        self.clip_baseline = winutil.clipboard_text()
        return {"ok": True, "supported": winutil.IS_WIN or bool(self.clip_baseline is not None)}

    def clip_check(self, mode: str) -> dict:
        text = winutil.clipboard_text()
        if not text or text == self.clip_baseline:
            return {"found": False}
        self.clip_baseline = text
        if mode == "account":
            if prof.is_console_command(text):  # 방금 [명령 복사]를 누른 것
                return {"found": False, "copied": True}
            found = prof.extract_account_id(text)
            if found:
                return {"found": True, **self.set_account(found)}
            return {"found": False}
        if mode == "profile":
            if prof.looks_like_profile(text):
                res = self.sync_from_text(text)
                return {"found": res.get("ok", False), **res}
            if "{" in text:
                return {"found": False, "hint": "내 정보가 아닌 내용이 복사되었습니다. 페이지가 비어 있거나 오류면 몇 시간 뒤에 다시 해 주세요."}
        return {"found": False}

    # ------------------------------------------------------------------ 커뮤니티 알림
    def show_popup(self, title: str, text: str) -> None:
        winutil.tray_notify(title, text, on_click=self.popup_clicked)

    def popup_clicked(self) -> None:
        self.focus_seq += 1
        winutil.focus_app_window()

    # ------------------------------------------------------------------ 가져오기 / 목록
    def import_excel(self, name: str, data: bytes) -> dict:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / (Path(name).name or "import.xlsx")
            f.write_bytes(data)
            try:
                res = store.import_excel(f)
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "message": f"엑셀을 읽지 못했습니다: {e}"}
        if not res["sheets"]:
            return {"ok": False, "message": "'영문명' 열이 있는 체크리스트가 아닙니다."}
        updates = {}
        for key, fields in res["updates"].items():
            f = {k: v for k, v in fields.items() if k in store.FIELDS}
            entry = self.catalog.find(key)
            if fields.get("masteredMark") and entry and entry.max_rank > 30:
                f["rank40"] = True  # 랭크 40 무기는 엑셀의 '완료' 표시를 믿는다
            if f:
                updates[key] = f
        count = store.merge(updates)
        return {"ok": True, "message": f"{len(updates)}개 항목에서 체크 {count}칸을 가져왔습니다."}

    def install_update(self) -> dict:
        info = update.check()
        if not info.get("available"):
            return {"ok": False, "message": "이미 최신 버전입니다."}
        if not info.get("canInstall"):
            return {"ok": False, "message": "자동 업데이트를 할 수 없습니다. 다운로드 페이지에서 받아 주세요.", "page": info.get("page")}

        def run() -> None:
            try:
                update.install(info)
            except Exception as e:  # noqa: BLE001
                _log_error(e)
                update._set(state="error", message=f"업데이트하지 못했습니다: {e}")
                return
            self.quit_at = time.time() + 1.5  # 창에 '다시 켜는 중'을 보여 줄 시간

        update._set(state="start", done=0, total=0, message="")
        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    def update_catalog(self) -> dict:
        try:
            count, _ = catalog_update.update()
        except Exception as e:  # noqa: BLE001
            _log_error(e)
            return {"ok": False, "message": f"목록을 받지 못했습니다: {e}"}
        with self.lock:
            self.catalog = self._load_catalog()
        return {"ok": True, "message": f"무기·워프레임 목록과 얻는 법을 최신으로 바꿨습니다 ({count}개)."}


# ====================================================================== HTTP

def make_handler(app: AppState, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "wf-mastery-sync"

        def log_message(self, *args) -> None:  # 콘솔 출력 안 함
            pass

        # ---------------------------------------------------------- 응답 도우미
        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _authed(self, query: dict) -> bool:
            return secrets.compare_digest(self.headers.get("X-Token", "") or query.get("t", [""])[0], token)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 50 * 1024 * 1024:
                raise ValueError("너무 큰 요청")
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")

        # ---------------------------------------------------------- GET
        def do_GET(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            q = parse_qs(url.query)
            try:
                if url.path == "/":
                    if not self._authed(q):
                        page = "<meta charset=utf-8><p style='font:16px sans-serif;padding:40px'>프로그램을 다시 실행해 주세요.</p>"
                        return self._send(403, page.encode("utf-8"), "text/html; charset=utf-8")
                    return self._index()
                if url.path in ("/favicon.ico", "/app.ico"):
                    return self._send(200, paths.ICON_FILE.read_bytes(), "image/x-icon")
                if url.path.startswith("/static/"):
                    return self._static(url.path[len("/static/"):])
                if url.path == "/api/hello":
                    return self._json({"app": "wf-mastery-sync", "ok": self._authed(q)})
                if not url.path.startswith("/api/") or not self._authed(q):
                    return self._json({"ok": False, "message": "접근 권한이 없습니다."}, 403)
                if url.path == "/api/state":
                    return self._json(app.state())
                if url.path == "/api/changelog":  # 업데이트 소식 (data/changelog.json)
                    try:
                        items = json.loads((paths.DATA_DIR / "changelog.json").read_text(encoding="utf-8"))["items"]
                    except (OSError, ValueError, KeyError):
                        items = []
                    return self._json({"ok": True, "items": items, "version": __version__})
                if url.path == "/api/items":
                    rows, hon = app.view_rows(), app.hon_rows()
                    return self._json({"items": rows, "honoria": hon,
                                       "summary": {**library.summary(rows), "honoria": honoria.summary(hon)}})
                if url.path == "/api/item":
                    key = q.get("key", [""])[0]
                    row = next((r for r in app.rows() if r["key"] == key), None)
                    if not row:
                        return self._json({"ok": False, "message": "항목을 찾지 못했습니다."}, 404)
                    return self._json({"ok": True, "item": row, "detail": library.detail(app.catalog, row)})
                if url.path == "/api/login/status":
                    return self._json(app.login_status())
                if url.path == "/api/clipboard":
                    return self._json(app.clip_check(q.get("mode", ["account"])[0]))
                if url.path == "/api/update":
                    return self._json(update.check(force=q.get("force", ["0"])[0] == "1"))
                if url.path == "/api/update/status":
                    return self._json(update.progress())
                if url.path == "/api/world":
                    return self._json(app.invasion_marks(app.circuit_marks(app.baro_marks(world.get(force=q.get("force", ["0"])[0] == "1")))))
                if url.path == "/api/relicpicks":  # 월드 '성유물 추천' (relicpicks.py, 1시간 기억)
                    return self._json(relicpicks.data())
                if url.path == "/api/chores":
                    return self._json(chores.state())
                if url.path == "/api/codex":  # 모드·아케인 도감 (codex.py, data/codex.json)
                    return self._json({"ok": True, **codex.data()})
                if url.path == "/api/bosses":  # 히든 보스 · 어콜레이드 글리프 (bosses.py, data/bosses.json)
                    return self._json({"ok": True, **bosses.view(store.load(), app.hon_rows(False))})
                if url.path == "/api/codex/src":  # 도감 [전부 보기]
                    return self._json({"ok": True, "src": codex.full_sources(q.get("n", [""])[0][:80])})
                if url.path == "/api/mxp":  # 다음 MR까지 (mxp.py)
                    return self._json({"ok": True, "mxp": app.mxp_info(full=True)})
                if url.path == "/api/stats":  # 친구 컬렉션 통계 (마스터 완료만)
                    return self._json(app.stats_view())
                if url.path == "/api/riven/weapons":
                    return self._json({"weapons": riven_session.weapon_list()})
                if url.path == "/api/riven/info":
                    res = riven_session.info(q.get("name", [""])[0])
                    if not res:
                        return self._json({"ok": False, "message": "리벤을 쓸 수 없는 무기입니다."}, 404)
                    return self._json({"ok": True, **res})
                if url.path == "/api/riven/session":
                    return self._json(app.riven.state())
                if url.path == "/api/riven/plan":
                    return self._json(app.riven.plan())
                if url.path == "/api/relic/state":
                    return self._json(app.relic.state())
                if url.path == "/api/mobile":  # 휴대폰에서 보기 (주소 + 계정 번호, QR 코드용)
                    base = update.mobile_url()
                    linked = share.enabled() and share.me()["mode"] == "account"
                    acc = app.account_id or ""
                    return self._json({"ok": bool(base), "base": base, "linked": linked,
                                       "url": f"{base}#a={acc}" if base and acc else base})
                if url.path == "/api/sync/status":
                    return self._json(app.cloud.status())
                if url.path == "/api/favs":  # 즐겨찾기한 글 id
                    return self._json({"ok": True, "ids": favs.ids()})
                if url.path == "/api/alerts":  # 월드·숙제 알림 설정
                    return self._json({"ok": True, "prefs": alerts.prefs()})
                if url.path == "/api/notify":  # 커뮤니티 알림 (fresh=1 이면 서버에 다시 물음, 15초에 한 번까지)
                    if q.get("fresh", ["0"])[0] == "1":
                        return self._json(app.notifier.poll())
                    return self._json(app.notifier.state())
                if url.path == "/api/scan/status":
                    return self._json(app.scan.status())
                if url.path == "/api/scan/shot":  # 빌드 화면 읽기 때 찍은 게임 화면 (글 이미지로)
                    return self._json({"ok": bool(app.scan.shot), "image": app.scan.shot,
                                       "message": "" if app.scan.shot else "찍은 화면이 없습니다."})
                if url.path.startswith("/api/share/"):
                    return self._json(self._share_get(url.path[len("/api/share/"):], q))
                return self._json({"ok": False, "message": "없는 주소"}, 404)
            except Exception as e:  # noqa: BLE001
                _log_error(e)
                return self._json({"ok": False, "message": f"오류가 났습니다: {e}"}, 500)

        def _index(self) -> None:
            """첫 화면: 고른 테마를 미리 넣어서 보낸다 (밝았다가 어두워지는 깜빡임 방지)"""
            html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
            theme = settings.load()["theme"]
            if theme != "auto":
                html = html.replace('<html lang="ko">', f'<html lang="ko" data-theme="{theme}">', 1)
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

        def _static(self, name: str) -> None:
            f = (WEB_DIR / name).resolve()
            if WEB_DIR.resolve() not in f.parents or not f.is_file():
                return self._send(404, b"not found", "text/plain")
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            self._send(200, f.read_bytes(), ctype)

        # ---------------------------------------------------------- POST
        def do_POST(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if url.path == "/api/bye" and self._authed(q):  # 창 닫힘 (sendBeacon)
                app.bye_at = time.time()
                return self._send(204, b"", "text/plain")
            if not self._authed(q):
                return self._json({"ok": False, "message": "접근 권한이 없습니다."}, 403)
            try:
                body = self._body()
                p = url.path
                if p == "/api/ping":
                    app.last_ping, app.bye_at = time.time(), None
                    return self._json({"ok": True, "syncSeq": app.cloud.seq,
                                       "syncError": app.cloud.error if app.cloud.state == "error" else "",
                                       "notifySeq": app.notifier.seq, "notifyN": len(app.notifier.items),
                                       "focusSeq": app.focus_seq})
                if p == "/api/notify/read-all":
                    return self._json(app.notifier.read_all())
                if p == "/api/favs":  # 즐겨찾기 켜기·끄기 {id, on}
                    try:
                        return self._json({"ok": True, "ids": favs.set_fav(str(body.get("id", "")), bool(body.get("on")))})
                    except ValueError as e:
                        return self._json({"ok": False, "message": str(e)})
                if p == "/api/alerts":  # 월드·숙제 알림 설정 바꾸기 (여러 기기에서 맞춤)
                    return self._json({"ok": True, "prefs": alerts.set_prefs(body)})
                if p == "/api/notify/popup":  # 윈도우 알림 켜기·끄기
                    settings.update({"popup": bool(body.get("on"))})
                    return self._json(app.notifier.state())
                if p == "/api/sync/now":  # 지금 맞추기
                    return self._json({"ok": True, **app.cloud.sync_once()})
                if p == "/api/flag":
                    flags = store.set_flag(str(body["key"]), str(body["field"]), bool(body["value"]))
                    if body.get("field") == "rank40" or str(body["key"]).startswith(honoria.PREFIX):  # 마스터 완료·아너리아 → 친구 통계도
                        app.stats_kick()
                    return self._json({"ok": True, "flags": flags})
                if p == "/api/account":
                    found = prof.extract_account_id(str(body.get("text", "")))
                    if not found:
                        return self._json({"ok": False, "message": "24자리 계정 번호를 찾지 못했습니다. 페이지 전체를 복사했는지 확인해 주세요."})
                    return self._json(app.set_account(found))
                if p == "/api/login/start":
                    return self._json(app.login_start())
                if p == "/api/login/stop":
                    if app.login:
                        app.login.stop()
                    return self._json({"ok": True})
                if p == "/api/clipboard/watch":
                    return self._json(app.clip_watch())
                if p == "/api/sync":
                    return self._json(app.sync())
                if p == "/api/sync/paste":
                    return self._json(app.sync_from_text(str(body.get("text", ""))))
                if p == "/api/import":
                    return self._json(app.import_excel(str(body.get("name", "")), base64.b64decode(body.get("data", ""))))
                if p == "/api/catalog/update":
                    return self._json(app.update_catalog())
                if p == "/api/settings":
                    return self._json({"ok": True, "settings": settings.update(body)})
                if p == "/api/market/open":  # 워프레임 마켓을 평소 쓰는 브라우저로
                    kind, en = str(body.get("kind") or "home"), str(body.get("en") or "")
                    if kind == "riven":
                        url, found = market.riven_url(en)
                    elif kind == "item":
                        url, found = market.item_url(en)
                    else:
                        url, found = market.SITE, True
                    import webbrowser
                    if not os.environ.get("WFMS_NO_WINDOW"):
                        webbrowser.open(url)
                    return self._json({"ok": True, "url": url, "found": found})
                if p == "/api/market/riven":  # 리벤 경매 시세 ([리벤 시세]를 누를 때만)
                    try:
                        return self._json(market.riven_prices(str(body.get("name", ""))[:80]))
                    except Exception as e:  # noqa: BLE001 - 마켓이 안 될 때
                        _log_error(e)
                        return self._json({"ok": False, "message": "리벤 시세를 불러오지 못했습니다. 잠시 뒤 다시 해 주세요."})
                if p == "/api/market/prices":  # 세트·부품 시세 ([시세 보기]를 누를 때만)
                    names = [str(n) for n in (body.get("names") or []) if isinstance(n, str)][:12]
                    rows = market.prices(names)
                    return self._json({"ok": True, "rows": rows})
                if p == "/api/diag/report":  # 문제 신고용 파일 (zip) 만들기
                    return self._json(app.diag_report(str(body.get("note", "")), body.get("mode", "post")))
                if p == "/api/share/files-zip":  # 신고 글의 파일·사진을 zip 으로 받기
                    try:
                        res = diag.save_post_files(str(body.get("id", "")))
                    except (share.ShareError, OSError, ValueError) as e:
                        return self._json({"ok": False, "message": f"파일을 받지 못했습니다: {e}"})
                    diag.reveal(res["path"])
                    return self._json({"ok": True, **res})
                if p == "/api/open-folder":
                    winutil.open_folder(ocr.debug_dir() if body.get("sub") == "ocr" else paths.user_dir())
                    return self._json({"ok": True})
                if p == "/api/update/install":
                    return self._json(app.install_update())
                if p.startswith("/api/chores/"):
                    return self._json(self._chores(p[len("/api/chores/"):], body))
                if p == "/api/riven/session":
                    return self._json(app.riven.configure(body))
                if p == "/api/riven/grade":
                    return self._json(app.riven.grade(body.get("lines") or [], body.get("rank"), body.get("weapon")))
                if p == "/api/riven/read":
                    return self._json(app.riven.read_screen())
                if p == "/api/overlay/open":
                    return self._json(app.riven.open_overlay())
                if p == "/api/overlay/close":
                    return self._json(app.riven.close_overlay())
                if p == "/api/relic/open":  # 성유물 보상 창
                    return self._json(app.relic.open_overlay())
                if p == "/api/relic/close":
                    return self._json(app.relic.close_overlay())
                if p == "/api/relic/read":
                    return self._json(app.relic.read_screen())
                if p == "/api/scan/start":
                    return self._json(app.scan.start(body.get("groups") or None))
                if p == "/api/scan/later":
                    return self._json(app.scan.later(body.get("groups") or None, float(body.get("delay") or 5)))
                if p == "/api/scan/cancel":
                    return self._json(app.scan.cancel())
                if p.startswith("/api/share/"):
                    return self._json(self._share_post(p[len("/api/share/"):], body))
                return self._json({"ok": False, "message": "없는 주소"}, 404)
            except (ValueError, share.ShareError) as e:
                return self._json({"ok": False, "message": str(e)}, 400)
            except Exception as e:  # noqa: BLE001
                _log_error(e)
                return self._json({"ok": False, "message": f"오류가 났습니다: {e}"}, 500)

        # ---------------------------------------------------------- 커뮤니티
        def _share_get(self, action: str, q: dict) -> dict:
            one = lambda k, d="": q.get(k, [d])[0]  # noqa: E731
            try:
                if action == "status":
                    return {"ok": True, "enabled": share.enabled(), "me": share.me(),
                            "admin": share.is_admin(force=one("fresh") == "1") if share.enabled() else False}
                if action == "mods":
                    return share.mod_data()
                if action == "accounts":  # (관리자) 비밀번호를 정한 계정들
                    return {"ok": True, "accounts": share.list_accounts()}
                if action == "people":  # (관리자) 사람 관리: 관리자 지정·이름 태그
                    return {"ok": True, "people": share.list_people(), "owner": share.is_owner(), "colors": list(share.TAG_COLORS)}
                if action == "admin-sql":
                    return {"ok": True, "sql": share.admin_sql()}
                if action == "posts":
                    res = share.list_posts(board=one("board") or None, item=one("item") or None, slot=one("slot") or None,
                                           q=one("q") or None, sort=one("sort", "new"), mine=one("mine") == "1",
                                           limit=int(one("limit", "30")), offset=int(one("offset", "0")),
                                           ids=favs.ids() if one("fav") == "1" else None,
                                           items=one("items").split(",") if one("items") else None)
                    return {"ok": True, **res}
                if action == "tagnames":  # 글쓰기의 '@' 사람 고르기
                    return {"ok": True, "names": share.tag_people()}
                if action == "post":
                    res = share.get_post(one("id"))
                    try:
                        app.notifier.saw_post(res["post"], res["comments"], res.get("edits") or [])  # 열어 본 글은 알림에서 읽음으로
                    except Exception as e:  # noqa: BLE001 - 알림 기록 실패가 글 보기를 막으면 안 됨
                        _log_error(e)
                    return {"ok": True, **res}
            except share.ShareError as e:
                return {"ok": False, "message": str(e)}
            raise ValueError("없는 동작")

        def _share_post(self, action: str, body: dict) -> dict:
            try:
                if action == "save":
                    board = str(body.get("board", "build"))
                    images = body.get("images")  # None 이면 이미지는 그대로
                    if images is not None:
                        share.clean_images(images)  # 글을 올리기 전에 이미지부터 확인
                    if body.get("id"):
                        share.update(str(body["id"]), body, board, body.get("slot"), images=images is not None)
                        post_id = str(body["id"])
                    else:
                        post_id = share.create(board, body, str(body.get("item_key") or ""), str(body.get("item_name") or ""),
                                               str(body.get("slot") or ""))
                    res = {"ok": True, "id": post_id}
                    if images is not None and (images or body.get("id")):
                        try:
                            res["images"] = share.set_images(post_id, images)
                        except share.ShareError as e:  # 글은 올라갔고 이미지만 실패
                            res["imageError"] = str(e)
                    return res
                if action == "delete":
                    share.delete(str(body["id"]))
                    return {"ok": True}
                if action == "comment":
                    return {"ok": True, "id": share.add_comment(str(body["post_id"]), str(body.get("body", "")),
                                                                str(body.get("parent") or "") or None)}
                if action == "comment/delete":
                    share.delete_comment(str(body["id"]))
                    return {"ok": True}
                if action == "like":
                    return {"ok": True, **share.toggle_like(str(body["post_id"]))}
                if action == "set-admin":  # (최고 관리자) 관리자 지정·해제
                    return {"ok": True, "admin": share.set_admin(str(body.get("id", "")), bool(body.get("on")))}
                if action == "set-tag":  # (관리자) 이름 옆 태그
                    return {"ok": True, "tagged": share.set_tag(str(body.get("id", "")), str(body.get("tag", "")), str(body.get("color", "blue")))}
                if action == "reset-account":  # (관리자) 비밀번호 초기화
                    return {"ok": share.reset_account(str(body.get("account", "")))}
                if action == "pin":
                    share.set_pinned(str(body["post_id"]), bool(body.get("on")))
                    return {"ok": True}
                if action == "pair":  # 같이 쓰는 빌드 잇기·끊기 (설정 v17)
                    share.set_pair(str(body.get("a", "")), str(body.get("b", "")), bool(body.get("on")))
                    return {"ok": True, "pairs": share.pairs(str(body.get("a", "")))}
                if action == "solve":
                    share.set_solved(str(body["post_id"]), bool(body.get("on")), body.get("comment_id") or None)
                    return {"ok": True}
                if action == "link":
                    res = share.link_account(str(body.get("password") or ""))
                    if res.get("ok"):
                        app.cloud.kick(0.5)  # 바로 체크 맞추기 (이 PC 것 + 다른 PC 것 합치기)
                    return res
                if action == "unlink":
                    return share.unlink_account()
            except share.ShareError as e:
                return {"ok": False, "message": str(e)}
            raise ValueError("없는 동작")

        def _chores(self, action: str, body: dict) -> dict:
            if action == "bump":
                return chores.bump(str(body["id"]), int(body.get("delta", 1)))
            if action == "upsert":
                return chores.upsert(body)
            if action == "remove":
                return chores.remove(str(body["id"]))
            if action == "graduate":
                return chores.graduate(str(body["id"]), bool(body.get("on", True)))
            if action == "pulses":
                return chores.set_pulses(body)
            if action == "reset":
                return chores.reset_defaults()
            if action == "order":
                return chores.reorder([str(x) for x in body.get("order") or []],
                                      [str(x) for x in body["side"]] if isinstance(body.get("side"), list) else None)
            raise ValueError("없는 동작")

    return Handler


# ====================================================================== 실행

def _info_file() -> Path:
    return paths.user_dir() / "server.json"


def _running_url() -> str | None:
    """이미 켜진 프로그램이 있으면 그 주소."""
    try:
        info = json.loads(_info_file().read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(info['port'])}"
        with urllib.request.urlopen(f"{url}/api/hello?t={info['token']}", timeout=1.5) as resp:
            if json.loads(resp.read().decode("utf-8")).get("ok"):
                return f"{url}/?t={info['token']}"
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        pass
    return None


def serve(open_window: bool = True, port: int = 0) -> None:
    update.cleanup_after_update()  # 업데이트로 새로 켜졌으면 남은 update exe 지우기
    existing = _running_url()
    if existing:
        if open_window:
            winutil.open_app_window(existing)
        return

    app = AppState()
    app.cloud.start()
    alerts.baro_source = app.baro_alert_source  # 바로 키티어 알림에 마스터 안 한 것 (테스트는 켜지 않음)
    world.vendor_source = vendors.current  # 코다·테넷 상인 보너스 (위키 사용자 제보, 테스트는 켜지 않음)
    world.acrithis_source = vendors.acrithis_now  # 아크리티스 이번 주 상품 (같은 위키 응답)
    world.descendia_source = vendors.descendia_now  # 디센디아 층별 보상 (같은 위키 응답)
    app.notifier.start()
    stats.start()
    app.stats_kick(10)  # 켤 때 한 번 (이미 올린 것과 같으면 안 올림)
    token = secrets.token_urlsafe(18)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, token))
    server.daemon_threads = True
    real_port = server.server_address[1]
    url = f"http://127.0.0.1:{real_port}/?t={token}"
    _info_file().write_text(json.dumps({"port": real_port, "token": token}), encoding="utf-8")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if open_window:
        winutil.open_app_window(url)
    else:
        print(url, flush=True)

    try:
        while True:
            time.sleep(1)
            now = time.time()
            if app.bye_at and now - app.bye_at > BYE_GRACE:
                break
            if app.quit_at and now > app.quit_at:
                break
            if app.last_ping is None:
                if open_window and now - app.started > FIRST_PING_TIMEOUT:
                    break
            elif now - app.last_ping > PING_TIMEOUT:
                break
    except KeyboardInterrupt:
        pass
    finally:
        if app.login:
            app.login.stop()
        app.riven.close_overlay()
        app.relic.close_overlay()
        app.scan.cancel()
        winutil.tray_close()
        server.shutdown()
        try:
            info = json.loads(_info_file().read_text(encoding="utf-8"))
            if info.get("token") == token:
                _info_file().unlink()
        except (OSError, ValueError):
            pass


def main() -> None:
    try:
        serve()
    except Exception as e:  # noqa: BLE001
        _log_error(e)
        winutil.message_box(f"프로그램을 시작하지 못했습니다.\n{e}\n\n기록: {paths.error_log()}")
        raise
