# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 빌드 설정.  실행: pyinstaller wf-mastery-sync.spec
#   WFMS_CONSOLE=1 이면 콘솔 창이 있는 테스트용 exe(wf-mastery-sync-console.exe)를 만든다.
import os
import re
from pathlib import Path

ROOT = Path(SPECPATH)
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "wf_mastery_sync" / "__init__.py").read_text(encoding="utf-8")).group(1)
CONSOLE = os.environ.get("WFMS_CONSOLE") == "1"
NAME = "wf-mastery-sync" + ("-console" if CONSOLE else "")

# 실행 파일 속성(자세히 탭)에 보이는 정보
nums = tuple(int(x) for x in (VERSION.split(".") + ["0", "0", "0"])[:4])
version_file = Path(workpath) / "version_info.txt"
version_file.parent.mkdir(parents=True, exist_ok=True)
version_file.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041204B0', [
      StringStruct('FileDescription', '워프레임 도우미 (마스터리·월드·리벤·숙제)'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'wf-mastery-sync'),
      StringStruct('OriginalFilename', '{NAME}.exe'),
      StringStruct('ProductName', 'wf-mastery-sync (비공식 팬 제작 도구)'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [0x0412, 1200])])
  ]
)
""", encoding="utf-8")

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / "wf_mastery_sync" / "data"), "wf_mastery_sync/data")],
    hiddenimports=["truststore", "certifi"],  # 인터넷 인증서 확인 (net.py)
    hookspath=[],
    runtime_hooks=[],
    # tkinter(게임 위 판정 창)·PIL(화면 캡처)·winrt(윈도우 글자 인식)는 v2.2부터 쓴다
    excludes=["numpy", "pandas", "pytest", "setuptools", "pkg_resources", "distutils",
              "pydoc", "test", "unittest", "lxml", "defusedxml", "PIL.ImageQt", "PIL.ImageTk"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [("X utf8", None, "OPTION")],  # 한글 경로·출력이 시스템 언어와 상관없이 깨지지 않게 UTF-8 모드로 실행
    name=NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=CONSOLE,
    disable_windowed_traceback=False,
    icon=str(ROOT / "wf_mastery_sync" / "data" / "app.ico"),
    version=str(version_file),
)
