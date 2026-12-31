# wf-mastery-sync (워프레임 도우미) — 작업 안내

친구들끼리 쓰는 비공식 워프레임 도우미. 자세한 구조·설정은 [README.md](README.md)에 있다.
이 파일은 이어서 작업할 때 알아야 할 것(현재 상태, 명령, 지킬 것, 기능별 메모)만 모은 것이다.

## 한눈에

- **PC 프로그램**: 윈도우 exe 한 파일(PyInstaller). 내 PC에서만 열리는 작은 웹 서버(`wf_mastery_sync/server.py`) + Edge 앱 창 UI
  (`wf_mastery_sync/data/web/`: `index.html`, `app.js`, `extra.js`(월드·숙제·리벤·업데이트), `builds.js`(커뮤니티), `stats.js`(친구 통계), `app.css`).
- **배포·업데이트**: GitHub Releases(`issac-98/wf-mastery-sync`)에 `…-windows.zip`을 붙이면 프로그램이 새 버전을 알아채고 [업데이트] 버튼을 띄운다.
- **커뮤니티·동기화**: Supabase(PostgREST) — 공개(publishable) 키만 쓰고, 쓰기는 전부 `supabase/setup.sql`의 `wf_…` 함수(SECURITY DEFINER)로.
- **휴대폰 웹앱**: `docs/` (GitHub Pages: `main` 브랜치 `/docs`, 주소 https://issac-98.github.io/wf-mastery-sync/).
  PC와 같은 비밀번호(또는 게임 닉네임)로 연결해 컬렉션·체크·도감·월드·커뮤니티·알림을 쓴다 (숙제는 2.32.0부터 PC만). 빌드 도구 없음(순수 HTML/JS/CSS).
- **안드로이드 앱**: `android/` (휴대폰 웹앱을 감싼 WebView 앱, 버전은 따로 — 아래 '안드로이드 앱').
- **디스코드 봇 '스토커'**: Edge Function `discord-build` (`/빌드`·`/다운로드`·`/월드`) — 아래 '디스코드 봇'.
- **현재 버전**: `wf_mastery_sync/__init__.py`의 `__version__` (이 파일을 쓸 때 2.40.4), Supabase 설정 **v22** (`supabase/setup.sql` 맨 위),
  안드로이드 1.8.0.
- UI·주석·커밋 설명은 한국어. 화면 문구는 "~입니다·~됩니다"(2.18.0부터, 사용자가 "~해요"는 AI 같다고 함), 부탁은 "~해 주세요"·"~하세요" 그대로.
  디스코드 봇 `/다운로드` 맨 아래 줄 "문제나 버그가 있으면 양윤석한테 카톡하셈"은 사용자가 정한 문구라 그대로. 컴퓨터를 잘 모르는 친구도 쓰게 선택지는 적게.
- 업데이트 소식: 새 버전마다 `wf_mastery_sync/data/changelog.json` 맨 위에 짧은 반말·명사형(예: "~추가", "~가능")으로 적고 `build_mobile.py`.

## 명령 (윈도우)

```bat
:: 처음 한 번: 가상환경 + 패키지 + 테스트 + exe 빌드 + 배포 zip 까지
build_exe.bat

:: 따로 할 때
python -m pip install -r requirements.txt pyinstaller pytest
python -m pytest -q tests                 :: 전부 통과해야 함 (지금 96개)
python -m PyInstaller --noconfirm --clean wf-mastery-sync.spec
python tools\make_release.py              :: release\wf-mastery-sync-v<버전>-windows.zip + SHA256SUMS.txt
python tools\build_mobile.py              :: docs\data\*.json (휴대폰용 고정 데이터) — 버전 올릴 때마다
python tools\build_exalted.py <export-plus 폴더> <WFCD json 폴더>  :: data\exalted.json (익절 무기) — 새 워프레임 나오면
python tools\build_market.py              :: data\market.json (마켓 영문 이름 → slug) — 새 프라임 나오면, 그다음 build_mobile
python tools\build_riven_attrs.py         :: data\riven_attrs.json (리벤 옵션 한국어 이름·단위) — 마켓에 새 옵션이 생기면
python tools\build_honoria.py <export-plus 폴더>  :: data\honoria.json (아너리아) — 새 아너리아가 나오면 (목표 숫자·얻는 법은 위키 보고 NEED·HOW에), 그다음 build_mobile
python tools\build_mxp.py <export-plus 폴더>      :: data\mxp.json (다음 MR까지: 노드 마스터리·행성 순서·장비 예외·K-드라이브 덱) — 새 노드·장비가 나오면, 그다음 build_mobile
python tools\build_relics.py <WFCD all json 폴더> <export-plus 폴더>  :: data\relics.json (성유물 보상: 공식 한국어 이름·두캇·마켓 slug·컬렉션 열쇠) — 새 프라임이 나오면
python tools\build_codex.py <WFCD json 폴더(+all.slim.json)> <export-plus 폴더> [market items.json]  :: data\codex.json·codex_src.json (모드·아케인·자원 도감) — 새 모드·아케인·자원이 나오면, 그다음 build_mobile
python tools\build_worldtext.py <export-plus 폴더> [oracle ko.json]  :: data\worldtext.json (나이트웨이브 과제·아르키메디아 조건 한국어) — 새 시즌·새 조건이 나오면, 그다음 build_mobile
python tools\build_calendar.py <export-plus 폴더> [CalendarManifest.json]  :: worldtext.json 의 calendar (1999 달력 과제·보상·강화·생일 한국어) — 새 강화·과제·보상이 나오면 (강화는 UPGRADES 에 직접), 그다음 build_mobile
python tools\build_items_gear.py <WFCD json 폴더>  :: items_extra.json 의 조립 장비 줄(앰프·키트건·조우·K-드라이브·네크라메크) — 새 프리즘·약실·덱이 나오면 (build_catalog 도), 그다음 build_mobile
python tools\build_dropnames.py <export-plus 폴더> <all.slim.json>  :: acq_extra.json 의 dropnames (드롭표 퀘스트·저장고·특수 적 공식 한국어) — 그다음 build_catalog·build_codex
python tools\build_worldko.py <export-plus 폴더> <WFCD json 폴더>  :: world.json 의 영어 이름(노드 행성·타우 노드·미션 종류·세력·소티 변형·물건) → 한국어 — build_world_data 뒤에 꼭, 그다음 build_mobile → world 함수 배포
```

- 이 PC(2026-12-18 새 노트북으로 옮김, 사용자 폴더 `C:\Users\SPAEON-L1`, 프로젝트 `C:\Dev\wf-mastery-sync`): 파이썬 3.12(사용자 계정 설치),
  가상환경 `.venv` (`.venv\Scripts\python.exe`, 12-18에 새로 만듦 — 테스트 93개 통과·exe 빌드 확인). Node·JDK·안드로이드 SDK 없음.
  git 원격 `origin` = https://github.com/issac-98/wf-mastery-sync.git (새 PC에서 다시 연결), `gh`는 issac-98로 로그인.
  파이썬으로 한국어를 찍을 때 Bash에서는 `PYTHONIOENCODING=utf-8`.
- 화면 확인: 휴대폰은 가짜 Supabase(진짜 서버로 안 보냄)를 넣은 작은 서버로 Browser 창에서 375×812로,
  PC는 `APPDATA`를 임시 폴더로 바꾸고 `python -m wf_mastery_sync serve --port 8766` (실제 설정·계정을 안 건드림, 주소의 `?t=` 토큰은 서버 출력에).
  **임시 폴더에 게임 기록(state.json)을 넣었으면 확인 뒤 폴더째 지우기** — `serve`가 켜질 때 친구 통계로 진짜 서버에 올림
  (2026-12-05 테스트 닉네임 '[DE]Rebecca'가 12-14 화면 확인 때 다시 올라감).
- 테스트는 `tests/test_app.py` 한 파일. Supabase는 `FakeRest`(가짜 PostgREST)로 흉내 낸다. 새 RPC·필터를 쓰면 `FakeRest`도 같이 고친다.
  실제 SQL은 로컬 Postgres + PostgREST에 `setup.sql`을 올려 따로 확인해 왔다.
- `.github/workflows/build.yml`: GitHub에서 exe를 빌드하는 수동 워크플로(Actions → Run workflow, 결과는 Artifacts).
- Supabase CLI 3.7.0: `C:\Users\SPAEON-L1\tools\supabase\supabase.exe` (2026-12-18 설치). Edge Function 다시 배포:
  `& 'C:\Users\SPAEON-L1\tools\supabase\supabase.exe' functions deploy <이름> --no-verify-jwt --use-api --remote=vqsbqnngvmjsprsnnowi --yes`
  (이 앱에서는 서버를 바꾸는 명령에 `--yes`가 있어야 함, `--project-ref` 대신 `--remote=`). 함수: `market-price`·`world`·`profile`·`push`·`discord-build` 모두 공개.
  이 앱의 도구가 `%LOCALAPPDATA%`에 쓴 파일은 사용자 터미널에서 안 보일 수 있음 → 도구 설치는 `C:\Users\SPAEON-L1\tools` 같은 곳에.

## 새 버전 내는 순서

1. `__version__` 올리기 + `changelog.json`. `docs/`를 바꿨으면 `python tools\build_mobile.py` 실행하고 `docs/sw.js`의 `CACHE` 이름 숫자도 올리기.
2. 테스트 → exe 빌드 → `make_release.py`.
3. `setup.sql`을 바꿨으면 **먼저** Supabase → SQL Editor에서 전체 실행 (여러 번 실행해도 안전하게 만들어 둠). Edge Function을 바꿨으면 다시 배포.
4. GitHub → Releases → 새 릴리스 `v<버전>` → **Publish 누르기 전에** windows zip 첨부. (zip 없이 게시하면 잠깐 '받으러 가기'만 뜸)
   릴리스 게시(`gh release edit --draft=false`)는 사용자가 "게시해"라고 한 뒤에만 — 초안까지 만들고 물어보기.
   게시한 뒤 안드로이드 APK를 새 릴리스로 옮기기 (아래 '안드로이드 앱').
5. `docs/`를 바꿨으면 저장소의 `docs` 폴더도 덮어쓰기(push).

## 꼭 지킬 것

- **비밀값**: Supabase **secret / service_role 키는 절대 코드·저장소에 넣지 않는다.** `data/share.json`에는 URL + 공개 키만.
  관리자 등록 SQL(`select public.wf_make_admin('<키 해시>')`)은 공유·커밋하지 않는다. 사용자 개인 정보(이메일 등)도 넣지 않는다.
  웹 푸시 개인 열쇠는 Supabase 비밀값 `VAPID_KEYS`에만, 디스코드 봇 토큰은 실행할 때 사용자가 직접 — 둘 다 저장소·채팅에 넣지 않는다.
- **게임**: 게임 메모리 읽기, 패킷 엿보기, 입력 자동화는 하지 않는다. 화면 읽기(OCR)는 캡처한 화면을 읽기만 한다.
  비공식 프로필 주소는 30분 쿨다운을 지키고 자주 부르지 않는다. (주조소·소지품 목록은 공식 API가 없어서 안 함 — 사용자에게 설명함)
- **예전 버전 호환**: 친구들이 여러 버전을 섞어 쓴다. SQL 함수는 이름·인자를 바꾸지 말고 새로 추가하고,
  저장 공간(`user_data`) JSON은 모르는 키를 지우지 않게(`{**data, …}`) 다룬다. 바꾸면 예전 버전이 그대로 도는지 확인한다.
- **자동 업데이트(update.py)**: 새 exe를 켤 때 PyInstaller의 `_PYI_*` 환경 변수를 빼야 한다(`clean_env`).
  남아 있으면 새 exe가 지워진 임시 폴더를 찾다가 안 켜진다(v2.13.0까지의 버그). `--finish-update`는 **새 버전 쪽** 코드가
  처리하므로 앞으로도 빼면 안 된다. 진행 기록: `%APPDATA%\wf-mastery-sync\update\update.log`.
- **같은 규칙이 여러 군데 — 한쪽을 바꾸면 나머지도 똑같이**:
  - 커뮤니티 알림: PC `notify.py` ↔ 휴대폰 `docs/app.js` `nMerge·nCompute` ↔ 안드로이드 `Notify.kt` ↔ 웹 푸시 `supabase/functions/push/rules.js` `communityItems`
    (사람 태그 `TAG_CH`·`tag_names`/`tagNames`·`tagged` 도 — 웹 푸시는 `push/index.ts`가 SQL로 같은 조건을 읽음)
  - 사람 태그 글쓰기·강조: PC `builds.js` ↔ 휴대폰 `docs/app.js` (`TAG_RE`·`withTags`·`tagInput`·`tagPick`, 고르기 목록 PC `share.tag_people` ↔ 휴대폰 `tagNameList`)
  - 월드·숙제 알림: PC `alerts.py` ↔ 안드로이드 `Notify.kt`(`worldAlerts`·`choresDue`) ↔ `push/rules.js`
    (숙제 알림은 2.32.0부터 PC만 — 웹 푸시 `push/index.ts`·안드로이드 1.7.0 이상은 `choresDue`를 안 부름, 함수는 남겨 둠)
    (바로 키티어 '마스터 안 한 것' `baro_index`·`baro_todo` ↔ `baroIndex`·`baroTodo`, 표 = `library.mastery_index` = 휴대폰 `data/mastery.json`)
    (코다·테넷 상인 보너스 50% `vendor_alerts`·`VENDOR_HOT` ↔ `vendorAlerts`·`VENDOR_HOT` — 월드 `vendors`만 봄, 무작위 1500경우 PC·웹 푸시 같음)
  - 빌드 칸 규칙: PC `builds.js` ↔ 휴대폰 `docs/app.js` '빌드 글쓰기'(`fits`·`toSlots`·`fromSlots`·`drain`, `PLAIN`·`normalKeys`)
  - 월드 정리: PC `world.py` `parse()` ↔ Edge Function `world` (침공·나이트웨이브·아르키메디아도 — 무작위 401경우 같음, 비교는 TS 에서 타입만 지운 JS 를 브라우저로)
    (1999 달력 PC `calendar_parse`·`cal_date` ↔ `calParse`·`calDate` 무작위 500경우 같음, 날짜 `ms` 도 true·'+5' 를 안 받게 맞춤)
  - 침공 무기 부품 마스터 표시: PC `server.invasion_marks` ↔ 휴대폰 `invMark` (마지막 낱말 뺀 낱말 묶음 = 컬렉션 한국어 이름 낱말 묶음)
  - 마스터리 계산: `library._mastery`·`mastery.judge` ↔ 휴대폰 `mxJudge`, 프로필 정리 `profile.py` `parse()` ↔ Edge Function `profile` (도전 과제 진행도 `challenges` ↔ `ch`)
  - 아너리아 자동 체크: PC `honoria.auto`·`rows`·`progress` ↔ 휴대폰 `honAuto`·`honProg`·`snapFromProfile`의 `hon` (무작위 400경우 같음)
  - 다음 MR까지: PC `mxp.py` `default_spec`·`calc`·`adjust40`·`summary`·`recommend`·`HARD`·`kdrive_cands`·`node_view` ↔ 휴대폰 `mxpSpec`·`mxpCalc`·`mxpAdj40`·`mxpSummary`·`mxpRec`·`MXP_HARD`·`mxpNodes`
    (`ease`는 PC만 — 휴대폰은 `build_mobile`이 items.json `ez`로 넣음), 프로필 `missions`·`skills`·`sy:` ↔ Edge Function `profile` `ms`·`sk`·`ch`
  - 두비리 순환로: 정리 PC `world.py` `circuit_entry`·`circuit_norm` ↔ Edge Function `world` `centry`·`cnorm` (표 `data/circuit.json` = `names.json`의 `circuit`, `build_mobile`),
    알림 PC `alerts.circuit_todo` ↔ `push/rules.js` `circuitTodo` ↔ `Notify.kt` `circuitTodo`, 표시 PC `server.circuit_marks` ↔ 휴대폰 `renderWorld`,
    낮·밤·날씨 PC `extra.js` `cycles` ↔ 휴대폰 `docs/app.js` `cycles`,
    인카논 1~5순위 PC `world.rank_hard`(circuit.json `rank`) ↔ 휴대폰 `renderWorld`(items.json `io`) — 순서표 `build_mobile.py` `INCARNON_RANK`
  - 집정관 사냥 샤드 색: PC `extra.js` `ARCHON_SHARD` ↔ 휴대폰 `docs/app.js` `ARCHON_SHARD` ↔ 디스코드 `discord-build` (이름으로 정함 — 예전 월드 자료도 됨)
  - 바로 키티어 마스터 표시: PC `server.baro_marks` ↔ 휴대폰 `baroMark` (물건 `u` = 월드 정리 PC `world.py` ↔ Edge Function `world`)
  - 즐겨찾기 합치기: PC `favs.py` `merge·clean` ↔ 휴대폰 `docs/app.js` `favMerge·favClean`
  - 리벤 시세: PC `market.py` `riven_slug·parse_auctions` ↔ Edge Function `market-price` `rivenSlug·parseAuctions` (구매 메세지 PC `extra.js` ↔ 휴대폰 `rvMsg`)
  - 워프레임 ↔ 익절 무기 빌드: PC `builds.js` `relatedOf`·'wf:detail' ↔ 휴대폰 `docs/app.js` `relatedOf`·`loadItemBuilds`
  - 같이 쓰는 빌드: PC `builds.js` `pairsHtml`·`pickSearch`·`setPair` (+ `share.pairs`·`set_pair`) ↔ 휴대폰 `docs/app.js` `loadPairs`·`pairsPostHtml`·`pickSearch`·`setPair`
  - 대댓글 묶기: PC `builds.js` `renderPost`의 `cmtHtml`·'reply' ↔ 휴대폰 `docs/app.js` `cmtsHtml`·`openReply`
  - 익절 무기 모드 종류 → 글 slot: PC `builds.js` `itemInfo`·`modGroups` ↔ 휴대폰 `exSlot`·`modGroups` (아크건 → `archweapon`)
  - 리벤 추천 옵션: PC `builds.js` ↔ 휴대폰 `docs/app.js` (`RV_MAX`·`RV_FIRST`·`rivenType`·`rvTidy`·`rvChoices`·`rvNext`·`rvEditHtml`·`rvViewHtml`), 저장 정리 `share._clean_riven`
  - 친구 통계(마스터 완료 목록·칸별 수·닉네임 중복은 나중 것만): PC `stats.py` `catalog`·`counts`·`people`·`upload` ↔ 휴대폰 `docs/app.js` `stCatalog`·`stMine`·`stUpload`·`stCount`·`stPeople`·`collUpload`
    ↔ SQL `wf_list_collections`(user_data snapshot → 완료 목록: 코드 'm', 'c' + `collection.<열쇠>.rank40`)
    (깬 노드 `node:`·`steel:` = PC `mxp.node_keys` ↔ 휴대폰 `stNodeKeys`, 전체 %에서 빼는 칸 `stats.EXTRA` ↔ `ST_EXTRA`)
  - 파운더리 제외(엑스칼리버 프라임·라토 프라임·스카나 프라임): PC `library.FOUNDER`·`hide_founder`(설정 `founderOff`) ↔ 휴대폰 `FOUNDER`·`isFounder`·`part(…, raw)`(`wfm.founder`).
    화면·비교 목록에서만 빼고, 올리는 완료 목록·휴대폰용 snapshot 은 그대로
  - 빌드·커뮤니티 탭 나누기: PC `builds.js` `setMode`(`feed.mode`, 서버 `board=-build` → `neq.build`) ↔ 휴대폰 `docs/app.js` `setMode`·`curTab`(`C.mode`, 칩 `data-m`)
  - 성유물 추천·테신 주간 품목: PC `extra.js` ↔ 휴대폰 `docs/app.js`의 `// ---- 성유물 추천·테신 시작`~`끝` 블록(`RP_TIERS`·`rpPicks`·`rpPlat`·`TESHIN`·`tsWeek`)
    글자 그대로 같게 (테스트 `test_relicpicks_rules_same_pc_phone`이 비교), 부품 한국어 = PC `data/relics.json` = 휴대폰 `docs/data/relics.json`(build_mobile)
    코다·테넷 상인 `CODA_SETS`·`TENET_ALL`·`vdCycle`·`vdNow`·`VD_HOT`·`vdWiki`·`vdListHtml`·`vdBodyHtml`, 아크리티스 `acBodyHtml`·새 3호 `b3Week`·디센디아 `dsItem`·`dsBodyHtml`도 이 블록 안 (`vdMark`·새 3호 줄 모양만 PC·휴대폰 따로)
  - 코다·테넷 상인 보너스(위키 사용자 제보): PC `vendors.py` `parse`(+ 일정·`NAME_KO`) ↔ Edge Function `world` `vdParse`(+ `VD_KO`) — 무작위 1500경우 같음.
    아크리티스 PC `vendors.acrithis_parse`(+ `ACRITHIS_ITEMS`) ↔ `acParse`(+ `AC_ITEMS`) — 무작위 1500경우 같음, 페이지 꺼내기 `_page` ↔ `vdPage`
    디센디아 PC `vendors.descendia_parse`·`_ds_reward`(+ `DESC_KO`·`DESC_GOOD`·`DESC_FLOORS`) ↔ `dsParse`·`dsReward`(+ `DS_KO`…) — 무작위 1500경우 같음
    일정·묶음(`CODA_START`·`CODA_SETS`…)은 화면 공통 블록과도 같게
  - 모드·아케인·자원 도감: PC `data/web/codex.js` ↔ 휴대폰 `docs/app.js` (`CX_RARITY`~`cxMeta`: `cxMatch`·`cxEff`·`cxSkel`·`cxLoose`·`cxSrcHtml`·`cxChipList` 글자 그대로 같게, 테스트 `test_codex_rules_same_pc_phone`), 자료는 둘 다 `data/codex.json`·`codex_src.json`
  - 히든 보스: PC `data/web/codex.js` ↔ 휴대폰 `docs/app.js`의 `// ---- 히든 보스 시작`~`끝` 블록(`BS_NEED`·`bsCount`·`bsRowHtml`·`bsBodyHtml`) 글자 그대로 같게
    (테스트 `test_bosses_rules_same_pc_phone`), owned·prog 는 PC `/api/bosses`(`bosses.view`) ↔ 휴대폰 `bsMine`
  - 확인 방법: 파이썬으로 무작위 경우 수백 개를 만들어 브라우저에서 JS 코드를 그대로 돌려 비교 (알림 600개, 즐겨찾기 593개 모두 같음).
    시각 비교는 서버 시각 ms(1ms 아래 버림)로 해서 파이썬과 JS가 같은 결과를 내게 한다.
- 커뮤니티에 게임 화면·기록(버그 신고)이 공개되는 건 괜찮다고 함 — 친구끼리만 쓰는 도구.

## 기능별 메모 (버전 순)

- 2.9.x: 글 이미지, 제작 재료, 동반자·아크윙 마스터리, 인터넷 오류 보강(`net.py`), 켤 때마다 업데이트 확인, 버그 신고(설정 v5: `bug` 게시판 + 파일)
- 2.10.x: 여러 PC 체크 맞추기(v6 `user_data`), 계정 하나에 비밀번호 하나 + 관리자 초기화(v7), 로그인 잠금(v8)
- 2.11~2.12: 휴대폰 웹앱(컬렉션·체크·숙제 → 월드·커뮤니티, v9 `world_cache` — 켜진 PC가 10분마다 올림)
- 2.13.x: 커뮤니티 알림(내 글·댓글 단 글의 새 댓글, 내 답 채택, 관리자에게 새 버그 신고, 안 읽은 공지), 읽음 기록 `user_data.notify`.
  자동 업데이트는 새 exe가 자기를 덮어쓰고 켬. 중재 티어(browse.wf `arbyTiers.js` 기준, 내장 `data/arby_tiers.json`) + 다음 S·A 시간.
- 휴대폰 빌드 글쓰기·내 글 고치기·사진 자르기. 모드 목록 `docs/data/modset.json`(= PC `data/mods.json`). 휴대폰은 OCR 안 함.
- 설정 v10: 관리자가 남의 글 수정 + 수정 기록 `post_edits`(트리거 `_wf_log_edit`, 고친 사람은 `set_config('wf.editor', …)`), `wf_edit_post`(본인·관리자),
  알림 종류 `edited`. v9 서버면 예전 `wf_update_post`로.
- 2.14.0 익절 무기: `data/exalted.json`, `library.add_exalted`(slot `exalted`, status `nomastery`, 워프레임 ↔ 무기 링크).
  빌드 글 slot = 모드 종류(`group`), 스탠스 없는 근접 `melee-x`, 리벤 없음. 자기 모드 칸이 없는 것(지금은 아이언브라이드뿐)은 빌드에서 뺌.
- 2.15.0 동반자·아크 빌드 (v11): slot `companion`·`companion_weapon`·`archwing`·`archweapon`·`archmelee`, 일반 칸만(동반자 0~9, 나머지 0~7).
  `library.link_companions`(센티널 → 기본 무기, MOA·하운드 → 종류 무기, 행의 `pair`/휴대폰 `pr`). 하루 글 30개 제한 없앰(댓글 200개 제한은 그대로).
- 2.15.1 휴대폰 닉네임 로그인 (v12): `wf_accounts.login_name`, `wf_set_login`·`wf_find_login`. PC는 동기화 뒤 `share.register_login()`, 휴대폰 `regLogin()`.
- 2.16.0 나눔 게시판 `give` (v13, '나눔 중/완료' = `posts.solved` 재사용) + 워프레임 마켓 시세 [시세 보기]: `/v2/orders/item/<slug>/top`,
  0.35초 간격·10분 기억·12개까지. 휴대폰은 CORS 때문에 Edge Function `market-price`가 대신 부름. 사고팔기는 마켓에서 직접 (자동 거래 없음).
- 2.17.0 관리자 여러 명 + 이름 태그 (v14): `wf_admins.owner`(최고 관리자), `wf_set_admin`·`wf_set_tag`·`wf_list_people`, 사람은 `author_id`(열쇠 앞 16글자).
- 2.17.1 안 읽은 업데이트 소식 알림 (`docs/data/changelog.json` 맨 위 버전 기준, 커뮤니티 알림 규칙과 따로).
- 2.17.2 PC 없이 휴대폰만으로: Edge Function `world`(`world_cache`가 10분보다 오래되면 직접 받아 저장, DB는 `SUPABASE_DB_URL`, 이름 번역 `names.json`은
  `build_mobile.py`가 만듦 → 바뀌면 다시 배포). 안드로이드 '처음 시작하기'(진짜 warframe.com 로그인 WebView → `user-info` 쿠키의 user_id만 → `wf_link_account`).
- 2.17.3 휴대폰 게임 기록 불러오기: Edge Function `profile`(공식 프로필 중계, 계정마다 30분 기억) → `snapFromProfile`이 PC와 같은 snapshot(`src: "phone"`).
  `docs/data/mastery.json` = `build_mobile.py` `mastery_index`.
- 2.18.0 건의함 `idea`·자유게시판 `free` (v15) + 화면 문구 ~입니다 말투. 게시판을 빨리 바꿀 때 예전 목록이 덮어쓰던 것 고침(`feed.seq`, `postSeq`).
- 2.19.0 알림 더하기 (v16): 관리자에게 새 건의, 월드·숙제 알림(설정 `user_data.alerts`), 아이폰 웹 푸시
  (`wf_push_subscribe` → 표 `wf_push`, Edge Function `push`를 `supabase/push_cron.sql` pg_cron이 10분마다, `jsr:@negrel/webpush@0.5.0`,
  `docs/sw.js`의 `push`·`notificationclick` → `#open=<글 id|news|world|chores>`, 공개 VAPID 열쇠 `docs/app.js` `VAPID_PUBLIC`).
  휴대폰 [정보 새로 고침](`refreshAll`: 체크·숙제 + 알림 + 월드 + 커뮤니티, `data/meta.json`이 바뀌었으면 페이지 새로 불러옴).
- 2.20.0 (설정 변경 없음):
  - 즐겨찾기: PC `favs.py`(`%APPDATA%\wf-mastery-sync\favs.json`) · `/api/favs` · `/api/share/posts?fav=1`(`share.list_posts(ids=…)` = `id=in.(…)` 150개까지),
    `builds.js` 글 [☆ 즐겨찾기]·'즐겨찾기만'·목록 ★. 휴대폰 게시판 칩 '★ 즐겨찾기'·글 버튼. 저장 공간 `user_data.favs` = `{글 id: {on, t}}` —
    끈 것도 t와 남김(다른 기기에 알리려고), 글마다 t가 더 나중 것(같으면 켠 것), 끈 기록 90일, 모두 500개(켠 것 먼저).
    `cloudsync`가 합쳐서 올림(`favs.on_change` → 바로 맞추기). 예전 버전은 `favs` 키를 그대로 둠.
  - 리벤 시세: 마켓 `v1/auctions/search?type=riven&sort_by=price_asc&weapon_url_name=<slug>` → 닫힘·비공개·숨김 빼고 즉시 구매가(없으면 시작가) 순,
    접속 중(`ingame`·`online`) 먼저 5개 + 접속 중 최저·중간값·0롤 최저. slug = `/v2/riven/weapons`에서 이름 그대로 → 뒤 ' prime·vandal·wraith' 빼고 →
    앞 kuva·tenet·coda·prisma·mk1- 등 하나 빼고. 10분 기억. PC 리벤 화면 [리벤 시세 보기] → `/api/market/riven`,
    휴대폰 무기 상세 [리벤 시세] → Edge Function `market-price?riven=<영문 이름>` + `docs/data/riven_attrs.json`(옵션 한국어 이름).
  - 워프레임 ↔ 익절 무기 빌드: 빌드 글 아래에 '익절 무기 빌드'(워프레임 글) / '워프레임 빌드 · 이름'(익절 무기 글, 가루다 탈론즈처럼 `frame`이 있는
    보통 무기도) 추천순 5~6개. 워프레임 상세의 커뮤니티 글(PC)·커뮤니티 빌드(휴대폰)에 그 익절 무기 글도 같이. 연결은 컬렉션 행의 `exalted`·`frame`
    (휴대폰 `ex`·`fr`). 서버는 `item_key=in.("a","b")` (PC `share.list_posts(items=…)` · `/api/share/posts?items=a,b`, 20개까지).
  - 익절 무기 모드 기준 고침 (위키 확인, 2026-12-05): 게임 자료의 `POWER_WEAPON_LITE` 표시는 틀림 — 윕클로·랜드슬라이드 피스트·섀도우 클론·섀터드 래쉬는
    자기 근접 모드 칸(스탠스 없음), 알퀘벡스는 아크건 모드(글 slot `archweapon`), 아이언브라이드만 칸 없이 본위도우의 네크라메크 모드.
    `build_exalted.py`의 `FORCE_GROUP`·`FORCE_WTYPE`에 넣어 둠 (다시 만들어도 같게). 예전 버전은 이 무기들을 '모드 없음'으로 보여 주지만 글은 그대로 보임.
  - PC `table.mk`(시세 표)가 `.mk`(판정 동그라미 16px)와 이름이 겹쳐 찌그러지던 것 고침 (2.16.0부터).
  - `make_release.py`가 cp932 콘솔에서 한국어 출력으로 죽던 것 고침.
- 2.21.0 같이 쓰는 빌드 (v17): 표 `post_pairs`(a < b 한 줄, 글 지우면 같이 사라짐) + `wf_pair_posts(secret, a, b, on)` — 빌드 글끼리만,
  둘 중 하나는 내 글(관리자는 아무 글이나, 끊기도 같음), 글마다 8개까지. 읽기는 `post_pairs?or=(a.eq.X,b.eq.X)` → `posts?id=in.(…)` 추천순.
  글 위쪽(버튼 줄 아래) '🔗 같이 쓰는 빌드' + [+ 같이 쓰는 빌드 잇기](고르기: 내 글이면 워프레임↔익절 무기 빌드 + 내 빌드, 남의 글이면 내 빌드만, 찾기).
  이어 둔 것은 아래 자동 '익절 무기 빌드' 목록에서 뺌. PC `get_post`의 `post.pairs`(v16 서버면 None → 칸 안 보임) · `/api/share/pair`.
  SQL은 pgserver(pip, 시험용 Postgres)로 확인: 두 번 실행·권한·8개·cascade. 화면 확인은 FakeRest를 HTTP로 감싼 가짜 서버에 PC·휴대폰을 같이 붙여서.
- 2.22.0 대댓글 (v18): `post_comments.parent_id`(맨 위 댓글, on delete set null → 맨 위 댓글을 지우면 답글은 보통 댓글로) +
  `wf_add_reply(post, secret, author, mr, body, parent)` — 안에서 `wf_add_comment`를 불러 같은 확인·댓글 수, 답글에 달면 맨 위 댓글로(한 단계).
  답글에 답하면 화면이 본문 앞에 `@이름`을 넣어 줌(예전 버전에서도 누구에게 한 말인지 보이게). 질문 글 채택은 맨 위 댓글만.
  읽기는 `parent_id`를 같이 고르고, v17 서버(열 없음 → 400)면 예전 열로 다시 읽음(PC `COMMENT_COLS_V18`, 휴대폰 `.catch`) → [답글] 버튼 안 보임.
  알림 규칙은 안 바꿈 (답글도 '댓글 단 글의 새 댓글'). 예전 버전은 답글을 보통 댓글처럼 시간순으로 보여 줌.
- 2.22.1 (설정 변경 없음) 익절 무기 빌드 찾기: 글 slot 은 모드 종류(근접·주무기…)라서 목록 '익절 무기' 칸(PC `#bSlot` `exalted`, 휴대폰 칩
  `data-b="exalted"`)은 익절 무기 이름들(`slot === "exalted"` 또는 `frame`이 있는 행)로 `item_key=in.(…)` — `share.list_posts(items=…)` 60개까지.
  빌드 글 아래 '익절 무기 빌드 · 이름'이 비어 있으면 [+ ○○ 빌드 쓰기](`relatedOf().write`, 익절 무기는 기본형만), 휴대폰 무기 상세에도 [+ ○○ 빌드 쓰기]
  (`openWriter(null, key)`). 실제 서버 익절 빌드는 6개(2026-12-05).
- 2.23.0 (설정 변경 없음) 사람 태그 `@이름`: 따로 저장하지 않고 본문 글자로. 알림 종류 `mention` — 내 글·댓글에 쓴 이름(`author`) 중 최근 3개를
  `or=(body.ilike.*@이름*)`로 남의 글·댓글에서 찾고 `tagged()`로 정확히 확인(대소문자 무시, 뒤에 이름 글자가 더 붙으면 다른 사람). 글마다 하나로 묶고
  그 글의 '새 댓글' 알림 대신 띄움, 읽음은 글을 열 때(`read`). 이름 글자 `0-9A-Za-z가-힣_.-` 2~24자(`[DE]…`처럼 다른 글자가 있는 이름은 태그 안 됨).
  고르기 목록 = 최근 글 300·댓글 500의 글쓴이(사람마다 최근 이름, 나 빼고, 5분 기억), PC `/api/share/tagnames`. 예전 버전은 `@이름`을 그냥 글자로 보여 줌.
  확인: 무작위 500경우(문장 3000개)로 PC·휴대폰·웹 푸시 결과 같음. Kotlin은 이 PC에서 못 돌려서 Actions 빌드로만 확인.
- 2.24.0 (설정 변경 없음):
  - 리벤 추천 옵션: 빌드의 리벤 모드 칸 항목에 `rv: {p: [옵션 slug ≤4], n: [≤2]}` (마켓 리벤 옵션 slug, `[a-z_/]{1,60}`). 칸에 리벤 모드를 넣으면
    옵션 칩(누를 때마다 + → − → 빼기, +만·−만 되는 옵션은 건너뜀), 무기 종류(`rivenType`: 근접·라이플·샷건(`wtype` 산탄)·피스톨·아크건)에 맞는 것만.
    `riven_attrs.json` attrs = `[이름, 단위, exclusiveTo(쉼표), "+"|"-"|""]` (예전 코드는 [0]·[1]만 읽음), PC는 `mod_data()`의 `rivenAttrs`.
    예전 버전은 `rv`를 모름 → 글을 고쳐 올리면 빠짐(보이기만 안 함). 리벤 옵션에 가스·폭발 같은 합성 원소도 마켓에 있어서 그대로 둠.
  - 빌드를 맨 위 메뉴로: PC 위쪽 탭 '빌드'(`data-view="build"`, 화면은 `view-builds` 같이 씀 — 게시판 칸 숨기고 종류 칸), 커뮤니티 '전체'는 빌드 빼고.
    휴대폰 아래 탭 '빌드'(6개), 칩 '전체 빌드·익절 무기 빌드·★ 즐겨찾기'(즐겨찾기도 탭마다 eq/neq.build). 탭마다 고른 칩 따로 기억.
- 2.25.0 (설정 변경 없음, PC만):
  - 리벤 읽기 버그 신고 4개(쿠바 자르) 고침 (`riven.py`): 글자 하나 틀린 옵션 이름(`_near`, 4글자 이상·딱 맞는 이름이 없을 때만),
    숫자 옆 l·I·|→1 / O→0 (`_fix_digits`), 혼자 못 읽은 줄은 바로 아랫줄과 이어 읽기(`parse_screen`), 발사 속도 → 게임 표기 '연사력'.
    탄약 효율은 자료에 음수인데 화면 +가 좋은 옵션 → `SHOW_REVERSED` (+ `build_world_data.py`도).
  - 리벤 접합 (게임 [리벤 접합], 2026 추가): `riven.SPLICE_RECIPES` 22개(allthings.how 조합표, 근접 상태 이상 피해는 위키), 무기 종류에
    세 옵션이 다 있는 것만(`splice_recipes`: 라이플 18·근접 14). 예상 값 = 결과 옵션 범위에서 두 재료 중 높은 위치 %(마이너스 재료는 숫자 크기 기준) —
    위키 범위(약점 피해 좋은 3+마이너스 227.8~278.4%, 탄약 효율 45.6~55.7%)와 같음. 리벤 탭 '접합 목표'(`riven.json`의 `splice`, 무기 바꾸면 지움) →
    `evaluate`가 재료가 같이 나오면 `spliceGoal`·verdict 맨 앞 '접합 목표!'(판정 창도 verdict·목표 줄로 보임). 마이너스 재료의 % 해석은 확실하지 않음.
- 2.26.0 친구 통계 (v19): 표 `wf_collections`(열쇠마다 한 줄: 닉네임·MR·게임 동기화 시각 `at`(ms)·마스터 완료 목록 `done`·`hidden`, 직접 읽기 막음) +
  `wf_put_collection`('ok'·'old'(더 나중 것이 있음)·'hidden') · `wf_set_collection_public`(끄면 목록 지우고 hidden → 다른 기기도 못 올림) ·
  `wf_collection_state` · `wf_list_collections`(공개한 사람 200명, id = author_id). `_wf_move_key`도 옮김. **마스터 완료만**(사용자가 정함, '40 찍음' 포함,
  열쇠 = 컬렉션 key, 워프레임 프라임 '<key> prime'), **기본 공개**. 익절 무기는 숙련도가 없어서 뺌(8칸, 지금 783개).
  PC: 게임 동기화·'40 찍음'·켤 때 `stats.kick` → 바뀌었을 때만 올림(`stats_upload.json`), 맨 위 탭 '통계'(`stats.js`, `/api/stats`·`/api/stats/public`),
  `stats._running`은 `serve()`에서만 켬(테스트가 진짜 서버로 올리지 않게). 휴대폰: 받은 뒤·게임 기록 불러온 뒤·'40 찍음' → `collUpload`(`wfm.coll`),
  컬렉션 위 [친구 통계] 시트, 내 정보 '내 컬렉션 친구에게 공개'. 같은 닉네임이 열쇠 둘(여러 PC에서 쓰기 안 한 PC + 휴대폰)로 올라오면 `at`이 나중 것만.
  예전 버전은 이 표를 모름 (안 올라올 뿐). 가짜 서버로 PC·휴대폰 같은 숫자 확인(681·638·481/783).
- 2.26.1 (v20) 친구 통계 모두 보이기: 사용자가 공개 체크를 없애고 다 보여 달라고 함 → `wf_set_collection_public`은 아무것도 안 하고 늘 true,
  `wf_put_collection`은 hidden 무시, `wf_list_collections`가 `user_data.snapshot`(PC·휴대폰이 동기화로 올린 게임 결과)도 읽어서 예전 버전 사람도 보임
  (열쇠마다 게임 동기화가 나중 것). 2.26.0 은 서버만 바뀌어도 모두 보임. '파운더리 제외' 체크(PC 컬렉션 도구 줄, 휴대폰 컬렉션 위, 기기마다 따로).
  댓글 버튼 '달기' → '작성'. SQL 은 pgserver 로 확인(이상한 snapshot 이 목록을 안 깨뜨림, user_data 직접 읽기 막힘).
- 2.26.2 (설정 변경 없음): 친구 통계에도 '파운더리 제외' 체크 (PC 통계 탭 `#fsFounder`, 휴대폰 시트 `data-stfounder`) —
  컬렉션 체크(`#founderChk`)에 change 를 보내서 같은 설정 하나만 씀.
- 2.26.3 (설정 변경 없음): 워프레임 헬민스 필터(PC `#helSel`·`ui.hel`, 분류 대신 워프레임 칸에서만 / 휴대폰 `#helSel`, 전체·미완료·완료 수에도 적용).
  워프레임 체크 '보유' = 기본, '프라임' = 프라임 보유. PC `library.summary` 보유 수는 둘을 따로 셈(프라임이 있는 것만),
  PC '보유한 것·없는 것'은 워프레임이면 둘 중 하나라도. 휴대폰은 보유 수·보유 필터가 원래 없음.
- 2.26.4 (설정 변경 없음, PC만) 리벤 판정 창(tkinter `overlay.py`):
  - [신고] 버튼: 한 번 누르면 '한 번 더 누르면 신고'(4초), 두 번째에 `RivenSession.report` → `reporter` = 서버 `overlay_report`
    → `diag_report`(메뉴·리벤 탭 신고와 같은 함수, 커뮤니티 '버그 신고'에 바로, 안 되면 zip). 글 = `report_note()`(무기 + 마지막으로 읽은 옵션 줄).
    결과는 판정 창 아래 한 줄(`notice`, 다음 읽기에서 지움).
  - 줄마다 '현재 값 · 범위'(`riven.show_text`, PC 리벤 탭 `valText`·`rangeText` 와 같은 모양, 마이너스는 범위에도 -).
  - `riven.grade`: 좋은 옵션 1개 + 마이너스(한 줄 못 읽음)일 때 KeyError 로 판정 창이 멈추던 것 고침.
- 2.26.5 (설정 변경 없음) 리벤 시세 줄마다 [메세지 복사](사용자가 이름을 '메세지'로 정함): 마켓 [구매]와 같은 모양
  `/w <판매자> Hi! I want to buy: "<무기> <리벤 이름>" riven for <값> platinum. (warframe.market)` (경매 시작가뿐이면 값 없이).
  무기 이름은 시세 결과의 `slug`에서(리벤은 기본 무기 이름 — gotva_prime 아니라 Gotva). PC `extra.js` `rvMsg` ↔ 휴대폰 `docs/app.js` `rvMsg`.
  복사만 함 (보내기·거래는 사용자가 게임에서).
- 2.27.0 (설정 변경 없음, Edge Function `profile` 다시 배포) 아너리아(칭호) 체크리스트 — 사용자가 '체크리스트'로 정함:
  - 자료 `data/honoria.json`(`tools/build_honoria.py`, 202개: export-plus ExportFlavour `titleTag` 한국어 이름, 도전 과제 ↔ 아너리아 = ExportChallenges
    `countedRewards`, 가격 = ExportVendors, 신디케이트 = ExportSyndicates). 목표 숫자(`NEED`)·얻는 법(`HOW`)은 게임 자료에 없어서 위키 Honoria(2026-12-07)로.
    개발자·[PH] 2개 뺌, 파운더 4개는 `founder`('파운더리 제외'면 숨김).
  - 공식 프로필에는 도전 과제 진행도(`ChallengeProgress`)만 있고 상점에서 산 아너리아(로스 60·헌하우 8 등)는 안 나옴 → 자동은 확실한 것만
    (`mr`: MR ≥ mr / `need`: 진행도 ≥ need, 목표를 모르는 7개는 진행도만 보여 줌), 나머지는 직접 체크 = 컬렉션 체크 `honoria:<id>`.`owned`
    (store·user_data.collection 그대로 → 여러 PC·휴대폰과 맞춰지고 예전 버전도 지우지 않음). 쿠바·코다·테넷 무기 5개처럼 진행도가 1로만 찍히는 것도 있어서 직접 체크로.
  - 휴대폰: snapshot `hon`(아너리아에 쓰는 진행도만, PC `mastery_snapshot`·휴대폰 `snapFromProfile`). Edge Function `profile`이 `ch`(모든 도전 과제)를 돌려줌
    — 다시 배포 전이면 휴대폰 혼자 불러온 기록엔 자동 체크가 MR 것만.
  - PC: 서버 `hon_rows()` → `/api/items`의 `honoria`, `state.summary.honoria`. 화면은 `app.js`가 `slot: "honoria"` 행으로 합쳐 같은 목록·검색·필터
    (분류 = group), 카드를 누르면 '얻음' 체크(상세 없음). 휴대폰은 `HON` 따로(`ITEMS`에 안 넣음 — 빌드 고르기 등에 안 섞이게).
  - 친구 통계: 같은 완료 목록에 `honoria:<id>`(SQL 은 그대로, 3000개 안), 칸 '아너리아', 전체 %·all·total 은 마스터 완료만, 비교 '전체'도 아너리아 뺌.
    예전 버전은 모르는 열쇠라 안 셈, user_data 로만 보이는 사람은 아너리아 0.
- 2.27.1 (설정 변경 없음) 아너리아 설명을 게임 공식 한국어로 (사용자가 '로스가 로테로 뜨고 헌하우 표기도 이상하다'고 함):
  고유명사는 export-plus `dict.en.json` ↔ `dict.ko.json`에서 찾아 씀(로스·헌하우·폰티스 탑·옛 평화·옥빛의 그림자: 성좌들·디센디아·타이포리스트·
  헌훌루스·반란군·파보스의 자매·야누스 캡틴 보어·어콜레이드 글리프·컨서베이션 엠블럼·심층 아르키메디아·강철의 길·밀실·지망생 조르바 등,
  La Cathédrale 은 게임도 영어 그대로). 분류 '로스 상점'·'헌하우 상점'(PC `HON_GROUPS`). 상점 가격: 크레딧(`credits`)도 넣고,
  게임 자료로 이름을 못 찾는 것은 `PRICE_KO`(위키 표 기준). 오브 스코리아·블러드레터·전우는 게임·위키 모두 얻는 법이 없음.
- 2.27.2 (설정 변경 없음) 컬렉션 slot `archmelee`(아크윙 근접 8개) — 예전엔 `archweapon`(이름 '아크윙 무기')에 같이 있었음. 이름은 게임 표기
  '아크윙 총기'·'아크윙 근접'(빌드 칸 이름 '아크건'·'아크 근접'은 그대로). `items_extra.json`·`library.SLOTS`·`stats.SLOTS`(9칸)·PC `app.js` SLOTS·
  휴대폰 `SLOT_KO`·`ST_SLOTS`. 빌드 글 slot 은 원래 `archmelee`라 그대로. 친구 통계 완료 목록은 열쇠만이라 서버·예전 버전 영향 없음
  (예전 버전은 둘을 합쳐서 보여 줌).

- 2.28.0 (설정 변경 없음, Edge Function `profile`·`world` 다시 배포):
  - 다음 MR까지 (`mxp.py`, 자료 `data/mxp.json` = `tools/build_mxp.py`): 장비 = 프로필 XPInfo 전부(무기 목록에 없는 앰프·킷건·K-드라이브·
    플렉서스(`/crewship/railjack/defaultharness`)도 경로 규칙으로, 베나리·다른 crewship 은 0), 랭크당 200(단위 1000)/100, 랭크 40 장비는 30까지
    (+ '40 찍음' 체크는 `adjust40`). 스타 차트 = 프로필 `Missions`(처음 완료, Tier 1 = 강철의 길 같은 양 한 번 더), 노드 마스터리는 export
    ExportRegions `masteryExp`, 교차점은 자료에 0이지만 1,000 (위키: 노드 14,569 + 교차점 13,000 = 27,569, 강철의 길도 같음).
    인트린직 = `PlayerSkills` LPS_… 랭크당 1,500. MR 기준 2,500n² (전설은 2,250,000 + 147,500×(n−30)). 내 계정 MR 36 → 3,142,138 (범위 안).
    snapshot `mxp` = {eq, sc, sp, ir, il, nl, sl} (PC `mastery_snapshot`, 휴대폰 `snapFromProfile` — 예전 Edge Function 이면 `ms`가 없어서 안 넣음).
    추천: '레벨만 올리면 되는 것'(경험치가 있거나 보유 체크) · '새로 얻을 것 (쉬운 순)'(`mxp.ease`, 내 MR로 못 쓰는 것은 뺌 — 아래 2.30.1 에서 부품까지 보게 바꿈).
    PC 컬렉션 위 막대 + 창(`/api/mxp`),
    휴대폰 컬렉션 위 막대 + 시트. 확인: 무작위 400경우 PC·휴대폰 계산 같음, 같은 snapshot 으로 추천 목록 같음.
  - 바로 키티어: 월드 물건에 `u`(StoreItems 뺀 게임 내부 이름) → 컬렉션과 맞춰 '마스터 안 함'·'랭크 n'·'✔', 이름도 컬렉션 한국어로.
    모드·장식은 알 수 없어서 그대로. 알림(바로 도착) 문구는 안 바꿈.
  - 아너리아: 신디케이트 6개(랭크 5)·나이트웨이브 쇼크웨이브(`RadioLegionIntermission16Syndicate` 랭크 29, `NW_RANK`) 자동 체크 —
    프로필 `Affiliations`의 Title 을 진행도 `sy:<태그>`로 ch 에 넣음(음수는 0), honoria.json 은 ch=['sy:…'], need=랭크 (규칙은 그대로).
    지금 랭크만 보이므로 예전에 5였다가 떨어진 것은 직접 체크.

- 2.28.1 (설정 변경 없음):
  - 노드 진행도: '다음 MR까지' [자세히]에 행성마다 '노드 n/m · 강철의 길 n/m'(`mxp.node_view`, 펼치면 노드마다 초록 = 깸, '강' 초록 = 강철의 길도).
    행성 순서 = `mxp.json` `p`(build_mxp `PLANET_ORDER`, 스타 차트 진행 순, 맨 뒤 교차점). 노드 이름은 게임 한국어도 대부분 영어 그대로.
    친구 통계 칸 '노드 해금'·'강철의 길' = 완료 목록에 `node:<태그>`·`steel:<태그>`(snapshot.mxp 의 nl·sl 로, SQL 그대로 — 3000개 안,
    지금 약 1,330개). 전체 %·비교 '전체'는 마스터 완료만(`stats.EXTRA`). 예전 버전·user_data 로만 보이는 사람은 노드 0.
    확인: 무작위 400경우 진행도·노드 열쇠 같음, 같은 기록으로 PC·휴대폰이 올리는 완료 목록 1,079개 같음.
  - 다음 MR까지 추천에 '얻기 쉽지만 랭크 올리기 어려운 것'(`rec.hard`): 칸이 `mxp.HARD`(아크윙·아크윙 총기·아크윙 근접·K-드라이브)인 것은
    lv·get 에서 빼서 따로 (가진 것 tier 0 먼저, 그다음 쉬움 단계), 줄마다 `why`. K-드라이브 덱 5개는 컬렉션에 없어서 `mxp.json` `k`
    ({덱 내부 이름: [이름, 단계, 얻는 법]}, 벤트키드 상점 = ExportSyndicates, 피버스파인은 위키: 캠비온 퇴적지 K-드라이브 레이스) +
    snapshot `mxp.kd`({덱: 랭크}, 경험치 있는 것만) → `kdrive_cands`. `kd`가 없는 예전 기록이면 K-드라이브 추천 안 함. 키는 `kdrive:<덱>`(상세 없음).
    확인: 무작위 400경우 계산 같음(K-드라이브 340경우), 같은 snapshot 으로 PC·휴대폰 목록 같음.
  - 게임 표기: 'Relic' = **성유물** (렐릭 아님) — `acquisition.py`·내장 `weapons_catalog.json`·화면. 예전에 업데이트해 둔 목록은
    `Catalog.load`가 읽을 때 바꿈, `mxp.ease`는 두 말 다 알아봄. 마스터리의 스타 차트 → '노드 해금'.

- 2.28.2 (설정 변경 없음, 휴대폰만): 2.28 전 PC 프로그램이 올린 게임 기록엔 `mxp`가 없어서 휴대폰 '다음 MR까지' 막대·[자세히]가
  안 보였음(친구 Jrabbit04 — 친구 통계 완료 목록에 `node:`가 없으면 예전 PC). 이제 `mxpOf(snap)` = snapshot.mxp 또는 `MXP_FILL`
  (Edge Function `profile`을 한 번 불러 `mxpCalc`, 함수가 계정마다 30분 기억이라 공식 서버를 더 안 부름) — 화면에만 쓰고 올리지 않음
  (친구 통계 노드도 안 셈). 못 받으면 막대 자리에 'PC 업데이트하거나 [게임 기록 불러오기]' 안내.
- 2.28.3 (설정 변경 없음): 다음 MR까지 [자세히] 순서 — 추천 세 분류(레벨만·쉽게 얻는 것·랭크 올리기 어려운 것)가 위,
  '노드 해금·인트린직'(행성별 노드 목록 포함)은 맨 아래 (사용자가 정함, PC `openMxp` ↔ 휴대폰 `renderMxp`).
- 2.29.0 (설정 변경 없음, Edge Function `push` 다시 배포, 안드로이드 1.5.0) 바로 키티어 도착 알림에 마스터 안 한 것:
  바로 물건 `u` → `mastery.json` 표(u → [열쇠, b|p|''], `baro_index`) → 내 게임 기록 snapshot.items 코드가 'n'·'p'인 것(`baro_todo`).
  제목 '바로 키티어 도착 · 마스터 안 한 것 n개', 내용 끝에 이름 3개 + '외 n개'. 바로 알림은 예전처럼 늘 띄우고(모드·장식), 게임 기록이 없으면 예전 문구.
  PC = `alerts.baro_source`(서버 `baro_alert_source`, `serve()`에서만 켬 — 테스트는 안 켬), 웹 푸시 = user_data.snapshot + Pages `data/mastery.json`(하루 기억),
  안드로이드 = `wf_load_data`의 snapshot + 사이트 `data/mastery.json`(파일로 하루 기억). `mastery_index`는 `tools/build_mobile.py` → `library.py`로 옮김(파일 내용 같음).
  화면의 바로 표시(`baro_marks`·`baroMark`)는 컬렉션 체크까지 보지만 알림은 게임 기록 코드만 봄. 확인: 무작위 400경우 PC·웹 푸시 같음, Kotlin 은 Actions 빌드로.

- 2.30.0 (설정 변경 없음, Edge Function `world`·`push` 다시 배포, 안드로이드 1.6.0):
  - 두비리 순환로 (월드 탭·휴대폰 월드): 월드 `EndlessXpSchedule`(예전 `EndlessXpChoices`는 없어짐) → `circuit` {activation, expiry, normal: 워프레임 3, hard: 인카논 5}
    (`{name, k: 컬렉션 열쇠, g: 2 강력 추천 · 1 추천}`, 좋은 인카논 = axeetech 2026 티어 SS 4·S 5개 `build_mobile.py` `INCARNON_GOOD`).
    알림(설정 `circuit`, 기본 켬): 그 주에 마스터 안 한 워프레임이나 좋은 인카논이 있으면 한 번 (`circuit:<activation>`).
    2.28 이하 PC가 올린 월드(`circuit` 없음)면 Edge Function `world`가 그 자리에서 만들어 돌려주고(저장 안 함, source `cache+`), 휴대폰·안드로이드는 함수를 부름.
  - 낮·밤·날씨: 시터스(현상금 `CetusSyndicate` Expiry = 150분 주기 끝, 마지막 50분 밤 → `cetus`) · 캠비온(시터스 낮 = 파스, 밤 = 봄) ·
    오브 협곡(기준 2018-11-10 08:13:48 UTC, 1600초 주기, 처음 400초 따뜻함). warframestat 과 1분 안으로 같음.
  - 성유물 보상 창 (PC만, `relic.py` + `overlay.RelicOverlay`, 월드 탭 균열 아래 [게임 위에 띄우기], F9 는 리벤 판정 창과 나눠 씀 — 나중에 연 창):
    화면 가운데 띠(`BAND`)를 읽어 낱말 자리로 카드 나누기 — 이름 낱말이 가장 많은 줄 ± 2줄만(`name_rows`), x 가 겹치는 낱말 = 한 기둥(두 줄 이름),
    이어진 기둥 묶음마다 이름 표와 맞춘 점수(자모로 풀어 Dice, `(점수-0.5)×글자 수`) 합이 가장 큰 나누기(`split_cards`) → 1~4장을 미리 몰라도 됨.
    OCR 이 한글을 '人'·'0H' 처럼 읽는 것은 `_LOOK`·`_MIX`로 되돌림. 덜 맞은 카드는 그 자리만 4배·2.5배로 다시 읽음(`_reread`). `ocr.recognize` 줄에 `words`(낱말 자리) 추가.
    시세 = 마켓 `/top` 판매 최저가(`market.prices_by_slug`, 10분 기억), 두캇·마스터(`server.relic_need`). 가장 비싼 카드에 테두리·★, 덜 맞은 카드는 '읽기 불확실'.
    [신고] = 찍은 화면·`last_ocr.json`(kind relic, 읽은 글자 전부)·카드마다 읽은 글자 → 버그 신고 (잘못 읽은 경우는 `_LOOK`·`BAND`를 고쳐 다음 버전에).
    확인: 가짜 화면 600개 다 맞음, 실제 윈도우 OCR 로 그린 화면 80개 중 78개(1600×900~3440×1440, 놓친 2개는 그림 글꼴의 '힐트'를 OCR 이 못 읽음).
    실제 게임 화면은 12-27 신고 2건으로 처음 확인(2.40.2) — 계속 신고로 고쳐 갈 것. EE.log 로 자동 읽기는 안 함(트리거 줄을 확인 못 함).

- 2.30.1 (설정 변경 없음) 다음 MR까지 '새로 얻을 것 (쉬운 순)' 단계를 부품까지 보고 다시 정함 (사용자: 설계도만 보고 워프레임이 다 쉬움으로 들어감):
  `mxp.ease(how_to_get 결과 dict, 열쇠)` — 설계도와 부품마다 가장 쉬운 곳(`src_level`), 그중 가장 어려운 것이 단계.
  1 크레딧 설계도(부품 없음) · 2 도장 · 3 보스 암살·한 판 20% 넘게(로테이션 A·B)·퀘스트·평판 상점 · 4 '오래 걸림' 현상금·로테이션 C·10~20%·지금 나오는 성유물 ·
  5 '어려움' 10% 아래·주마다 재화만 받는 상점(`_limited`, 예: 치퍼 상점)·구울 퍼지 기간만. 레일잭·보이드 폭풍·중재·강철의 길은 한 단계 더(`_TOUGH`),
  보스는 드롭표에 로테이션 C 로 적혀도 한 판. 이벤트·볼트된 성유물만 있는 부품이 하나라도 있으면 None.
  같은 부품은 설계도/완성품을 묶어(`_base`, 라보스: 이벤트 설계도 ↔ 아버지 상점 완성품) 쉬운 쪽, 워프레임은 섀시·뉴로옵틱스·시스템·형상만
  (드롭표 이름이 겹쳐 붙은 '턱' 같은 것 빼기). 드롭표 'Cephalon Simaris 처치' = 시마리스 상점. 부품 자료가 없는 것은 `PART_FIX`(그렌델 = 중재 상점 4).
  설명에 확률은 4·5 단계만(성유물은 확률 안 씀). 결과(기본 워프레임): 2 도장 7 · 3 보스·퀘스트 25 · 4 14 · 5 18. 예전처럼 문장 목록만 주면 1~4만.
  PC `server` cands ↔ `build_mobile.py` items.json `ez` 같은 함수·같은 인자 (휴대폰 `mxpRec` 은 그대로).

- 2.30.2 (설정 변경 없음, Edge Function `discord-build` 다시 배포): 월드 집정관 사냥 이름 옆 샤드 색(`ARCHON_SHARD`, 아마르 적색·나이라 황색·보리얼 청색,
  게임 공식 '적색 집정관 샤드' 등) · 두비리 순환로 강철의 길 인카논 5개를 1~5순위로(`INCARNON_RANK` 45개: axeetech 2026-09 + 빠진 18개는 shacknews 2025-01 등급으로).
  타우포지드 확률(기본 20%, 같은 색 보통이 나올 때마다 +20%)은 연속 횟수를 게임 자료로 알 수 없어서 안 넣음 — 사용자가 '자동 안 되면 색만'이라고 함.

- 2.31.0 (설정 변경 없음, Edge Function `world` 다시 배포 — names.json 도 바뀜) 월드에 침공·나이트웨이브·아르키메디아:
  - 번역표 `data/worldtext.json`(`tools/build_worldtext.py`): 나이트웨이브 = export-plus ExportNightwave + dict.ko (`|COUNT|` 채움, 경로 끝 이름이 열쇠),
    아르키메디아 = calamity-inc/wf.browse.oracle `dicts/ko.json` `/Lotus/Language/Conquest/…`(편차 lab·hex, 위험 risk, 개인 변수 pers, `<DT_…>` 지움, `|val|`은 browse.wf 값),
    월드 이름 ≠ 자료 이름은 `alias`(Undersupplied → MaxAmmo, DullBlades → ComboCountChance), 한국어가 아직 없는 개인 변수 6개(AnemicShields 등, 업데이트 44)는
    영어 설명을 옮긴 `EXTRA_PERS`, 세력 FC_MITW 속삭임·FC_TECHROT 테크병·FC_SCALDRA 스칼드라. `world.data()`·`build_mobile`(names.json)이 world.json 위에 합침
    — build_world_data 가 world.json 을 새로 만들어도 남음.
  - `parse()`: `invasions`[{node, att, def, inf, pct(공격 쪽 %, warframestat 식), attR·defR [{name, n, u}]}] (끝난 것 뺌),
    `nightwave`{season, expiry, items[{kind d·w·e, name, desc, standing, expiry}]} (진행도는 공식 자료에 없음),
    `archimedea`[{kind lab·hex, expiry, missions[{mission, faction, dev, risks, hard(엘리트에서 더해지는 위험)}], vars}] (심층 먼저, 모르는 이름은 영어 낱말로).
  - 예전 PC(2.30 이하)가 올린 월드엔 세 칸이 없음 → 휴대폰은 `archimedea`가 없으면 함수를 부르고, 함수는 빠진 칸만 만들어 붙임(`cache+`).
    **함수를 다시 배포하기 전에 docs 를 올리면 휴대폰은 세 칸이 '정보가 없습니다'** — 함수 먼저.
  - 화면: PC 왼쪽 균열 아래 아르키메디아(이름에 마우스 = 설명)·나이트웨이브, 오른쪽 얼럿 아래 침공 /
    휴대폰 집정관 사냥 아래 아르키메디아('설명 보기'), 얼럿 아래 침공, 순환로 아래 나이트웨이브.
  - 리벤 순환 계산 (PC 리벤 탭 '접합 목표' 아래 '순환 계산', 설계 `design/2026-12-08-riven-cycle-calculator.md`): `riven_plan.py` `plan()` ·
    `/api/riven/plan` · 세션 `grade`(40·70·90)·`cycles`(돌린 횟수, 무기 바꾸면 0). 목표 = 리벤 탭 목표 + 접합 목표(꼭 포함, 목표 하나로 셈),
    '전부'는 화면처럼 3개까지. 자연히 뜨는 옵션 = `stats_for` − 접합 결과 옵션(`splice_only`) − 25% 미만 물리 피해. 가정(배치 4가지 각 25%,
    옵션 같은 확률, 마이너스 안 잠금, 접합 0쿠바, 접합은 카운터 안 움직임)은 파일 위 상수. 경우를 직접 셈(무작위 없음) → 상태(처음·접합·잠금·
    접합+잠금 × 배치) 사슬, 10번째 순환부터 3,500 고정이라 그 뒤는 연립방정식. 후보(잠금 유무 × 받아들일 배치 4가지) 중 평균 쿠바가 가장 적은 것.
    10명 중 9명은 분포를 따라가다 6,000걸음 뒤는 줄어드는 비율로 이어 셈. 확인: 무작위 60경우를 실제 옵션 이름으로 모든 경우를 센 다른
    계산과 평균 같음, 90% 지점은 정확한 분포와 1% 안. 판정 창의 '목표 달성'은 등급을 안 봄(접합은 재료만 같이 떠도 알림).
  - 원하는 마이너스: 리벤 탭 '괜찮은 마이너스' 칩을 여러 개 고름 → 세션 `want`(무기 바꾸면 지움, 고르면 `avoid`에서 빠짐).
    판정 창 '목표 달성'(`evaluate(…, want)`)과 계산기 모두 마이너스가 그중 하나여야 끝(마이너스 없는 리벤은 안 됨, 줄 표시 `wanted` ✓).
    계산기는 마이너스 종류 bad·want·n 묶음으로 셈 (다른 계산과 80경우 같음).

- 2.32.0 (설정 변경 없음, Edge Function `push` 다시 배포, 안드로이드 1.7.0) 모드·아케인 도감 (설계 `design/2026-12-10-mod-arcane-codex.md`):
  - 자료 `tools/build_codex.py` → `data/codex.json`(목록 + 얻는 곳 상위 5곳, 약 665KB·압축 113KB) · `codex_src.json`(5곳 넘는 것의 전체, 영문 소문자 이름 → 줄).
    목록 = WFCD @wfcd/items Mods·Arcanes(+ i18n ko), 얻는 곳 = 공식 드롭표 all.slim.json + export-plus 상점(ExportVendors·ExportSyndicates `favours`).
    규칙은 `codex.py`: 포커스·세트 보너스·리벤·Flawed·초보자용 뺌, 같은 이름은 최대 랭크 큰 것. 줄 = {w, k, c, x?, e?(이벤트), u?(묶은 적 이름)} —
    같은 장소는 높은 확률 하나, 같은 확률·같은 세력의 적 3종 이상은 '그리니어 적 4종' 한 줄, 순서 = 확률 높은 순 → 상점 → 이벤트(`EVENT_RE`, 이벤트 상점은 한 줄).
    `h` = baro(Primed·Amalgam 얻는 곳 없음) · pet(동반자 기본 모드) · none · event. 상점 이름은 `VENDORS`(공식 이름 못 찾은 것은 뜻으로),
    나이트웨이브는 가장 최근 시즌 상점만. 드롭표 확률이 NaN 인 줄은 c=None(브라우저 JSON 이 못 읽음), 적 세력 영어는 `fix_faction`,
    '처치'로 잘못 보이는 장소(시마리스 = 상점, 언더크로프트 포털·디센디아 보상·중재·악몽 = 미션 등)는 `PLACE_FIX`, 상점 줄은 확률 없음.
    찾기는 이름(한·영, 띄어쓰기 무시)이 정확히 맞는 것이 없으면 한글 자음 뼈대(`cxSkel`, 소리 없는 ㅇ 빼고)로 '비슷한 이름'(세레이션 → 서레이션, 스플릿챔버 → 스플릿 체임버).
    보유 여부는 안 셈(사용자가 정함). 시세는 판매 최저가(≈ 랭크 0) — PC `/api/market/prices`(영문 이름), 휴대폰 `market-price?s=<t>`.
  - PC 맨 위 탭 '도감'(`codex.js`, `/api/codex`·`/api/codex/src?n=`), 휴대폰 아래 탭 숙제 자리에 '도감'(상세는 아래 시트).
    휴대폰 숙제 화면·알림 설정 줄은 숨김(설정값 `alerts.chores`·저장 공간 `chores`는 그대로 → PC·예전 버전 영향 없음), `#open=chores` → 컬렉션.

- 2.33.0 (설정 변경 없음) 도감에 자원 — 사용자가 '기본+희귀+오픈월드'(물고기·음악·묶음 상자 빼고)와 '행성별 보기'를 고름:
  - 후보 = WFCD Resources.json 전부 + Misc.json 의 Resource·Misc (Misc 는 공식 '획득 가능 장소'가 있거나 집정관 샤드만, 한 낱말로 붙은 내부 이름 빼기),
    같은 이름(튜토리얼용 샐비지 등)은 한국어 이름·장소가 있는 것 하나 + 상점은 모두 모음. 244개 (`codex.res_include`·`res_group`: 일반·레일잭·광석·보석·식물·버섯·지역·집정관 샤드).
  - 장소 = 게임 공식 한국어 설명의 '획득 가능 장소:' 글(`res_loc`) → `res_places`(`PLACES` 27곳: 행성 17 → 쿠바 요새·자리만·두비리 → 오픈월드 → 레일잭).
    오픈월드 이름 앞뒤의 행성('지구 내 …', '… (지구)')은 같이 지움(행성 칸에 안 섞이게), 프록시마·레일잭 글은 레일잭만, '보이드 균열'·'그라넘 보이드'는 보이드 아님.
    장소 글이 없는 52개(집정관 샤드·차용증서 등)는 '전체'에만. 행 `pl`·`s`(장소 글), 화면은 `cxMatch` 의 g 가 장소면 `pl`로 거름, 칩은 `cxChipList`(자원 = `places`).
  - 드롭표 '3X 이름'은 개수(`drop_name`, 줄 x 에 'n개' — 아케인도 디센디아 '3배 보상'이 새로 잡혀 36개 줄이 늘어남), 콘클레이브 보상은 자원에서 뺌(`res_drop_ok`),
    심층·템포럴 아르키메디아 보상·네트라셀 상자 장소 이름 고침. 상점 이름 11개 더(채광 상인 등 — 게임 자료에 이름이 없는 것은 하는 일로).
  - codex.json 760KB(gzip 126KB) — 테스트 한도 800KB 로 올림. 자원은 시세 없음(거래 안 되는 것이 대부분, slug 있으면 보임).

- 2.33.1 (설정 변경 없음) 업데이트 45 '타우' 1차 — WFCD @wfcd/items 1.1276.58 만 들어옴(2026-12-12), export-plus 는 아직 44.1.4.1:
  - 컬렉션: `items.json`에 브리스코·본다르·라우타 프라임·다보르무·레인 & 샤인·비트리카 프라임 직접 넣음(한국어 = WFCD i18n, 등급 '미평가'),
    쿨레르보 프라임은 기본 행에 붙음. `weapons_catalog.json`(build_catalog, 844개, 세던·듀얼 조렌·라보스 프라임 볼트 풀림), 라이카는 숙련도 없음.
  - 다시 만든 것: `mods.json`(build_mod_data — 물리 모드 수치 바뀜), `codex.json`(새 모드 33·아케인 13·자원 2, export-plus 는 예전 것 dl3),
    `market.json`(쿨레르보·라우타·비트리카 프라임 부품). WFCD 가 뺀 나이트웨이브 무기 증강 4개(Combat Reload·Metamorphic Magazine·Range/Eximus Advantage)는
    빌드 글이 깨지지 않게 예전 줄을 mods.json·codex.json 에 그대로 남김.
  - **안 바꾼 것**: `world.json`(build_world_data 가 이름 683개를 영어로 되돌림 — worldstate-data 한국어가 빠짐), `riven.json`(WFCD 가 다보르무·레인 & 샤인을
    Rifle 로 적고, 탄약 효율 `reverse`가 새로 True 라 `SHOW_REVERSED`와 겹침 + 물리 리벤 값 0.0133→0.02 확인 전). 새 적(섬프·클로톨리스트 등) 이름은 영어.
  - export-plus 가 45 로 나오면: build_exalted(코어크래커)·build_relics(쿨레르보 프라임 부품)·build_mxp(새 노드)·build_honoria·build_items_extra·build_worldtext·
    build_acq_data·build_codex(새 상점·적 한국어) 다시.

- 2.34.0 (설정 변경 없음) 컬렉션 조립 장비 칸 + 도감 분류 이름 — 사용자가 '앰프가 없다'고 함, 빠진 것 전부 넣기로 정함:
  - 칸 `amp` 앰프 9(프리즘 8 + 드리프터 시로코) · `kitgun` 키트건 6(약실, 감염체 2 포함) · `zaw` 조우 11(타격부) · `kdrive` K-드라이브 5(덱) ·
    `necramech` 네크라메크 2 + 워프레임 엑스칼리버 움브라. 마스터리는 부품 하나로 셈 — 어느 것이 그 부품인지 `catalog_update.gear_kind`
    (카탈로그 slot `Amps`·`Kitguns`·`Zaws`·`K-Drives`·`Necramechs` → `library.WFCD_SLOT`). 프리즘·감염체 약실은 WFCD 가 마스터리 없음으로 적어서 켬,
    프로필에 `<경로>_Primary` 경험치(주무기로 만든 키트건 등)가 따로 있어 같은 이름 줄로 하나 더(`PRIMARY_TWIN`, 큰 쪽).
    네크라메크 = 랭크 40·단위 1000(31~40 포르마, '40 찍음'), `mxp.FRAME_SLOTS`·휴대폰 `MXP_FRAME_SLOTS`에 necramech, `adjust40(…, frame_keys)` ×200.
    '다음 MR까지' 추천에서 컬렉션 K-드라이브 줄은 빼고 예전처럼 `kdrive_cands`(mxp.json k)만.
  - 카탈로그 `schema: 2` — 예전 버전이 [목록 업데이트]로 만든 목록(schema 없음)은 더 새것이어도 `Catalog.load`가 안 씀.
    예전 버전이 새 목록을 읽어도 모르는 slot 이라 무시. 줄은 `tools/build_items_gear.py`(WFCD i18n 한국어) → items_extra.json.
  - 얻는 법: 설계도만 상점에서 파는 것은 'OO 상점: 설계도'(`(Neutral 등급)` 지움), 조우 부품 파밍의 콘클레이브 줄 뺌, 모트 프리즘·피버스파인은 OVERRIDES.
  - 친구 통계 칸도 5개 더(`stats.SLOTS`·`ST_SLOTS`) — 예전 버전·예전 게임 기록은 이 열쇠가 없어서 0 (휴대폰 '동기화 전').
    빌드 글은 안 됨(`buildable`이 칸 이름표에 없는 slot 은 뺌).
  - 도감 분류 = 게임 표기: Shotgun 산탄총 · Posture(동반자 발톱 스탠스) 클로 스탠스 · Peculiar 페큘리어 · Tektolyst Artifact 텍톨리스트 유물 ·
    아케인 Zaw 조우 · Kitgun 키트건. 자리 채우기 `Sampleantiqueupgrade` 뺌. '퍼시스턴트 퍼스처'는 게임 공식 표기 그대로.

- 2.35.0 (설정 변경 없음, PC·휴대폰 월드 탭) 성유물 추천 + 강철의 길 상점(테신) 주간 품목 (설계 `design/2026-12-14-relic-picks-teshin.md`):
  - 성유물 추천: WFInfo(warframestat) `wfinfo/filtered_items`(성유물마다 부품 6개·볼트 여부) + `wfinfo/prices`(부품 하루 거래 평균 `custom_avg`) —
    마켓 `/top`은 부품마다 불러야 해서 안 씀. PC 는 서버 `relicpicks.py`(`/api/relicpicks`, 1시간 기억, 못 받으면 예전 것 stale), 휴대폰은 직접(CORS *).
    정렬 = 가장 비싼 부품 값, 기대값 = 정제 안 함(일반 25.33%×3·고급 11%×2·희귀 2%), '지금 균열 n곳' = 같은 등급 + 옴니아(일반·강철의 길·폭풍 모두).
    기본은 볼트 안 된 것만(지금 35개), '볼트된 것도' 체크. 워프레임 부품은 성유물 목록이 'X Prime Systems', 시세·한국어 표는 '… Blueprint'라 둘 다 찾음.
    가진 성유물은 공식 자료가 없어서 모름. 쿨레르보 프라임처럼 WFInfo 에 아직 없는 새 성유물은 안 보임.
  - 테신: WFCD worldstate-parser 와 같은 계산(2020-11-16 00:00 UTC 부터 7일마다, 8개 순환), 이름은 export-plus dict.ko ('소총 리벤 모드' 등). 서버·함수 변경 없음.
  - 디스코드 `/월드`·알림에는 안 넣음.
- 2.35.1 (설정 변경 없음) 도감 효과로 찾기: 모드·아케인은 이름으로 맞은 것 뒤에 효과 글(`s`)로 찾은 것(`cxEff`: 띄어 쓴 낱말이 모두 들어 있으면,
  '근접 치명타'), 개수 옆 '(효과로 찾은 것 n개)'. 자원은 `s`가 장소 글이라 이름만. 둘 다 없을 때만 '비슷한 이름'. 효과 글은 게임 공식 한국어 그대로
  (물리 피해는 게임 표기 '베기'·'관통'·'충격' — '슬래시'로는 안 나옴).

- 2.36.0 (설정 변경 없음, Edge Function `world` 다시 배포 — names.json 도 바뀜) 월드에 1999 달력·코다/테넷 무기 상인:
  - 1999 달력: 월드 `KnownCalendarSeasons`(매주 월요일 바뀜) → `calendar` {season(겨울·봄·여름·가을), activation, expiry, days[{day, date('1월 3일', 1999년 = 윤년 아님), ev[{t c·r·u·p, name, desc}]}]}.
    번역 `tools/build_calendar.py` → worldtext.json `calendar`(c 과제 = ExportChallenges + dict.ko, r 보상 = Recipes·Resources·BoosterPacks·FusionBundles + dict.ko(1999/Calendar*Name),
    u 강화 = 게임 자료에 한국어가 없어서 위키 'Hex Overrides' 효과를 옮긴 `UPGRADES` 38개, p 생일 10명). 나올 수 있는 것 목록 = packages-bin-data `CalendarManifest.json`.
    build_worldtext 가 worldtext.json 을 새로 써도 calendar 는 남김 (oracle 주소도 `oracle.browse.wf/dicts/ko.json` 으로 — 예전 GitHub raw 는 없어짐).
    내 진행도·고른 것은 공식 자료에 없음. 2.35 이하 PC가 올린 월드면 함수가 `calendar`를 붙여 줌(`NEW_KEYS`), 휴대폰은 `calendar`가 없으면 함수를 부름.
  - 코다·테넷 무기 상인: 월드 자료에 없어서 계산 (묶음 = 게임 자료 ExportVendors, 바뀌는 때 = 위키 타이머):
    코다(InfestedLichWeaponVendorManifest, 라이브 심장 세포 10개) = 7개 묶음 둘(위키 Batch A 헤마… · B 바소시스트…)이 2025-03-18 00:00 UTC 부터 4일마다 번갈아,
    테넷 근접(PerrinSequenceWeaponVendorManifest, 에르고 글래스트·커럽티드 홀로키 40개) = 5개 늘 전부, 2025-04-18 부터 4일마다 보너스만 바뀜.
    2.36.0 은 SpaceNinjaServer 의 코다 시작일(2025-03-03)을 써서 하루 어긋나고 묶음이 반대였음 → 위키 Coda Weapons 고친 기록(4일마다 00시 UTC, 2026-12-14 = B)으로 고침.
    보너스 원소·%는 서버 무작위(SpaceNinjaServer 의 mixSeeds 는 자기들이 지어낸 것)라 계산 못 함 — 공식은 로그인해야 하는 getVendorInfo 뿐(안 씀),
    공개된 것은 위키 Coda_Weapons·Tenet_Weapons 의 '사용자 제보' 표(api.php 로 읽힘, 바뀐 뒤 몇 시간 안에 고쳐짐). 마스터리 표시는 PC 게임 동기화 뒤에만(`WF.state().synced`), 아이템 목록이 늦게 오면 `wf-items` 이벤트로 다시 그림.
  - 테스트가 `diag.make` 로 진짜 바탕화면에 '워프레임도우미-신고-<시각>.zip'을 만들던 것 고침 (`test_overlay_report_without_community` 가 `diag.out_dir`을 임시 폴더로).

- 2.37.0 (설정 변경 없음, Edge Function `world`·`push` 다시 배포, 안드로이드 1.8.0) 코다·테넷 상인 보너스 원소·% + 50% 알림 (사용자: '그게 제일 중요'):
  - 위키 api.php `action=query&prop=revisions&rvprop=content|timestamp&titles=Coda_Weapons|Tenet_Weapons` (공개, CORS *) → `vendors.parse`:
    표 줄 `<tr><td>이름 또는 {{Weapon|이름}}</td><td>{{D|원소}}</td><td>{{ValenceBonusPercentageColor|%}}</td></tr>` 중 이번 순환 묶음 무기만,
    **글을 고친 시각(rev)이 이번 순환 시작 뒤일 때만** (아니면 items 빔 = '아직 위키에 없음'). 원소는 게임 표기(충격·냉기…), % 는 0 초과 100 이하.
  - 월드 정보 `vendors` = {coda·tenet: {start, expiry, rev, items[{k, name, el, pct}]}} — PC 는 `world.vendor_source`(= `vendors.current`, `serve()`에서만 켬,
    30분 · 제보 전이면 10분에 한 번 위키) → `world.get`에 붙여 world_cache 로도 올림. Edge Function `world` 도 `build()`에서 같게 (NEW_KEYS 에 vendors —
    2.36 이하 PC가 올린 월드면 함수가 붙여 줌). 휴대폰은 `vendors`가 없으면 함수를 부름, 안드로이드도 `vendors`가 없으면 함수(1.8.0).
    **함수를 다시 배포하기 전에 docs 를 올리면 휴대폰 상인 칸은 '보너스 정보를 받지 못했습니다'** — 함수 먼저.
  - 화면: 무기 옆 '원소 %' 칩, 50% 이상은 금색 테두리 + '★' 칩, 칸 제목 옆 '★ 보너스 50% 넘음 n개', 아래 '위키 사용자 제보 (○월 ○일 고침)'.
  - 알림 설정 `vendor`(기본 켬, PC 커뮤니티 알림 칸 `#alVendor`, 휴대폰 내 정보) — 상인마다 순환에 한 번 `vendor:<coda|tenet>:<start>`,
    제목 '코다 무기 보너스 50% 넘음', 내용 '코다 히루도 냉기 57%'. 예전 버전이 알림 설정을 저장하면 `vendor`가 빠짐 → 기본(켬)으로 보임.
  - 안드로이드는 2.36 이하에서 `p.circuit`만 켜 둔 사람은 월드 알림을 안 받던 것도 같이 고침(조건에 circuit·vendor).
  - 위키 표 모양이 바뀌면 값이 비어 '아직 위키에 없음'으로만 보임 → `_ROW`·`vdParse` 둘 다 고치기.

- 2.38.0 (설정 변경 없음, Edge Function `world` 다시 배포) 아크리티스 주간 상품 + 새 3호 주간 샤드:
  - 아크리티스(두비리, 게임 공식 이름 — 위키 영어 Acrithis): 위키 `Acrithis/Current Offerings`(사람들이 매주 `AcrithisObserved` 날짜 + `AcrithisItem1~5`로 고침)를
    코다·테넷과 **같은 요청**으로 받음(`WIKI_URL` titles 에 추가). 주 = 2015-12-21(월) 00:00 UTC 부터 7일, **관찰 날짜가 이번 주일 때만** items.
    15가지 이름 → 게임 한국어·파토스 고정쇠 값(위키 AcrithisOffering 표)·good(카탈리스트·리액터). 월드 `acrithis` {start, expiry, obs, items[{k, name, cost, good}]}
    (PC `world.acrithis_source` = `vendors.acrithis_now`, 함수 NEW_KEYS 에 acrithis, 휴대폰은 `acrithis`가 없으면 함수를 부름).
    화면 '아크리티스 이번 주 상품 (두비리)' — good 은 금색·★. **알림은 안 함** (사용자가 뺌).
  - 새 3호(해부의 성역, 카비아 랭크 5·평판 30,000) 주간 집정관 샤드: 위키 Bird 3 공식 그대로 2022-09-12 부터 7일마다 청색 → 황색 → 적색 (`b3Week`, 서버 없음).
    집정관 사냥 칸 아래 한 줄. 게임 화면과 맞는지는 아직 확인 안 함 — 다르면 `B3_START`·순서를.

- 2.39.0 (설정 변경 없음, Edge Function `world` 다시 배포) 디센디아 이번 주 층별 보상 — 사용자: 층 조건(페넌스)은 안 보여 줘도 됨, 보상 칸만:
  - 위키 `The Descendia`의 `===This Week's Missions (M/D/YYYY)===` 표(사람들이 매주 월요일 채움, 2026-12-14 은 리셋 4시간 뒤 다 채워짐)를
    코다·테넷·아크리티스와 **같은 요청**으로(`WIKI_URL` titles 에 `The_Descendia`, 약 43KB). 표 날짜가 이번 주(월요일 00:00 UTC)일 때만 floors.
    줄은 `|-`로 나누고 칸은 `|`로 시작하는 줄 하나씩 — [층, 미션, 페넌스, 메모, 일반 보상, 강철의 길 보상]. 보상이 있는 층만(`DESC_FLOORS` 2·4·6·9·11·13·16·18·20·21),
    같은 층은 처음 것. 보상 칸은 틀(`{{Resource|X}}` → X) 벗기고 `''` 지우고 → 이름이 `DESC_KO`에 있으면 그대로, 아니면 앞의 'n x '·'n '를 개수로
    (`3x 10,000 Credits Cache` → 10,000 크레딧 캐시 ×3, `2,500 Endo` → 엔도 ×2500), 모르는 이름은 영어 그대로. 한국어 = export-plus dict.ko·도감 codex.json.
    good = 카탈리스트·리액터·옴니 포르마 설계도·집정관 샤드(`DESC_GOOD`). 월드 `descendia` {start, expiry, obs, floors[{f, n, s}]} (n·s = {name, n, good} 또는 null)
    (PC `world.descendia_source` = `vendors.descendia_now`, 함수 NEW_KEYS 에 descendia, 휴대폰은 `descendia`가 없으면 함수를 부름).
    화면 '디센디아 이번 주 보상' 층·일반·강철의 길 표, good 은 금색 줄·★. 알림 없음. 미션 이름·층 조건은 안 보여 줌(게임 한국어를 못 찾음).
    공식 월드 `Descents`(21층 미션 종류·조건, 6주치)는 안 씀. 보상이 RandSeed 로 계산되는지는 모름 — 위키 표 모양이 바뀌면 `_DS_WEEK`·`dsParse` 둘 다.

- 2.39.1 (설정 변경 없음, 도감 자료만) 업데이트 45 새 모드의 적·나오는 곳 — 사용자: '정확하게 드랍하는 몬스터 이름, 어디서 나오는지까지':
  - 묶은 적 줄('적 3종')의 이름 u 는 예전엔 codex_src.json(6곳 이상)에만 있어서 5곳 이하 모드는 이름을 볼 수 없었음 → `codex._top5`가 5곳 이하면 u 를 남김
    (codex.json 772→807KB, gzip 136KB, 테스트 한도 850KB). 6곳 이상은 예전처럼 [전부 보기]에서.
  - 게임 자료(export-plus 44)에 없는 새 적은 `codex.ENEMY_NEW`(Drowner → 'Fornax Drowners 적'·Fornax, Sump → 'Sump Dazannah 적'·페리타)로 세력과
    x '…에서 나옵니다'를 붙임 (공식 한국어가 없어서 영어, 페리타만 게임 공식 이름). 묶은 줄은 모두 같은 곳이면 x 도. `ENEMY_WHERE` 쿠바 베일리프 = 쿠바 요새.
    Alliance Clotholyst 는 위키에 문서가 없어서 그대로. export-plus 45 가 나오면 세력은 자료가 먼저(이 표는 나오는 곳만 더함).
  - 얻는 곳이 비어 있던 증강 4개(라칼리 차지·레드라인 배러지·언다잉 램페이지·블레이징 글로리 — 신디케이트 랭크 5, 평판 25,000)·킨바운드 2개(퀘스트 '옥빛의 그림자: 성좌들')는
    `codex.MANUAL`(위키 2026-12-16) — 자료에 얻는 곳이 하나라도 있으면 자료를 씀.
  - `build_codex.py`가 예전 codex.json 에 있다가 이번 목록에서 빠진 줄(나이트웨이브 증강 4개)을 그대로 남기게 함 (예전엔 손으로 넣었음).
    다시 만든 입력: WFCD 1.1276.58(scratchpad dl9, all.slim.json 같이) + export-plus 44(dl3) + 마켓 items.json — 새 줄 말고는 예전 파일과 같은 것 확인.

- 2.40.0 (설정 변경 없음) 도감 '히든 보스' (설계 `design/2026-12-16-secret-bosses.md`, 사용자가 '히든 보스 4종만'으로 정함 — 스토커 같은 암살자 보스는 뺌):
  - 자료 `data/bosses.json`은 직접 씀(위키 Accolade Glyphs·각 보스 문서 2026-12-16 + 게임 공식 한국어 dict.ko) — 만드는 도구 없음, 휴대폰은 build_mobile 이 복사.
    야누스 캡틴 보어(수성 Tolstoj)·H-09 에이펙스(홀바니아 Victory Plaza)·조각난 자(데이모스 Effervo)·죄인(페리타 반란) — 어디서·여는 법·주의·보상·글리프 6개(어느 워프레임).
    Victory Plaza·Effervo·Tolstoj 는 게임 한국어도 영어, 비상 송신기·아트로포스 탐침은 게임 한국어를 못 찾아 뜻 + 영어.
  - 글리프 체크 = 컬렉션 체크 `glyph:<보스>:<워프레임>`.owned (아너리아처럼 user_data.collection 으로 맞춰짐, 친구 통계·알림엔 안 넣음).
    게임 기록 = 보스 아너리아(`hon`, 글리프 6개 모으기)의 도전 과제 진행도 → 모은 수 = max(체크한 수, 진행도), 6 이상이면 6개 다 ✔. 어느 워프레임인지는 안 나옴.
  - PC 도감 칸 '히든 보스'(찾기·분류 줄 숨김, 왼쪽 목록 · 오른쪽 상세), 휴대폰 도감 칸 '히든 보스'(누르면 시트).

- 2.40.1 (설정 변경 없음, Edge Function `world` 다시 배포 — names.json 바뀜) 영어 표기 → 한국어 + 적 나오는 곳 + 켤 때 자동 동기화:
  - 브리스코 랭크가 안 보이던 것: 자료는 맞았고 PC 게임 기록이 12-07 것(그 뒤 [동기화]를 안 누름). 이제 PC `app.js`가 켤 때 게임 기록이
    6시간보다 오래됐고 쿨다운이 아니면 `syncNow(true)`(실패해도 창·알림 없음).
  - 얻는 법(`acquisition.py`)과 도감(`codex.py`)이 같은 표를 씀: `PLACE_FIX`(장소 규칙, 도감에서 옮김) · `ENEMY_PLACE`/`ENEMY_PLACE_RE`(보스·특수 적 → 나오는 곳,
    위키 2026-12-17 — 켈라 = 세드나 Merrow 암살, 반란군·징발된 프라임 = 타우 페리타 반란, 집정관 = 주간 집정관 사냥 등) · `FACTION_KO`·`FACTION_DROP`.
    남은 영어 장소는 `acq_extra.json` `dropnames`(`tools/build_dropnames.py`: 드롭표 이름 ↔ export-plus dict.en/ko 정확히 같은 것, 74개 — 퀘스트 '또 다른 배신자'·저장고·쿠아카 등).
    타우 행성 포르낙스·페리타, 미션 갈취·난동·호송 방어(호송 방어는 게임 한국어가 아직 없어서 뜻). 노드 이름(Tolstoj 등)은 게임도 영어라 그대로.
    오브 협곡 지역 이름(우주항·농축 연구소·이윤의 사원)은 공식 한국어를 못 찾아 뜻으로.
  - 월드: `tools/build_worldko.py`가 world.json 을 고침 — 노드 행성(예: '… (지구 프록시마)')·타우 노드(WFCD Node.json + i18n)·미션 종류·세력(나르메르 등)·
    집정관·사가스 럭 장군·소티 변형 이름 8개와 설명 30개(공식 문구가 없어서 뜻으로)·물건 이름(성유물 '빛나는 네오 V4 성유물', 설계도·부품 3,555개 — 칼리반 섀시 등).
    **build_world_data 로 world.json 을 새로 만들면 이것도 다시 돌릴 것.** world.json 864KB 는 PC·함수만 씀(휴대폰은 안 받음).
  - `build_mod_data.py`가 예전 mods.json 에 있다가 새 목록에서 빠진 줄(나이트웨이브 증강 4개)을 남김. WFCD 1.1276.61: 코스틱 모드 7개 새 이름.

- 2.40.2 (설정 변경 없음, PC만) 성유물 보상 읽기 신고 2건(2026-12-27, 2560×1440):
  - 라우타 프라임이 바자로: 글자는 맞게 읽었고 `relics.json`에 업데이트 45 프라임이 없었음 → WFCD 1.1276.74 + export-plus 0.6.15(npm)로 다시 만듦
    (라우타 = 영문 Rauta, 쿨레르보·비트리카까지 11개, 마켓의 프라임 부품과 모두 맞음). **새 프라임이 나오면 build_relics 를 꼭.**
  - 하이드로이드가 라이노로: 두 줄 이름의 첫 줄이 밝은 그림과 겹쳐 깨짐 → 잘 읽힌 낱말에서 글자색을 배워(`ocr.ink_color`) 그 색만 남기고(`ocr.tint`) 다시 읽기,
    깨진 글자는 '?'로 두고 여러 번 읽은 것을 모아 고르기(`relic.vote`), 첫 낱말을 놓친 카드 자리 맞추기(`_place`). 읽은 것들은 last_ocr.json 카드의 `reads`.
  - 앞 이름이 안 맞으면 '읽기 불확실'(`head_sure` → 카드 `sure`) — 표에 없는 새 프라임도 걸림.
  - 확인: 신고 화면(1600 폭으로 줄인 사진을 다시 키운 것) 4개 해상도에서 8장씩 다 맞음, 그림을 겹친 어려운 합성 카드 83장 중 44 → 61장,
    경고 없이 틀린 것 18 → 1장.

- 2.40.3 (설정 v22) 버그 신고 글 '해결됨'·'처리 전': `posts.solved` 재사용, `wf_set_solved`가 `bug`도 받음(쓴 사람·관리자, 답 채택 없음).
  v21 서버면 버튼을 눌렀을 때 '질문·나눔 글에서만' 오류만 뜸. 예전 버전 화면에는 표시가 안 보일 뿐. 알림 규칙은 안 바꿈.

- 2.40.4 (설정 변경 없음) 빌드 목록 '동반자 무기' 칸: PC `#bSlot` '동반자'(예전엔 `pet` = 둘 다)를 `companion`·`companion_weapon` 둘로,
  휴대폰 빌드 탭 칩 '동반자'·'동반자 무기'(`data-b` = 글 slot). `share.SLOT_GROUPS`의 `pet`은 남겨 둠.
  버그 신고(라세르텐 '찾은 모드: 없음'): 하운드 무기 3개·디컨스트럭터는 근접 모드(위키) → PC `builds.js` ↔ 휴대폰 `docs/app.js` `petMelee`(모드 종류·리벤 옵션).
  읽기는 `modscan.read_equip`(장착 칸을 반 높이씩 겹치는 세 띠로 더 읽음, 화면 폭 3200 기준) — 커뮤니티 빌드 글 화면 12장에서 모드 108개 중 100 → 105개, 잘못 읽은 것은 그대로.

- 설정 v21 (프로그램 버전과 따로, SQL Editor 에서 한 번 실행) 관리자 '사람 관리'에 글·댓글이 없는 친구도: `wf_list_people`이 친구 통계 자리
  (`wf_collections` 이름 · `user_data` snapshot 이름)도 읽고, `_wf_key_of`(태그·관리자 지정 대상 찾기)도 같이 — 그래서 `language plpgsql`로 바꿈
  (sql 함수는 만들 때 뒤에서 만드는 wf_collections 가 있어야 해서). 친구 changdong(PC 게임 동기화만, 글·계정 이름 없음)이 안 보였던 것.
  `@` 태그 고르기 목록은 그대로 글·댓글 쓴 사람만 (태그 알림은 그 사람이 쓴 글·댓글 이름으로 찾아서, 글이 없으면 알림이 안 감).
  pgserver 로 새 DB·v20 위에 올리기 둘 다 확인. 예전 버전 화면은 그대로 받아서 보여 줌.

## 디스코드 봇 (끝남, 봇 이름 '스토커')

- 디스코드 앱 ID `1577176576003539066`(공개 ID). Message Content Intent 켬, 공개 봇 켬(꺼면 서버 주인 친구가 못 넣음), 설치 링크 '없음'.
  초대 링크: `https://discord.com/oauth2/authorize?client_id=1577176576003539066&permissions=117760&scope=bot+applications.commands`
- `supabase/functions/discord-build/index.ts` (Interactions Endpoint = `https://vqsbqnngvmjsprsnnowi.supabase.co/functions/v1/discord-build`):
  - 서명(Ed25519, 비밀값 `DISCORD_PUBLIC_KEY`) 확인 → 먼저 '생각 중'(type 5, **flags 64 = 부른 사람에게만**) → `EdgeRuntime.waitUntil`로 원래 메시지 고침(PATCH).
  - `/빌드 이름:` 추천 많은 빌드 하나 + 다른 빌드 링크 + [📢 채널에 올리기](`share:<글 id>`, `allowed_mentions` 비움). 이름 자동 완성(type 4).
    Supabase 주소·공개 키·모드 이름은 GitHub Pages의 `data/meta.json`·`data/mods.json`에서 읽음. 카드 링크 `…/#post=<글 id>`(휴대폰이 그 글을 엶).
  - `/다운로드`: GitHub `releases?per_page=15`(10분 기억)에서 `-windows.zip`·`.apk`가 붙은 가장 최근 것 → 링크 버튼 + "휴대폰 웹 (아이폰)".
  - `/월드 보기:<요약|균열 전체>`: Edge Function `world` 결과로, 시각은 `<t:초:R>`. [채널에 올리기](`wshare:<view>`) · [균열 전체](`wview:fissures`, type 6).
    확인용 `GET …/discord-build?preview=world|fissures`.
  - 명령어 모양을 안 바꾸면 다시 등록 필요 없음.
- `tools/discord_tool.py`: `commands`(봇이 든 서버마다 `COMMANDS` 등록 — 새 서버에 넣으면 다시) · `import`(예전 '빌드' 메시지 → 커뮤니티 글,
  올린 것은 `%APPDATA%\wf-mastery-sync\discord_imported.json`). `#워프레임-공지방`에서 73개 가져옴(2026-12-03), 12-04에 다시 돌려 보니 새 글 없음.
- 토큰이 필요한 실행은 이 앱의 Terminal 탭에 명령을 넣어 주고(run_in_terminal) 토큰은 사용자가 getpass에 직접. 이 앱의 터미널은 붙여 넣을 때
  `ESC[200~`…를 붙여서 `token()`이 토큰 글자만 남김. **토큰을 PowerShell 프롬프트에 그대로 붙이면 화면에 남아 대화로 들어옴** → 그러면 Reset Token
  (2026-12-03에 한 번 그랬음). 'Enter 한 번만'이라고 안내.

## 안드로이드 앱 (`android/`, 앱 버전은 PC와 따로: `android/app/build.gradle.kts`의 versionName, 지금 1.8.0)

- **형태**: 휴대폰 웹앱(GitHub Pages)을 WebView로 감싼 앱 "WF 도우미" (`io.github.issac98.wfhelper`, 안드로이드 8.0+, targetSdk 34 —
  35로 올리면 안드로이드 15가 화면을 상태 표시줄 밑까지 늘려서 웹 위쪽이 가려짐). 우리 사이트만 열고 다른 링크는 브라우저로.
- **웹 ↔ 앱 연결**: 웹앱 `appCall()` → `window.WfmAndroid` (`setLogin`·`clearLogin`·`setNotify`·`wfLogin`·`checkUpdate`, 우리 사이트일 때만 받음).
  앱 → 웹: `window.wfmBack()`(뒤로 가기: 열린 창부터 닫기), `window.wfmOpenPost(id)`(알림 누르면 그 글). 브라우저에서는 아무 영향 없음.
- **로그인 열쇠**: Keystore AES-GCM으로 암호화 저장 (`SecureStore.kt`). 비밀번호는 원래 저장 안 함.
- **앱을 닫아도 알림**: `NotifyWorker`(WorkManager 15분) → `Notify.kt` (위 '같은 규칙'). 이미 띄운 것은 `alerted`(월드·숙제는 `wsent`)에 기록,
  읽음 처리는 웹 화면에서만. 웹에서 알림을 한 번도 안 봐서 `base`가 없으면 커뮤니티 알림은 안 띄움.
- **새 APK 안내**(`Updater.kt`): 켤 때 6시간에 한 번 + 내 정보 [앱 업데이트 확인](1.3.0부터, '앱 버전' 줄도). 최근 릴리스 15개 중 가장 높은
  `wf-helper-android-<버전>.apk` → [설치] → 앱 안에서 받기(우리 저장소 releases/download 주소만, 크기 확인) → 처음엔 '이 출처 허용' 설정 →
  FileProvider(`${applicationId}.files`)로 설치 화면. `versionCode`는 `versionName`에서 계산(1.3.0 → 10300) — 덮어 설치하려면 올라가야 함.
  **1.2.0 이하 앱은 `releases/latest`만 보고 거기서 처음 찾은 APK 하나만 비교함** → 한 릴리스에 APK를 두 개 붙이지 말 것
  (새 APK를 예전 릴리스에 붙이면 예전 APK는 지움). PC 릴리스와 같은 태그에 붙인다. 지금 v2.40.4 릴리스에 1.8.0 APK.
  **PC 릴리스를 새로 게시하면 APK도 새 릴리스로 옮기기** (받기 → `gh release upload <새 태그>` → `gh release delete-asset <예전 태그> <apk> --yes`) — 안 그러면 1.2.0 이하 앱에 업데이트 안내가 안 뜸.
- **빌드**: `.github/workflows/android.yml` (android/ 를 바꿔 push 하면 자동, 또는 `gh workflow run android.yml -f release_tag=<태그>`로 릴리스에 첨부).
  서명 키 Secrets: `WFH_KEYSTORE_B64`·`WFH_KEYSTORE_PASSWORD`·`WFH_KEY_ALIAS`(wfhelper)·`WFH_KEY_PASSWORD`.
  **키 원본은 이 PC `%USERPROFILE%\wf-helper-signing\` (`wf-helper-release.p12` + password.txt). 잃어버리면 친구들이 앱을 지우고 새로 깔아야 함.**
  노트북을 옮길 때 백업에서 p12만 빠져서, 2026-12-18 Secrets `WFH_KEYSTORE_B64`를 임시 워크플로로 암호화해 꺼내 되살림
  (지문 `A5:EC:87:9B…7F:68:56` = 배포 중인 APK 서명과 같음 확인). **PC를 옮길 때는 이 폴더를 따로 챙길 것.**
  Secrets를 다시 넣을 때는 Bash에서 (PowerShell 파이프는 글자를 바꿔서 base64가 깨짐).
- 이 PC에는 JDK·안드로이드 SDK가 없다. 빌드·확인은 GitHub Actions에서 (`gh`는 issac-98로 로그인돼 있음).

## 남은 것

- `android-app` 원격 브랜치는 남아 있음 (지우기는 자동 안전 확인이 막음 — 사용자가 원하면 웹에서).
- 정해 둔 다음 작업은 없음 (2026-12-04 기준, 사용자가 새로 정하면 여기에).
