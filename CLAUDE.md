# wf-mastery-sync (워프레임 도우미) — 작업 안내

친구들끼리 쓰는 비공식 워프레임 도우미. 자세한 구조·설정은 [README.md](README.md)에 있다.
이 파일은 이어서 작업할 때 알아야 할 것(현재 상태, 명령, 지킬 것, 다음 작업)만 모은 것이다.

## 한눈에

- **PC 프로그램**: 윈도우 exe 한 파일(PyInstaller). 내 PC에서만 열리는 작은 웹 서버(`wf_mastery_sync/server.py`) + Edge 앱 창 UI
  (`wf_mastery_sync/data/web/`: `index.html`, `app.js`, `extra.js`(월드·숙제·리벤·업데이트), `builds.js`(커뮤니티), `app.css`).
- **배포·업데이트**: GitHub Releases(`issac-98/wf-mastery-sync`)에 `…-windows.zip`을 붙이면 프로그램이 새 버전을 알아채고 [업데이트] 버튼을 띄운다.
- **커뮤니티·동기화**: Supabase(PostgREST) — 공개(publishable) 키만 쓰고, 쓰기는 전부 `supabase/setup.sql`의 `wf_…` 함수(SECURITY DEFINER)로.
- **휴대폰 웹앱**: `docs/` (GitHub Pages: `main` 브랜치 `/docs`, 주소 https://issac-98.github.io/wf-mastery-sync/).
  PC와 같은 비밀번호로 연결해 컬렉션·체크·숙제·월드·커뮤니티·알림을 쓴다. 빌드 도구 없음(순수 HTML/JS/CSS).
- **현재 버전**: `wf_mastery_sync/__init__.py`의 `__version__` (이 파일을 쓸 때 2.19.0), Supabase 설정 **v16** (`supabase/setup.sql` 맨 위).
- UI·주석·커밋 설명은 한국어. 화면 문구는 "~입니다·~됩니다"(2.18.0부터, 사용자가 "~해요"는 AI 같다고 함), 부탁은 "~해 주세요"·"~하세요" 그대로.
  디스코드 봇 `/다운로드` 맨 아래 줄 "문제나 버그가 있으면 양윤석한테 카톡하셈"은 사용자가 정한 문구라 그대로. 컴퓨터를 잘 모르는 친구도 쓰게 선택지는 적게.

## 명령 (윈도우)

```bat
:: 처음 한 번: 가상환경 + 패키지 + 테스트 + exe 빌드 + 배포 zip 까지
build_exe.bat

:: 따로 할 때
python -m pip install -r requirements.txt pyinstaller pytest
python -m pytest -q tests                 :: 전부 통과해야 함 (지금 47개)
python -m PyInstaller --noconfirm --clean wf-mastery-sync.spec
python tools\make_release.py              :: release\wf-mastery-sync-v<버전>-windows.zip + SHA256SUMS.txt
python tools\build_mobile.py              :: docs\data\*.json (휴대폰용 고정 데이터) — 버전 올릴 때마다
python tools\build_exalted.py <export-plus 폴더> <WFCD json 폴더>  :: data\exalted.json (익절 무기) — 새 워프레임 나오면
```

- 이 PC: 파이썬 3.12를 사용자 계정에 설치(winget, 2026-12-02), 가상환경 `.venv` (`.venv\Scripts\python.exe`). Node 없음.
- 화면 확인: 휴대폰은 가짜 Supabase(진짜 서버로 안 보냄)를 넣은 작은 서버로 Browser 창에서 375×812로,
  PC는 `APPDATA`를 임시 폴더로 바꾸고 `python -m wf_mastery_sync serve --port 8766` (실제 설정·계정을 안 건드림).

- 테스트는 `tests/test_app.py` 한 파일. Supabase는 `FakeRest`(가짜 PostgREST)로 흉내 낸다. 새 RPC·필터를 쓰면 `FakeRest`도 같이 고친다.
  실제 SQL은 로컬 Postgres + PostgREST에 `setup.sql`을 올려 따로 확인해 왔다.
- `.github/workflows/build.yml`: GitHub에서 exe를 빌드하는 수동 워크플로(Actions → Run workflow, 결과는 Artifacts).

## 새 버전 내는 순서

1. `__version__` 올리기. `docs/`를 바꿨으면 `python tools\build_mobile.py` 실행하고 `docs/sw.js`의 `CACHE` 이름 숫자도 올리기.
2. 테스트 → exe 빌드 → `make_release.py`.
3. `setup.sql`을 바꿨으면 **먼저** Supabase → SQL Editor에서 전체 실행 (여러 번 실행해도 안전하게 만들어 둠).
4. GitHub → Releases → 새 릴리스 `v<버전>` → **Publish 누르기 전에** windows zip 첨부. (zip 없이 게시하면 잠깐 '받으러 가기'만 뜸)
5. `docs/`를 바꿨으면 저장소의 `docs` 폴더도 덮어쓰기(push).

## 꼭 지킬 것

- **비밀값**: Supabase **secret / service_role 키는 절대 코드·저장소에 넣지 않는다.** `data/share.json`에는 URL + 공개 키만.
  관리자 등록 SQL(`select public.wf_make_admin('<키 해시>')`)은 공유·커밋하지 않는다. 사용자 개인 정보(이메일 등)도 넣지 않는다.
- **게임**: 게임 메모리 읽기, 패킷 엿보기, 입력 자동화는 하지 않는다. 화면 읽기(OCR)는 캡처한 화면을 읽기만 한다.
  비공식 프로필 주소는 30분 쿨다운을 지키고 자주 부르지 않는다.
- **예전 버전 호환**: 친구들이 여러 버전을 섞어 쓴다. SQL 함수는 이름·인자를 바꾸지 말고 새로 추가하고,
  저장 공간(`user_data`) JSON은 모르는 키를 지우지 않게(`{**data, …}`) 다룬다. 바꾸면 예전 버전이 그대로 도는지 확인한다.
- **자동 업데이트(update.py)**: 새 exe를 켤 때 PyInstaller의 `_PYI_*` 환경 변수를 빼야 한다(`clean_env`).
  남아 있으면 새 exe가 지워진 임시 폴더를 찾다가 안 켜진다(v2.13.0까지의 버그). `--finish-update`는 **새 버전 쪽** 코드가
  처리하므로 앞으로도 빼면 안 된다. 진행 기록: `%APPDATA%\wf-mastery-sync\update\update.log`.
- **알림 규칙은 세 군데**: PC `wf_mastery_sync/notify.py` ↔ 휴대폰 `docs/app.js`의 `nMerge·nCompute` ↔ 안드로이드 `Notify.kt`
  (+ 웹 푸시 서버 `supabase/functions/push/rules.js`의 `communityItems`). 한쪽을 바꾸면 나머지도 똑같이.
  월드·숙제 알림은 PC `alerts.py` ↔ 안드로이드 `Notify.kt`(`worldAlerts`·`choresDue`) ↔ `push/rules.js` (2.19.0).
  확인: 파이썬으로 만든 무작위 경우 600개를 브라우저에서 rules.js 로 돌려 같은지 비교함.
  시각 비교는 서버 시각 ms(1ms 아래 버림)로 해서 파이썬과 JS가 같은 결과를 내게 한다.
- 커뮤니티에 게임 화면·기록(버그 신고)이 공개되는 건 괜찮다고 함 — 친구끼리만 쓰는 도구.

## 지금까지 (최근 것)

- 2.9.x: 글 이미지, 제작 재료 표시, 동반자·아크윙 마스터리, 이름 고침(두비리·자리만 함선), 인터넷 오류 보강(`net.py`),
  빌드 화면 읽기 개선, 켤 때마다 업데이트 확인, 버그 신고 버튼(설정 v5: `bug` 게시판 + 파일 첨부)
- 2.10.x: 여러 PC 체크 맞추기(설정 v6 `user_data`), 계정 하나에 비밀번호 하나 + 관리자 초기화(v7), 로그인 잠금(v8)
- 2.11.0: 휴대폰 웹앱 1단계(컬렉션·체크·숙제) / 2.12.0: 휴대폰 월드·커뮤니티(v9 `world_cache`, 켜진 PC가 10분마다 올림)
- 2.13.0: 커뮤니티 알림(내 글·댓글 단 글의 새 댓글, 내 답 채택, 관리자에게 새 버그 신고, 안 읽은 공지 강조) — PC는 윈도우 알림,
  휴대폰은 앱 열었을 때. 읽음 기록은 `user_data.notify`로 맞춤
- 2.13.1: 자동 업데이트 고침(PowerShell 대신 새 exe가 자기를 덮어쓰고 켬)
- 2.13.2: 중재 티어(S~F, browse.wf `supplemental-data/arbyTiers.js` = Arbitration Goons/arbi.guide 기준, 내장 `data/arby_tiers.json`)
  + 다음 S·A 티어 시간
- (docs만) 휴대폰 빌드 글쓰기·내 글 고치기: `docs/app.js`의 '빌드 글쓰기' 부분이 PC `builds.js` 칸 규칙(`fits`·`toSlots`·`fromSlots`·
  `drain`)을 그대로 옮긴 것 — 한쪽을 바꾸면 다른 쪽도. 모드 목록은 `docs/data/modset.json`(= PC `data/mods.json`, `build_mobile.py`가 씀).
  화면 읽기(OCR)는 휴대폰에서 안 함. Supabase 설정 변경 없음.
- (docs만) 휴대폰 사진 자르기(원본 `C.srcs`에서 잘라 JPEG), 버튼 문구 '고치기' → '수정'.
- (docs + 설정 v10) 관리자가 남의 글 수정 + 수정 기록 + 글쓴이 알림: `post_edits` 표, `posts` 트리거 `_wf_log_edit`
  (고친 사람은 `wf_edit_post`가 `set_config('wf.editor', …)`로 넘김, 없으면 글쓴이 본인), `wf_edit_post`(본인·관리자).
  휴대폰은 `wf_edit_post`가 없으면(v9 서버) 내 글만 예전 `wf_update_post`로. 알림 종류 `edited`(by_admin, 내 글, 내가 고친 것 제외).
  PC는 2.14.1에서 같게: `share.update`가 `wf_edit_post`(v10 전 서버면 `wf_update_post`), `get_post`가 `edits`도,
  `notify.py`에 `edited`·`saw_post(…, edits)`, `builds.js`에 관리자 [수정]·수정 기록·안내. 테스트 `test_admin_edit_and_history`.

- 2.14.0 익절 무기: `data/exalted.json`(tools/build_exalted.py, WFCD `exalted` + 공식 한국어).
  `library.add_exalted`가 slot `exalted` 행(status `nomastery`, 마스터리 합계에 안 셈)을 만들고 워프레임 행 `exalted` ↔ 무기 행 `frame`으로 서로 링크.
  가루다 탈론즈처럼 숙련도가 있는 보통 무기는 그 행에 링크만. 컬렉션·빌드 검색은 워프레임 이름으로도 됨.
  빌드: 익절 무기 글의 slot = 모드 종류(`group`: melee·primary·secondary), 칸 모양 `kindOf` = 스탠스 없는 근접은 `melee-x`,
  리벤 없음, 수용량 30랭크. 모드를 못 끼는 것(윕클로 등 `POWER_WEAPON_LITE`)·네크라메크 무기는 빌드 대상에서 뺌.
  빌드 글쓰기 '워프레임·무기' 고르기에 종류·유형 드롭다운.

- 2.15.0 동반자·아크 빌드 (설정 v11): 글 slot에 `companion`·`companion_weapon`·`archwing`·`archweapon`·`archmelee`
  (아크 근접 = 컬렉션은 `archweapon` 행 + wtype '아크 근접', 글은 모드가 달라서 `archmelee`). 칸은 일반 칸만(동반자 0~9, 나머지 0~7),
  오라·엑실러스·아케인·샤드 없음 — PC `builds.js`·휴대폰 `docs/app.js`의 `PLAIN`·`normalKeys`, `share.clean_payload`는 칸 0~9.
  모드 그룹(`build_mod_data.py`): `companion`(Companion Mod 전부), `archwing`·`archgun`·`archmelee`; 동반자 무기는 주무기·산탄총 모드.
  목록 거르기 `pet`·`arch`(`share.SLOT_GROUPS`, `in.(…)`). 컬렉션 `library.link_companions`: 센티널 → 기본 무기(`SENTINEL_WEAPON`),
  MOA·하운드 → 그 종류 무기 전부 (행의 `pair`, 휴대폰 `pr`). 익절: 템플 리지(`Lizzie`, WFCD 목록에 없어서 `build_exalted.EXTRA`, 주무기)·
  섀터드 래쉬(`FORCE_GROUP` 근접) — 사용자 확인. 하루 글 30개 제한은 없앰(사용자 결정, 댓글 200개 제한은 그대로).
  설정 v11에 나눔 게시판 `give`도 허용해 둠 (화면은 아직).
  예전 버전에서 동반자 글은 칸 모양이 워프레임식으로 보이고 9·10번 칸 모드가 빠져 보임 (글은 그대로).

- 2.15.1 휴대폰 닉네임 로그인 (설정 v12): `wf_accounts`에 `account_id`·`login_name`(소문자, 겹치면 안 됨).
  `wf_set_login(p_secret, p_account_id, p_name)` = 열쇠 주인만, 닉네임이 다른 계정 것이면 번호만 넣고 false.
  `wf_find_login(p_name)` → 24자리 번호 (그다음은 예전대로 `wf_check_login`). PC는 동기화 뒤 한 번 `share.register_login()`
  (`cloudsync.login_state`), 휴대폰은 로그인·불러오기 뒤 `regLogin()`(`LOGIN.reg`). 휴대폰 칸은 닉네임, 24자리 번호도 그대로 됨.
  v12 전 서버면 '서버 설정이 아직' 안내. 안드로이드 `setLogin` JSON에 `name`·`reg`가 더 붙어도 괜찮음.

- 2.16.0 나눔 게시판 (설정 v13): board `give` (서버는 v11부터 허용). '나눔 중/나눔 완료'는 `posts.solved` 재사용 —
  `wf_set_solved`가 v13부터 `give` 글도 받음(답 채택은 없음, `p_comment_id` 무시). PC `share.BOARDS`·`builds.js`·`index.html`,
  휴대폰 `docs/app.js`·`index.html`. 예전 버전에서는 나눔 글이 '전체'에 이름표 없이 보임.

- 2.16.0 워프레임 마켓 시세: 상세 화면 [시세 보기] (누를 때만). 세트 먼저 + 부품, slug마다 `/v2/orders/item/<slug>/top`
  (접속 중인 사람의 주문) → 가장 싼 판매가·비싼 구매가. 0.35초 간격, 10분 기억, 한 번에 12개까지. PC는 `market.prices()` →
  `/api/market/prices`. 휴대폰은 마켓이 CORS로 막혀서 Supabase Edge Function `market-price`(공개, `--no-verify-jwt`)가 대신 부름.
  휴대폰 주소는 `docs/data/market.json` (= `data/market.json`, 영문 이름 소문자 → slug, `tools/build_market.py`로 만듦 —
  새 프라임 나오면 다시 실행하고 `build_mobile.py`). 사고팔기는 마켓에서 직접 (자동 거래 없음).
  다시 배포: `functions deploy market-price --no-verify-jwt --use-api --remote=vqsbqnngvmjsprsnnowi --yes`

- 2.17.0 관리자 여러 명 + 이름 태그 (설정 v14): `wf_admins.owner` = 최고 관리자 (v14 처음 실행 때 그때까지의 관리자,
  그 뒤 `wf_make_admin`으로 SQL 등록한 사람). `wf_set_admin`(최고 관리자만, 최고 관리자는 해제 불가, 글·댓글 `is_admin`도 바꿈),
  `wf_set_tag`(관리자, 10글자, 색 blue·green·purple·orange·red·pink·gray), `wf_list_people`(글·댓글 쓴 사람 + 계정 + 관리자),
  사람은 `author_id`(열쇠 앞 16글자)로 가리킴 → `_wf_key_of`. 표 `wf_tags`(공개 열: author_id·tag·color), 열쇠 옮길 때(`_wf_move_key`)
  태그·owner도 옮김. `wf_whoami`에 `owner`. PC: ⋯ → 커뮤니티 관리자 창의 '사람 관리'(`builds.js` `renderPeople`),
  이름 옆 태그 `utag`. 휴대폰: 이름 옆 태그만 (관리는 PC에서), `loadTags` 5분 기억. 예전 버전은 태그 없이 보임.

- 2.17.1 안 읽은 업데이트 소식 알림: PC는 커뮤니티 알림 목록 맨 위(`app.js` `window.wfNews` ↔ `builds.js` `newsUnread`,
  이벤트 `wf-news`, '모두 읽음'은 `wfNews.seen()`), 휴대폰은 종 숫자·목록 맨 위(커뮤니티 탭 숫자엔 안 셈, `nReadAll`도 `wfm.newsSeen`),
  안드로이드는 `Notify.news()` — `docs/data/changelog.json` 맨 위 버전이 웹에서 본 버전(`setNews`)과 다르면 버전마다 한 번 (6시간에 한 번 확인),
  누르면 `wfmOpenPost("news")` → 소식 창. 커뮤니티 알림 규칙(세 군데 같게)과는 따로.

- 2.17.2 (docs + 안드로이드 + Edge Function, 설정 변경 없음, PC 코드는 그대로) PC 없이 휴대폰만으로:
  - 월드: Edge Function `world` (`supabase/functions/world/`, 공개 `--no-verify-jwt`) = PC `world.py` `parse()`를 TS로 옮긴 것 —
    **한쪽을 바꾸면 다른 쪽도**. 이름 번역은 같은 폴더 `names.json`(`build_mobile.py`가 `data/world.json` + `arby_tiers.json`으로 만듦,
    바뀌면 함수 다시 배포). `world_cache`가 10분보다 새것이면 그대로, 아니면 공식 월드 상태를 받아 정리하고 저장
    (DB 연결 `SUPABASE_DB_URL` — service_role은 표 권한이 없음, 더 새것이 있으면 안 덮어씀). 휴대폰 `loadWorld`가 서버 것이 10분보다
    오래됐을 때만 부름. 중재 티어는 browse.wf 파일을 받는 곳에 따라 잠깐 다를 수 있음(실제로 봄). PC가 올리는 것도 그대로.
    다시 배포: `functions deploy world --no-verify-jwt --use-api --remote=vqsbqnngvmjsprsnnowi --yes`
  - 처음 시작하기(안드로이드 앱만): 로그인 화면 [워프레임 계정으로 처음 시작하기] → `WfmAndroid.wfLogin()` → `WfLoginActivity`
    (진짜 warframe.com/login WebView, 위에 주소 표시, `user-info` 쿠키의 user_id만 읽고 쿠키 지움, 닉네임은 공식 프로필 한 번)
    → `window.wfmSignup({id, name})` → 비밀번호 두 번 → `wf_check_login`(잠금 규칙) → none/reset이면 `wf_link_account(p_old=p_new)`
    (PC [여러 PC에서 쓰기]와 같은 함수) → `wf_set_login`으로 닉네임 등록. 브라우저(아이폰 포함)는 다른 사이트 쿠키를 못 읽어서 안 됨.
  - 실제 서버에서 확인한 것: `world` 함수 결과 = 파이썬 `parse()` (중재 티어 출처 차이 하나 빼고), 저장·`wf_get_world`로 읽힘.
    처음 시작하기는 가짜 서버 응답으로 화면·호출 순서만 확인 (실제 warframe.com 로그인은 APK에서 사용자 확인 필요).

- 2.17.3 (docs + 안드로이드 1.1.0 + Edge Function, 설정 변경 없음, PC 코드는 그대로):
  - 휴대폰 게임 기록 불러오기: 내 정보 [게임 기록 불러오기] (+ 하루 넘게 안 불러왔으면 `load()` 뒤 저절로). Edge Function `profile`
    (`supabase/functions/profile/`, 공개) = 공식 프로필 중계, 계정마다 30분 기억, 닉네임·MR·무기별 경험치만 돌려줌 (`profile.py` `parse()`와 같게).
    휴대폰 `snapFromProfile`이 `docs/data/mastery.json`(`build_mobile.py` `mastery_index`: key → [내부 이름들, 최대 랭크, 경험치 단위, 대상])으로
    PC `server.mastery_snapshot`과 **같은 snapshot**을 만들어 저장(`src: "phone"`, PC는 `at`이 더 새것을 씀). 계산 = `library._mastery`·`mastery.judge` —
    **한쪽을 바꾸면 `mxJudge`도**. 30분 규칙: `snapshot.at`(PC 것 포함)이 30분 안이면 안 부름.
    확인: 실제 프로필 733줄 + 무작위 경험치 733줄 모두 파이썬과 같음 (브라우저에서 app.js 코드 그대로 실행).
    다시 배포: `functions deploy profile --no-verify-jwt --use-api --remote=vqsbqnngvmjsprsnnowi --yes`
  - 안드로이드 1.1.0 앱 안 업데이트: `Updater.kt` [설치] → 앱 안에서 받기(우리 저장소 releases/download 주소만, 크기 확인, 캐시 apk/) →
    처음엔 '이 출처 허용' 설정으로 보내고 `onResume`에서 이어서 → FileProvider(`${applicationId}.files`, `res/xml/files.xml`)로 설치 화면.
    `versionCode`는 `versionName`에서 계산(1.1.0 → 10100) — 덮어 설치하려면 숫자가 올라가야 함. 1.0.0(versionCode 1)에서도 올라감.
    1.0.0 은 받기 = 브라우저라서 1.1.0 으로 갈 때만 예전 방식.

- 2.18.0 (설정 v15, 안드로이드 1.1.1):
  - 건의함(board `idea`)·자유게시판(`free`): `_wf_check_post` 허용 목록에 추가, PC `share.BOARDS`·`builds.js`·`index.html`,
    휴대폰 `docs/app.js`·`index.html`. 게시판을 고르면 목록 맨 위에 안내(`BOARD_GUIDE`). 예전 버전에서는 이름표 없이 '전체'에만 보임.
    **v15 SQL을 실행하기 전에는 이 두 게시판에 글을 못 올림** ('알 수 없는 게시판').
  - 화면 문구 전체를 ~입니다 말투로 (PC·휴대폰·안드로이드·SQL 오류·Edge Function·얻는 법 자료 `acq_extra.json`·`weapons_catalog.json`·`exalted.json`).
    게임 공식 번역(`world.json`)은 그대로. 코드가 오류 글자로 판단하는 곳은 '설정'·'게시판'·'30개' 같은 낱말만 봐서 끝말이 바뀌어도 괜찮음.
  - 게시판을 빨리 바꾸면 늦게 온 예전 목록이 덮어쓰던 것 고침 (PC `feed.seq`, 휴대폰 `postSeq`).
- (docs + 안드로이드 1.3.0) 휴대폰 [정보 새로 고침](예전 이름 '지금 새로 받기', 앱 받기로 헷갈려서 바꿈)·위 새로 고침 = `refreshAll`: 체크·숙제 + 알림 + 월드 + 커뮤니티, 끝나면 '정보를 새로 받았습니다',
  `data/meta.json`의 version·built가 바뀌었으면 페이지를 새로 불러옴. 안드로이드 앱 버전 표시 + [앱 업데이트 확인].

- 2.19.0 알림 더하기 (설정 v16, 안드로이드 1.2.0):
  - 건의 알림: 관리자에게 새 건의(board `idea`)도 새 버그 신고처럼 (세 군데 모두 `board=in.(bug,idea)`, 항목 kind 는 `bug` + `board`).
  - 월드·숙제 알림: `alerts.py` (위 규칙), 설정 `user_data.alerts` = PC 알림 창 '월드·숙제 알림'(`/api/alerts`) · 휴대폰 내 정보 '알림' ·
    안드로이드는 웹에서 정한 것을 읽음. PC는 `alerts.json`(설정 + 띄운 것), 안드로이드 `wsent`, 웹 푸시 `wf_push.sent`로 한 번만.
  - 아이폰 알림 = 웹 푸시: 휴대폰 내 정보 [휴대폰 알림 켜기] (아이폰은 '홈 화면에 추가'로 연 경우만, 안드로이드 앱 안에서는 안 보임)
    → `wf_push_subscribe` (v16 표 `wf_push`, 밖에서 못 읽음, 한 사람 10기기) → Edge Function `push`(공개, 4분 안에 다시 부르면 그냥 끝)가
    `supabase/push_cron.sql`(pg_cron + pg_net, 10분마다)로 돌며 user_data·world 로 알릴 것 계산 → `jsr:@negrel/webpush@0.5.0`로 보냄.
    `docs/sw.js`가 `push`·`notificationclick`(→ `#open=<글 id|news|world|chores>`). 공개 VAPID 열쇠는 `docs/app.js` `VAPID_PUBLIC`,
    **개인 열쇠는 Supabase 비밀값 `VAPID_KEYS`(JWK JSON)에만 — 저장소·채팅에 넣지 않는다.**
    다시 배포: `functions deploy push --no-verify-jwt --use-api --remote=vqsbqnngvmjsprsnnowi --yes`

## 그다음 작업 순서 (사용자와 정함, 2026-12-01)

1. ~~휴대폰 빌드 올리기~~ (위)
2. ~~안드로이드 앱~~ (아래, 1.0.0)
3. 디스코드 봇 — 디스코드 앱 ID `1577176576003539066`(공개 ID). Message Content Intent 켬, 공개 봇 켬(꺼면 서버 주인 친구가 못 넣음),
   설치 링크 '없음'. 초대 링크 권한 `117760`(채널 보기·메시지 기록 보기·메시지 보내기·링크 첨부·파일 첨부) + `applications.commands`.
   3-1 예전 `~빌드` 글 가져오기 도구(PC에서 한 번, 봇 토큰은 실행할 때만 입력) / 3-2 `/빌드` 명령어(Supabase Edge Function, 디스코드 Interactions).
   **봇 토큰은 저장소·채팅에 넣지 않는다.** 친구 서버에 봇 초대는 끝남(사용자가 권한 받음).

## 지금 하던 것: 디스코드 봇 (2026-12-03 기준, **다음 채팅은 여기부터**)

`/빌드`는 올려서 친구 서버에서 동작 확인함 (봇 이름 '스토커'). 예전 빌드 가져오기도 끝남 — 디스코드 봇 작업은 다 끝남.

- `supabase/functions/discord-build/index.ts` — `/빌드 이름:<워프레임·무기>`. 서명(Ed25519, Supabase 비밀값 `DISCORD_PUBLIC_KEY`) 확인 →
  먼저 '생각 중'(type 5, **flags 64 = 부른 사람에게만 보임**) → `EdgeRuntime.waitUntil`로 글 찾아서 원래 메시지 고침(PATCH, 첫 사진은 첨부 파일).
  추천 많은 빌드 하나(모드·아케인·샤드·포르마) + 다른 빌드 링크 + [📢 채널에 올리기] 버튼(`custom_id` `share:<글 id>`) →
  누르면(type 3) 같은 빌드를 채널에 모두에게 보이게 새 메시지로 ('○○ 님이 공유한 빌드', `allowed_mentions` 비움 = 알림 안 울림).
  이름 자동 완성(type 4). Supabase 주소·공개 키·모드 이름은 GitHub Pages의 `data/meta.json`·`data/mods.json`에서 읽음 (글은 읽기만).
  다시 배포: `& 'C:\Users\yysdi\tools\supabase\supabase.exe' functions deploy discord-build --no-verify-jwt --use-api --remote=vqsbqnngvmjsprsnnowi --yes`
  (CLI 3.5.0: 이 앱에서는 서버를 바꾸는 명령에 `--yes`가 있어야 함, `--project-ref` 대신 `--remote=`). 명령어 모양을 안 바꾸면 다시 등록 필요 없음.
  Interactions Endpoint URL = `https://vqsbqnngvmjsprsnnowi.supabase.co/functions/v1/discord-build` (저장 끝남).
- `docs/app.js` — 링크 `…/#post=<글 id>` 로 열면 그 글을 염 (로그인 전이면 로그인 뒤). 디스코드 카드 링크가 이걸 씀 (push 끝남).
- 봇 초대 링크: `https://discord.com/oauth2/authorize?client_id=1577176576003539066&permissions=117760&scope=bot+applications.commands`
- `tools/discord_tool.py` — `commands`(봇이 든 서버마다 /빌드 등록, 바로 보임 — 등록 끝남, 새 서버에 넣으면 다시) · `import`(채널·포럼 고르기 → '빌드' 글 목록 →
  번호 골라 이 PC 계정으로 커뮤니티 빌드 글로 올림, `번호=이름`으로 워프레임·무기 지정, 사진 4장까지, 설명 끝에 '디스코드 원글: 누구, 날짜',
  참고 링크 = 원래 메시지, 올린 것은 `%APPDATA%\wf-mastery-sync\discord_imported.json`, 서버 제한 하루 30개면 다음 날 이어서).
  토큰은 실행할 때 getpass로만. 이 앱의 터미널은 붙여 넣을 때 `ESC[200~`… 를 붙여서 `token()`이 토큰 글자만 남김. 해석 부분은 오프라인으로만 확인함.
- Supabase CLI 3.5.0: `C:\Users\yysdi\tools\supabase\supabase.exe` (로그인 끝남). 이 앱의 도구가 `%LOCALAPPDATA%`에 쓴 파일은
  사용자 터미널에서 안 보일 수 있음 → 도구 설치는 `C:\Users\yysdi\tools` 같은 곳에.
- 토큰이 필요한 실행은 이 앱의 Terminal 탭에 명령을 넣어 주고(run_in_terminal) 토큰은 사용자가 직접. **토큰을 PowerShell 프롬프트에
  그대로 붙이면 화면에 남아 대화로 들어옴** → 그러면 Reset Token 다시 (2026-12-03에 한 번 그랬음). 'Enter 한 번만'이라고 안내.

남은 순서:
1. ~~예전 빌드 가져오기~~ (끝남: 2026-12-03에 `#워프레임-공지방`에서 73개, 서버에 '디스코드 원글' 글 73개 확인. 12-04에 다시 돌려 보니 새 글 없음)
   예전 메모: `.venv\Scripts\python.exe tools\discord_tool.py import` 로 예전 빌드 가져오기 (Terminal 탭에서, 토큰은 사용자가 직접).
   대상: 친구 서버 `#워프레임-공지방`(글쓴이 '전문' 등, 빌드라는 말 없이 '이름 + 사진'). 가져오기는 '빌드'라는 말이 있거나
   사진 + 워프레임·무기·동반자·아크 이름이 있는 글을 잡음. 70개 중 47번(애쉬프라임 오벡스 ver)은 `47=애쉬`로 고쳐야 함.
   **설정 v11을 Supabase에 먼저 실행해야** 동반자·아크 글이 올라가고 30개 제한이 풀림.

사용자가 정한 다음 순서 (2026-12-03):
1. ~~휴대폰 로그인을 '게임 닉네임(아이디) + 비밀번호'로~~ (2.15.1)
2. ~~디스코드 `/다운로드`~~ (끝남, 2026-12-04): 같은 Edge Function `discord-build`의 `download()`. GitHub API `releases?per_page=15`
   (10분 기억)에서 `-windows.zip`·`.apk`가 붙은 가장 최근 것 → 링크 버튼(style 5) + 휴대폰 웹. 부른 사람에게만 보임.
   APK가 아직 어느 릴리스에도 없으면 '준비 중'. 명령어는 `discord_tool.py commands`가 `COMMANDS`(빌드·다운로드·월드)로 등록.
   휴대폰 웹 항목·버튼은 "휴대폰 웹 (아이폰)" (사용자 요청, 사파리 '홈 화면에 추가' 안내).
   `/월드 보기:<요약|균열 전체>` (2026-12-04): 같은 함수의 `world()`·`worldEmbed()`. 자료는 Edge Function `world`(휴대폰 월드 탭과 같은 것)를
   불러 씀. 중재(티어·다음·다음 S·A)·출격·집정관·균열 개수·얼럿·바로 키티어, 시각은 `<t:초:R>`(보는 사람 시간대). 부른 사람에게만 +
   [채널에 올리기](`wshare:<view>`, 누를 때 새로 받음) · [균열 전체](`wview:fissures`, 같은 메시지를 바꿈 type 6).
   확인용 `GET …/discord-build?preview=world|fissures` → 카드 JSON (공개 월드 정보뿐).
3. ~~안드로이드 앱 업데이트를 앱 안에서 받아 '설치' 한 번으로~~ (앱 1.1.0, 2.17.3)
4. ~~나눔 게시판~~ (2.16.0)
- 주조소·소지품 목록은 공식 API가 없고 메모리·패킷 읽기는 금지라 안 함 (화면 읽기로만 가능, 사용자에게 설명함).

그 밖에 남은 것:
- 안드로이드 앱 1.0.0: v2.17.2 릴리스에 `wf-helper-android-1.0.0.apk` 첨부함 (2026-12-04, 사용자 요청으로 시험 전에). 사용자가 나중에 시험 —
  특히 '처음 시작하기'(실제 warframe.com 로그인). 다시 붙일 때: `gh workflow run android.yml -f release_tag=<태그>`.
- `android-app` 원격 브랜치는 남아 있음 (지우기는 자동 안전 확인이 막음 — 사용자가 원하면 웹에서).
- 릴리스 게시(`gh release edit --draft=false`)는 사용자가 "게시해"라고 한 뒤에만 됨 — 초안까지 만들고 물어보기.
- 업데이트 소식: 새 버전마다 `wf_mastery_sync/data/changelog.json` 맨 위에 짧은 반말(예: "~추가", "~가능")로 적고 `build_mobile.py`.

## 안드로이드 앱 (`android/`, 앱 버전은 PC와 따로: `android/app/build.gradle.kts`의 versionName)

- **형태**: 휴대폰 웹앱(GitHub Pages)을 WebView로 감싼 앱 "WF 도우미" (`io.github.issac98.wfhelper`, 안드로이드 8.0+, targetSdk 34 —
  35로 올리면 안드로이드 15가 화면을 상태 표시줄 밑까지 늘려서 웹 위쪽이 가려짐). 우리 사이트만 열고 다른 링크는 브라우저로.
- **웹 ↔ 앱 연결**: 웹앱 `appCall()` → `window.WfmAndroid` (`setLogin`·`clearLogin`·`setNotify`, 우리 사이트일 때만 받음).
  앱 → 웹: `window.wfmBack()`(뒤로 가기: 열린 창부터 닫기), `window.wfmOpenPost(id)`(알림 누르면 그 글). 브라우저에서는 아무 영향 없음.
- **로그인 열쇠**: Keystore AES-GCM으로 암호화 저장 (`SecureStore.kt`). 비밀번호는 원래 저장 안 함.
- **앱을 닫아도 알림**: `NotifyWorker`(WorkManager 15분) → `Notify.kt` = `docs/app.js` `nMerge·nFetch·nCompute`와 **같은 규칙**
  (알림 규칙은 이제 세 군데: notify.py · docs/app.js · Notify.kt). 이미 띄운 것은 `alerted`에 기록, 읽음 처리는 웹 화면에서만.
  웹에서 알림을 한 번도 안 봐서 `base`가 없으면 안 띄움.
- **새 APK 안내**: 앱이 켜질 때(6시간에 한 번) 최근 릴리스 15개 중 가장 높은 `wf-helper-android-<버전>.apk`가 지금보다 높으면 [설치].
  1.3.0부터 내 정보에 '앱 버전' 줄과 [앱 업데이트 확인](`WfmAndroid.checkUpdate()` → "ok", 바로 확인, 최신이면 '최신 버전입니다').
  **1.2.0 이하 앱은 `releases/latest`만 보고 거기서 처음 찾은 APK 하나만 비교함** → 한 릴리스에 APK를 두 개 붙이지 말 것
  (새 APK를 예전 릴리스에 붙이면 예전 APK는 지움). PC 릴리스와 같은 태그에 붙인다.
- **빌드**: `.github/workflows/android.yml` (android/ 를 바꿔 push 하면 자동, 또는 Run workflow + `release_tag`로 릴리스에 첨부).
  서명 키 Secrets: `WFH_KEYSTORE_B64`·`WFH_KEYSTORE_PASSWORD`·`WFH_KEY_ALIAS`(wfhelper)·`WFH_KEY_PASSWORD`.
  **키 원본은 이 PC `%USERPROFILE%\wf-helper-signing\` (p12 + password.txt). 잃어버리면 친구들이 앱을 지우고 새로 깔아야 함 → 따로 백업.**
  Secrets를 다시 넣을 때는 Bash에서 (PowerShell 파이프는 글자를 바꿔서 base64가 깨짐).
- 이 PC에는 JDK·안드로이드 SDK가 없다. 빌드·확인은 GitHub Actions에서 (`gh`는 issac-98로 로그인돼 있음).
