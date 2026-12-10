# 모드·아케인 도감 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 모든 모드·아케인을 찾아보고 얻는 곳(확률)까지 보는 도감을 PC '도감' 탭과 휴대폰 '도감' 탭(숙제 자리)에 넣고, 휴대폰 숙제 탭·숙제 알림을 없앤다.

**Architecture:** `tools/build_codex.py` 가 WFCD 목록 + 공식 드롭표 + export-plus 상점·한국어 + 마켓 slug 를 `wf_mastery_sync/codex.py` 의 순수 함수로 정리해
`data/codex.json`(목록 + 상위 5곳)·`data/codex_src.json`(전체)을 만든다. PC는 서버가 두 파일을 그대로 돌려주고 `data/web/codex.js` 가 그린다.
휴대폰은 `build_mobile.py` 가 `docs/data/` 로 복사하고 `docs/app.js` 의 도감 화면이 같은 규칙으로 그린다.

**Tech Stack:** Python 3.12 (서버·도구·pytest), 순수 HTML/JS/CSS (PC `data/web`, 휴대폰 `docs/`), Deno Edge Function `push`, Kotlin 안드로이드 (Actions 빌드).

**Spec:** `design/2026-12-10-mod-arcane-codex.md`

## Global Constraints

- UI 문구 "~입니다·~됩니다", 부탁은 "~해 주세요". 주석·커밋 설명 한국어. 커밋 끝줄 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- 커밋·푸시·릴리스는 사용자가 말할 때만 (각 Task 의 커밋 단계는 사용자가 커밋하라고 했을 때 한 번에 해도 됨). 릴리스 게시는 "게시해" 뒤에만.
- `user_data` 의 모르는 키를 지우지 않는다 (`chores`·`alerts.chores` 그대로 합치고 올림).
- PC ↔ 휴대폰 같은 규칙: 도감 찾기·거르기(`cxMatch`)·얻는 곳 줄 그리기(`cxSrcHtml`)는 PC `codex.js` 와 휴대폰 `docs/app.js` 에 같은 코드로. CLAUDE.md '같은 규칙'에 추가.
- 크기: `codex.json` 600KB 아래, `codex_src.json` 1.5MB 아래 (`separators=(",", ":")`).
- 시세: 지금 기능 그대로 — PC `/api/market/prices`(영문 이름), 휴대폰 Edge Function `market-price?s=<slug>`. `market-price` 고치지 않음·다시 배포 안 함.
- 버전: PC 2.32.0 (설정 변경 없음, `push` 다시 배포), 안드로이드 1.7.0 (`android/app/build.gradle.kts` versionName), `docs/sw.js` CACHE 숫자 +1, changelog 맨 위 반말·명사형.
- 다운받은 자료는 스크래치 폴더의 빈 새 폴더에, 파이썬은 `-I` 로 읽기 (CLAUDE.md 환경 규칙).

## Review Focus

1. 상점에서만 파는 모드(예: 신디케이트 증강 `Abating Link`, 시마리스 `Energy Conversion`) — 얻는 곳이 상점 줄로 보여야 함(빈칸이면 안 됨). → Task 1 `test_codex_vendor_only`.
2. 얻는 곳이 하나도 없는 아케인(`Arcane Shield`)·프라임드 모드(`Primed Continuity`) — '지금 얻을 수 없음' / '바로 키티어가 가끔 가져옴'. → Task 1 `test_codex_sources`.
3. 한국어 띄어쓰기·일부만 친 검색("세레이" , "split chamber", "스플릿챔버") — 이름 공백을 무시하고 한·영 둘 다 맞아야 함. → Task 4 브라우저 비교 + Task 2 `cxMatch` 같은 코드.
4. 아주 흔한 모드(`Stretch`·`Fury` 각 154곳) — 적 묶기로 상위 5곳이 뜻 있게, 전체 파일 크기 예산 안. → Task 1 `test_codex_data_file`.
5. 예전 안드로이드 1.6.0 의 숙제 알림을 눌러 `#open=chores` 로 열림 — 휴대폰이 '컬렉션'을 열고 오류 없음. → Task 3 확인 단계.

---

### Task 1: 도감 자료 만들기 (`codex.py` + `build_codex.py`)

**Files:**
- Create: `wf_mastery_sync/codex.py`, `tools/build_codex.py`, `wf_mastery_sync/data/codex.json`, `wf_mastery_sync/data/codex_src.json`
- Test: `tests/test_app.py`

