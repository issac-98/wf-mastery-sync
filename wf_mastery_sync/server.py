"""앱 본체: 내 PC 안에서만 열리는 작은 웹 서버 + Edge 앱 창.

- 127.0.0.1(내 PC)에만 열리고, 실행할 때마다 바뀌는 토큰이 있어야 접근된다.
- 창을 닫으면(신호가 끊기면) 스스로 종료한다. 이미 켜져 있으면 창만 다시 띄운다.
"""
from __future__ import annotations

import base64
import json
import mimetypes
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
from . import ocr, riven_session, update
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
        self.riven = riven_session.RivenSession()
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

    def state(self) -> dict:
        st = prof.load_state()
        rows = self.rows()
        return {
            "version": __version__,
            "account": {"connected": bool(self.account_id),
                        "short": f"{self.account_id[:4]}…{self.account_id[-4:]}" if self.account_id else "",
                        "nickname": st.get("nickname", "")},
            "lastSync": st.get("last_sync"),
            "synced": self.profile is not None,
            "cooldown": prof.cooldown_remaining(),
            "catalog": {"date": self.catalog.generated_at[:10], "source": self.catalog.source},
            "summary": library.summary(rows),
            "consoleCommand": prof.CONSOLE_COMMAND,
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
        return {"ok": True, "message": "계정을 연결했어요."}

    def login_start(self) -> dict:
        if self.login:
            self.login.stop()
        self.login = login.LoginWindow(lambda found: self.set_account(found))
        if not self.login.supported:
            return {"ok": False, "supported": False, "message": "Edge나 Chrome을 찾지 못했어요. 아래 '다른 방법'을 써 주세요."}
        try:
            self.login.start()
        except OSError as e:
            _log_error(e)
            return {"ok": False, "supported": True, "message": f"로그인 창을 열지 못했어요: {e}"}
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
        return {"ok": True, "first": before is None, "newly": [names.get(k, k) for k in newly],
                "mastered": len(now_keys), "source": source}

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
                    "message": f"서버 보호를 위해 {remaining // 60}분 {remaining % 60}초 뒤에 다시 할 수 있어요."}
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
                return {"found": False, "hint": "내 정보가 아닌 내용이 복사됐어요. 페이지가 비어 있거나 오류면 몇 시간 뒤에 다시 해 주세요."}
        return {"found": False}

    # ------------------------------------------------------------------ 가져오기 / 목록
    def import_excel(self, name: str, data: bytes) -> dict:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / (Path(name).name or "import.xlsx")
            f.write_bytes(data)
            try:
                res = store.import_excel(f)
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "message": f"엑셀을 읽지 못했어요: {e}"}
        if not res["sheets"]:
            return {"ok": False, "message": "'영문명' 열이 있는 체크리스트가 아니에요."}
        updates = {}
        for key, fields in res["updates"].items():
            f = {k: v for k, v in fields.items() if k in store.FIELDS}
            entry = self.catalog.find(key)
            if fields.get("masteredMark") and entry and entry.max_rank > 30:
                f["rank40"] = True  # 랭크 40 무기는 엑셀의 '완료' 표시를 믿는다
            if f:
                updates[key] = f
        count = store.merge(updates)
        return {"ok": True, "message": f"{len(updates)}개 항목에서 체크 {count}칸을 가져왔어요."}

    def install_update(self) -> dict:
        info = update.check()
        if not info.get("available"):
            return {"ok": False, "message": "이미 최신 버전이에요."}
        if not info.get("canInstall"):
            return {"ok": False, "message": "자동 업데이트를 할 수 없어요. 다운로드 페이지에서 받아 주세요.", "page": info.get("page")}

        def run() -> None:
            try:
                update.install(info)
            except Exception as e:  # noqa: BLE001
                _log_error(e)
                update._set(state="error", message=f"업데이트하지 못했어요: {e}")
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
            return {"ok": False, "message": f"목록을 받지 못했어요: {e}"}
        with self.lock:
            self.catalog = self._load_catalog()
        return {"ok": True, "message": f"무기·워프레임 목록과 얻는 법을 최신으로 바꿨어요 ({count}개)."}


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
                    return self._static("index.html")
                if url.path in ("/favicon.ico", "/app.ico"):
                    return self._send(200, paths.ICON_FILE.read_bytes(), "image/x-icon")
                if url.path.startswith("/static/"):
                    return self._static(url.path[len("/static/"):])
                if url.path == "/api/hello":
                    return self._json({"app": "wf-mastery-sync", "ok": self._authed(q)})
                if not url.path.startswith("/api/") or not self._authed(q):
                    return self._json({"ok": False, "message": "접근 권한이 없어요."}, 403)
                if url.path == "/api/state":
                    return self._json(app.state())
                if url.path == "/api/items":
                    rows = app.rows()
                    return self._json({"items": rows, "summary": library.summary(rows)})
                if url.path == "/api/item":
                    key = q.get("key", [""])[0]
                    row = next((r for r in app.rows() if r["key"] == key), None)
                    if not row:
                        return self._json({"ok": False, "message": "항목을 찾지 못했어요."}, 404)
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
                    return self._json(world.get(force=q.get("force", ["0"])[0] == "1"))
                if url.path == "/api/chores":
                    return self._json(chores.state())
                if url.path == "/api/riven/weapons":
                    return self._json({"weapons": riven_session.weapon_list()})
                if url.path == "/api/riven/info":
                    res = riven_session.info(q.get("name", [""])[0])
                    if not res:
                        return self._json({"ok": False, "message": "리벤을 쓸 수 없는 무기예요."}, 404)
                    return self._json({"ok": True, **res})
                if url.path == "/api/riven/session":
                    return self._json(app.riven.state())
                return self._json({"ok": False, "message": "없는 주소"}, 404)
            except Exception as e:  # noqa: BLE001
                _log_error(e)
                return self._json({"ok": False, "message": f"오류가 났어요: {e}"}, 500)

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
                return self._json({"ok": False, "message": "접근 권한이 없어요."}, 403)
            try:
                body = self._body()
                p = url.path
                if p == "/api/ping":
                    app.last_ping, app.bye_at = time.time(), None
                    return self._json({"ok": True})
                if p == "/api/flag":
                    flags = store.set_flag(str(body["key"]), str(body["field"]), bool(body["value"]))
                    return self._json({"ok": True, "flags": flags})
                if p == "/api/account":
                    found = prof.extract_account_id(str(body.get("text", "")))
                    if not found:
                        return self._json({"ok": False, "message": "24자리 계정 번호를 찾지 못했어요. 페이지 전체를 복사했는지 확인해 주세요."})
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
                return self._json({"ok": False, "message": "없는 주소"}, 404)
            except ValueError as e:
                return self._json({"ok": False, "message": str(e)}, 400)
            except Exception as e:  # noqa: BLE001
                _log_error(e)
                return self._json({"ok": False, "message": f"오류가 났어요: {e}"}, 500)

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
    existing = _running_url()
    if existing:
        if open_window:
            winutil.open_app_window(existing)
        return

    app = AppState()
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
        winutil.message_box(f"프로그램을 시작하지 못했어요.\n{e}\n\n기록: {paths.error_log()}")
        raise
