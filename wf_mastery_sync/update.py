"""새 버전 확인 + 한 번 눌러 업데이트 (GitHub Releases).

- 저장소는 data/update.json 의 "repo" (예: "아이디/wf-mastery-sync"). 비어 있으면 이 기능은 꺼진다.
- 프로그램을 켤 때마다 한 번 확인하고, 켜 둔 동안은 1시간에 한 번 (GitHub 공개 API, 로그인 필요 없음).
  (예전에는 6시간 캐시라서, 새 버전을 올린 직후에 껐다 켜도 알림이 안 뜰 수 있었다)
- 업데이트 (v2.13.1~): 새 zip을 받아 exe를 꺼내 프로그램 옆에 'wf-mastery-sync-update.exe'로 두고, 그 새 exe를
  '--finish-update' 로 켠 뒤 이 프로그램은 꺼진다. 새 exe가 이 프로그램이 꺼질 때까지 기다렸다가 자기 자신을 원래 자리에
  덮어쓰고 그걸 켠다. 새로 켜진 프로그램이 남은 update exe를 지운다. (PowerShell을 쓰지 않음)
  · 새 exe를 켤 때 PyInstaller가 넣어 둔 _PYI_* 환경 변수를 지운다. 이게 남아 있으면 새 exe가 자기를 '꺼진 프로그램의
    부속'으로 알고 이미 지워진 임시 폴더를 찾다가 켜지지 않는다 (v2.13.0까지 '창만 닫히고 업데이트가 안 되던' 까닭).
  · 진행 기록: %APPDATA%\\wf-mastery-sync\\update\\update.log
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from . import __version__, net, paths

CHECK_TTL = 3600
_run = {"checked": False}  # 이번 실행에서 서버에 물어봤는지
_lock = threading.Lock()
_progress = {"state": "idle", "done": 0, "total": 0, "message": ""}


def repo() -> str:
    env = os.environ.get("WFMS_UPDATE_REPO")
    if env is not None:
        return env.strip()
    try:
        return str(json.loads((paths.DATA_DIR / "update.json").read_text(encoding="utf-8")).get("repo", "")).strip()
    except (OSError, ValueError):
        return ""


def mobile_url() -> str:
    """휴대폰 웹앱 주소 (GitHub Pages). update.json 의 "mobile" 이 있으면 그것, 없으면 저장소에서 만든다."""
    try:
        cfg = json.loads((paths.DATA_DIR / "update.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    if cfg.get("mobile"):
        return str(cfg["mobile"])
    r = repo()
    if "/" not in r:
        return ""
    owner, name = r.split("/", 1)
    return f"https://{owner.lower()}.github.io/{name}/"


def vtuple(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(x) for x in nums[:4]) or (0,)


def _get(url: str, timeout: int = 20) -> urllib.request.addinfourl:
    req = urllib.request.Request(url, headers={"User-Agent": f"wf-mastery-sync/{__version__}",
                                               "Accept": "application/vnd.github+json"})
    return net.urlopen(req, timeout=timeout)  # https 고정 주소


def _cache_file() -> Path:
    return paths.cache_dir() / "update.json"


def check(force: bool = False) -> dict:
    """{enabled, available, current, latest, notes, page, asset}"""
    r = repo()
    base = {"enabled": bool(r), "current": __version__, "available": False}
    if not r:
        return base
    cached = None
    try:
        cached = json.loads(_cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    fresh = _run["checked"] and cached and cached.get("repo") == r and time.time() - cached.get("at", 0) < CHECK_TTL \
        and (cached.get("release") or {}).get("asset")  # 첨부 파일 없이 받은 것(릴리스를 먼저 올리고 zip을 나중에 붙인 경우)은 다시 물음
    if not force and fresh:
        rel = cached["release"]
    else:
        try:
            api = os.environ.get("WFMS_UPDATE_API", "https://api.github.com").rstrip("/")  # 테스트에서 바꿈
            with _get(f"{api}/repos/{r}/releases/latest") as resp:
                data = json.loads(resp.read().decode("utf-8"))
            _run["checked"] = True
        except Exception as e:  # noqa: BLE001 - 인터넷이 없거나 저장소가 없으면 조용히 넘어간다
            if cached and cached.get("repo") == r:
                rel = cached["release"]
            else:
                return {**base, "error": str(e)}
        else:
            asset = next((a for a in data.get("assets") or [] if a.get("name", "").endswith("-windows.zip")), None) \
                or next((a for a in data.get("assets") or [] if a.get("name", "").endswith(".exe")), None)
            rel = {"tag": data.get("tag_name", ""), "notes": (data.get("body") or "")[:3000],
                   "page": data.get("html_url", f"https://github.com/{r}/releases"),
                   "asset": {"name": asset["name"], "url": asset["browser_download_url"], "size": asset.get("size", 0)}
                   if asset else None}
            try:
                _cache_file().write_text(json.dumps({"repo": r, "at": time.time(), "release": rel}, ensure_ascii=False),
                                         encoding="utf-8")
            except OSError:
                pass
    latest = rel.get("tag", "").lstrip("vV")
    return {**base, "latest": latest, "notes": rel.get("notes", ""), "page": rel.get("page"),
            "asset": rel.get("asset"), "available": bool(latest) and vtuple(latest) > vtuple(__version__),
            "canInstall": bool(rel.get("asset")) and can_self_update()}


def can_self_update() -> bool:
    if not (getattr(sys, "frozen", False) and sys.platform == "win32"):
        return False
    exe = Path(sys.executable)
    return os.access(exe.parent, os.W_OK)


def progress() -> dict:
    with _lock:
        return dict(_progress)


def _set(**kw) -> None:
    with _lock:
        _progress.update(kw)


def _download(url: str) -> bytes:
    with _get(url, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        _set(state="download", total=total, done=0)
        buf = io.BytesIO()
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            buf.write(chunk)
            _set(done=buf.tell())
    return buf.getvalue()


def _extract_exe(data: bytes, name: str) -> bytes:
    if name.endswith(".exe"):
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        exes = [n for n in z.namelist() if n.lower().endswith(".exe") and "console" not in n.lower()]
        if not exes:
            raise ValueError("받은 파일 안에 프로그램(exe)이 없습니다.")
        return z.read(exes[0])


FINISH_ARG = "--finish-update"
HELPER_SUFFIX = "-update.exe"
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP (이 프로그램이 꺼져도 계속)


def _log(msg: str) -> None:
    try:
        d = paths.user_dir() / "update"
        d.mkdir(parents=True, exist_ok=True)
        with (d / "update.log").open("a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] v{__version__} pid {os.getpid()}: {msg}\n")
    except OSError:
        pass


def clean_env(env: dict | None = None) -> dict:
    """새로 켤 프로그램에 넘길 환경 변수: PyInstaller가 이 프로그램(한 파일 exe)에 넣어 둔 것은 뺀다.
    남아 있으면 새 exe가 자기를 이 프로그램의 부속으로 알고, 꺼지면서 지워진 임시 폴더(_MEI…)를 찾다가 켜지지 않는다."""
    env = dict(os.environ if env is None else env)
    mei = str(getattr(sys, "_MEIPASS", "") or "")
    out = {k: v for k, v in env.items()
           if not k.upper().startswith(("_PYI_", "_MEIPASS", "PYINSTALLER_")) and not (mei and mei.lower() in str(v).lower())}
    return out  # _PYI_* 가 없으면 탐색기에서 켠 것과 똑같이 새로 켜진다


def _spawn(args: list[str], cwd: Path | None = None) -> None:
    flags = DETACHED if sys.platform == "win32" else 0
    subprocess.Popen(args, env=clean_env(), cwd=str(cwd) if cwd else None, creationflags=flags, close_fds=True)


def _alive(pid: int) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
    if not h:
        return False
    try:
        return k.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT = 아직 켜져 있음
    finally:
        k.CloseHandle(h)


def _our_pids() -> list[int]:
    """이 프로그램의 프로세스들: 나 + (한 파일 exe면) 같은 exe인 부모(압축 풀기 담당).
    os.getppid() 대신 프로세스 목록에서 찾는다 (파이썬 3.12의 getppid 는 일부 환경에서 쓸 수 없는 윈도우 기능을 부름)."""
    me = os.getpid()
    if sys.platform != "win32":
        return [me]
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    procs: dict[int, tuple[int, str]] = {}
    snap = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return [me]
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            procs[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    out = [me]
    parent = procs.get(me, (0, ""))[0]
    if parent in procs and procs[parent][1].lower() == Path(sys.executable).name.lower():
        out.append(parent)
    return out


def install(info: dict) -> None:
    """새 exe를 받아 프로그램 옆에 두고, 그 새 exe를 '마무리' 모드로 켠다. (그다음 이 프로그램을 끄는 건 호출한 쪽)"""
    asset = info.get("asset") or {}
    if not asset.get("url"):
        raise ValueError("다운로드할 파일이 없습니다.")
    if not can_self_update():
        raise ValueError("이 위치에서는 자동 업데이트를 할 수 없습니다. 다운로드 페이지에서 받아 주세요.")
    data = _download(asset["url"])
    _set(state="prepare")
    exe_bytes = _extract_exe(data, asset.get("name", ""))
    if len(exe_bytes) < 1_000_000 or exe_bytes[:2] != b"MZ":
        raise ValueError("받은 파일이 올바른 프로그램이 아닙니다.")
    cur = Path(sys.executable)
    helper = cur.with_name(cur.stem + HELPER_SUFFIX)
    try:
        helper.unlink()
    except OSError:
        pass
    helper.write_bytes(exe_bytes)
    pids = _our_pids()  # 한 파일(exe) 방식은 부모(압축 풀기) + 자식(본체) 두 개
    _log(f"v{info.get('latest')} 받음 → {helper} 로 마무리 시작 (기다릴 프로세스 {pids})")
    _spawn([str(helper), FINISH_ARG, str(cur), *map(str, pids)], cwd=cur.parent)
    _set(state="restart")


def finish_update(args: list[str]) -> None:
    """(새 exe가 '--finish-update 원래자리 pid…' 로 켜졌을 때) 옛 프로그램이 꺼지길 기다렸다가 자기를 원래 자리에 덮어쓰고 켠다"""
    if not args:
        return
    target = Path(args[0])
    pids = [int(x) for x in args[1:] if x.isdigit()]
    me = Path(sys.executable)
    for _ in range(240):  # 60초까지
        if not any(_alive(p) for p in pids):
            break
        time.sleep(0.25)
    time.sleep(0.5)
    ok, err = False, ""
    tmp = target.with_name(target.stem + ".tmp-update")
    for _ in range(60):  # 백신 검사 등으로 잠깐 잠겨 있을 수 있음 (30초까지)
        try:
            shutil.copyfile(me, tmp)
            os.replace(tmp, target)
            ok = True
            break
        except OSError as e:
            err = str(e)
            time.sleep(0.5)
    _log(f"마무리: {target} 바꾸기 {'성공' if ok else '실패 — ' + err}")
    if not ok:
        try:
            tmp.unlink()
        except OSError:
            pass
        from . import winutil
        winutil.message_box("새 버전으로 바꾸지 못했습니다. 프로그램을 다시 켜고, 새 버전 알림의 [다운로드 페이지]에서 받아 주세요.\n\n"
                            f"({err})")
    _spawn([str(target)], cwd=target.parent)


def cleanup_after_update() -> None:
    """업데이트로 켜졌으면 남은 파일(update exe)을 지운다. 그 exe가 끝날 때까지 잠깐 기다리며 다시 해 본다."""
    if not getattr(sys, "frozen", False):
        return
    cur = Path(sys.executable)
    left = [cur.with_name(cur.stem + HELPER_SUFFIX), cur.with_name(cur.stem + ".tmp-update")]
    left = [f for f in left if f.exists() and f != cur]
    if not left:
        return

    def run() -> None:
        for _ in range(40):
            for f in list(left):
                try:
                    f.unlink()
                    left.remove(f)
                except FileNotFoundError:
                    left.remove(f)
                except OSError:
                    pass
            if not left:
                _log(f"v{__version__} 로 켜짐, 남은 업데이트 파일 지움")
                return
            time.sleep(0.5)

    threading.Thread(target=run, name="update-cleanup", daemon=True).start()
