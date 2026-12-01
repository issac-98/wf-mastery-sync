"""전역 단축키 F9 하나를 여러 기능이 나눠 쓴다 (리벤 판정 창, 빌드 화면 읽기).

- 윈도우 RegisterHotKey 로 등록한다. 게임에 키를 보내거나 가로채지 않는다.
- 가장 나중에 등록한 기능이 F9를 받는다 (빌드 읽기를 기다리는 동안은 빌드 읽기, 끝나면 다시 리벤 판정).
"""
from __future__ import annotations

import sys
import threading
import time

VK_F9, MOD_NOREPEAT, WM_HOTKEY, WM_QUIT = 0x78, 0x4000, 0x0312, 0x0012


class HotkeyService:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.handlers: list[tuple[int, object]] = []
        self.ok = False            # 등록 성공 여부 (윈도우가 아니면 항상 False)
        self._tid = None
        self._thread: threading.Thread | None = None
        self._seq = 0

    @property
    def supported(self) -> bool:
        return sys.platform == "win32"

    def push(self, fn) -> int:
        """F9를 받을 기능을 맨 위에 올린다. 돌려준 번호로 pop 한다."""
        with self.lock:
            self._seq += 1
            token = self._seq
            self.handlers.append((token, fn))
            need_start = self.supported and self._thread is None
        if need_start:
            ready = threading.Event()
            self._thread = threading.Thread(target=self._loop, args=(ready,), daemon=True)
            self._thread.start()
            ready.wait(2)
        return token

    def pop(self, token: int) -> None:
        with self.lock:
            self.handlers = [h for h in self.handlers if h[0] != token]
            stop = not self.handlers and self._tid is not None
        if stop:
            self._stop()

    def fire(self) -> None:
        """F9가 눌렸을 때 (테스트에서도 부름)"""
        with self.lock:
            fn = self.handlers[-1][1] if self.handlers else None
        if fn:
            threading.Thread(target=fn, daemon=True).start()

    def _loop(self, ready: threading.Event) -> None:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self._tid = kernel32.GetCurrentThreadId()
        self.ok = bool(user32.RegisterHotKey(None, 1, MOD_NOREPEAT, VK_F9))
        ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    self.fire()
        finally:
            if self.ok:
                user32.UnregisterHotKey(None, 1)
            self.ok = False
            self._tid = None
            self._thread = None

    def _stop(self) -> None:
        tid = self._tid
        if tid and self.supported:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            for _ in range(20):
                if self._thread is None:
                    break
                time.sleep(0.05)
