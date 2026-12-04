"""문제 신고: 화면 읽기 기록·오류 기록·환경 정보를 커뮤니티 '버그 신고' 게시판에 올리거나, zip 하나로 묶는다.

친구가 "읽기가 이상합니다" 할 때 버튼 하나로 만든 사람이 원인을 볼 수 있게.
(커뮤니티에 올리면 같이 쓰는 사람 모두가 볼 수 있다 — 친구끼리 쓰는 도구라 괜찮다고 함)
들어가는 것: 마지막으로 찍은 게임 화면(last_capture.jpg), 읽은 글자(last_ocr.json), 빌드 읽기 결과(last_scan.json),
            오류 기록(error.log 끝부분), 프로그램·PC 정보, 월드·업데이트 상태, 사용자가 적은 설명.
넣지 않는 것: 커뮤니티 비밀값(share.json), 계정 정보(state.json), 프로필 원본, 체크 목록.
"""
from __future__ import annotations

import io
import os
import platform
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import __version__, net, ocr, paths

MAX_LOG = 200_000  # error.log 은 끝부분만


def _desktop() -> Path | None:
    """바탕화면 (OneDrive 로 옮긴 경우 포함). 못 찾으면 None"""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:  # CSIDL_DESKTOPDIRECTORY
                p = Path(buf.value)
                if p.is_dir():
                    return p
        except Exception:  # noqa: BLE001
            pass
    p = Path.home() / "Desktop"
    return p if p.is_dir() else None


def out_dir() -> Path:
    d = _desktop()
    if d and os.access(d, os.W_OK):
        return d
    d = paths.user_dir() / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _info(note: str, world_state: dict | None, update_state: dict | None) -> str:
    lines = [
        f"워프레임 도우미 v{__version__}",
        f"만든 시각: {time.strftime('%Y-%m-%d %H:%M:%S')} (UTC{time.strftime('%z')})",
        f"윈도우: {platform.platform()} · 파이썬 {platform.python_version()} · {'exe' if getattr(sys, 'frozen', False) else 'source'}",
        f"인터넷 인증서 방식: {net.method_name() or '-'} (가능: {', '.join(n for n, _ in net.contexts())})",
    ]
    try:
        ok, why = ocr.available()
        lines.append(f"화면 글자 읽기(OCR): {'사용 가능' if ok else '사용 불가 — ' + str(why)}")
    except Exception as e:  # noqa: BLE001
        lines.append(f"화면 글자 읽기(OCR): 확인 실패 ({e})")
    if world_state is not None:
        if world_state.get("error"):
            w = f"오류 — {world_state['error']}" + (f" · {world_state['detail']}" if world_state.get("detail") else "")
        else:
            w = "정상" if world_state.get("ok") else "아직 받은 적 없음"
        lines.append(f"월드: {w}")
    if update_state is not None:
        lines.append(f"업데이트 확인: 최신 {update_state.get('latest') or '?'} · 새 버전 {'있음' if update_state.get('available') else '없음'}"
                     + (f" · 오류 {update_state.get('error')}" if update_state.get("error") else ""))
    lines += ["", "[사용자 설명]", (note or "").strip() or "(없음)"]
    return "\n".join(lines) + "\n"


def make(note: str = "", world_state: dict | None = None, update_state: dict | None = None,
         dest: Path | None = None) -> dict:
    """zip 을 만들고 {path, name, size, files} 를 돌려준다."""
    d = ocr.debug_dir()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = (dest or out_dir()) / f"워프레임도우미-신고-{stamp}.zip"
    files = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("정보.txt", _info(note, world_state, update_state))
        for name in ("last_capture.jpg", "last_ocr.json", "last_scan.json"):
            f = d / name
            if f.is_file():
                z.write(f, name)
                files.append(name)
        log = paths.error_log()
        if log.is_file():
            data = log.read_bytes()[-MAX_LOG:]
            z.writestr("error.log", data)
            files.append("error.log")
        try:  # 설정은 테마·숙제 배치 정도라 같이 (비밀값 없음)
            st = paths.user_dir() / "settings.json"
            if st.is_file():
                z.writestr("settings.json", st.read_bytes())
        except OSError:
            pass
    return {"path": str(out), "name": out.name, "folder": str(out.parent), "size": out.stat().st_size, "files": files}


LOG_POST = 100_000  # 커뮤니티에 올릴 때 error.log 끝부분 (글자 수)


