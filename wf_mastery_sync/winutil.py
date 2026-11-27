"""윈도우 기능: 클립보드 읽기, 앱 창 띄우기(Edge/Chrome 앱 모드), 알림 창, 폴더 열기.

윈도우가 아니면 대체 동작을 한다 (개발·테스트용).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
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
