"""'로그인 창'으로 계정 연결.

warframe.com 은 로그인하면 'user-info' 쿠키에 {"user_id": ...} 를 넣어 둔다.
이 프로그램 전용 브라우저 창(Edge/Chrome, 임시 프로필)을 열어 사용자가 직접 로그인하게 하고,
그 창의 쿠키 중 warframe.com 의 user-info 하나만 읽어 계정 번호를 얻는다.

- 비밀번호는 사용자가 진짜 warframe.com 페이지(주소창이 보이는 일반 창)에 직접 입력한다. 이 프로그램은 보지 않는다.
- 읽는 쿠키는 임시 프로필 것뿐이고, 연결이 끝나면 창을 닫고 임시 프로필을 지운다.
- 창 제어는 브라우저 기본 기능(DevTools 프로토콜, 127.0.0.1 전용)을 쓴다. 웹소켓은 표준 라이브러리로 직접 구현.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import unquote

from . import paths, winutil

LOGIN_URL = "https://www.warframe.com/login"
COOKIE_NAME = "user-info"
COOKIE_DOMAIN = "warframe.com"
TIMEOUT = 15 * 60


# ---------------------------------------------------------------- 아주 작은 웹소켓 클라이언트

def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("연결이 끊겼습니다")
        buf += chunk
    return buf


def _send_text(sock: socket.socket, text: str) -> None:
    data = text.encode("utf-8")
    head = bytearray([0x81])
    n = len(data)
    if n < 126:
        head.append(0x80 | n)
    elif n < 65536:
        head.append(0x80 | 126)
        head += struct.pack(">H", n)
    else:
        head.append(0x80 | 127)
        head += struct.pack(">Q", n)
    mask = os.urandom(4)
    sock.sendall(bytes(head) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


def _recv_message(sock: socket.socket) -> str | None:
    parts = []
    while True:
        b1, b2 = _recv_exact(sock, 2)
        fin, opcode = b1 & 0x80, b1 & 0x0F
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack(">H", _recv_exact(sock, 2))[0]
        elif n == 127:
            n = struct.unpack(">Q", _recv_exact(sock, 8))[0]
        mask = _recv_exact(sock, 4) if b2 & 0x80 else None
        payload = _recv_exact(sock, n) if n else b""
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        if opcode == 0x8:  # close
            return None
        if opcode == 0x9:  # ping → pong
            sock.sendall(bytes([0x8A, 0x80 | len(payload)]) + b"\0\0\0\0" + payload)
            continue
        if opcode in (0x1, 0x0):
            parts.append(payload)
            if fin:
                return b"".join(parts).decode("utf-8", errors="replace")


def cdp_call(port: int, path: str, method: str, params: dict | None = None, timeout: float = 5) -> dict:
    """DevTools 프로토콜 명령 1개를 보내고 결과를 받는다."""
    sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                      f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("브라우저가 응답하지 않습니다")
            buf += chunk
        if b" 101 " not in buf.split(b"\r\n", 1)[0]:
            raise ConnectionError("브라우저 제어 연결이 거절되었습니다")
        _send_text(sock, json.dumps({"id": 1, "method": method, "params": params or {}}))
        while True:
            msg = _recv_message(sock)
            if msg is None:
                raise ConnectionError("연결이 닫혔습니다")
            data = json.loads(msg)
            if data.get("id") == 1:
                if "error" in data:
                    raise RuntimeError(data["error"].get("message", "오류"))
                return data.get("result", {})
    finally:
        try:
            sock.close()
        except OSError:
            pass


def bring_to_front(port: int) -> bool:
    """로그인 창이 프로그램 창 뒤에 숨어 뜨는 일이 있어서, 앞으로 꺼낸다 (실패해도 그만)."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as r:
            targets = json.loads(r.read().decode("utf-8"))
        page = next((t for t in targets if t.get("type") == "page"), None)
        if not page:
            return False
        cdp_call(port, f"/devtools/page/{page['id']}", "Page.bringToFront")
        return True
    except (OSError, ValueError, ConnectionError, RuntimeError, StopIteration, KeyError):
        return False


