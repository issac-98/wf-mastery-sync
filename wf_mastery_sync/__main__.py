import sys


def run() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--finish-update":  # 업데이트 마무리 (update.install 이 새 exe를 이렇게 켬)
        from .update import finish_update
        finish_update(sys.argv[2:])
        return
    if len(sys.argv) > 1:
        if sys.stdout is None:  # 창 모드 exe에 인자를 주고 실행한 경우: 출력은 파일로
            from . import paths
            out = open(paths.user_dir() / "cli_output.txt", "w", encoding="utf-8")  # noqa: SIM115
            sys.stdout = sys.stderr = out
        from .cli import main
        main()
    else:
        from .server import main
        main()


if __name__ == "__main__":
    run()