**Interfaces:**
- Produces (`wf_mastery_sync/codex.py`):
  - `include(m: dict) -> bool` — WFCD 항목을 도감에 넣을지. 뺌: `type` 이 `Focus Way`·`Mod Set Mod`·`… Riven Mod`, 이름이 내부 이름(`^[A-Za-z]+setmod$` 등).
  - `group_of(m: dict) -> str` — 종류 id (모드: warframe·primary·shotgun·secondary·melee·stance·companion·archwing·archgun·archmelee·parazon·kdrive·necramech·railjack·plexus·posture·peculiar·tektolyst, 아케인: warframe·primary·secondary·melee·operator·amp·zaw·kitgun). `GROUPS = {"mods": [[id, 한국어]…], "arcanes": [...]}` (게임 표기).
  - `line(place_en: str, chance: float | None, rarity: str | None) -> dict` — `{w, k, c, x?}` (`acquisition.place_ko` 재사용 + `PLACE_EXTRA` 표로 콘클레이브·스토리 미션 등 영어로 남는 장소 보충, `x` = 적 설명·상점 가격).
  - `summarize(drops: list[dict], shop: list[dict]) -> list[dict]` — 줄 목록(정렬·묶음·이벤트 표시까지 끝난 것). `drops` = all.slim 항목 `{place,item,rarity,chance}`, `shop` = `[{w, x}]`.
  - `special(name_en: str, lines: list[dict]) -> str` — `""` | `"baro"`(줄 없음 + `Primed ` 로 시작) | `"none"`(줄 없음) | `"event"`(줄이 모두 이벤트).
  - `row(m: dict, ko: dict, lines: list[dict], slug: str) -> dict` — codex.json 한 줄.
- Produces (파일): `codex.json` = `{"_": 설명, "groups": GROUPS, "mods": [row…], "arcanes": [row…]}`,
  row = `{n: 영문, k: 한국어, g: 종류, r: c|u|r|l|p, p: 극성(아케인 없음), m: 최대 랭크, d: 소모(아케인 없음), s: 최대 랭크 효과, t: 마켓 slug|"", src: 줄 ≤5, ns: 전체 줄 수, h: special}`,
  줄 = `{w: 장소, k: mission|enemy|bounty|shop|quest|relic|other, c: 확률|null, x?: 설명/가격, e?: 1(이벤트), u?: [적 이름…]}`.
  `codex_src.json` = `{영문 이름 소문자: [줄…]}` (ns > 5 인 것만).

규칙 (spec 그대로):
- 정렬: 이벤트 아닌 드롭(확률 내림차순) → 상점·퀘스트 → 이벤트(`e: 1`). 드롭이 없으면 상점이 맨 앞.
- 적 묶기: `k == "enemy"` 이고 확률과 세력 설명(`x` 의 '○○ 적')이 같은 것이 3개 이상이면 한 줄 `w = "그리니어 적 37종"`, `u` = 이름들(한국어). 세력을 모르면 `"적 n종"`.
- 같은 장소가 여러 번(로테이션 같음)이면 확률 높은 것 하나.
- 이벤트: `EVENT_RE`(정규식, 구현 때 드롭표 장소를 훑어 채움 — 플레이그 스타·구울 퍼지·Operation·Event 등).

- [ ] **Step 1: 실패하는 테스트 쓰기** — `tests/test_app.py` 에:
  - `test_codex_sources`: `summarize` 에 같은 확률·같은 세력 적 4개(2%) + 미션 로테이션 B 7.69% + 적 1개 0.5% + 이벤트 장소 1개 → `[0]` 은 미션(c 7.69), `[1]` 은 `w` 가 `"…적 4종"` 이고 `len(u) == 4`, 이벤트 줄은 맨 끝 `e == 1`. `special("Primed Continuity", []) == "baro"`, `special("Arcane Shield", []) == "none"`, 이벤트 줄만 → `"event"`.
  - `test_codex_vendor_only`: `summarize([], [{"w": "스테일러스 상점 (랭크 3)", "x": "25,000 평판"}])[0]["k"] == "shop"`.
  - `test_codex_data_file`: `codex.json` 을 읽어 — `Serration` 행 `src` 비어 있지 않고 `t == "serration"`, 어떤 행도 `g` 가 GROUPS 밖이 아님, `Focus Way` 이름(`Affinity Spike`) 없음, `Abating Link` 의 `src[0]["k"] == "shop"`, 파일 크기 예산 안, 모드 1,200개 이상·아케인 160개 이상.
