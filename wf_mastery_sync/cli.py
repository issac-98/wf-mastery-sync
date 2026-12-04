"""명령줄 (개발·문제 확인용). 보통은 인자 없이 실행해서 앱 창을 쓴다.

예)
  python -m wf_mastery_sync                 # 앱 실행 (창)
  python -m wf_mastery_sync serve           # 창 없이 서버만 (주소 출력)
  python -m wf_mastery_sync find-id         # EE.log에서 계정 ID 찾기 (이메일 로그인만)
  python -m wf_mastery_sync update-catalog  # 최신 목록·얻는 법 받기
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import catalog_update, eelog, paths, profile as prof


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):  # 한글을 못 쓰는 콘솔이어도 멈추지 않게
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(prog="wf_mastery_sync", description="워프레임 도우미")
    sub = ap.add_subparsers(dest="cmd")

    p_serve = sub.add_parser("serve", help="창 없이 서버만 실행")
    p_serve.add_argument("--port", type=int, default=0)

    p_find = sub.add_parser("find-id", help="EE.log에서 계정 ID 찾기")
    p_find.add_argument("--log", help="EE.log 경로")

    p_cat = sub.add_parser("update-catalog", help="최신 목록·얻는 법 받기 (%%APPDATA%%\\wf-mastery-sync에 저장)")
    p_cat.add_argument("--bundled", action="store_true", help="(개발용) 프로그램 내장 목록을 갱신")
    p_cat.add_argument("--src", help="(개발용) 미리 받아 둔 WFCD JSON 폴더")

    args = ap.parse_args(argv)
    if args.cmd == "serve":
        from .server import serve
        serve(open_window=False, port=args.port)
    elif args.cmd == "find-id":
        found = eelog.find_account_id(Path(args.log) if args.log else None)
        if not found:
            print("계정 ID를 찾지 못했습니다. (스팀 자동 로그인은 로그에 ID가 남지 않습니다)")
            sys.exit(1)
        print(f"계정 ID: {found[0]}  닉네임: {found[1] or '(알 수 없음)'}")
        print(f"프로필 주소: {prof.profile_url(found[0])}")
    elif args.cmd == "update-catalog":
        dest = paths.BUNDLED_CATALOG if args.bundled else None
        count, out = catalog_update.update(dest, Path(args.src) if args.src else None)
        print(f"{count}개 항목 저장: {out}")
    else:
        from .server import main as app_main
        app_main()
