# 워프레임 도우미 (wf-mastery-sync)

친구들끼리 쓰는 워프레임 PC용 도우미 프로그램입니다. 비공식 팬 제작 도구예요.

- **컬렉션**: 워프레임 66종과 무기 571종의 마스터리 완료를 계정 공개 프로필에서 자동으로 불러오고, 보유·프라임·헬민스 체크, 얻는 법(부품별 드롭 위치·확률)
- **월드**: 균열(일반 / 강철의 길 / 보이드 폭풍), 중재(S~F 티어 + 다음 S·A 티어 시간), 얼럿, 소티, 집정관 사냥, 바로 키티어
- **리벤**: 무기 스탯 기반 추천 옵션, 목표 옵션, 수치 등급(최상옵~하옵), 게임 위 판정 창(F9 + 윈도우 글자 인식)
  + 리벤 시세(워프레임 마켓 리벤 경매, 접속 중인 사람 싼 것부터 · `market.riven_prices` / 휴대폰은 Edge Function `market-price?riven=`)
- **숙제**: 일일·주간·N시간·입장권형 숙제 체크(자동 초기화), 탐색 펄스 계산, 졸업 표시
- **커뮤니티**: 빌드(모딩·아케인·집정관 샤드) · 질문·답변(채택) · 공략·팁, 추천·댓글·대댓글·즐겨찾기(PC·휴대폰 맞춤)·같이 쓰는 빌드 잇기, 관리자(삭제·공지 고정·배지). 글쓴이는 워프레임 닉네임+MR (Supabase 무료 프로젝트)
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
| 얻는 법 (부품별 미션·적·성유물·상점, 확률) | [WFCD/warframe-drop-data](https://github.com/WFCD/warframe-drop-data) (공식 드롭 테이블 정리본) | 같은 파일의 `acquisition` |
| 마스터리 | 계정 공개 프로필 `LoadOutInventory.XPInfo` | `%APPDATA%\wf-mastery-sync\cache` |
| 내 체크 (보유·프라임·헬민스·랭크40 확인) | 사용자가 클릭 | `%APPDATA%\wf-mastery-sync\collection.json` |

- 랭크 n까지 경험치: 무기 **500 × n²** (30랭크 45만), 워프레임 **1000 × n²** (30랭크 90만).
- 랭크 40 무기(쿠바·테넷·코다·파라세시스): 프로필 `XPInfo`의 경험치는 **최대 랭크 이후에도 계속 쌓이는 누적값**입니다
  (실제 계정에서 많이 쓴 무기는 수천만~1억 이상). 그래서 30랭크(45만)까지만 정확히 알 수 있고, 31~40랭크는 알 수 없습니다.
  45만 이상이면 "30랭크 이상 · 40?"(확인 필요)로 두고, 카드의 **"40 찍음"** 한 번으로 완료 처리합니다.
  (장착 중인 무기 4개만 `LoadOutInventory.LongGuns/Pistols/Melee`에 포르마 횟수 `Polarized`가 있지만, 전체 무기에는 없습니다.)
- 얻는 법 요약 규칙: 프라임은 성유물(지금 미션에서 나오는 성유물이면 "지금 나옴", 아니면 볼트), 클랜 연구(`ClanTech` 설계도) → 연구실 이름, 마켓 설계도 가격, 신디케이트·퀘스트·적 드롭, 쿠바/테넷/코다/프리즈마/레이스/반달/덱스 규칙, 일부 직접 적은 예외. 그 밖은 "위키 확인".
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

프로그램은 켤 때마다, 켜 둔 동안은 1시간에 한 번 `https://api.github.com/repos/<data/update.json의 repo>/releases/latest`를 확인합니다.
최신 릴리스의 태그(`v2.2.1` 등)가 지금 버전보다 높고 `…-windows.zip` 파일이 붙어 있으면 [업데이트] 버튼이 뜹니다
(zip을 아직 안 붙였으면 '받으러 가기'만 — zip 없이 받은 결과는 캐시하지 않고 다시 물어봄).
누르면 zip을 받아 새 exe를 프로그램 옆에 `wf-mastery-sync-update.exe`로 두고 `--finish-update`로 켠 뒤 프로그램이 꺼집니다.
새 exe가 옛 프로그램이 꺼지길 기다렸다가 자기를 원래 자리에 덮어쓰고 켜고, 새로 켜진 프로그램이 남은 파일을 지웁니다
(`wf_mastery_sync/update.py`, 기록은 `%APPDATA%\wf-mastery-sync\update\update.log`). 체크 기록은 `%APPDATA%`에 있어서 그대로 남습니다.
- 새 exe를 켤 때 PyInstaller가 넣어 둔 `_PYI_*` 환경 변수를 꼭 빼야 합니다. 남아 있으면 새 exe가 이미 지워진 임시 폴더를 찾다가
  켜지지 않습니다 (v2.13.0까지 PowerShell 방식이 '창만 닫히고 다시 안 켜지던' 원인 — 파일 교체는 됐을 수 있어서 직접 켜 보면 새 버전일 수 있음).
- `--finish-update`는 **새 버전 쪽** 코드가 처리하므로, 앞으로 나올 버전에서도 빼면 안 됩니다.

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
├─ world.py          월드 상태(공식 worldState.php, 90초 캐시) + 중재 일정(browse.wf/arbys.txt)·티어 해석
│                    (티어: browse.wf supplemental-data/arbyTiers.js = Arbitration Goons·arbi.guide 의 비투스 정수/분 기준,
│                     browse.wf 는 MIT. 일정과 함께 받고 못 받으면 data/arby_tiers.json, 목록에 없는 노드는 F)
├─ riven.py          리벤 공식(성향 1.2 통일), 등급, 무기 스탯 기반 추천, 화면 글자 → 옵션
├─ riven_session.py  리벤 탭 상태(무기·목표·피할 마이너스), 화면 읽기, 판정 창 연결
├─ ocr.py            화면 캡처(Pillow) + 윈도우 기본 글자 인식(Windows.Media.Ocr, pywinrt)
├─ overlay.py        게임 위 판정 창(tkinter, 항상 위)
├─ hotkey.py         전역 단축키 F9(RegisterHotKey) — 판정 창·빌드 화면 읽기가 나눠 씀
├─ modscan.py        게임 모드 설정 화면 → 장착 칸('모두 표시/검색' 줄 위)만 크게 다시 읽어 모드·아케인 찾기 (두 줄 이름, 한글 자모 단위 오타 허용)
├─ chores.py         숙제: 일일/주간/N시간/입장권, 탐색 펄스, 졸업
├─ update.py         GitHub Releases 새 버전 확인·자동 교체
├─ share.py          커뮤니티 (Supabase PostgREST 클라이언트, 내 글 열쇠, 관리자 확인)
├─ acquisition.py    얻는 법: 드롭 테이블 + 상점·평판·도장·퀘스트 (data/acq_extra.json), 공식 한국어 이름, 레일잭·암살자 표시
├─ market.py         워프레임 마켓 바로 열기 (아이템 세트·설계도 페이지, 리벤 경매)
├─ cloudsync.py      여러 PC 체크 맞추기: 보유·헬민스·40랭크 체크(항목마다 나중 것)·숙제(통째로 나중 것)·알림 읽음 기록, 계정 + 비밀번호 열쇠로만
├─ notify.py         커뮤니티 알림: 내 글·댓글 단 글의 새 댓글, 내 답 채택, (관리자) 새 버그 신고·건의, 안 읽은 공지 표시
├─ alerts.py         월드·숙제 알림: 고른 티어 중재 1시간 전, 좋은 보상 얼럿, 바로 키티어, 주간 숙제 마감 12시간 전
├─ diag.py           버그 신고: 마지막 화면(이미지)·읽기 기록·오류 기록(파일)을 커뮤니티 '버그 신고'에 올림. 못 쓰면 zip (비밀값·계정 정보는 빼고)
├─ net.py            인터넷 요청 공통: 윈도우 인증서 확인(truststore) → 내장 인증서(certifi), 잠깐 끊기면 다시, 알기 쉬운 오류
└─ data/             items.json, weapons_catalog.json, world.json, riven.json, mods.json, update.json, share.json, web/, app.ico
```

## 휴대폰 웹앱 (docs/, GitHub Pages)

- `docs/` 폴더가 휴대폰용 웹앱이에요. GitHub 저장소의 Settings → Pages → `main` 브랜치 `/docs` 로 켜면
  `https://<아이디>.github.io/<저장소>/` 에서 열려요. 홈 화면에 추가하면 앱처럼 써요 (manifest + 서비스 워커).
- 로그인: 워프레임 계정 번호 + '여러 PC에서 쓰기' 비밀번호. 휴대폰 브라우저에서 PC와 같은 열쇠(PBKDF2-SHA256 20만 번)를 만들고,
  `wf_check_login`(설정 v8)으로 확인만 해요 (휴대폰에서는 비밀번호를 새로 정하지 않음, 10분에 10번 틀리면 잠깐 막힘).
- 데이터: Supabase 의 내 저장 공간(`wf_load_data`·`wf_save_data`) — 체크·숙제는 PC와 같은 규칙으로 합치고,
  마스터리는 PC가 게임 동기화할 때 같이 올리는 결과(snapshot)를 보여 줘요. 휴대폰이 워프레임 서버에 직접 묻지는 않아요.
- 월드(설정 v9): 휴대폰은 워프레임 서버에 직접 묻지 않고, '여러 PC에서 쓰기'를 켠 PC 중 켜져 있는 아무 PC가
  10분마다 올리는 월드 상태(`wf_put_world` → 공용 한 칸 `world_cache`, 더 새것일 때만)를 `wf_get_world`로 읽어요.
  화면에 몇 분 전 정보인지 나오고, 30분 넘게 지나면 "오래됐어요"로 알려 줘요. 켜진 PC가 하나도 없으면 비어 있어요.
- 커뮤니티: 글 목록·검색·정렬, 빌드 글(모드·아케인·샤드 표시), 사진 크게 보기, 좋아요·댓글·채택·해결·삭제,
  질문·팁·버그 신고 글쓰기(사진 첨부, 휴대폰에서 줄여서 올림). 빌드 글 쓰기는 PC에서만 (게임 화면 읽기가 PC에 있어서).
- 고정 데이터(`docs/data/*.json`, 모드 이름표 `mods.json` 포함)는 `python tools/build_mobile.py` 로 다시 만들어요 (버전을 올릴 때마다).
- PC: ⋯ → 여러 PC에서 쓰기 창에 QR 코드(계정 번호가 들어간 주소)가 나와요. QR 만들기: `data/web/vendor/qrcode.js` (Kazuhiko Arase, MIT).

## 커뮤니티 (Supabase)

- 프로그램은 `wf_mastery_sync/data/share.json`의 Supabase 주소와 **공개(publishable) 키**로 PostgREST(`/rest/v1`)에 접속합니다.
  공개 키는 원래 앱에 넣어 배포하는 값입니다. **secret / service_role 키는 절대 넣지 마세요.**
- 설정: Supabase → SQL Editor → [`supabase/setup.sql`](supabase/setup.sql) 전체를 붙여 넣고 Run. (여러 번 실행해도 안전, v1 `builds` 표가 있으면 한 번만 옮김)
  - 표: `posts`(board = build / qna / tips), `post_comments`, `post_likes`, `wf_admins`, `wf_meta` — 행 수준 보안, 읽기는 누구나, 비밀 열(`*_key`)은 못 읽음
  - 쓰기: `wf_create_post`, `wf_update_post`, `wf_delete_post`, `wf_add_comment`, `wf_delete_comment`, `wf_toggle_like`,
    `wf_set_solved`(질문 해결·채택), `wf_set_pinned`(관리자), `wf_whoami`, `wf_link`(여러 PC에서 쓰기), `wf_set_images`(글 이미지)
  - 글 수정 기록 (설정 v10): `post_edits` 표(누가·언제·어느 부분을 추가/변경/삭제). `posts`의 트리거가 내용이 바뀔 때 남겨서
    예전 프로그램의 `wf_update_post`로 고쳐도 기록됨. `wf_edit_post`는 글쓴이 또는 **관리자**가 고칠 수 있고(관리자가 고치면
    글쓴이 이름은 그대로, `by_admin`), 글쓴이에게 알림. 지금은 휴대폰 웹앱만 씀 (PC는 다음 버전에서)
  - 계정 하나에 비밀번호 하나 (설정 v7): `wf_accounts`(계정 해시 → 지금 열쇠). `wf_link_account`가 다른 비밀번호를 거절,
    체크 저장 함수도 등록된 열쇠만 받음. 비밀번호를 잊으면 관리자가 ⋯ → 커뮤니티 관리자 → 비밀번호 초기화 (`wf_list_accounts`·`wf_reset_account`).
    초기화 뒤 처음 정하는 비밀번호로 예전 글·체크가 이어짐. 예전 프로그램의 `wf_link`는 '업데이트해 주세요' 안내.
  - 내 체크 저장 (설정 v6): `user_data` 표(직접 읽기 불가), `wf_load_data`·`wf_save_data`(판 번호로 동시 저장 막기).
    '여러 PC에서 쓰기' 비밀번호를 정한 PC끼리만, 켤 때·체크 바꾼 뒤 3초·5분마다 맞춤.
  - 버그 신고 (설정 v5): 게시판 `bug`, `post_files` 표(글자 파일 6개·하나 60만 자·모두 150만 자까지), `wf_set_files`.
    ⋯ 메뉴·빌드 읽기·리벤 판정 창의 '버그 신고' → 게임 화면은 이미지로, last_ocr.json·last_scan.json·error.log·정보.txt는 파일로.
    글 보기의 '기록·사진 모두 받기 (zip)'로 한 번에 받기.
  - 이미지 (설정 v4): 글마다 4장까지, `post_images` 표에 base64로 저장 (JPG·PNG·WEBP, 1장 70만 자 이하).
    화면에서 1600px·JPEG로 줄여서 올리고, 빌드 "게임 화면에서 읽기"로 찍은 화면도 바로 넣을 수 있어요.
    서버가 아직 v3이면 글은 그대로 올라가고 이미지만 "setup.sql을 다시 실행해야 해요" 안내가 나옵니다.
- 글쓴이: 계정 연결·동기화한 워프레임 닉네임과 MR (`profile.load_state()`의 `last_sync`). 동기화 전에는 읽기만.
  (서버가 닉네임을 따로 확인하지는 않습니다 — 친구끼리 쓰는 도구 기준)
- "내 글" 확인: 비밀값(`%APPDATA%\wf-mastery-sync\share.json`) → 서버에는 SHA-256 해시만 저장.
  - 처음엔 PC마다 무작위 비밀값 (이 PC 전용)
  - **여러 PC에서 쓰기** (⋯ 메뉴 또는 커뮤니티 탭의 "이 PC 전용" 표시): 워프레임 계정 ID + 커뮤니티 비밀번호 → PBKDF2-SHA256(20만 번)으로
    비밀값을 만들고, `wf_link`가 그 PC에서 쓴 글·댓글·추천·관리자 권한을 옮깁니다. 다른 PC에서 같은 계정을 연결하고 같은 비밀번호를
    넣으면 같은 사람이 되고, 그 PC에서 쓴 것도 합쳐집니다. 비밀번호 자체는 저장하지 않습니다.
  - 계정 ID만으로 묶지 않는 까닭: 계정 ID를 아는 사람이 남의 글을 지우거나 관리자 행세를 할 수 있어서.
- 관리자: 프로그램 ⋯ 메뉴 → "커뮤니티 관리자 등록" → 복사한 `select public.wf_make_admin('<해시>');`를 SQL Editor에서 실행.
  `wf_make_admin`은 anon이 부를 수 없어서 프로젝트 주인만 등록할 수 있습니다. 관리자는 아무 글·댓글 삭제, 공지 고정, 관리자 배지.
- 제한: 글 30개/일, 댓글 200개/일, 제목 80자, 내용 5000자, 댓글 2000자 (SQL 함수에서 검사)
- 알림 (`notify.py`, 휴대폰은 `docs/app.js`의 같은 규칙, 새 SQL 없이 기존 표를 읽기만):
  - 알리는 것: 내 글에 달린 새 댓글, 내가 댓글 단 글의 새 댓글, 내 답 채택, (관리자만) 새 버그 신고·건의. 30일 지난 것은 알리지 않음.
  - 공지는 알리지 않고, 목록에서 아직 열어 보지 않은 공지만 '새 공지'로 강조.
  - PC: 켜져 있는 동안 2분마다 확인 (GET 3~5번), 커뮤니티 탭 숫자·종(알림) 버튼 창·안 읽은 글 강조, 새 알림은 윈도우 알림
    (알림 영역 아이콘 풍선 → 윈도우 10·11 알림 센터, 누르면 프로그램 창의 알림이 열림. 알림 창에서 끌 수 있음).
  - 휴대폰: 앱을 열었을 때·켜 둔 동안 2~3분마다 확인, 위의 종·탭 숫자·강조.
    앱을 닫아 둔 동안은 안드로이드 앱(15분마다 `NotifyWorker`) 또는 웹 푸시(2.19.0, 아이폰은 '홈 화면에 추가' 앱에서 내 정보 → 휴대폰 알림 켜기):
    구독은 `wf_push`(설정 v16), 보내기는 Edge Function `push`(`supabase/push_cron.sql`의 pg_cron이 10분마다, VAPID 열쇠는 비밀값 `VAPID_KEYS`).
  - 월드·숙제 알림 (2.19.0, `alerts.py` = 안드로이드 `Notify.kt` = `supabase/functions/push/rules.js`): 고른 티어(S 또는 S·A) 중재 시작 1시간 전,
    포르마·카탈리스트·리액터·엑실러스·니타인 얼럿, 바로 키티어 도착, 주간 초기화(월요일 UTC 0시) 12시간 전에 남은 주간 숙제. 각각 한 번만.
    설정은 내 저장 공간 `alerts` `{at, arb, reward, baro, chores}` (at 이 나중 것). PC는 윈도우 알림을 켜 둔 경우만.
  - 읽음 기록 `{base, read, nread, acc}`: 글을 열어 보면 읽음, '모두 읽음'. 여러 PC에서 쓰기를 켜면 내 저장 공간의 `notify`로
    PC·휴대폰이 맞춤 — base는 가장 이른 것, read·nread는 큰 쪽, acc는 합치기 (늘기만 해서 순서와 상관없이 같은 결과).
    시각은 서버 시각(ms, 1ms 아래 버림)으로 비교해서 PC(파이썬)와 휴대폰(JS)이 똑같이 계산함.
- 모드·아케인 한국어 이름·소모량(`d`)·엑실러스 가능(`x`): `python tools/build_mod_data.py <@wfcd/items의 data/json>` → `data/mods.json`
- 빌드 편집은 게임 모드 화면처럼 칸으로: 오라(워프레임)/스탠스(근접) · 엑실러스 · 일반 8칸 · 아케인(워프레임 2, 무기 1).
  글의 `mods`에 칸 위치 `s`(`aura`/`stance`/`exilus`/0~7)와 칸 극성 `sp`를 함께 저장합니다 (예전 글은 오라·스탠스 → 맨 위, 나머지 차례대로).
  - 수용량: 리액터·카탈리스트 60(없으면 30) + 오라·스탠스. 모드 소모 = 기본 소모량 + 랭크.
    극성이 맞으면 소모 절반(올림)·오라 2배, 안 맞으면 소모 +25%·오라 −25% (반올림). 실제 게임 화면(로키 9/74)과 맞춰 확인.

## 얻는 법 데이터

- `data/weapons_catalog.json` (`tools/build_catalog.py <WFCD 폴더>`): WFCD 드롭 테이블 기반. 프로그램의 [목록 업데이트]도 같은 방식으로 다시 만든다.
- `data/acq_extra.json` (`tools/build_acq_data.py <export-plus 폴더> <WFCD 폴더>`): 드롭 테이블에 없는 것 보충
- `data/relics.json` (`tools/build_relics.py <WFCD all json 폴더> <export-plus 폴더>`): 성유물 보상 이름(공식 한국어·영문)·두캇·마켓 slug — 성유물 보상 창
  - 상점(두비리 아크리티스·테신의 동굴, 나이트웨이브 크레드, 칼의 주둔지 치퍼, 홀바니아, 에르고 글래스트 …)과 가격·필요 등급
  - 신디케이트 평판 상점, 클랜 도장 연구(복제 크레딧), 퀘스트 보상
  - 공식 한국어 이름: 미션 종류(상승·생츄어리 맹습·접전 …), 행성, 적(+ 세력·어디서 나오는지), 신디케이트·등급, 화폐
  - 다른 무기를 재료로 쓰는 무기(`ingredients`) → 재료 무기 카드에 '재료 · 팔지 마세요' (완성 무기를 아직 마스터리하지 않았을 때)
- WFCD `bpCost`는 클랜 도장 연구품이면 '복제' 비용이라, 도장 연구품은 마켓 가격으로 쓰지 않는다.

## 리벤 계산

- 최대 랭크 기준값 = 옵션 기본값 × 90 (% 옵션 ×100) × 성향 1.2 × 개수 배수
  (좋은 옵션 2개 0.99 / 2개+마이너스 1.2375(마이너스 0.495) / 3개 0.75 / 3개+마이너스 0.9375(마이너스 0.75))
- 랭크 r(0~8)은 × (r+1)/9, 실제 값은 그 0.9~1.1배 → 이 범위 안 위치(0~100%)로 등급: 최상옵 90+, 상옵 70+, 중옵 40+, 중하옵 15+, 하옵
- 마이너스는 작을수록 좋아서 거꾸로 계산. 랭크를 모르면 값으로 추정(순환할 때 흔한 0·8랭크 우선)
- 기본값: WFCD `Mods.json` 리벤 `upgradeEntries` (`tools/build_world_data.py`로 `data/riven.json` 생성)
- 2026년 10월 22일부터 모든 무기의 리벤 성향이 1.2로 통일되어 무기별 보정은 하지 않습니다.

## 화면 인식(OCR)

- 게임은 **테두리 없는 창** 모드여야 캡처가 됩니다. 판정 창 자리는 캡처에서 검게 지워서 자기 글자를 읽지 않게 합니다.
- 마지막 캡처(축소본)와 인식 결과는 `%APPDATA%\wf-mastery-sync\ocr`에 남깁니다(문제 확인용). 빌드 읽기는 장착 칸을 키워 다시 읽은 결과를 `last_scan.json`에 따로 남깁니다.
- 리벤 옵션 이름은 게임 공식 한국어 표기(예: 연속기 지속 시간, 상태 이상 확률, 두께 꿰뚫기)를 기준으로 읽고, 예전·다른 표기도 함께 찾습니다(`riven.LABELS`).
- 숫자는 줄 안의 부호(+/−) 붙은 값을 찾아 읽어서, 앞의 자물쇠·원소 아이콘이 숫자로 잘못 읽혀도 무시합니다.
- 화면 배치는 실제 스크린샷으로 계속 맞춰 갈 부분입니다(`parse_screen`의 묶음 규칙).

## 참고한 자료

- 프로필 데이터 구조와 경험치 계산식: [Peejidle/seshat](https://github.com/Peejidle/seshat), [arkodxs/warframe-mastery-tracker](https://github.com/arkodxs/warframe-mastery-tracker)
- 계정 ID 찾기·요청 제한 경고: [FrameHub sync gist](https://gist.github.com/DaPigGuy/18349a0fd5ad08502305a98f8b115c26)
- 아이템·드롭 데이터: [WFCD](https://github.com/WFCD)
- 상점·평판 상점·클랜 도장 연구·퀘스트 보상, 공식 한국어 이름(미션·행성·적·신디케이트·화폐): [warframe-public-export-plus](https://github.com/calamity-inc/warframe-public-export-plus) (MIT)

Warframe은 Digital Extremes의 상표입니다. 이 프로그램은 Digital Extremes와 관계없는 비공식 도구입니다.