- [ ] **Step 2: 실패 확인** — `python -m pytest -q tests -k codex` → `ModuleNotFoundError: wf_mastery_sync.codex` / 파일 없음.
- [ ] **Step 3: `codex.py` 함수 구현** (위 Interfaces). 장소 번역은 `acquisition.place_ko` → `" — "` 앞은 `w`, 뒤는 `x` (acquisition `_sources` 와 같은 방식).
- [ ] **Step 4: `tools/build_codex.py` 구현** — 사용법 `python tools/build_codex.py <WFCD json 폴더(Mods.json·Arcanes.json·i18n/ko.json·all.slim.json)> <export-plus 폴더(ExportVendors.json·ExportSyndicates.json·dict.ko.json)> [market items.json]`.
  한국어 이름·효과는 `build_mod_data.py` 와 같은 방법(i18n ko), 빠지면 dict.ko, 그래도 없으면 영어. 상점은 ExportVendors 의 물건 `uniqueName` ↔ WFCD `uniqueName`,
  가격·필요 랭크는 `build_honoria.py` 의 상점 읽기와 같게. 마켓 slug 는 `build_market.py` 의 `load_items` 로 영문 이름 → slug.
  영어로 남은 장소는 콘솔에 개수·상위 20개를 찍는다(다음에 `PLACE_EXTRA` 채우기용).
- [ ] **Step 5: 자료 받기·실행** — 스크래치 새 폴더에 WFCD(`warframe-items/master/data/json/{Mods,Arcanes}.json`, `i18n.json` 또는 ko, `warframe-drop-data/gh-pages/data/all.slim.json`)·export-plus(`calamity-inc/warframe-public-export-plus` 의 세 파일) 받고 실행 → 두 파일 생성, 크기·개수 출력 확인.
- [ ] **Step 6: 테스트 통과** — `python -m pytest -q tests` → 모두 통과.
- [ ] **Step 7: 커밋** — `git add wf_mastery_sync/codex.py tools/build_codex.py wf_mastery_sync/data/codex*.json tests/test_app.py` / `git commit -m "도감 자료: codex.json·codex_src.json 만들기"`.

### Task 2: PC '도감' 탭

**Files:**
- Modify: `wf_mastery_sync/server.py` (GET 라우트), `wf_mastery_sync/data/web/index.html` (탭 버튼 + `<main class="view" id="view-codex" hidden>` + `<script src="/static/codex.js">`), `wf_mastery_sync/data/web/app.css`
- Create: `wf_mastery_sync/data/web/codex.js`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: Task 1 의 `codex.json`·`codex_src.json` 모양.
- Produces: GET `/api/codex` → `{"ok": true, **codex.json}`, GET `/api/codex/src?n=<영문 소문자>` → `{"ok": true, "src": [줄…]}` (없으면 `[]`). 둘 다 파일을 한 번 읽어 기억.
  `codex.js` 안: `cxMatch(row, q, g, r) -> bool`(q 는 소문자·공백 없앤 것과 `k`·`n` 의 공백 없앤 소문자 포함 비교, g/r 은 "" 이면 전부), `cxSrcHtml(line) -> string`(장소·확률 `%`(소수 둘째 자리까지, 뒤 0 없앰)·설명·'이벤트 때만' 배지·적 묶음은 `<details>` 로 이름들) — 휴대폰과 글자 하나까지 같은 코드.

- [ ] **Step 1: 실패하는 테스트** — `test_codex_api`: 테스트 서버(다른 API 테스트와 같은 방법)로 `/api/codex` → `ok` 이고 `mods` 길이 > 1000, `/api/codex/src?n=serration` → `src` 길이 > 5.
- [ ] **Step 2: 실패 확인** — `python -m pytest -q tests -k codex_api` → 404/KeyError.
- [ ] **Step 3: 서버 라우트 구현** (`/api/mxp` 근처, 같은 `_json` 사용).
- [ ] **Step 4: 화면** — 위쪽 탭 '도감'(`data-view="codex"`, 통계 뒤), 안: [모드 | 아케인] 전환, 검색창, 종류 칩(GROUPS), 희귀도 고르기, 목록(이름·종류·희귀도·효과 한 줄, 200개씩 '더 보기'), 줄을 누르면 오른쪽 상세(효과, 극성·소모·최대 랭크, 얻는 곳 `src` + `ns > 5` 면 [전부 보기] → `/api/codex/src`, `h` 문구, `t` 가 있으면 [시세 보기] → POST `/api/market/prices {names:[n]}` → '판매 최저가 n 플래티넘').
  `wf:view` 이벤트로 처음 열 때만 `/api/codex` (stats.js 와 같은 방식).
- [ ] **Step 5: 테스트 통과 + 화면 확인** — `python -m pytest -q tests`. 임시 `APPDATA` 로 `python -m wf_mastery_sync serve --port 8766` → Browser 창: 세레이션 검색·상세·[전부 보기]·[시세 보기], 아케인 전환, 콘솔 오류 없음.
- [ ] **Step 6: 커밋** — `"PC 도감 탭"`.

### Task 3: 휴대폰 '도감' 탭 · 숙제는 PC만

**Files:**
- Modify: `tools/build_mobile.py` (`files` 에 `codex.json`·`codex_src.json` 복사), `docs/index.html` (아래 탭 숙제 → 도감, 책 아이콘), `docs/app.js`, `docs/app.css`, `docs/sw.js` (CACHE +1)

