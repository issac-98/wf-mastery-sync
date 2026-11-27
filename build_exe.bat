@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
rem 윈도우 PC에서 exe를 직접 빌드한다. 파이썬 3.10 이상이 필요하다 (친구들은 필요 없음).

where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")

if not exist .venv (
    echo [1/4] 빌드용 가상환경 만드는 중...
    %PY% -m venv .venv || goto :fail
)
call .venv\Scripts\activate.bat || goto :fail

echo [2/4] 필요한 패키지 설치 중...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt pyinstaller pytest || goto :fail

echo [3/4] 테스트 실행 중...
python -m pytest -q tests || goto :fail

echo [4/4] exe 빌드 중...
python -m PyInstaller --noconfirm --clean wf-mastery-sync.spec || goto :fail
python tools\make_release.py || goto :fail

echo.
echo 완료: release 폴더의 zip 파일을 친구들에게 보내면 됩니다.
explorer release
exit /b 0

:fail
echo.
echo 빌드에 실패했습니다. 위의 오류 메시지를 확인하세요.
pause
exit /b 1
