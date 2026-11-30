# 워프레임 도우미 (wf-mastery-sync)

친구들끼리 쓰는 워프레임 PC용 도우미 프로그램입니다. 비공식 팬 제작 도구입니다.

- **컬렉션**: 워프레임 66종과 무기 571종의 마스터리 완료를 계정 공개 프로필에서 자동으로 불러오고, 보유·프라임·헬민스 체크, 얻는 법(부품별 드롭 위치·확률)
- **월드**: 균열(일반 / 강철의 길 / 보이드 폭풍), 중재, 얼럿, 소티, 아르콘 사냥, 바로 키티어
- **리벤**: 무기 스탯 기반 추천 옵션, 목표 옵션, 수치 등급(최상옵~하옵), 게임 위 판정 창(F9 + 윈도우 글자 인식)
- **숙제**: 일일·주간·N시간·입장권형 숙제 체크(자동 초기화), 탐색 펄스 계산, 졸업 표시
- **자동 업데이트**: GitHub Releases에 새 zip을 올리면 프로그램에 [업데이트] 버튼이 뜹니다

**다운로드: [최신 버전 받기](https://github.com/issac-98/wf-mastery-sync/releases/latest)** → `wf-mastery-sync-v버전-windows.zip`

## 쓰는 사람 (친구들)

1. `wf-mastery-sync-v버전-windows.zip`을 받아 압축을 풀고 `wf-mastery-sync.exe`를 실행합니다. **설치할 것 없음.**
   - 파란 "Windows의 PC 보호" 창이 뜨면 **[추가 정보] → [실행]** (코드 서명이 없어서 뜨는 경고).
2. 처음 한 번 **계정 연결**: [로그인 창 열기] → 새 창에서 워프레임 홈페이지 로그인 → 자동으로 연결.
3. 오른쪽 위 **[동기화]** → 마스터리 완료가 채워집니다.
4. 탭·검색·필터로 보고, 보유 칸은 클릭으로 체크, 항목을 누르면 얻는 법.

자세한 안내는 zip 안의 `README.txt`(= [packaging/README.txt](packaging/README.txt)).

## 구조

```
exe 실행 → 내 PC(127.0.0.1)에만 열리는 작은 웹 서버 + Edge '앱 창'(주소창 없음)
          ├─ 화면: wf_mastery_sync/data/web (HTML/CSS/JS, 인터넷 없이도 동작. 무기 그림만 인터넷에서)
          ├─ API: 상태·목록·상세·체크 저장·동기화·계정 연결(클립보드 감지)·엑셀 가져오기
          └─ 창을 닫으면 신호가 끊겨 스스로 종료. 이미 켜져 있으면 창만 다시 띄움
```

- 접속에는 실행할 때마다 바뀌는 토큰이 필요하고, 127.0.0.1에만 열려서 다른 PC에서는 접근할 수 없습니다.
- Edge가 없으면 Chrome 앱 창, 그것도 없으면 기본 브라우저로 엽니다.

## 데이터

| 무엇 | 어디서 | 파일 |
|---|---|---|
| 목록·한글명·분류·등급·워프레임 설명 | 직접 만든 엑셀 체크리스트 2개 (`tools/build_items.py`로 변환) | `data/items.json` |
| 내부 ID·최대 랭크·프라임/볼트·위키·그림 | [WFCD/warframe-items](https://github.com/WFCD/warframe-items) | `data/weapons_catalog.json` |
| 얻는 법 (부품별 미션·적·렐릭·상점, 확률) | [WFCD/warframe-drop-data](https://github.com/WFCD/warframe-drop-data) (공식 드롭 테이블 정리본) | 같은 파일의 `acquisition` |
| 마스터리 | 계정 공개 프로필 `LoadOutInventory.XPInfo` | `%APPDATA%\wf-mastery-sync\cache` |
| 내 체크 (보유·프라임·헬민스·랭크40 확인) | 사용자가 클릭 | `%APPDATA%\wf-mastery-sync\collection.json` |

- 랭크 n까지 경험치: 무기 **500 × n²** (30랭크 45만), 워프레임 **1000 × n²** (30랭크 90만).
- 랭크 40 무기(쿠바·테넷·코다·파라세시스): 프로필 `XPInfo`의 경험치는 **최대 랭크 이후에도 계속 쌓이는 누적값**입니다
  (실제 계정에서 많이 쓴 무기는 수천만~1억 이상). 그래서 30랭크(45만)까지만 정확히 알 수 있고, 31~40랭크는 알 수 없습니다.
  45만 이상이면 "30랭크 이상 · 40?"(확인 필요)로 두고, 카드의 **"40 찍음"** 한 번으로 완료 처리합니다.
  (장착 중인 무기 4개만 `LoadOutInventory.LongGuns/Pistols/Melee`에 포마 횟수 `Polarized`가 있지만, 전체 무기에는 없습니다.)
- 얻는 법 요약 규칙: 프라임은 렐릭(지금 미션에서 나오는 렐릭이면 "지금 나옴", 아니면 볼트), 클랜 연구(`ClanTech` 설계도) → 연구실 이름, 마켓 설계도 가격, 신디케이트·퀘스트·적 드롭, 쿠바/테넷/코다/프리즈마/레이스/반달/덱스 규칙, 일부 직접 적은 예외. 그 밖은 "위키 확인".
- 목록을 만든 뒤 새로 나온 무기·워프레임은 WFCD 출시일로 찾아 영문명으로 자동 추가됩니다(분류 "신규").

## 계정 ID 찾기

- **로그인 창 (기본)**: Edge/Chrome을 임시 프로필 + `--remote-debugging-port=0`(127.0.0.1)으로 띄워 warframe.com 로그인 화면을 엽니다.
  사용자가 직접 로그인하면 DevTools 프로토콜 `Storage.getCookies`로 **warframe.com의 `user-info` 쿠키 하나만** 읽고, 창을 닫고 임시 프로필을 지웁니다(`login.py`, 웹소켓은 표준 라이브러리로 구현).
  주소창이 보이는 일반 창이라 진짜 warframe.com인지 확인할 수 있고, 비밀번호는 프로그램이 보지 않습니다.
- **콘솔 명령 (다른 방법)**: warframe.com은 로그인하면 `user-info` 쿠키에 `{"user_id": ...}`를 넣어 둡니다.
  예전에 쓰던 `https://www.warframe.com/api/user-data` 주소는 2026년에 없어졌습니다(404).
  연결 창의 [명령 한 줄 복사] → 홈페이지 개발자 도구 콘솔에 붙여 넣으면 이 값만 꺼내 `copy()`로 클립보드에 넣고,
  프로그램이 클립보드를 보고 자동으로 연결합니다(붙여넣기 칸도 있음). 명령: `profile.CONSOLE_COMMAND`.
  참고: [Snooji/Tennoform #9](https://github.com/Snooji/Tennoform/pull/9)
- **EE.log (자동, 일부만)**: 이메일로 게임에 로그인하면 `Logged in 닉네임 (ID)`가 남아 시작할 때 자동으로 씁니다.
  **스팀 자동 로그인은 `Logged in 닉네임`만 남아서** 이 방법이 안 됩니다.

## 서버 요청 제한 (중요)

- 프로필 주소(`api.warframe.com/cdn/getProfileViewingData.php`)는 공식 지원 API가 아닙니다.
  요청을 반복하거나 잘못된 ID로 요청하면 **IP가 일시 차단되어 게임 접속까지 막힐 수 있다**고 알려져 있습니다.
- 그래서 **30분에 1번만** 요청하고, 형식이 틀린 ID로는 요청하지 않습니다. 그 안에 다시 누르면 받은 원문을 다시 씁니다.
- 인터넷 문제·서버 오류·HTTP 403이면 "브라우저로 받기"(내 정보 페이지 복사)를 안내합니다. 429는 기다리라고만 안내합니다.
- 2026년 9~10월에 한 IP에서 많은 프로필을 읽던 도구가 `api.warframe.com`에서 403을 받고 게임 로그인까지 막힌 사례가 있습니다 ([WFHelper #25](https://github.com/tntuser77/WFHelper/pull/25)). 이 프로그램은 내 계정 1개를 30분에 1번만 읽습니다.

## 새 버전 내기 (자동 업데이트)

프로그램은 켤 때(6시간에 한 번) `https://api.github.com/repos/<data/update.json의 repo>/releases/latest`를 확인합니다.
최신 릴리스의 태그(`v2.2.1` 등)가 지금 버전보다 높고 `…-windows.zip` 파일이 붙어 있으면 [업데이트] 버튼이 뜹니다.
누르면 zip을 받아 exe를 꺼내 두고, 프로그램이 꺼진 뒤 작은 PowerShell 스크립트가 exe를 바꿔 끼우고 다시 켭니다
(`wf_mastery_sync/update.py`). 체크 기록은 `%APPDATA%`에 있어서 그대로 남습니다.

1. `wf_mastery_sync/__init__.py`의 `__version__`을 올리고 exe를 빌드 → `release/wf-mastery-sync-v버전-windows.zip`
2. GitHub 저장소 → **Releases → Draft a new release** → 태그 `v버전`(새로 만들기) → zip 첨부 → **Publish release**
3. 끝. 친구들 프로그램에 다음에 켤 때 업데이트 안내가 뜹니다.

## 배포하는 사람 (exe 만들기)

- **내 윈도우 PC에서**: 파이썬 3.12가 있는 PC에서 `build_exe.bat` → `release\wf-mastery-sync-v버전-windows.zip`.
- **GitHub Actions(선택)**: Actions 탭 → build-windows-exe → Run workflow → Artifacts에서 zip 받기 (`.github/workflows/build.yml`).
- 새 버전: `wf_mastery_sync/__init__.py`의 `__version__`을 올리고, 필요하면 내장 데이터 갱신
  - `python tools/build_catalog.py` (무기·워프레임·얻는 법)
  - `python tools/build_items.py <무기 체크리스트.xlsx> <워프레임 체크리스트.xlsx>` (한글명·분류·등급)

## 개발자용

```bat
pip install -r requirements.txt
python -m wf_mastery_sync              :: 앱 실행
python -m wf_mastery_sync serve        :: 창 없이 서버만 (주소 출력)
python -m wf_mastery_sync find-id      :: EE.log에서 계정 ID
python -m wf_mastery_sync update-catalog [--bundled]
python -m pytest tests
```

```
wf_mastery_sync/
├─ server.py         앱 본체: 로컬 서버, API, 창 띄우기·종료
├─ library.py        화면용 목록 (내장 목록 + 카탈로그 + 프로필 + 내 체크)
├─ store.py          내 체크 저장, 예전 엑셀 가져오기
├─ profile.py        프로필 요청(쿨다운·캐시)·해석, 계정 ID 추출
├─ catalog.py        영문명 → 내부 ID·최대 랭크·얻는 법
├─ catalog_update.py WFCD에서 목록·드롭 데이터 받아 만들기
├─ acquisition.py    얻는 법 만들기 (한국어 번역표 포함)
├─ mastery.py        경험치 → 랭크, 완료 판정
├─ eelog.py          EE.log에서 계정 ID
├─ winutil.py        클립보드, Edge 앱 창, 알림 창
├─ login.py          로그인 창(임시 프로필 + DevTools 프로토콜)으로 계정 번호 얻기
├─ world.py          월드 상태(공식 worldState.php, 90초 캐시) + 중재 일정(browse.wf/arbys.txt) 해석
├─ riven.py          리벤 공식(성향 1.2 통일), 등급, 무기 스탯 기반 추천, 화면 글자 → 옵션
├─ riven_session.py  리벤 탭 상태(무기·목표·피할 마이너스), 화면 읽기, 판정 창 연결
├─ ocr.py            화면 캡처(Pillow) + 윈도우 기본 글자 인식(Windows.Media.Ocr, pywinrt)
├─ overlay.py        게임 위 판정 창(tkinter, 항상 위) + 전역 단축키 F9(RegisterHotKey)
├─ chores.py         숙제: 일일/주간/N시간/입장권, 탐색 펄스, 졸업
├─ update.py         GitHub Releases 새 버전 확인·자동 교체
└─ data/             items.json, weapons_catalog.json, world.json, riven.json, update.json, web/, app.ico
```

## 리벤 계산

- 최대 랭크 기준값 = 옵션 기본값 × 90 (% 옵션 ×100) × 성향 1.2 × 개수 배수
  (좋은 옵션 2개 0.99 / 2개+마이너스 1.2375(마이너스 0.495) / 3개 0.75 / 3개+마이너스 0.9375(마이너스 0.75))
- 랭크 r(0~8)은 × (r+1)/9, 실제 값은 그 0.9~1.1배 → 이 범위 안 위치(0~100%)로 등급: 최상옵 90+, 상옵 70+, 중옵 40+, 중하옵 15+, 하옵
- 마이너스는 작을수록 좋아서 거꾸로 계산. 랭크를 모르면 값으로 추정(순환할 때 흔한 0·8랭크 우선)
- 기본값: WFCD `Mods.json` 리벤 `upgradeEntries` (`tools/build_world_data.py`로 `data/riven.json` 생성)
- 2026년 10월 22일부터 모든 무기의 리벤 성향이 1.2로 통일되어 무기별 보정은 하지 않습니다.

## 화면 인식(OCR)

- 게임은 **테두리 없는 창** 모드여야 캡처가 됩니다. 판정 창 자리는 캡처에서 검게 지워서 자기 글자를 읽지 않게 합니다.
- 마지막 캡처(축소본)와 인식 결과는 `%APPDATA%\wf-mastery-sync\ocr`에 남깁니다(문제 확인용).
- 한국어 표기·화면 배치는 실제 스크린샷으로 계속 맞춰 갈 부분입니다(`riven.LABELS`의 다른 표기, `parse_screen`의 묶음 규칙).

## 참고한 자료

- 프로필 데이터 구조와 경험치 계산식: [Peejidle/seshat](https://github.com/Peejidle/seshat), [arkodxs/warframe-mastery-tracker](https://github.com/arkodxs/warframe-mastery-tracker)
- 계정 ID 찾기·요청 제한 경고: [FrameHub sync gist](https://gist.github.com/DaPigGuy/18349a0fd5ad08502305a98f8b115c26)
- 아이템·드롭 데이터: [WFCD](https://github.com/WFCD)

Warframe은 Digital Extremes의 상표입니다. 이 프로그램은 Digital Extremes와 관계없는 비공식 도구입니다.