**Interfaces:**
- Consumes: Task 1 파일 모양, Task 2 의 `cxMatch`·`cxSrcHtml` (그대로 복사).
- Produces: `setView("codex")` → `renderCodex()` (처음 열 때 `data/codex.json` fetch), 상세는 아래 시트, [전부 보기] → `data/codex_src.json` 한 번 fetch, [시세 보기] → Edge Function `market-price?s=<t>` (기존 시세 부르기 함수 재사용).

- [ ] **Step 1: 탭 바꾸기** — 아래 탭 `data-view="chores"` 버튼을 `data-view="codex"`('도감')로. `renderChores` 는 남겨 둠(부르는 곳만 없앰). `choreN` 배지 갱신 코드는 요소가 없어도 안 깨지게.
- [ ] **Step 2: 숙제 알림 정리** — 내 정보 알림 설정에서 `chk("chores", …)` 줄 숨김(값은 `alClean` 그대로 → 저장할 때 `chores` 키 유지). `#open=chores` 와 `wfmOpenPost("chores")` 는 `setView("collection")`.
- [ ] **Step 3: 도감 화면** — PC 와 같은 구성(전환·검색·칩·희귀도·목록·시트 상세).
- [ ] **Step 4: `python tools\build_mobile.py`** → `docs/data/codex*.json` 생성 확인.
- [ ] **Step 5: 화면 확인** — 가짜 Supabase 작은 서버 + Browser 375×812: 도감 탭 열기, 검색, 시트, [전부 보기], 아래 탭 6개, 내 정보 알림 설정에 숙제 줄 없음, `#open=chores` → 컬렉션, 콘솔 오류 없음.
- [ ] **Step 6: 커밋** — `"휴대폰 도감 탭, 숙제는 PC에서만"`.

### Task 4: 휴대폰 숙제 알림 끄기 (웹 푸시 · 안드로이드) + 같은 규칙 확인

**Files:**
- Modify: `supabase/functions/push/rules.js` (휴대폰 알림 목록을 만드는 곳에서 `choresDue` 를 더하지 않음 — 함수 자체는 남겨도 됨), `android/app/src/main/java/io/github/issac98/wfhelper/Notify.kt` (`choresDue` 를 목록에 더하지 않음), `android/app/build.gradle.kts` (versionName 1.7.0)

- [ ] **Step 1: 고치기** — 위 두 곳. PC `alerts.py` 는 건드리지 않음. 주석에 'PC 만 (2.32.0, 사용자가 정함)'.
- [ ] **Step 2: 웹 푸시 확인** — rules.js 를 브라우저(또는 node 없이 Browser 창)에서 불러 숙제 남은 상태 + 마감 12시간 전 → 숙제 알림 없음, 월드 알림은 그대로. 기존 PC ↔ 웹 푸시 비교(무작위 400경우)에서 숙제만 빼고 같음.
- [ ] **Step 3: PC ↔ 휴대폰 도감 규칙 비교** — 파이썬으로 무작위 검색어·칩·희귀도 500경우를 만들고 Browser 창에서 PC `codex.js` 와 휴대폰 `app.js` 의 `cxMatch` 로 같은 `codex.json` 을 걸러 결과 목록이 모두 같은지, `cxSrcHtml` 출력이 같은지.
- [ ] **Step 4: 커밋** — `"휴대폰 숙제 알림 끄기 (웹 푸시·안드로이드 1.7.0)"`.

### Task 5: 버전·문서

**Files:**
- Modify: `wf_mastery_sync/__init__.py` (2.32.0), `wf_mastery_sync/data/changelog.json` (맨 위: "모드·아케인 도감 추가 (얻는 곳·확률·시세)", "휴대폰 숙제 탭 → 도감, 숙제는 PC에서만"), `CLAUDE.md` (명령에 `build_codex.py`, 같은 규칙에 도감 `cxMatch`·`cxSrcHtml`, 휴대폰 숙제 알림 끔, 기능별 메모 2.32.0, 안드로이드 1.7.0), `docs/sw.js`

- [ ] **Step 1: 고치고 `python tools\build_mobile.py` 다시** (changelog 가 docs 로).
- [ ] **Step 2: 전체 테스트** — `python -m pytest -q tests` → 모두 통과 (지금 68개 + 새 4개).
- [ ] **Step 3: 커밋** — `"v2.32.0: 모드·아케인 도감, 휴대폰 숙제 탭 → 도감"`. 배포(exe·릴리스 초안·`push` 다시 배포·안드로이드 Actions·docs push)는 사용자가 말한 뒤 CLAUDE.md '새 버전 내는 순서'대로.
