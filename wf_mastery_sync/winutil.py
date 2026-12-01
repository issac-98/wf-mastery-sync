"""윈도우 기능: 클립보드 읽기, 앱 창 띄우기(Edge/Chrome 앱 모드), 알림 창, 폴더 열기,
알림 영역 아이콘 + 윈도우 알림(커뮤니티 새 댓글 등), 앱 창 앞으로 가져오기.

윈도우가 아니면 대체 동작을 한다 (개발·테스트용).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

IS_WIN = sys.platform == "win32"


def clipboard_text() -> str | None:
    """클립보드의 글자. 글자가 아니거나 읽을 수 없으면 None."""
    override = os.environ.get("WFMS_FAKE_CLIPBOARD")  # 테스트용: 파일 내용을 클립보드로 취급
    if override:
        try:
            return Path(override).read_text(encoding="utf-8")
        except OSError:
            return None
    if not IS_WIN:
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.restype = wintypes.BOOL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    CF_UNICODETEXT = 13
    if not user32.OpenClipboard(None):
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def set_dpi_aware() -> None:
    """화면 캡처 좌표와 창 좌표를 실제 픽셀로 맞춘다 (배율 125%·150% 모니터 대비)."""
    if not IS_WIN:
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # 모니터별 DPI
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def _registry_app_path(exe: str) -> str | None:
    if not IS_WIN:
        return None
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                value, _ = winreg.QueryValueEx(k, None)
                if value and Path(value).is_file():
                    return value
        except OSError:
            continue
    return None


def find_app_browser() -> str | None:
    """주소창 없는 '앱 창'을 띄울 수 있는 브라우저 (Edge 우선, 없으면 Chrome)."""
    if IS_WIN:
        candidates = [_registry_app_path("msedge.exe")]
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            if base:
                candidates.append(str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"))
        candidates.append(_registry_app_path("chrome.exe"))
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if base:
                candidates.append(str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"))
        for c in candidates:
            if c and Path(c).is_file():
                return c
        return None
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def open_app_window(url: str, width: int = 1280, height: int = 860) -> str:
    """앱 창을 띄운다. 어떤 방법으로 열었는지 돌려준다."""
    if os.environ.get("WFMS_NO_WINDOW"):
        return "none"
    browser = find_app_browser()
    if browser:
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen([browser, f"--app={url}", f"--window-size={width},{height}", "--no-first-run",
                              "--no-default-browser-check"], creationflags=flags)
            return "app"
        except OSError:
            pass
    webbrowser.open(url)
    return "browser"


def message_box(text: str, title: str = "워프레임 도우미") -> None:
    if IS_WIN:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
    else:
        print(f"[{title}] {text}", file=sys.stderr)


def open_folder(path: Path) -> None:
    path = Path(path)
    if IS_WIN:
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        webbrowser.open(path.as_uri())


# ---------------------------------------------------------------- 윈도우 알림
# 알림 영역(시계 옆)에 아이콘을 두고 풍선 알림을 띄운다. 윈도우 10·11에서는 화면 오른쪽 아래 알림(알림 센터)으로 보인다.
# 앱 등록(바로 가기·AppID) 없이 되는 방법이라 설치 없는 exe에 맞다. 알림이나 아이콘을 누르면 on_click.

SENT: list[tuple[str, str]] = []  # (윈도우가 아닐 때) 보낸 알림 — 테스트용


class _Tray:
    MSG_SHOW, MSG_ICON, MSG_QUIT = 0x8001, 0x8002, 0x8003  # WM_APP + n

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.pending: list[tuple[str, str]] = []
        self.on_click = None
        self.hwnd = None
        self.added = False
        self.failed = ""
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()

    def show(self, title: str, text: str) -> bool:
        with self.lock:
            self.pending.append((title, text))
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, name="tray", daemon=True)
                self._thread.start()
        self._ready.wait(5)
        if not self.hwnd:
            return False
        import ctypes
        return bool(ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self.hwnd), self.MSG_SHOW, 0, 0))

    def close(self) -> None:
        if self.hwnd:
            import ctypes
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self.hwnd), self.MSG_QUIT, 0, 0)
            t = self._thread
            if t:
                t.join(2)  # 아이콘을 지우고 끝날 때까지 (안 그러면 알림 영역에 아이콘이 남아 보일 수 있음)

    def _loop(self) -> None:  # noqa: C901 - 윈도우 메시지 처리 한 곳에
        import ctypes
        from ctypes import wintypes
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            LRESULT = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            class WNDCLASSW(ctypes.Structure):
                _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                            ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                            ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                            ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                            ("Data4", ctypes.c_ubyte * 8)]

            class NOTIFYICONDATAW(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                            ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
                            ("szTip", ctypes.c_wchar * 128), ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                            ("szInfo", ctypes.c_wchar * 256), ("uVersion", wintypes.UINT),
                            ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", wintypes.DWORD),
                            ("guidItem", GUID), ("hBalloonIcon", wintypes.HICON)]

            user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.DefWindowProcW.restype = LRESULT
            user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
            user32.RegisterClassW.restype = wintypes.ATOM
            user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                               ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                               wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
            user32.CreateWindowExW.restype = wintypes.HWND
            user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                          wintypes.UINT]
            user32.LoadImageW.restype = wintypes.HANDLE
            user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
            user32.RegisterWindowMessageW.restype = wintypes.UINT
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user32.DestroyWindow.argtypes = [wintypes.HWND]
            user32.GetSystemMetrics.argtypes = [ctypes.c_int]
            shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.c_void_p]
            shell32.Shell_NotifyIconW.restype = wintypes.BOOL
            kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            kernel32.GetModuleHandleW.restype = wintypes.HMODULE

            from . import paths
            ico = str(paths.ICON_FILE)
            small = user32.LoadImageW(None, ico, 1, user32.GetSystemMetrics(49), user32.GetSystemMetrics(50), 0x10)  # SM_CXSMICON
            large = user32.LoadImageW(None, ico, 1, 48, 48, 0x10)  # LR_LOADFROMFILE
            taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")

            def nid(flags: int) -> NOTIFYICONDATAW:
                d = NOTIFYICONDATAW()
                d.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
                d.hWnd, d.uID, d.uFlags = self.hwnd, 1, flags
                d.uCallbackMessage = self.MSG_ICON
                d.hIcon = small
                d.szTip = "워프레임 도우미 — 커뮤니티 알림"
                return d

            def add() -> None:
                if not self.added:
                    d = nid(0x1 | 0x2 | 0x4)  # NIF_MESSAGE | NIF_ICON | NIF_TIP
                    self.added = bool(shell32.Shell_NotifyIconW(0, ctypes.byref(d)))  # NIM_ADD

            def show_pending() -> None:
                with self.lock:
                    items, self.pending = self.pending, []
                if not items:
                    return
                add()
                title, text = items[-1]
                d = nid(0x1 | 0x2 | 0x4 | 0x10)  # + NIF_INFO
                d.szInfoTitle = title[:63]
                d.szInfo = text[:255]
                if large:
                    d.dwInfoFlags, d.hBalloonIcon = 0x4 | 0x20, large  # NIIF_USER | NIIF_LARGE_ICON
                else:
                    d.dwInfoFlags = 0x1  # NIIF_INFO
                shell32.Shell_NotifyIconW(1, ctypes.byref(d))  # NIM_MODIFY

            def remove() -> None:
                if self.added:
                    d = nid(0)
                    shell32.Shell_NotifyIconW(2, ctypes.byref(d))  # NIM_DELETE
                    self.added = False

            def proc(hwnd, msg, wp, lp):
                try:
                    if msg == self.MSG_SHOW:
                        show_pending()
                        return 0
                    if msg == self.MSG_ICON:
                        if (lp & 0xFFFF) in (0x405, 0x202):  # NIN_BALLOONUSERCLICK, WM_LBUTTONUP
                            fn = self.on_click
                            if fn:
                                threading.Thread(target=fn, daemon=True).start()
                        return 0
                    if msg == taskbar_created and taskbar_created:  # 탐색기가 다시 켜지면 아이콘 다시
                        self.added = False
                        return 0
                    if msg == self.MSG_QUIT:
                        remove()
                        user32.DestroyWindow(hwnd)
                        return 0
                    if msg == 0x0002:  # WM_DESTROY
                        user32.PostQuitMessage(0)
                        return 0
                except Exception:  # noqa: BLE001 - 창 처리 중 오류로 프로그램이 죽으면 안 됨
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wp, lp)

            self._proc = WNDPROC(proc)  # 지워지지 않게 잡아 둠
            hinst = kernel32.GetModuleHandleW(None)
            wc = WNDCLASSW()
            wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = self._proc, hinst, "wfMasterySyncTray"
            user32.RegisterClassW(ctypes.byref(wc))
            self.hwnd = user32.CreateWindowExW(0, "wfMasterySyncTray", "워프레임 도우미 알림", 0, 0, 0, 0, 0,
                                               None, None, hinst, None)
            if not self.hwnd:
                raise OSError(f"알림 창을 만들지 못함 ({ctypes.get_last_error()})")
        except Exception as e:  # noqa: BLE001
            self.failed = f"{type(e).__name__}: {e}"
            self.hwnd = None
            self._ready.set()
            return
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        self.hwnd = None


_tray = _Tray()


def tray_notify(title: str, text: str, on_click=None) -> bool:
    """윈도우 알림 (오른쪽 아래). 누르면 on_click()"""
    if os.environ.get("WFMS_NO_WINDOW") or not IS_WIN:
        SENT.append((title, text))
        return True
    if on_click:
        _tray.on_click = on_click
    return _tray.show(title, text)


def tray_close() -> None:
    """알림 영역 아이콘 지우기 (프로그램 끝날 때)"""
    if IS_WIN:
        _tray.close()


def focus_app_window(title: str = "워프레임 도우미") -> bool:
    """앱 창(Edge/Chrome 앱 모드)을 찾아 앞으로. 최소화돼 있으면 되살린다."""
    if not IS_WIN or os.environ.get("WFMS_NO_WINDOW"):
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: list = []
    ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        if n and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if buf.value.startswith(title) and cls.value.startswith("Chrome_WidgetWin"):
                found.append(hwnd)
                return False
        return True

    try:
        user32.EnumWindows(ENUM(each), 0)
        if not found:
            return False
        hwnd = found[0]
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        return bool(user32.SetForegroundWindow(hwnd))
    except Exception:  # noqa: BLE001
        return False
