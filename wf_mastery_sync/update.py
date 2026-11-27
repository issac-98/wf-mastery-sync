"""새 버전 확인 + 한 번 눌러 업데이트 (GitHub Releases).

- 저장소는 data/update.json 의 "repo" (예: "아이디/wf-mastery-sync"). 비어 있으면 이 기능은 꺼진다.
- 확인은 6시간에 한 번만 (GitHub 공개 API, 로그인 필요 없음).
- 업데이트: 새 zip을 받아 exe를 꺼낸 뒤, 프로그램이 꺼지면 작은 PowerShell 스크립트가 exe를 바꿔 끼우고 다시 켠다.
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from . import __version__, paths

CHECK_TTL = 6 * 3600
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


def vtuple(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(x) for x in nums[:4]) or (0,)


def _get(url: str, timeout: int = 20) -> urllib.request.addinfourl:
    req = urllib.request.Request(url, headers={"User-Agent": f"wf-mastery-sync/{__version__}",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 - https 고정 주소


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
    if not force and cached and cached.get("repo") == r and time.time() - cached.get("at", 0) < CHECK_TTL:
        rel = cached["release"]
    else:
        try:
            with _get(f"https://api.github.com/repos/{r}/releases/latest") as resp:
                data = json.loads(resp.read().decode("utf-8"))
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
            raise ValueError("받은 파일 안에 프로그램(exe)이 없어요.")
        return z.read(exes[0])


def _ps_quote(p: Path | str) -> str:
    return "'" + str(p).replace("'", "''") + "'"


def install(info: dict) -> None:
    """새 exe를 받아 두고, 이 프로그램이 꺼진 뒤 바꿔 끼우는 스크립트를 띄운다. (그다음 프로그램을 끄는 건 호출한 쪽)"""
    asset = info.get("asset") or {}
    if not asset.get("url"):
        raise ValueError("다운로드할 파일이 없어요.")
    if not can_self_update():
        raise ValueError("이 위치에서는 자동 업데이트를 할 수 없어요. 다운로드 페이지에서 받아 주세요.")
    data = _download(asset["url"])
    _set(state="prepare")
    exe_bytes = _extract_exe(data, asset.get("name", ""))
    if len(exe_bytes) < 1_000_000 or exe_bytes[:2] != b"MZ":
        raise ValueError("받은 파일이 올바른 프로그램이 아니에요.")
    cur = Path(sys.executable)
    work = paths.user_dir() / "update"
    work.mkdir(parents=True, exist_ok=True)
    new = work / f"wf-mastery-sync-{info.get('latest', 'new')}.exe"
    new.write_bytes(exe_bytes)
    pids = {os.getpid(), os.getppid()}  # 한 파일(exe) 방식은 부모(압축 풀기) + 자식(본체) 두 개
    script = work / "apply-update.ps1"
    script.write_text("﻿" + f"""$ErrorActionPreference = 'SilentlyContinue'
$pids = @({', '.join(str(p) for p in pids)})
for ($i = 0; $i -lt 120; $i++) {{
  $alive = $pids | Where-Object {{ Get-Process -Id $_ -ErrorAction SilentlyContinue }}
  if (-not $alive) {{ break }}
  Start-Sleep -Milliseconds 500
}}
Start-Sleep -Milliseconds 700
$ok = $false
for ($i = 0; $i -lt 30; $i++) {{
  try {{ Copy-Item -LiteralPath {_ps_quote(new)} -Destination {_ps_quote(cur)} -Force -ErrorAction Stop; $ok = $true; break }}
  catch {{ Start-Sleep -Milliseconds 500 }}
}}
if ($ok) {{ Remove-Item -LiteralPath {_ps_quote(new)} -Force }}
Start-Process -FilePath {_ps_quote(cur)}
""", encoding="utf-8")
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP (창 없이, 이 프로그램이 꺼져도 계속)
    subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                      "-File", str(script)], creationflags=flags, close_fds=True)
    _set(state="restart")
