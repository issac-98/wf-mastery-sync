"""dist/wf-mastery-sync.exe 로 친구에게 줄 배포용 zip을 만든다.

사용법: python tools/make_release.py
결과:   release/wf-mastery-sync-v<버전>-windows.zip  (exe + README.txt)
        release/SHA256SUMS.txt
"""
from __future__ import annotations

import hashlib
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "dist" / "wf-mastery-sync.exe"
README_TEMPLATE = ROOT / "packaging" / "README.txt"
OUT_DIR = ROOT / "release"

# 콘솔 글자판이 한글이 아니어도(예: cp932) 마지막 출력에서 멈추지 않게
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass


def version() -> str:
    text = (ROOT / "wf_mastery_sync" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    if not EXE.is_file():
        sys.exit(f"{EXE} 가 없습니다. 먼저 build_exe.bat(또는 pyinstaller wf-mastery-sync.spec)로 빌드하세요.")
    ver, digest = version(), sha256(EXE)
    readme = README_TEMPLATE.read_text(encoding="utf-8").replace("{VERSION}", ver).replace("{SHA256}", digest)
    # 메모장에서 한글이 깨지지 않게 BOM + 윈도우 줄바꿈
    readme_bytes = ("﻿" + readme.replace("\r\n", "\n").replace("\n", "\r\n")).encode("utf-8")

    OUT_DIR.mkdir(exist_ok=True)
    zip_path = OUT_DIR / f"wf-mastery-sync-v{ver}-windows.zip"
    # 압축 안의 파일 이름은 영문만 쓴다(오래된 윈도우 탐색기에서 한글 파일명이 깨지는 문제 방지).
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(EXE, "wf-mastery-sync/wf-mastery-sync.exe")
        z.writestr("wf-mastery-sync/README.txt", readme_bytes)
    sums = f"{digest}  wf-mastery-sync.exe\n{sha256(zip_path)}  {zip_path.name}\n"
    (OUT_DIR / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    print(f"만듦: {zip_path}\n{sums}")


if __name__ == "__main__":
    main()