def account_id_from_cookies(cookies: list[dict], domain: str = COOKIE_DOMAIN) -> str | None:
    for c in cookies:
        if c.get("name") != COOKIE_NAME or not str(c.get("domain", "")).lstrip(".").endswith(domain):
            continue
        try:
            uid = str(json.loads(unquote(c.get("value", ""))).get("user_id", "")).lower()
        except (ValueError, AttributeError):
            continue
        if len(uid) == 24 and all(ch in "0123456789abcdef" for ch in uid):
            return uid
    return None


# ---------------------------------------------------------------- 로그인 창

class LoginWindow:
    """로그인 창을 띄우고, 로그인이 끝나면 계정 번호를 돌려준다."""

    def __init__(self, on_found, url: str = LOGIN_URL, domain: str = COOKIE_DOMAIN, browser: str | None = None,
                 extra_args: list[str] | None = None):
        self.on_found = on_found
        self.url = url
        self.domain = domain
        self.browser = browser or winutil.find_app_browser()
        self.extra_args = extra_args or []
        self.profile = paths.user_dir() / "login-window"
        self.proc: subprocess.Popen | None = None
        self.state = "idle"     # idle / starting / waiting / done / closed / error / unsupported
        self.message = ""
        self._stop = threading.Event()

    @property
    def supported(self) -> bool:
        return bool(self.browser)

    def start(self) -> None:
        if not self.browser:
            self.state, self.message = "unsupported", "Edge나 Chrome을 찾지 못했습니다."
            return
        self.stop()
        self._stop.clear()
        shutil.rmtree(self.profile, ignore_errors=True)
        self.profile.mkdir(parents=True, exist_ok=True)
        args = [self.browser, f"--user-data-dir={self.profile}", "--remote-debugging-port=0", "--no-first-run",
                "--no-default-browser-check", "--disable-sync", "--new-window", *self.extra_args, self.url]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(args, creationflags=flags)
        self.state, self.message = "starting", ""
        threading.Thread(target=self._watch, daemon=True).start()

    def _port(self) -> tuple[int, str] | None:
        f = self.profile / "DevToolsActivePort"
        try:
            lines = f.read_text(encoding="utf-8").split()
            return int(lines[0]), lines[1]
        except (OSError, ValueError, IndexError):
            return None

    def _watch(self) -> None:
        started = time.time()
        conn = None
        while not self._stop.is_set():
            if time.time() - started > TIMEOUT:
                self.state, self.message = "error", "시간이 너무 지나서 멈췄습니다. 다시 눌러 주세요."
                break
            if self.proc and self.proc.poll() is not None and conn is None and time.time() - started > 20:
                self.state, self.message = "closed", "창이 닫혔습니다."
                break
            if conn is None:
                conn = self._port()
                time.sleep(0.5)
                continue
            try:
                cookies = cdp_call(conn[0], conn[1], "Storage.getCookies").get("cookies", [])
                if self.state != "waiting":
                    self.state = "waiting"
                    bring_to_front(conn[0])
            except (OSError, ConnectionError, RuntimeError, ValueError):
                if self.proc and self.proc.poll() is not None:
                    self.state, self.message = "closed", "창이 닫혔습니다."
                    break
                time.sleep(1)
                continue
            found = account_id_from_cookies(cookies, self.domain)
            if found:
                self.state = "done"
                try:
                    self.on_found(found)
                finally:
                    self._close(conn)
                break
            time.sleep(1.2)
        self._cleanup_later()

    def _close(self, conn) -> None:
        try:
            cdp_call(conn[0], conn[1], "Browser.close")
        except (OSError, ConnectionError, RuntimeError, ValueError):
            pass

    def _cleanup_later(self) -> None:
        def run():
            for _ in range(30):
                if self.proc is None or self.proc.poll() is not None:
                    break
                time.sleep(0.5)
            for _ in range(10):  # 브라우저가 파일을 놓을 때까지
                shutil.rmtree(self.profile, ignore_errors=True)
                if not self.profile.exists():
                    break
                time.sleep(1)
        threading.Thread(target=run, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        conn = self._port() if self.profile.exists() else None
        if conn and self.proc and self.proc.poll() is None:
            self._close(conn)