def _title(note: str) -> str:
    first = next((ln.strip() for ln in (note or "").splitlines() if ln.strip()), "")
    return ("[신고] " + (first or "문제 신고"))[:80]


def collect(note: str = "", world_state: dict | None = None) -> dict:
    """커뮤니티에 올릴 것: {info, files:[{name,data}], image(data URL)|None}"""
    d = ocr.debug_dir()
    info = _info(note, world_state, None)
    files = [{"name": "정보.txt", "data": info}]
    for name in ("last_ocr.json", "last_scan.json"):
        f = d / name
        if f.is_file():
            text = f.read_text(encoding="utf-8", errors="replace")
            files.append({"name": name, "data": text if len(text) <= 400_000 else text[:400_000]})  # 보통 수십 KB
    log = paths.error_log()
    if log.is_file():
        files.append({"name": "error.log", "data": log.read_text(encoding="utf-8", errors="replace")[-LOG_POST:]})
    image = None
    cap = d / "last_capture.jpg"
    if cap.is_file():
        try:
            from PIL import Image
            from .modscan import jpeg_data_url
            with Image.open(cap) as im:
                image = jpeg_data_url(im)
        except Exception:  # noqa: BLE001 - 사진은 덤
            image = None
    return {"info": info, "files": files, "image": image}


def post(note: str = "", world_state: dict | None = None) -> dict:
    """커뮤니티 '버그 신고' 게시판에 글 + 게임 화면(이미지) + 기록(파일)을 올린다. 실패하면 ShareError."""
    from . import share
    c = collect(note, world_state)
    body = ((note or "").strip() + "\n\n" + c["info"]).strip()[:5000]
    try:
        pid = share.create("bug", {"title": _title(note), "body": body})
    except share.ShareError as e:
        if "게시판" in str(e):
            raise share.ShareError("버그 신고 게시판을 쓰려면 만든 사람이 새 setup.sql(v5)을 실행해야 합니다.") from e
        raise
    res = {"id": pid, "images": 0, "files": 0, "warnings": []}
    if c["image"]:
        try:
            res["images"] = share.set_images(pid, [c["image"]])
        except share.ShareError as e:
            res["warnings"].append(str(e))
    try:
        res["files"] = share.set_files(pid, c["files"])
    except share.ShareError as e:
        res["warnings"].append(str(e))
    return res


def save_post_files(post_id: str, dest: Path | None = None) -> dict:
    """(만든 사람용) 신고 글의 파일·이미지를 zip 하나로 받기"""
    import base64
    from . import share
    g = share.get_post(post_id)
    files = share.get_files(post_id) if g["post"].get("file_count") else []
    stamp = time.strftime("%Y%m%d-%H%M%S")
    who = "".join(ch for ch in str(g["post"].get("author", "")) if ch.isalnum())[:20] or "익명"
    out = (dest or out_dir()) / f"워프레임도우미-신고-{who}-{stamp}.zip"
    names = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("글.txt", f"{g['post'].get('title', '')}\n{g['post'].get('author', '')} · {g['post'].get('created_at', '')}\n\n"
                            f"{g['post'].get('body', '')}\n")
        for f in files:
            z.writestr(f["name"], f.get("data", ""))
            names.append(f["name"])
        for i, url in enumerate(g["post"].get("images") or []):
            head, _, b64 = url.partition(",")
            ext = "png" if "png" in head else "webp" if "webp" in head else "jpg"
            name = "last_capture.jpg" if i == 0 and ext == "jpg" and "last_capture.jpg" not in names else f"image{i + 1}.{ext}"
            z.writestr(name, base64.b64decode(b64))
            names.append(name)
    return {"path": str(out), "name": out.name, "folder": str(out.parent), "files": names}


def reveal(path: str) -> None:
    """탐색기에서 파일을 골라 둔 채로 연다."""
    if os.environ.get("WFMS_NO_WINDOW"):
        return
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(path)])  # noqa: S603,S607 - 윈도우 탐색기
    else:
        from . import winutil
        winutil.open_folder(Path(path).parent)


def read_zip(path: str) -> dict[str, bytes]:
    """(검사용) zip 안의 파일들"""
    with zipfile.ZipFile(io.BytesIO(Path(path).read_bytes())) as z:
        return {n: z.read(n) for n in z.namelist()}
