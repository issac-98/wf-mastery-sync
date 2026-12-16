"use strict";
// 월드 · 리벤 · 숙제 탭
(() => {
  const { api, toast, esc, $, $$, showModal, hideModals } = window.WF;
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* 저장 안 돼도 괜찮음 */ } },
  };
  let view = "collection";
  const loaded = {};

  // ------------------------------------------------------------------ 공통: 남은 시간
  function left(ms) {
    if (ms == null) return "";
    let s = Math.floor((ms - Date.now()) / 1000);
    if (s <= 0) return "끝남";
    const d = Math.floor(s / 86400); s -= d * 86400;
    const h = Math.floor(s / 3600); s -= h * 3600;
    const m = Math.floor(s / 60); s -= m * 60;
    if (d) return `${d}일 ${h}시간`;
    if (h) return `${h}시간 ${m}분`;
    return `${m}분 ${String(s).padStart(2, "0")}초`;
  }
  const until = (ms, cls = "") => `<span class="until ${cls}" data-until="${ms ?? ""}">${left(ms)}</span>`;
  function tick() {
    $$("[data-until]").forEach((el) => {
      const ms = Number(el.dataset.until);
      if (!ms) return;
      el.textContent = left(ms);
      el.classList.toggle("soon", ms - Date.now() < 10 * 60 * 1000);
    });
  }
  const clock = (ms) => new Date(ms).toLocaleString("ko-KR", { weekday: "short", hour: "numeric", minute: "2-digit" });

  // ------------------------------------------------------------------ 탭
  function setView(v) {
    view = v;
    $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.view === v));
    $$(".view").forEach((el) => (el.hidden = el.id !== `view-${v === "build" ? "builds" : v}`));  // 빌드·커뮤니티는 같은 화면 (builds.js 가 나눔)
    $("#syncBtn").hidden = v !== "collection";
    store.set("wfms.view", v);
    if (v === "world") loadWorld(false);
    if (v === "riven" && !loaded.riven) initRiven();
    if (v === "riven") loadSession();
    if (v === "chores") loadChores();
    document.dispatchEvent(new CustomEvent("wf:view", { detail: v }));
    window.scrollTo(0, 0);
  }

  // ================================================================== 월드
  let WORLD = null;
  let fisKind = store.get("wfms.fis") || "normal";

  async function loadWorld(force = false) {
    const btn = $("#worldRefresh");
    btn.classList.add("busy");
    try {
      WORLD = await api(`/api/world${force ? "?force=1" : ""}`);
      loaded.world = true;
    } catch {
      WORLD = { ok: false, message: "프로그램과 연결이 끊겼습니다." };
    }
    btn.classList.remove("busy");
    renderWorld();
    if (!RELIC) api("/api/relic/state").then((r) => { RELIC = r; renderRelic(); }).catch(() => {});
  }

  // 성유물 보상 창 (relic.py, 게임 위 창 + F9)
  let RELIC = null;

  function renderRelic() {
    const s = RELIC;
    const el = $("#relicBox");
    if (!s || !el) return;
    const ocrOk = s.ocr?.ok;
    el.innerHTML = `<div class="relic-head"><b>성유물 보상 창</b>
        ${s.overlay
          ? `<button class="btn" type="button" data-relic="close">창 닫기</button>`
          : `<button class="btn primary" type="button" data-relic="open" ${ocrOk ? "" : "disabled"}>게임 위에 띄우기</button>`}</div>
      <div class="fine">보상을 고르는 화면에서 <b>F9</b> → 카드마다 플래티넘 시세 · 두캇 · 마스터 안 한 것 (2·3·4명 모두).
        잘못 읽으면 창의 <b>신고</b>를 두 번 누르세요 — 찍은 화면이 버그 신고로 올라가서 다음 버전에서 고칩니다.</div>
      ${ocrOk ? "" : `<div class="state-line warn"><span class="dot"></span>${esc(s.ocr?.message || "글자 인식을 쓸 수 없습니다.")}</div>`}
      ${s.overlay && !s.hotkey ? `<div class="state-line warn"><span class="dot"></span>F9 등록 실패 (창의 [읽기] 버튼을 쓰세요 · 리벤 판정 창과 같이 쓰면 나중에 연 창이 F9를 받습니다)</div>` : ""}`;
  }

  async function onRelicClick(e) {
    const b = e.target.closest("[data-relic]");
    if (!b) return;
    b.disabled = true;
    RELIC = await api(b.dataset.relic === "open" ? "/api/relic/open" : "/api/relic/close", {});
    if (b.dataset.relic === "open" && RELIC.overlay) toast("성유물 보상 창을 띄웠습니다. 보상을 고르는 화면에서 F9를 누르세요.", "ok", 6000);
    renderRelic();
  }

  function renderWorld() {
    const w = WORLD;
    const err = $("#worldError");
    $(".world-grid").hidden = !w || !w.ok;
    if (!w || !w.ok) {
      err.hidden = false;
      err.innerHTML = `${esc(w?.message || "월드 정보를 받지 못했습니다. 인터넷 연결을 확인해 주세요.")}
        <div class="err-detail">1분마다 다시 시도합니다.${w?.detail ? ` · ${esc(w.detail)}` : ""}</div>`;
      return;
    }
    err.hidden = !w.error;
    if (w.error) {
      err.innerHTML = `${esc(w.error)}
        <div class="err-detail">마지막으로 받은 정보를 보여 줍니다 · 1분마다 다시 시도합니다${w.detail ? ` · ${esc(w.detail)}` : ""}</div>`;
    }
    $("#worldWhen").textContent = `${new Date(w.fetchedAt).toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" })} 기준`;
    renderFissures();
    renderArb();
    renderAlerts();
    renderSortie();
    renderArchon();
    renderCycles();
    renderCircuit();
    renderTeshin();
    renderVendors();
    renderAcrithis();
    renderDescendia();
    renderCalendar();
    renderRelicPicks();
    loadRelicPicks();
    renderBaro();
    renderInvasions();
    renderNightwave();
    renderArchimedea();
    tick();
  }

  function renderFissures() {
    const all = WORLD.fissures || [];
    const pick = { normal: (f) => !f.hard && !f.storm, hard: (f) => f.hard, storm: (f) => f.storm };
    $$("#fissureSeg button").forEach((b) => {
      const n = all.filter(pick[b.dataset.v]).length;
      b.classList.toggle("on", b.dataset.v === fisKind);
      b.innerHTML = `${{ normal: "일반", hard: "강철의 길", storm: "보이드 폭풍" }[b.dataset.v]}<span class="n">${n}</span>`;
    });
    const list = all.filter(pick[fisKind]);
    if (!list.length) {
      $("#fissureList").innerHTML = `<div class="muted-box">${WORLD.error && WORLD.stale
        ? "받은 정보가 오래돼서 지금 열린 균열을 알 수 없습니다. 새로 받으면 바로 보여 드립니다." : "지금은 열린 균열이 없습니다."}</div>`;
      return;
    }
    let html = "";
    let tier = null;
    for (const f of list) {
      if (f.tier !== tier) {
        tier = f.tier;
        html += `<div class="fis-tier t${f.tierNum}">${esc(tier)}</div>`;
      }
      html += `<div class="fis-row">
        <div class="fis-main"><b>${esc(f.mission)}</b><span class="fis-node">${esc(f.node)}</span></div>
        <span class="fis-enemy">${esc(f.enemy)}</span>
        ${until(f.expiry)}
      </div>`;
    }
    $("#fissureList").innerHTML = html;
  }

  function panel(title, sub, body) {
    return `<div class="panel-head"><h2>${title}</h2>${sub ? `<span class="panel-sub">${sub}</span>` : ""}</div>${body}`;
  }

  // 중재 티어 (Arbitration Goons·arbi.guide 의 비투스 정수/분 기준, 목록에 없는 곳은 F)
  const ARB_TIP = "중재 티어: arbi.guide(Arbitration Goons)의 비투스 정수 획득 효율 기준. S가 가장 좋고, 목록에 없는 곳은 F";
  const arbTier = (t) => (t ? `<span class="tier ${esc(t[0])}" title="${ARB_TIP}">${esc(t)}</span>` : "");
  function arbWhen(ms) {  // 오늘이면 시각만, 내일이면 '내일 …'
    const d = new Date(ms), now = new Date();
    const t = d.toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" });
    const days = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000);
    return days <= 0 ? t : days === 1 ? `내일 ${t}` : `${d.getMonth() + 1}/${d.getDate()} ${t}`;
  }
  const arbLine = (n) => `<div><span class="time">${arbWhen(n.start)}</span> ${arbTier(n.tier)} ${esc(n.mission)} · ${esc(n.node)}</div>`;

  function renderArb() {
    const a = WORLD.arbitration || {};
    let body;
    if (!a.current) {
      body = `<div class="muted-box">${WORLD.arbysOk ? "지금 중재 정보가 없습니다." : "중재 일정을 받지 못했습니다. 잠시 뒤 새로 고침해 주세요."}</div>`;
    } else {
      const c = a.current;
      body = `<div class="big-line">${arbTier(c.tier)} <b>${esc(c.mission)}</b> <span>${esc(c.node)}</span> <span class="tag">${esc(c.enemy)}</span></div>
        <div class="next-list">${(a.next || []).map(arbLine).join("")}</div>
        ${(a.best || []).length ? `<div class="next-list arb-best"><div class="arb-best-h">다음 S·A 티어</div>${a.best.map(arbLine).join("")}</div>` : ""}
        ${c.tier ? `<div class="arb-note">티어: arbi.guide 기준 비투스 정수 효율 (S가 가장 좋음)</div>` : ""}`;
    }
    $("#arbPanel").innerHTML = panel("중재", a.current ? until(a.current.expiry) : "", body);
  }

  function renderAlerts() {
    const list = WORLD.alerts || [];
    const body = list.length
      ? list.map((x) => `<div class="alert-row">
          <div><b>${esc(x.mission)}</b> · ${esc(x.node)} <span class="tag">${esc(x.faction)}${x.levels ? ` ${esc(x.levels)}` : ""}</span></div>
          <div class="reward">${x.rewards.map(esc).join(", ") || "보상 정보 없음"}</div>
          <div class="row-end">${until(x.expiry)}</div>
        </div>`).join("")
      : `<div class="muted-box">지금은 얼럿이 없습니다.</div>`;
    $("#alertPanel").innerHTML = panel("얼럿", list.length ? `${list.length}개` : "", body);
  }

  function renderSortie() {
    const s = WORLD.sortie;
    const body = s
      ? `<div class="boss">${esc(s.boss)}${s.faction ? ` <span class="tag">${esc(s.faction)}</span>` : ""}</div>
        <ol class="stage-list">${s.missions.map((m) => `<li><b>${esc(m.mission)}</b> · ${esc(m.node)}<div class="mod" title="${esc(m.desc)}">${esc(m.modifier)}</div></li>`).join("")}</ol>`
      : `<div class="muted-box">출격 정보가 없습니다.</div>`;
    $("#sortiePanel").innerHTML = panel("출격", s ? until(s.expiry) : "", body);
  }

  // 집정관 → 사냥 보상 샤드 색 (게임 공식 이름, 색은 빌드 화면 샤드와 같음) — 휴대폰 docs/app.js ARCHON_SHARD 와 같게
  const ARCHON_SHARD = [["아마르", "적색", "#d6453d"], ["나이라", "황색", "#e3a72f"], ["보리얼", "청색", "#3d7fd6"],
    ["amar", "적색", "#d6453d"], ["nira", "황색", "#e3a72f"], ["boreal", "청색", "#3d7fd6"]];
  const archonShard = (boss) => ARCHON_SHARD.find(([k]) => String(boss || "").toLowerCase().includes(k));

  function renderArchon() {
    const s = WORLD.archon;
    const sh = s && archonShard(s.boss);
    const body = s
      ? `<div class="boss">${esc(s.boss)}${sh ? ` <span class="archon-shard"><i class="sdot" style="--c:${sh[2]}"></i>${sh[1]} 집정관 샤드</span>` : ""}</div>
        <ol class="stage-list">${s.missions.map((m) => `<li><b>${esc(m.mission)}</b> · ${esc(m.node)}</li>`).join("")}</ol>`
      : `<div class="muted-box">집정관 사냥 정보가 없습니다.</div>`;
    const b3 = b3Week(Date.now());  // 새 3호 주간 샤드 (공통 블록)
    const b3Html = `<div class="b3-line">새 3호 <span class="fine">(해부의 성역)</span> 이번 주 <span class="archon-shard"><i class="sdot" style="--c:${b3.cur[1]}"></i>${b3.cur[0]} 집정관 샤드</span>
      <div class="fine">카비아 랭크 5 · 평판 30,000 · 다음 주 ${b3.next[0]} · 바뀌기까지 ${until(b3.expiry)}</div></div>`;
    $("#archonPanel").innerHTML = panel("집정관 사냥", s ? until(s.expiry) : "", body + b3Html);
  }

  // 낮·밤·날씨 (PC extra.js ↔ 휴대폰 docs/app.js 같은 계산, warframestat 과 1분 안으로 같음):
  // 아이돌론의 평원 = 시터스 현상금이 끝나는 때 기준 150분 한 바퀴, 마지막 50분이 밤 · 캠비온 퇴적지 = 평원이 낮이면 파스, 밤이면 봄 ·
  // 오브 협곡 = 2018-11-10 08:13:48 UTC 부터 1600초 한 바퀴, 처음 400초가 따뜻함
  function cycles(cetus, now) {
    const out = [];
    if (cetus && cetus.expiry) {
      const P = 150 * 60000, N = 50 * 60000;
      let end = cetus.expiry;
      while (end <= now) end += P;
      while (end - P > now) end -= P;
      const night = end - now <= N, next = night ? end : end - N;
      out.push(["아이돌론의 평원", night ? "밤" : "낮", next, night ? "낮" : "밤", night]);
      out.push(["캠비온 퇴적지", night ? "봄" : "파스", next, night ? "파스" : "봄", night]);
    }
    const E = Date.UTC(2018, 10, 10, 8, 13, 48), L = 1600000, W = 400000, t = (((now - E) % L) + L) % L, warm = t < W;
    out.push(["오브 협곡", warm ? "따뜻함" : "추움", now + (warm ? W - t : L - t), warm ? "추움" : "따뜻함", !warm]);
    return out;
  }
  function renderCycles() {
    const body = cycles(WORLD.cetus, Date.now()).map(([name, st, next, nst, dark]) => `<div class="cyc-row"><b>${name}</b>
      <span class="cyc ${dark ? "dark" : "light"}">${st}</span><span class="fine">${nst}까지 ${until(next)}</span></div>`).join("");
    $("#cyclePanel").innerHTML = panel("낮·밤·날씨", "", body);
  }

  // ---- 성유물 추천·테신 시작 (PC extra.js ↔ 휴대폰 docs/app.js 글자 그대로 같게 — 테스트가 비교)
  const RP_TIERS = [["Lith", "리스", 1], ["Meso", "메소", 2], ["Neo", "네오", 3], ["Axi", "액시", 4]];
  const RP_RARITY = { rare: ["희귀", 0.02, 0], uncommon: ["고급", 0.11, 1], common: ["일반", 0.2533, 2] };  // 정제 안 한 성유물 확률
  // relics = WFInfo filtered_items.relics, prices = WFInfo prices [{name, custom_avg}], parts = data/relics.json parts [한국어, 영문, …],
  // fissures = 월드 균열 (tierNum 1~4, 옴니아 6 = 모든 등급) → 가장 비싼 부품 값 순 [{tier, tierKo, n, name, vaulted, parts, best, ev, fis}]
  function rpPicks(relics, prices, parts, fissures, now) {
    const price = new Map(), ko = new Map(), fisN = {};
    for (const x of Array.isArray(prices) ? prices : []) {
      const v = parseFloat(x && x.custom_avg);
      if (x && typeof x.name === "string" && Number.isFinite(v)) price.set(x.name, v);
    }
    for (const p of Array.isArray(parts) ? parts : []) if (Array.isArray(p) && typeof p[1] === "string" && p[0]) ko.set(p[1], String(p[0]));
    for (const f of Array.isArray(fissures) ? fissures : []) if (f && !(f.expiry && f.expiry <= now)) fisN[f.tierNum] = (fisN[f.tierNum] || 0) + 1;
    const pv = (x) => (x.p == null ? -1 : x.p);
    const out = [];
    for (const [tier, tierKo, n] of RP_TIERS) {
      const group = relics && typeof relics === "object" ? relics[tier] : null;
      if (!group || typeof group !== "object") continue;
      for (const [name, r] of Object.entries(group)) {
        if (!r || typeof r !== "object") continue;
        const ps = [];
        for (const [slot, en] of Object.entries(r)) {
          const rr = slot.replace(/\d+$/, "");
          if (!RP_RARITY[rr] || typeof en !== "string" || !en) continue;
          const bp = `${en} Blueprint`;  // 워프레임 부품: 성유물 목록은 'X Prime Systems', 시세·한국어 표는 'X Prime Systems Blueprint'
          ps.push({ en, ko: ko.get(en) || ko.get(bp) || en, r: rr, p: en === "Forma Blueprint" ? 0 : price.has(en) ? price.get(en) : price.has(bp) ? price.get(bp) : null });
        }
        if (!ps.length) continue;
        ps.sort((a, b) => RP_RARITY[a.r][2] - RP_RARITY[b.r][2] || pv(b) - pv(a) || (a.en < b.en ? -1 : a.en > b.en ? 1 : 0));
        const best = ps.reduce((m, x) => (pv(x) > pv(m) ? x : m), ps[0]);
        const ev = ps.reduce((s, x) => s + RP_RARITY[x.r][1] * (x.p || 0), 0);
        out.push({ tier, tierKo, n, name, vaulted: !!r.vaulted, parts: ps, best, ev: Math.round(ev * 10) / 10, fis: (fisN[n] || 0) + (fisN[6] || 0) });
      }
    }
    const num = (s) => parseInt(String(s).replace(/^\D+/, ""), 10) || 0;
    out.sort((a, b) => pv(b.best) - pv(a.best) || b.ev - a.ev || a.n - b.n
      || (a.name.replace(/\d+$/, "") < b.name.replace(/\d+$/, "") ? -1 : a.name.replace(/\d+$/, "") > b.name.replace(/\d+$/, "") ? 1 : num(a.name) - num(b.name)));
    return out;
  }
  const rpPlat = (p) => (p == null ? "시세 없음" : `${p >= 10 ? Math.round(p) : Math.round(p * 10) / 10}p`);
  // 강철의 길 상점(테신) 매주 바뀌는 품목: 2020-11-16 00:00 UTC 부터 7일마다 다음 것, 8개 순환 (WFCD worldstate-parser 와 같은 계산)
  const TESHIN = [["Umbra Forma Blueprint", "움브라 포르마 설계도", 150], ["50,000 Kuva", "쿠바 50,000", 55], ["Kitgun Riven Mod", "키트건 리벤 모드", 75],
    ["3x Forma", "포르마 3개", 75], ["Zaw Riven Mod", "조우 리벤 모드", 75], ["30,000 Endo", "엔도 30,000", 150],
    ["Rifle Riven Mod", "소총 리벤 모드", 75], ["Shotgun Riven Mod", "산탄총 리벤 모드", 75]];
  const TS_START = Date.UTC(2020, 10, 16), TS_WEEK = 7 * 86400000;
  function tsWeek(now) {
    const w = Math.floor((now - TS_START) / TS_WEEK), L = TESHIN.length;
    const at = (k) => ({ i: k, en: TESHIN[k][0], ko: TESHIN[k][1], cost: TESHIN[k][2] });
    const i = ((w % L) + L) % L;
    return { cur: at(i), next: at((i + 1) % L), start: TS_START + w * TS_WEEK, expiry: TS_START + (w + 1) * TS_WEEK, list: TESHIN.map((_, k) => at(k)) };
  }
  // 코다 무기 상인(라이브 심장 세포 10개): 7개 묶음 둘이 4일마다 번갈아 · 테넷 근접 무기(에르고 글래스트, 커럽티드 홀로키 40개): 5개 늘 같고 4일마다 보너스만 바뀜
  // 묶음 = 게임 자료 ExportVendors, 바뀌는 때 = 위키 Coda Weapons·Tenet Weapons 타이머 (2026-12 위키 고친 기록 4일마다와 맞음 —
  // SpaceNinjaServer 의 코다 시작일 2025-03-03 은 하루 어긋남). 보너스 원소·%는 서버 무작위라 계산 못 함. 값 = 컬렉션 열쇠
  const VD_DAYS = 4 * 86400000, CODA_START = Date.UTC(2025, 2, 18), TENET_START = Date.UTC(2025, 3, 18);
  const CODA_SETS = [  // 위키 Batch A (2025-03-18 부터) · Batch B
    ["coda hema", "dual coda torxica", "coda motovore", "coda sporothrix", "coda catabolyst", "coda mire", "coda pox"],
    ["coda bassocyst", "coda tysis", "coda caustacyst", "coda synapse", "coda hirudo", "coda pathocyst", "coda bubonico"],
  ];
  const TENET_ALL = ["tenet agendus", "tenet exec", "tenet livia", "tenet grigori", "tenet ferrox"];
  function vdCycle(start, now) {
    const i = Math.floor((now - start) / VD_DAYS);
    return { i, start: start + i * VD_DAYS, expiry: start + (i + 1) * VD_DAYS };
  }
  function vdNow(now) {
    const c = vdCycle(CODA_START, now), b = ((c.i % 2) + 2) % 2;
    return { coda: { ...c, cur: CODA_SETS[b], next: CODA_SETS[1 - b] }, tenet: { ...vdCycle(TENET_START, now), cur: TENET_ALL } };
  }
  // 월드 vendors = 이번 순환 보너스 (위키 사용자 제보, PC vendors.py ↔ Edge Function world vdParse) → 상인마다
  // {state: ok(이번 순환 값)·wait(아직 제보 없음)·none(못 받음), by: {열쇠: {el, pct}}, rev}. VD_HOT 넘으면 강조 (알림 기준 alerts.VENDOR_HOT 과 같게)
  const VD_HOT = 50;
  function vdWiki(vendors, kind, c) {
    const x = vendors && typeof vendors === "object" ? vendors[kind] : null;
    if (!x || typeof x !== "object") return { state: "none", by: {}, rev: 0 };
    if (x.start !== c.start || !(x.rev >= x.start) || !Array.isArray(x.items)) return { state: "wait", by: {}, rev: 0 };
    const by = {};
    for (const it of x.items) if (it && typeof it.k === "string" && typeof it.pct === "number") by[it.k] = it;
    return { state: "ok", by, rev: x.rev };
  }
  function vdNote(w) {
    return w.state === "ok" ? `보너스 = 위키 사용자 제보 (${new Date(w.rev).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "numeric", minute: "2-digit" })} 고침)`
      : w.state === "wait" ? "이번 순환 보너스가 아직 위키에 없습니다 (보통 몇 시간 안에 올라옵니다)." : "보너스 정보를 받지 못했습니다.";
  }
  function vdListHtml(keys, w) {  // vdMark·esc 는 PC·휴대폰이 따로 (이름·마스터리 = 컬렉션)
    const pill = (x) => (x.m === "todo" ? ` <span class="pill prog">마스터 안 함</span>` : x.m === "prog" ? ` <span class="pill prog">랭크 ${x.rank ?? 0}</span>`
      : x.m === "done" ? ` <span class="pill done">✔</span>` : "");
    return `<div class="circ-list">${keys.map((k) => {
      const x = vdMark(k), b = w.by[k], hot = !!b && b.pct >= VD_HOT;
      const bonus = b ? ` <span class="pill ${hot ? "inc2" : "vd"}">${hot ? "★ " : ""}${esc(b.el)} ${b.pct}%</span>` : "";
      return `<span class="circ-it${x.m === "todo" || x.m === "prog" ? " want" : ""}${hot ? " good2" : ""}">${esc(x.name)}${bonus}${pill(x)}</span>`;
    }).join("")}</div>`;
  }
  function vdBodyHtml(now, vendors) {
    const v = vdNow(now), cw = vdWiki(vendors, "coda", v.coda), tw = vdWiki(vendors, "tenet", v.tenet);
    const hot = v.coda.cur.filter((k) => cw.by[k]?.pct >= VD_HOT).length + v.tenet.cur.filter((k) => tw.by[k]?.pct >= VD_HOT).length;
    return { sub: hot ? `★ 보너스 50% 넘음 ${hot}개` : "",
      body: `<div class="circ-h">코다 무기 <span class="fine">· 라이브 심장 세포 10개 · 바뀌기까지 ${until(v.coda.expiry)}</span></div>${vdListHtml(v.coda.cur, cw)}
      <div class="fine">${vdNote(cw)}</div>
      <div class="fine">다음: ${v.coda.next.map((k) => esc(vdMark(k).name)).join(", ")}</div>
      <div class="circ-h">테넷 근접 무기 <span class="fine">· 에르고 글래스트 · 커럽티드 홀로키 40개 · 보너스 바뀌기까지 ${until(v.tenet.expiry)}</span></div>${vdListHtml(v.tenet.cur, tw)}
      <div class="fine">${vdNote(tw)}</div>
      <div class="fine">순서는 게임 자료로 계산한 것입니다. 게임과 다르면 신고해 주세요.</div>` };
  }
  // 두비리 아크리티스 이번 주 상품 (월드 acrithis = 위키 사용자 제보, PC vendors.acrithis_parse ↔ Edge Function world acParse) — 카탈리스트·리액터 강조
  // 새 3호 이번 주 집정관 샤드 (위키 Bird 3: 2022-09-12 부터 7일마다 청색 → 황색 → 적색, 월요일 00:00 UTC 바뀜)
  const WEEK_MS = 7 * 86400000, AC_START = Date.UTC(2015, 11, 21), B3_START = Date.UTC(2022, 8, 12);
  const B3_SHARDS = [["청색", "#3d7fd6"], ["황색", "#e3a72f"], ["적색", "#d6453d"]];
  function b3Week(now) {
    const i = Math.floor((now - B3_START) / WEEK_MS), k = ((i % 3) + 3) % 3;
    return { cur: B3_SHARDS[k], next: B3_SHARDS[(k + 1) % 3], expiry: B3_START + (i + 1) * WEEK_MS };
  }
  function acBodyHtml(now, a) {
    const start = AC_START + Math.floor((now - AC_START) / WEEK_MS) * WEEK_MS, expiry = start + WEEK_MS;
    const ok = !!a && typeof a === "object" && a.start === start && Array.isArray(a.items) && a.items.length > 0;
    const items = ok ? a.items.filter((x) => x && typeof x.name === "string") : [];
    const good = items.some((x) => x.good === true);
    const body = !a || typeof a !== "object" ? `<div class="fine">아크리티스 정보를 받지 못했습니다.</div>`
      : !ok ? `<div class="fine">이번 주 상품이 아직 위키에 없습니다 (보통 월요일 안에 올라옵니다).</div>`
      : `<div class="circ-list">${items.map((x) => `<span class="circ-it${x.good === true ? " good2" : ""}">${x.good === true ? "★ " : ""}${esc(x.name)} <span class="pill ${x.good === true ? "inc2" : "vd"}">파토스 고정쇠 ${Number(x.cost) || 0}</span></span>`).join("")}</div>
        <div class="fine">위키 사용자 제보 (${new Date(a.obs).toLocaleDateString("ko-KR", { month: "long", day: "numeric", timeZone: "UTC" })} 기준) · 매주 5개가 바뀝니다.</div>`;
    return { sub: `바뀌기까지 ${until(expiry)}${good ? " · ★ 카탈리스트·리액터" : ""}`, body };
  }
  // 디센디아 이번 주 층별 보상 (월드 descendia = 위키 사용자 제보, PC vendors.descendia_parse ↔ Edge Function world dsParse) — 좋은 보상 강조
  function dsItem(x) {
    if (!x || typeof x.name !== "string") return `<span class="fine">제보 전</span>`;
    const n = Number(x.n) > 1 ? ` ×${Number(x.n).toLocaleString("ko-KR")}` : "";
    return x.good === true ? `<span class="pill inc2">★ ${esc(x.name)}${n}</span>` : `${esc(x.name)}${n}`;
  }
  function dsBodyHtml(now, d) {
    const start = AC_START + Math.floor((now - AC_START) / WEEK_MS) * WEEK_MS, expiry = start + WEEK_MS;
    const ok = !!d && typeof d === "object" && d.start === start && Array.isArray(d.floors) && d.floors.length > 0;
    const floors = ok ? d.floors.filter((f) => f && Number.isInteger(f.f)) : [];
    const good = floors.filter((f) => (f.n && f.n.good === true) || (f.s && f.s.good === true)).length;
    const body = !d || typeof d !== "object" ? `<div class="fine">디센디아 정보를 받지 못했습니다.</div>`
      : !ok ? `<div class="fine">이번 주 보상이 아직 위키에 없습니다 (보통 월요일 안에 올라옵니다).</div>`
      : `<div class="ds-list"><div class="ds-row ds-head"><span>층</span><span>일반</span><span>강철의 길</span></div>${floors.map((f) => `<div class="ds-row${(f.n && f.n.good === true) || (f.s && f.s.good === true) ? " good2" : ""}"><b>${f.f}층</b><span>${dsItem(f.n)}</span><span>${dsItem(f.s)}</span></div>`).join("")}</div>
        <div class="fine">위키 사용자 제보 (${new Date(d.obs).toLocaleDateString("ko-KR", { month: "long", day: "numeric", timeZone: "UTC" })} 주) · 보상은 층마다 주에 한 번 · 21층 로스는 깰 때마다 우리엘·빈퀴부스 부품도 나옵니다.</div>`;
    return { sub: `바뀌기까지 ${until(expiry)}${good ? ` · ★ 좋은 보상 ${good}층` : ""}`, body };
  }
  // ---- 성유물 추천·테신 끝

  // 성유물 추천 (가장 비싼 부품 값 순, WFInfo 시세 — 서버 /api/relicpicks 가 1시간 기억) — 휴대폰 docs/app.js 성유물 추천 칸과 같게
  const RP = { d: null, at: 0, loading: false, tier: store.get("wfms.rpTier") || "all", vaulted: store.get("wfms.rpVault") === "1", open: "", more: 0 };
  async function loadRelicPicks(force = false) {
    if (RP.loading || (!force && RP.d?.ok && Date.now() - RP.at < 3600000)) return;
    RP.loading = true;
    try {
      RP.d = await api("/api/relicpicks");
    } catch {
      RP.d = { ok: false, message: "프로그램과 연결이 끊겼습니다." };
    }
    RP.at = Date.now();
    RP.loading = false;
    renderRelicPicks();
  }
  function renderRelicPicks() {
    const el = $("#rpPanel");
    if (!el) return;
    const d = RP.d;
    let body;
    if (!d) body = `<div class="muted-box">불러오는 중…</div>`;
    else if (!d.ok) body = `<div class="muted-box">${esc(d.message || "성유물 정보를 받지 못했습니다.")}</div>`;
    else {
      const all = rpPicks(d.relics, d.prices, d.parts, WORLD?.fissures, Date.now());
      const rows = all.filter((x) => (RP.vaulted || !x.vaulted) && (RP.tier === "all" || x.tier === RP.tier));
      const shown = rows.slice(0, 30 + RP.more);
      const chips = [["all", "전체"], ...RP_TIERS.map(([t, k]) => [t, k])].map(([t, k]) => `<button type="button" data-rpt="${t}" class="${RP.tier === t ? "on" : ""}">${k}</button>`).join("");
      body = `<div class="rp-bar"><div class="seg">${chips}</div>
          <label class="rp-vault"><input type="checkbox" id="rpVault" ${RP.vaulted ? "checked" : ""}> 볼트된 것도</label></div>
        ${d.prices ? "" : `<div class="muted-box">시세를 못 받았습니다. 잠시 뒤 다시 열어 주세요.</div>`}
        ${shown.length ? shown.map((x) => {
          const id = `${x.tier} ${x.name}`, open = RP.open === id;
          return `<div class="rp-row ${open ? "open" : ""}" data-rp="${esc(id)}">
            <span class="rp-name"><span class="fis-tier-mini t${x.n}">${esc(x.tierKo)}</span> <b>${esc(x.name)}</b>${x.vaulted ? ` <span class="tag">볼트</span>` : ""}</span>
            <span class="rp-best">${esc(x.best.ko)} <b>${rpPlat(x.best.p)}</b></span>
            <span class="rp-end"><span class="fine">기대값 ${rpPlat(x.ev)}</span>${x.fis ? ` <span class="pill inc1">지금 균열 ${x.fis}곳</span>` : ""}</span>
          </div>${open ? `<div class="rp-parts">${x.parts.map((p) => `<div class="rp-part ${p.r}"><span class="rp-r">${RP_RARITY[p.r][0]}</span><span>${esc(p.ko)}</span><span class="rp-p">${p.en === "Forma Blueprint" ? "" : rpPlat(p.p)}</span></div>`).join("")}</div>` : ""}`;
        }).join("") : `<div class="muted-box">${RP.vaulted ? "성유물이 없습니다." : "지금 파밍할 수 있는 성유물이 없습니다. '볼트된 것도'를 눌러 보세요."}</div>`}
        ${rows.length > shown.length ? `<button type="button" class="btn small" data-rpmore>더 보기 (${rows.length - shown.length}개)</button>` : ""}
        <div class="fine">가장 비싼 부품 값 순 · 시세 = WFInfo 하루 거래 평균${d.stale ? " (예전에 받은 것)" : ""} · 기대값 = 정제 안 하고 한 번 열 때 · 가진 성유물은 알 수 없습니다.</div>`;
    }
    el.innerHTML = panel("성유물 추천", "", body);
  }
  function onRelicPickClick(e) {
    const t = e.target.closest("[data-rpt]"), row = e.target.closest("[data-rp]");
    if (t) {
      RP.tier = t.dataset.rpt;
      RP.more = 0;
      store.set("wfms.rpTier", RP.tier);
    } else if (e.target.closest("[data-rpmore]")) RP.more += 30;
    else if (row) RP.open = RP.open === row.dataset.rp ? "" : row.dataset.rp;
    else return;
    renderRelicPicks();
  }

  // 강철의 길 상점(테신) 이번 주·다음 주 품목 — 휴대폰과 같은 tsWeek
  function renderTeshin() {
    const t = tsWeek(Date.now());
    const body = `<div class="big-line">이번 주 <b>${esc(t.cur.ko)}</b> <span class="tag">스틸 에센스 ${t.cur.cost}</span></div>
      <div class="fine">다음 주: ${esc(t.next.ko)} (스틸 에센스 ${t.next.cost})</div>
      <details class="ts-all"><summary>8주 순서 보기</summary><ol class="ts-list">${t.list.map((x) => `<li class="${x.i === t.cur.i ? "on" : ""}">${esc(x.ko)} <span class="fine">${x.cost}</span></li>`).join("")}</ol></details>`;
    $("#teshinPanel").innerHTML = panel("강철의 길 상점 (테신)", `바뀌기까지 ${until(t.expiry)}`, body);
  }

  // 1999 달력 (이번 주 과제·보상·강화·생일, 날짜순) — 휴대폰 docs/app.js calHtml 과 같은 모양. 진행도·고른 것은 공식 자료에 없음
  const CAL_KIND = { c: ["과제", "cal-c"], r: ["보상", "cal-r"], u: ["강화", "cal-u"], p: ["생일", "cal-p"] };
  function calHtml(cal) {
    if (!cal || !Array.isArray(cal.days) || !cal.days.length) return `<div class="muted-box">1999 달력 정보가 없습니다.</div>`;
    return cal.days.map((d) => {
      const ev = Array.isArray(d.ev) ? d.ev : [];
      const kinds = [...new Set(ev.map((e) => e.t))];
      return `<div class="cal-row"><div class="cal-date">${esc(d.date || "")}</div><div>${kinds.map((k) => {
        const xs = ev.filter((e) => e.t === k), [label, cls] = CAL_KIND[k] || ["", ""];
        const pick = (k === "r" || k === "u") && xs.length > 1 ? ` <span class="fine">${xs.length}개 중 1개</span>` : "";
        return `<div class="cal-line"><span class="cal-k ${cls}">${label}</span>${pick}${xs.map((e) => `<div class="cal-it"><b>${esc(e.name)}</b>${e.desc ? ` <span class="fine">${esc(e.desc)}</span>` : ""}</div>`).join("")}</div>`;
      }).join("")}</div></div>`;
    }).join("") + `<div class="fine">내 진행도·고른 것은 게임에서 확인해 주세요. 강화 효과는 위키를 옮긴 것입니다.</div>`;
  }
  function renderCalendar() {
    const cal = WORLD.calendar && (!WORLD.calendar.expiry || WORLD.calendar.expiry > Date.now()) ? WORLD.calendar : null;
    $("#calPanel").innerHTML = panel(`1999 달력${cal?.season ? ` · ${esc(cal.season)}` : ""}`, cal?.expiry ? `바뀌기까지 ${until(cal.expiry)}` : "", calHtml(cal));
  }

  // 코다·테넷 무기 상인 (계산한 순서, vdNow) — 컬렉션 이름·내 마스터리 표시. 휴대폰 docs/app.js 와 같은 vdBodyHtml (공통 블록)
  function vdMark(key) {  // 게임 동기화 전이면 표시 안 함 (순환로와 같게)
    const r = (window.WF.items() || []).find((x) => x.key === key);
    const st = window.WF.state()?.synced ? r?.status : "";
    const m = st === "mastered" || st === "check40" ? "done" : st === "progress" ? "prog" : st === "none" ? "todo" : "";
    return { name: r ? r.ko || r.en : key, m, rank: r?.rank };
  }
  function renderVendors() {
    const r = vdBodyHtml(Date.now(), WORLD.vendors);
    $("#vendorPanel").innerHTML = panel("코다·테넷 무기 상인", r.sub, r.body);
  }
  window.addEventListener("wf-items", () => { if (WORLD) renderVendors(); });
  function renderDescendia() {  // 디센디아 이번 주 층별 보상 (공통 블록 dsBodyHtml)
    const r = dsBodyHtml(Date.now(), WORLD.descendia);
    $("#descendiaPanel").innerHTML = panel("디센디아 이번 주 보상", r.sub, r.body);
  }
  function renderAcrithis() {  // 아크리티스 이번 주 상품 (공통 블록 acBodyHtml)
    const r = acBodyHtml(Date.now(), WORLD.acrithis);
    $("#acrithisPanel").innerHTML = panel("아크리티스 이번 주 상품 (두비리)", r.sub, r.body);
  }

  // 두비리 순환로 이번 주 보상 (일반 = 워프레임 + 내 마스터리 표시, 강철의 길 = 인카논 제네시스 + 좋은 것 강조)
  function renderCircuit() {
    const c = WORLD.circuit, on = c && c.expiry > Date.now();
    let body = `<div class="muted-box">순환로 정보가 없습니다.</div>`;
    if (on) {
      const mark = (x) => (x.m === "todo" ? ` <span class="pill prog">마스터 안 함</span>` : x.m === "prog" ? ` <span class="pill prog">랭크 ${x.rank ?? 0}</span>`
        : x.m === "done" ? ` <span class="pill done">✔</span>` : "");
      const good = (x) => (x.g >= 2 ? ` <span class="pill inc2">강력 추천</span>` : x.g === 1 ? ` <span class="pill inc1">추천</span>` : "");
      body = `<div class="circ-h">일반 · 워프레임</div>
        <div class="circ-list">${(c.normal || []).map((x) => `<span class="circ-it ${x.m === "todo" || x.m === "prog" ? "want" : ""}">${esc(x.name)}${mark(x)}</span>`).join("")}</div>
        <div class="circ-h">강철의 길 · 인카논 제네시스 <span class="fine">(5·10단계에서 2개 고름)</span></div>
        <div class="circ-list">${(c.hard || []).map((x) => `<span class="circ-it ${x.g ? `good${x.g >= 2 ? 2 : 1}` : ""}">${x.o ? `<b class="circ-o">${x.o}순위</b> ` : ""}${esc(x.name)}${good(x)}</span>`).join("")}</div>
        <div class="fine">순위·추천은 2026 인카논 티어표 기준입니다.</div>`;
    }
    $("#circuitPanel").innerHTML = panel("두비리 순환로", on ? `바뀌기까지 ${until(c.expiry)}` : "", body);
  }

  function renderBaro() {
    const b = WORLD.baro;
    let body;
    if (!b) body = `<div class="muted-box">바로 키티어 정보가 없습니다.</div>`;
    else if (!b.active) {
      body = `<div class="big-line">${until(b.activation)} 뒤 도착 <span class="tag">${esc(b.location)}</span></div>
        <div class="fine">도착: ${esc(clock(b.activation))}</div>`;
    } else {
      // 컬렉션에 있는 것은 내 마스터리 표시 (서버 baro_marks — 마스터 안 한 것을 먼저 알려 줌)
      const todo = b.items.filter((i) => i.m === "todo" || i.m === "prog");
      const mark = (i) => (i.m === "todo" ? ` <span class="pill prog">마스터 안 함</span>` : i.m === "prog" ? ` <span class="pill prog">랭크 ${i.rank ?? 0}</span>`
        : i.m === "done" ? ` <span class="pill done">✔ 마스터</span>` : "");
      body = `<div class="big-line">지금 와 있습니다 · <b>${esc(b.location)}</b></div>
        ${b.items.some((i) => i.m) ? `<div class="baro-todo">${todo.length ? `마스터 안 한 것 <b>${todo.length}개</b>: ${todo.map((i) => esc(i.name)).join(", ")}` : "컬렉션에 있는 물건은 모두 마스터했습니다."}</div>` : ""}
        <table class="baro"><thead><tr><th>물건</th><th>두캇</th><th>크레딧</th></tr></thead><tbody>
        ${b.items.map((i) => `<tr class="${i.m === "todo" || i.m === "prog" ? "baro-want" : ""}"><td>${esc(i.name)}${mark(i)}</td><td>${i.ducats ?? ""}</td><td>${i.credits ? Number(i.credits).toLocaleString("ko-KR") : ""}</td></tr>`).join("")}
        </tbody></table>`;
    }
    $("#baroPanel").innerHTML = panel("바로 키티어", b?.active ? `떠나기까지 ${until(b.expiry)}` : "", body);
  }

  // 침공 (보상 중 무기 설계도·부품은 서버 invasion_marks 가 내 마스터리 표시) — 휴대폰 docs/app.js 침공 칸과 같게
  const markPill = (x) => (x.m === "todo" ? ` <span class="pill prog">마스터 안 함</span>` : x.m === "prog" ? ` <span class="pill prog">랭크 ${x.rank ?? 0}</span>`
    : x.m === "done" ? ` <span class="pill done">✔</span>` : "");
  function renderInvasions() {
    const list = Array.isArray(WORLD.invasions) ? WORLD.invasions : [];
    const rw = (xs) => xs.map((x) => `<span class="${x.m === "todo" || x.m === "prog" ? "inv-want" : ""}">${esc(x.name)}${x.n > 1 ? ` ×${x.n}` : ""}${markPill(x)}</span>`).join(", ");
    const want = list.flatMap((i) => [...(i.attR || []), ...(i.defR || [])]).filter((x) => x.m === "todo" || x.m === "prog");
    const body = list.length
      ? `${want.length ? `<div class="baro-todo">마스터 안 한 무기 부품: ${[...new Set(want.map((x) => x.name))].map(esc).join(", ")}</div>` : ""}
        ${list.map((i) => `<div class="inv-row">
          <div class="inv-node"><b>${esc(i.node)}</b></div>
          <div class="inv-bar"><span style="width:${i.pct}%"></span></div>
          <div class="inv-sides">
            <div>${esc(i.att)} <span class="fine">${i.pct}%</span>${(i.attR || []).length ? `<div class="reward">${rw(i.attR)}</div>` : ""}</div>
            <div class="inv-def">${esc(i.def)} <span class="fine">${100 - i.pct}%</span>${(i.defR || []).length ? `<div class="reward">${rw(i.defR)}</div>` : ""}</div>
          </div></div>`).join("")}`
      : `<div class="muted-box">지금은 침공이 없습니다.</div>`;
    $("#invPanel").innerHTML = panel("침공", list.length ? `${list.length}곳` : "", body);
  }

  // 나이트웨이브 과제 (진행도는 공식 자료에 없어서 목록만) — 휴대폰 docs/app.js 와 같게
  const NW_KIND = [["d", "일일"], ["w", "주간"], ["e", "엘리트 주간"]];
  function renderNightwave() {
    const nw = WORLD.nightwave, items = nw?.items || [];
    const body = items.length
      ? NW_KIND.map(([k, label]) => {
        const xs = items.filter((x) => x.kind === k);
        if (!xs.length) return "";
        return `<div class="circ-h">${label}${k !== "d" && xs[0].expiry ? ` <span class="fine">· 바뀌기까지 ${until(xs[0].expiry)}</span>` : ""}</div>
          ${xs.map((x) => `<div class="nw-row"><div><b>${esc(x.name)}</b>${x.desc ? `<div class="mod">${esc(x.desc)}</div>` : ""}</div>
            <div class="nw-end">${x.standing ? `<span class="tag">${Number(x.standing).toLocaleString("ko-KR")} 평판</span>` : ""}${k === "d" ? `<div class="fine">${until(x.expiry)}</div>` : ""}</div></div>`).join("")}`;
      }).join("") + `<div class="fine">진행도는 게임에서 확인해 주세요.</div>`
      : `<div class="muted-box">나이트웨이브 정보가 없습니다.</div>`;
    $("#nwPanel").innerHTML = panel("나이트웨이브", nw?.expiry ? `시즌 끝까지 ${until(nw.expiry)}` : "", body);
  }

  // 아르키메디아 (심층·템포럴): 미션마다 편차·위험, 엘리트에서 더해지는 위험, 개인 변수 — 이름에 마우스를 올리면 설명
  function renderArchimedea() {
    const list = Array.isArray(WORLD.archimedea) ? WORLD.archimedea : [];
    const chip = (x, cls = "") => `<span class="cq ${cls}" title="${esc(x.desc || "")}">${esc(x.name)}</span>`;
    const body = list.length
      ? list.map((a) => `<div class="arch-block">
          <div class="arch-h"><b>${a.kind === "lab" ? "심층 아르키메디아" : "템포럴 아르키메디아"}</b>${a.expiry ? ` <span class="fine">바뀌기까지 ${until(a.expiry)}</span>` : ""}</div>
          <ol class="stage-list">${(a.missions || []).map((m) => `<li><b>${esc(m.mission)}</b> <span class="tag">${esc(m.faction)}</span>
            <div class="cq-line"><span class="cq-k">편차</span>${chip(m.dev, "dev")}</div>
            <div class="cq-line"><span class="cq-k">위험</span>${(m.risks || []).map((x) => chip(x)).join("")}${(m.hard || []).length ? `<span class="cq-k">엘리트 +</span>${m.hard.map((x) => chip(x, "hard")).join("")}` : ""}</div></li>`).join("")}</ol>
          ${(a.vars || []).length ? `<div class="cq-line"><span class="cq-k">개인 변수</span>${a.vars.map((x) => chip(x)).join("")}</div>` : ""}
        </div>`).join("") + `<div class="fine">이름에 마우스를 올리면 설명이 보입니다.</div>`
      : `<div class="muted-box">아르키메디아 정보가 없습니다.</div>`;
    $("#archPanel").innerHTML = panel("아르키메디아", "", body);
  }

  // ================================================================== 리벤
  const WT = { Rifle: "소총", Shotgun: "산탄총", Pistol: "권총", "Dual Pistols": "쌍권총", Throwing: "투척", Bow: "활", Sniper: "저격총", Launcher: "발사기", Melee: "근접" };
  let WEAPONS = [];
  let SESSION = null;
  let INFO = null;
  let pickIdx = -1;
  let sessTimer = null;

  async function initRiven() {
    loaded.riven = true;
    const r = await api("/api/riven/weapons");
    WEAPONS = r.weapons || [];
    const q = $("#rivenQ");
    q.oninput = () => renderPick(q.value);
    q.onfocus = () => renderPick(q.value);
    q.onkeydown = (e) => {
      const items = $$("#rivenList .pick");
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        pickIdx = Math.max(0, Math.min(items.length - 1, pickIdx + (e.key === "ArrowDown" ? 1 : -1)));
        items.forEach((el, i) => el.classList.toggle("hl", i === pickIdx));
        items[pickIdx]?.scrollIntoView({ block: "nearest" });
      } else if (e.key === "Enter" && items.length) {
        e.preventDefault();
        chooseWeapon(items[Math.max(0, pickIdx)].dataset.name);
      } else if (e.key === "Escape") {
        $("#rivenList").hidden = true;
      }
    };
    $("#rivenList").onclick = (e) => { const el = e.target.closest(".pick"); if (el) chooseWeapon(el.dataset.name); };
    document.addEventListener("click", (e) => { if (!e.target.closest(".picker")) $("#rivenList").hidden = true; });
    $("#manualGo").onclick = manualGrade;
    $("#rivenRec").onclick = onRecClick;
    $("#rivenSplice").onclick = (e) => {  // 접합 목표: 하나만 (다시 누르면 끔)
      const c = e.target.closest("[data-splice]");
      if (c) saveSession({ splice: SESSION.splice === c.dataset.splice ? "" : c.dataset.splice });
    };
    $("#rivenRec").onchange = (e) => { if (e.target.id === "needSel") saveSession({ need: Number(e.target.value) }); };
    $("#planGrade").onchange = (e) => saveSession({ grade: Number(e.target.value) });
    $("#planCycles").onchange = (e) => saveSession({ cycles: Math.max(0, Math.floor(Number(e.target.value) || 0)) });
    $("#overlayPanel").onclick = onOverlayClick;
  }

  const norm = (s) => String(s || "").toLowerCase().replace(/[\s\-·'’]/g, "");
  function renderPick(text) {
    const n = norm(text);
    const list = (n ? WEAPONS.filter((w) => norm(w.ko).includes(n) || norm(w.name).includes(n)
      || (w.alias || []).some((a) => norm(a).includes(n))) : WEAPONS).slice(0, 40);
    pickIdx = -1;
    $("#rivenList").innerHTML = list.length
      ? list.map((w) => `<div class="pick" role="option" data-name="${esc(w.name)}"><b>${esc(w.ko)}</b><span>${esc(w.name)} · ${esc(WT[w.wtype] || w.wtype)}</span></div>`).join("")
      : `<div class="pick-empty">찾는 무기가 없습니다</div>`;
    $("#rivenList").hidden = false;
    $("#rivenQ").setAttribute("aria-expanded", "true");
  }

  async function chooseWeapon(name) {
    $("#rivenList").hidden = true;
    $("#rivenQ").value = "";
    SESSION = await api("/api/riven/session", { weapon: name });
    await loadInfo();
  }

  async function loadSession() {
    SESSION = await api("/api/riven/session");
    if (SESSION.weapon && (!INFO || INFO.weapon.name !== SESSION.weapon)) await loadInfo();
    else renderRiven();
    clearInterval(sessTimer);
    sessTimer = setInterval(async () => {
      if (view !== "riven") return;
      const before = JSON.stringify(SESSION?.last || null) + SESSION?.overlay + SESSION?.weapon;
      SESSION = await api("/api/riven/session");
      const after = JSON.stringify(SESSION?.last || null) + SESSION?.overlay + SESSION?.weapon;
      if (before !== after) {
        if (SESSION.weapon && INFO?.weapon.name !== SESSION.weapon) await loadInfo();
        else { renderOverlayPanel(); renderLast(); }
      }
    }, 2000);
  }

  async function loadInfo() {
    INFO = SESSION.weapon ? await api(`/api/riven/info?name=${encodeURIComponent(SESSION.weapon)}`) : null;
    if (INFO && !INFO.ok) INFO = null;
    renderRiven();
  }

  async function saveSession(change) {
    SESSION = await api("/api/riven/session", change);
    renderRec();
    renderLast();
  }

  // ------------------------------------------------------------------ 리벤 시세 (워프레임 마켓 리벤 경매, 누를 때만, 10분 기억)
  const POL_KO = { madurai: "마두라이", vazarin: "바자린", naramon: "나라몬", zenurik: "제누릭", unairu: "우나이루", penjaga: "펜자가", umbra: "움브라" };
  function rivenAttr(a) {
    const v = Math.abs(Number(a.v) || 0), sign = a.pos ? "+" : "-";
    const val = a.u === "percent" ? `${sign}${v}%` : a.u === "multiply" ? `×${v}` : a.u === "seconds" ? `${sign}${v}초` : `${sign}${v}`;
    return `<span class="ra ${a.pos ? "" : "neg"}">${esc(val)} ${esc(a.n || a.s)}</span>`;
  }
  // 게임 채팅에 붙여 넣을 귓속말 (워프레임 마켓 [구매] 메시지 모양) — 휴대폰 docs/app.js rvMsg 와 같게
  //   무기 이름은 마켓 slug 에서 (리벤은 기본 무기 이름으로 붙음: gotva_prime 이 아니라 gotva → Gotva)
  function rvMsg(r, x, weapon) {
    const up = (w) => w.charAt(0).toUpperCase() + w.slice(1);
    const wn = r.slug ? String(r.slug).split("_").filter(Boolean).map(up).join(" ") : weapon;
    const what = `"${[wn, up(String(x.name || ""))].filter(Boolean).join(" ")}" riven`;
    return `/w ${x.seller} Hi! I want to buy: ${what}${x.bid ? "" : ` for ${x.price} platinum`}. (warframe.market)`;
  }
  async function copyText(t) {
    try { await navigator.clipboard.writeText(t); } catch {
      const ta = document.createElement("textarea");
      ta.value = t; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
    }
  }
  function rivenPricesHtml(r, weapon) {
    const p = (v) => (v == null ? `<span class="fine">없음</span>` : `<b>${Number(v).toLocaleString("ko-KR")}</b>p`);
    const st = { ingame: "게임 중", online: "접속 중" };
    return `<h3>리벤 시세 <span class="h-note">워프레임 마켓 리벤 경매 · 싼 것 ${r.total}개 중 지금 접속 중 ${r.online}개</span></h3>
      <div class="d-box"><div class="rp-sum"><span>접속 중 최저 ${p(r.min)}</span><span>접속 중 중간값 ${p(r.median)}</span><span>0롤 최저 ${p(r.minUnrolled)}</span></div>
      ${r.list.length ? `<table class="rp-table"><tbody>${r.list.map((x) => `<tr>
        <td class="rp-p">${p(x.price)}${x.bid ? `<div class="fine">경매 시작가</div>` : ""}</td>
        <td><div class="rp-attrs">${x.attrs.map(rivenAttr).join("")}</div>
          <div class="fine">${esc(x.name)} · MR ${esc(x.mr ?? "?")} · 롤 ${x.rerolls}${x.polarity ? ` · ${esc(POL_KO[x.polarity] || x.polarity)}` : ""} · ${esc(x.seller)} ${st[x.status] ? `<span class="tag ok">${st[x.status]}</span>` : `<span class="fine">(접속 안 함)</span>`}</div></td>
        <td class="rp-act">${x.seller ? `<button class="btn small" type="button" data-rv-msg="${esc(rvMsg(r, x, weapon))}" title="판매자에게 보낼 귓속말을 복사합니다">메세지 복사</button>` : ""}
          <a class="linklike" href="${esc(r.auctionUrl + x.id)}" target="_blank" rel="noopener">마켓 ↗</a></td></tr>`).join("")}</tbody></table>` : `<div class="muted-box">지금 올라온 리벤이 없습니다.</div>`}
      <p class="fine">값은 즉시 구매가(없으면 경매 시작가)입니다. 0롤 = 한 번도 옵션을 안 바꾼 리벤. 사고팔기는 마켓에서 직접 합니다.
        [메세지 복사]를 누르고 게임 채팅에 붙여 넣으면 판매자에게 귓속말이 갑니다.
        <a class="linklike" href="${esc(r.url)}" target="_blank" rel="noopener">전체 경매 보기 ↗</a></p></div>`;
  }
  async function showRivenPrices(btn) {
    const box = $("#rivenPrices");
    if (!box) return;
    btn.disabled = true;
    btn.textContent = "불러오는 중…";
    const r = await api("/api/market/riven", { name: btn.dataset.rivenPrices }).catch(() => null);
    btn.disabled = false;
    btn.textContent = "리벤 시세 다시 보기";
    if (!r?.ok) { toast(esc(r?.message || "리벤 시세를 불러오지 못했습니다."), "warn"); return; }
    box.hidden = false;
    box.innerHTML = rivenPricesHtml(r, btn.dataset.rivenPrices);
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-riven-prices]");
    if (b) showRivenPrices(b);
    const m = e.target.closest("[data-rv-msg]");
    if (m) copyText(m.dataset.rvMsg).then(() => toast("메세지를 복사했습니다. 게임 채팅에 붙여 넣으세요 (Ctrl+V).", "ok"));
  });

  function renderRiven() {
    const wEl = $("#rivenWeapon");
    if (!INFO) {
      wEl.innerHTML = `<div class="muted-box">무기를 고르면 그 무기에 맞는 추천 옵션과 판정 기준이 나옵니다.</div>`;
      $("#rivenRec").hidden = true;
      $("#rivenSplice").hidden = true;
      $("#rivenPlan").hidden = true;
      $("#rivenManual").hidden = true;
    } else {
      const w = INFO.weapon;
      const rec = INFO.recommend;
      const pct = (v) => `${Math.round((v || 0) * 1000) / 10}%`;
      wEl.innerHTML = `<div class="r-name"><b>${esc(w.ko)}</b><span>${esc(w.name)}</span>
          <button class="btn small" type="button" data-riven-prices="${esc(w.name)}">리벤 시세 보기</button>
          <button class="btn small ghost" type="button" data-market="${esc(w.name)}" data-market-kind="riven" data-market-label="${esc(w.ko)}">마켓 리벤 경매 ↗</button></div>
        <div class="r-stats">
          <span class="tag">${esc(WT[w.wtype] || w.wtype)}</span>
          ${rec.crit ? `<span class="tag hot">치명타 무기</span>` : ""}${rec.status ? `<span class="tag hot">상태이상 무기</span>` : ""}
          <span>치명타 ${pct(w.cc)} · ${w.cd ? `${Math.round(w.cd * 10) / 10}배` : "-"}</span>
          <span>상태이상 ${pct(w.sc)}</span>
        </div>
        <div class="r-prices" id="rivenPrices" hidden></div>`;
      $("#rivenRec").hidden = false;
      $("#rivenSplice").hidden = !INFO.splices?.length;
      $("#rivenPlan").hidden = false;
      $("#rivenManual").hidden = false;
      renderRec();
      renderManualRows();
    }
    renderOverlayPanel();
    renderLast();
  }

  const stars = (n) => "★".repeat(n) + `<span class="off">${"★".repeat(3 - n)}</span>`;
  function renderRec() {
    if (!INFO) return;
    renderSplice();
    loadPlan();
    const rec = INFO.recommend;
    const t = new Set(SESSION.targets);
    const av = new Set(SESSION.avoid);
    const wt = new Set(SESSION.want || []);
    const need = SESSION.need || 0;
    const nT = SESSION.targets.length;
    const chips = (list, kind, set) => list.map((x) => `<button type="button" class="chip ${set && set.has(x.tag) ? "on" : ""} ${kind}" data-kind="${kind}" data-tag="${esc(x.tag)}" title="${esc(x.why)}">
        ${esc(x.label)} <span class="stars">${stars(x.stars)}</span></button>`).join("");
    $("#rivenRec").innerHTML = `
      <div class="panel-head"><h2>추천 옵션 <small>눌러서 목표로 고르기</small></h2></div>
      <div class="chips">${chips(rec.good, "target", t)}</div>
      <div class="need-line">
        ${nT ? `고른 목표 ${nT}개 중
          <select id="needSel">${[0, 1, 2, 3].filter((n) => n <= Math.min(3, nT)).map((n) => `<option value="${n}" ${n === need ? "selected" : ""}>${n === 0 ? `전부(${Math.min(3, nT)}개)` : `${n}개 이상`}</option>`).join("")}</select>
          나오면 <b>목표 달성</b>으로 알려 줍니다.` : `<span class="muted">목표를 고르면 판정 창에서 '목표 달성'을 알려 줍니다.</span>`}
      </div>
      <div class="sub-h">괜찮은 마이너스 <small>눌러서 고르면 마이너스가 그중 하나여야 목표 달성</small></div>
      <div class="chips">${chips(rec.okNeg, "want", wt)}</div>
      <div class="sub-h">피할 마이너스 <small>켜 둔 것이 나오면 경고합니다</small></div>
      <div class="chips">${chips(rec.badNeg, "avoid", av)}</div>`;
  }

  // 접합 목표: 게임의 [리벤 접합]은 정해진 두 옵션을 합쳐 다른 옵션 하나로 바꿈 → 그 두 옵션이 같이 나오면 판정에서 알려 줌
  function renderSplice() {
    if (!INFO?.splices?.length) return;
    const cur = INFO.splices.find((x) => x.tag === SESSION.splice);
    $("#rivenSplice").innerHTML = `
      <div class="panel-head"><h2>접합 목표 <small>정해진 두 옵션을 [리벤 접합]으로 합쳐 얻는 옵션</small></h2></div>
      <div class="chips">${INFO.splices.map((x) => `<button type="button" class="chip target ${x.tag === SESSION.splice ? "on" : ""}" data-splice="${esc(x.tag)}"
        title="${esc(x.recipes.map((r) => r.join(" + ")).join(" / "))}">${esc(x.label)}</button>`).join("")}</div>
      ${cur ? `<div class="splice-need"><b>${esc(cur.label)}</b> 재료: ${cur.recipes.map((r) => `<span class="sp-pair">${r.map(esc).join(" + ")}</span>`).join(" 또는 ")}
          <div class="fine">이 두 옵션이 한 리벤에 같이 나오면 판정 창이 '접합 목표!'로 알려 줍니다. 마이너스 옵션도 재료가 될 수 있습니다.
          접합 옵션 값은 두 재료 중 더 잘 뜬 쪽(범위 안 %)을 따르고, 접합한 자리에는 무작위 옵션이 하나 더 붙습니다.</div></div>`
        : `<p class="muted">고르면 그 옵션의 재료 두 가지를 알려 주고, 리벤을 돌리다 재료가 같이 나오면 알려 줍니다.</p>`}`;
  }

  // 순환 계산: 고른 목표·등급으로 평균 순환 횟수·쿠바와 잠금·접합 순서 (서버 riven_plan, 같은 입력이면 같은 결과)
  let planSeq = 0;
  const kuva = (n) => Math.round(n).toLocaleString("ko-KR");
  const times = (n) => (n < 10 ? (Math.round(n * 10) / 10).toLocaleString("ko-KR") : Math.round(n).toLocaleString("ko-KR"));
  async function loadPlan() {
    if (!INFO) return;
    $("#planGrade").value = String(SESSION.grade || 40);
    if (document.activeElement !== $("#planCycles")) $("#planCycles").value = String(SESSION.cycles || 0);
    const seq = ++planSeq;
    let r;
    try { r = await api("/api/riven/plan"); } catch (err) { r = { ok: false, message: "계산하지 못했습니다." }; }
    if (seq !== planSeq) return;
    const out = $("#planOut");
    if (!r.ok) {
      out.innerHTML = `<div class="muted-box" style="margin-top:10px">${esc(r.message || "")}</div>`;
      return;
    }
    const p90 = r.p90 || {};
    out.innerHTML = `
      <div class="plan-goal">목표: <b>${esc(r.goal)}</b></div>
      <div class="plan-sum">
        <span>평균 <b>${kuva(r.kuva)}</b>쿠바</span>
        <span>평균 <b>${times(r.cycles)}</b>번 돌림</span>
        ${p90.cycles != null ? `<span class="p90">10명 중 9명은 <b>${kuva(p90.cycles)}번</b>${p90.kuva != null ? `(<b>${kuva(p90.kuva)}</b>쿠바)` : ""} 안에 끝납니다.</span>` : ""}
      </div>
      <ol class="plan-steps">${r.steps.map((s) => `<li>${esc(s.text)}${s.locked ? `<span class="tag x2">비용 2배</span>` : ""}
        <span class="ps-num">평균 ${times(s.cycles)}번 · ${kuva(s.kuva)}쿠바</span></li>`).join("")}</ol>
      ${(r.others || []).map((o) => `<div class="plan-alt">${esc(o.label)} 평균 <b>${kuva(o.kuva)}</b>쿠바 (${times(o.cycles)}번)</div>`).join("")}
      ${r.excluded?.length ? `<div class="plan-alt">리벤에 그냥 뜨지 않아 계산에서 뺀 목표: ${r.excluded.map((e) => `${esc(e.label)}(${esc(e.why)})`).join(", ")}</div>` : ""}
      <p class="fine">도중에 목표가 다 뜨면 그 단계에서 바로 끝입니다(평균에 포함). 등급은 이 계산에만 씁니다 — 판정 창의 '목표 달성'은 등급을 보지 않습니다.
        ${esc(r.assume)} 마이너스는 잠그지 않고, 접합에는 쿠바가 들지 않는다고 봅니다.</p>`;
  }

  function onRecClick(e) {
    const c = e.target.closest(".chip");
    if (!c) return;
    const tag = c.dataset.tag;
    if (c.dataset.kind === "want") {  // 원하는 마이너스: 여러 개 (그중 하나면 됨)
      const w = new Set(SESSION.want || []);
      w.has(tag) ? w.delete(tag) : w.add(tag);
      return saveSession({ want: [...w] });
    }
    if (c.dataset.kind === "target") {
      const t = new Set(SESSION.targets);
      if (t.has(tag)) t.delete(tag);
      else { if (t.size >= 6) return toast("목표는 6개까지 고를 수 있습니다.", "warn"); t.add(tag); }
      saveSession({ targets: [...t] });
    } else {
      const a = new Set(SESSION.avoid);
      a.has(tag) ? a.delete(tag) : a.add(tag);
      saveSession({ avoid: [...a] });
    }
  }

  function renderManualRows() {
    const opts = [...INFO.options].sort((a, b) => a.label.localeCompare(b.label, "ko"));
    const sel = (i) => `<select data-i="${i}" class="m-tag"><option value="">${i < 3 ? `옵션 ${i + 1}` : "마이너스 (있으면)"}</option>
      ${opts.map((o) => `<option value="${esc(o.tag)}" data-f="${o.faction ? 1 : 0}" data-p="${o.pct ? 1 : 0}">${esc(o.label)}</option>`).join("")}</select>`;
    $("#manualRows").innerHTML = [0, 1, 2, 3].map((i) => `<div class="m-row">${sel(i)}
      <input class="m-val" data-i="${i}" inputmode="decimal" placeholder="${i < 3 ? "+123.4" : "-45.6"}" autocomplete="off"></div>`).join("");
    $("#manualRows").onchange = (e) => {
      if (!e.target.classList.contains("m-tag")) return;
      const o = e.target.selectedOptions[0];
      const inp = $(`.m-val[data-i="${e.target.dataset.i}"]`);
      inp.placeholder = o?.dataset.f === "1" ? (e.target.dataset.i === "3" ? "x0.77" : "x1.45") : (e.target.dataset.i === "3" ? "-45.6" : "+123.4");
    };
    $("#manualOut").innerHTML = "";
  }

  async function manualGrade() {
    const lines = [];
    for (let i = 0; i < 4; i++) {
      const tag = $(`.m-tag[data-i="${i}"]`).value;
      const raw = $(`.m-val[data-i="${i}"]`).value.trim();
      if (!tag && !raw) continue;
      if (!tag || !raw) return toast("옵션과 숫자를 같이 넣어 주세요.", "warn");
      const num = parseFloat(raw.replace(/[x×%\s]/gi, "").replace(",", ".").replace("−", "-"));
      if (Number.isNaN(num)) return toast(`'${esc(raw)}'는 숫자가 아닙니다.`, "warn");
      const isF = $(`.m-tag[data-i="${i}"]`).selectedOptions[0].dataset.f === "1";
      // 마이너스 칸은 부호를 안 넣어도 마이너스로 본다
      const value = isF ? Math.abs(num) : (i === 3 && !/^[+-]/.test(raw) ? -Math.abs(num) : num);
      lines.push({ tag, value });
    }
    if (lines.length < 2) return toast("옵션을 2개 이상 넣어 주세요.", "warn");
    const rank = $("#manualRank").value;
    const g = await api("/api/riven/grade", { lines, rank });
    $("#manualOut").innerHTML = gradeHtml(g);
  }

  function valText(r) {
    if (r.tag.includes("FactionDamage")) return `x${Number(r.value).toFixed(2)}`;
    const opt = INFO?.options.find((o) => o.tag === r.tag);
    const v = Number(r.value);
    return `${v > 0 ? "+" : ""}${v}${opt?.pct === false ? "" : "%"}`;
  }
  function rangeText(r) {
    if (!r.range) return "";
    const f = r.tag.includes("FactionDamage");
    const fmt = (x) => (f ? `x${(r.curse ? 1 - x : 1 + x).toFixed(2)}` : `${Math.round(x * 10) / 10}`);
    const [lo, hi] = r.curse && f ? [r.range[1], r.range[0]] : r.range;
    return `${fmt(lo)} ~ ${fmt(hi)}`;
  }
  const gClass = { 최상옵: "g-best", 상옵: "g-good", 중옵: "g-mid", 중하옵: "g-low", 하옵: "g-bad", "범위 밖": "g-low" };

  function gradeHtml(g, title = "") {
    if (!g) return "";
    if (!g.ok) return `<div class="grade-box bad">${title ? `<div class="gb-title">${esc(title)}</div>` : ""}${esc(g.message || "판정하지 못했습니다.")}</div>`;
    const rows = g.rows.map((r) => {
      if (r.error) return `<tr class="err"><td colspan="4">${esc(r.label)} — ${esc(r.error)}</td></tr>`;
      const mark = r.target ? `<span class="mk hit" title="목표">✓</span>` : r.wanted ? `<span class="mk hit" title="원하는 마이너스">✓</span>` : r.unwanted ? `<span class="mk bad" title="피할 마이너스">!</span>` : "";
      return `<tr class="${r.curse ? "curse" : ""}">
        <td>${mark}${r.curse ? "−" : "+"} ${esc(r.label)}${r.warn ? `<div class="warn-t">${esc(r.warn)}</div>` : ""}</td>
        <td class="num">${esc(valText(r))}<div class="rng">${esc(rangeText(r))}</div></td>
        <td class="pbar"><div class="bar"><i style="width:${r.pct}%"></i></div></td>
        <td><span class="g ${gClass[r.grade]}" ${r.approx ? `title="값이 작아서 게임 표시(소수 첫째 자리)로는 정확히 알기 어렵습니다"` : ""}>${r.approx ? "≈" : ""}${esc(r.grade)}${r.warn ? "" : ` ${r.pct}`}</span></td></tr>`;
    }).join("");
    return `<div class="grade-box ${g.goal ? "goal" : ""}">
      ${title ? `<div class="gb-title">${esc(title)}</div>` : ""}
      <div class="gb-meta">랭크 ${g.rank}${g.rankGuessed ? " (값으로 추정)" : ""} · 좋은 옵션 ${g.buffs}개${g.curse ? " + 마이너스" : ""}</div>
      ${g.note ? `<div class="gb-note">${esc(g.note)}</div>` : ""}
      <table class="grade-t"><tbody>${rows}</tbody></table>
      ${g.splices?.length ? `<div class="splices">${g.splices.map((s) => `<div class="sp-row ${s.target ? "hit" : ""}">${s.target ? "★ " : ""}접합 가능:
        ${esc(s.fromLabels.join(" + "))} → <b>${esc(s.label)} ${esc(s.text)}</b> <span class="g ${gClass[s.grade]}">${esc(s.grade)} ${s.pct}</span></div>`).join("")}</div>` : ""}
      ${g.verdict ? `<div class="verdict">${esc(g.verdict)}</div>` : ""}
    </div>`;
  }

  function renderOverlayPanel() {
    const s = SESSION || {};
    const ocrOk = s.ocr?.ok;
    $("#overlayPanel").innerHTML = `
      <div class="panel-head"><h2>게임 위 판정 창</h2></div>
      <ol class="mini-steps">
        <li>게임 설정 → 화면 → 화면 모드를 <b>테두리 없는 창</b>으로</li>
        <li>아래 <b>판정 창 띄우기</b> (무기·목표는 이 화면에서 고른 대로)</li>
        <li>리벤 순환 화면에서 <kbd>F9</kbd> → 옵션을 읽어 등급을 띄웁니다</li>
        <li>잘못 읽으면 판정 창의 <b>신고</b>를 두 번 → 읽은 화면·기록이 버그 신고에 올라갑니다</li>
      </ol>
      <div class="state-line ${ocrOk ? "ok" : "warn"}"><span class="dot"></span>${ocrOk ? "글자 인식 준비됨" : esc(s.ocr?.message || "확인 중…")}</div>
      ${s.overlay ? `<div class="state-line ${s.hotkey ? "ok" : "warn"}"><span class="dot"></span>${s.hotkey ? "판정 창 켜짐 · F9 단축키 사용 중" : "판정 창 켜짐 · F9 등록 실패 (창의 [읽기] 버튼을 쓰세요)"}</div>` : ""}
      <div class="btn-row">
        ${s.overlay
          ? `<button class="btn" type="button" data-act="close">판정 창 닫기</button>`
          : `<button class="btn primary" type="button" data-act="open" ${ocrOk ? "" : "disabled"}>판정 창 띄우기</button>`}
        <button class="btn ghost" type="button" data-act="folder">인식 기록 폴더</button>
        <button class="btn ghost" type="button" data-act="report" title="잘 안 읽혔을 때: 읽은 화면·기록을 zip으로 묶습니다">신고용 파일 만들기</button>
      </div>
      <p class="fine">화면에 보이는 글자만 읽습니다. 게임 파일이나 메모리는 건드리지 않고, 게임에 키 입력도 보내지 않습니다.</p>`;
  }

  async function onOverlayClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    if (b.dataset.act === "folder") return api("/api/open-folder", { sub: "ocr" });
    if (b.dataset.act === "report") return window.WF.openReport(`리벤 읽기가 이상합니다: ${SESSION?.weapon || ""}\n`);
    b.disabled = true;
    SESSION = await api(b.dataset.act === "open" ? "/api/overlay/open" : "/api/overlay/close", {});
    if (b.dataset.act === "open" && SESSION.overlay) toast("판정 창을 띄웠습니다. 게임으로 돌아가 리벤 순환 화면에서 F9를 누르세요.", "ok", 6000);
    renderOverlayPanel();
  }

  function renderLast() {
    const last = SESSION?.last;
    const el = $("#lastPanel");
    if (!last) { el.hidden = true; return; }
    el.hidden = false;
    const when = new Date(last.at * 1000).toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit", second: "2-digit" });
    const names = last.groups?.length === 2 ? ["현재 리벤", "새 옵션"] : (last.groups || []).map((_, i) => `리벤 ${i + 1}`);
    el.innerHTML = `<div class="panel-head"><h2>마지막 화면 판정</h2><span class="panel-sub">${when}</span></div>
      ${last.ok ? last.groups.map((g, i) => gradeHtml(g, names[i])).join("") : `<div class="grade-box bad">${esc(last.message)}</div>`}`;
  }

  // ================================================================== 숙제
  let CH = null;

  async function loadChores() {
    CH = await api("/api/chores");
    renderChores();
  }

  function choreDone(it) {
    if (it.cycle === "tickets") return it.mustUse === 0;
    return it.count >= it.max;
  }

  function renderBadge() {
    if (!CH) return;
    const n = CH.items.filter((it) => !it.graduated && !choreDone(it) && (it.cycle !== "hours")).length;
    const b = $("#choresBadge");
    b.hidden = !n;
    b.textContent = n;
  }

  // 항목이 원래 들어가는 칸
  function secOf(it) {
    if (it.cycle === "daily") return "daily";
    if (it.cycle === "hours") return "hours";
    return it.group === "exchange" ? "wex" : "wmi";
  }

  function choreRow(it, inSide = false) {
    let ctl;
    let info = it.note ? `<span class="note">${esc(it.note)}</span>` : "";
    if (it.cycle === "tickets") {
      ctl = `<div class="counter"><button type="button" data-act="bump" data-d="-1" ${it.left <= 0 ? "disabled" : ""} title="한 장 썼습니다">−</button>
        <span class="cnt"><b>${it.left}</b>/${it.cap}</span><button type="button" data-act="bump" data-d="1" ${it.left >= it.cap ? "disabled" : ""} title="개수 바로잡기">+</button></div>`;
      const msg = !it.calibrated
        ? `<span class="hint warn">처음 한 번은 게임에 보이는 입장권 개수로 맞춰 주세요</span>`
        : it.mustUse
          ? `<span class="hint warn">다음 초기화 전에 ${it.mustUse}장은 써야 안 버려집니다</span>`
          : `<span class="hint">다음 주에 +${it.perWeek}장 (최대 ${it.cap}장)</span>`;
      info = `<span class="note">입장권${it.note ? ` · ${esc(it.note)}` : ""}</span>${msg}`;
    } else if (it.max > 1) {
      ctl = `<div class="counter"><button type="button" data-act="bump" data-d="-1" ${it.count <= 0 ? "disabled" : ""}>−</button>
        <span class="cnt"><b>${it.count}</b>/${it.max}</span><button type="button" data-act="bump" data-d="1" ${it.count >= it.max ? "disabled" : ""}>+</button></div>`;
    } else {
      ctl = `<button type="button" class="chk ${it.count ? "on" : ""}" data-act="toggle" aria-pressed="${it.count ? "true" : "false"}" aria-label="${esc(it.name)} 완료"></button>`;
    }
    if (it.cycle === "hours") {
      info += it.count && it.readyAt
        ? `<span class="hint">다시 가능까지 ${until(it.readyAt)}</span>`
        : `<span class="hint ok">지금 가능 · ${it.hours}시간마다</span>`;
    }
    const grad = it.graduated
      ? `<button type="button" class="btn small ghost" data-act="ungrad">되돌리기</button>`
      : it.canGraduate ? `<button type="button" class="btn small ghost" data-act="grad" title="보상을 다 모았으면 목록에서 뺍니다">졸업</button>` : "";
    const cyc = { daily: "일일", weekly: "주간", hours: `${it.hours}시간`, tickets: "입장권" }[it.cycle] || "";
    const grip = it.graduated ? "" : `<span class="grip" data-grip title="끌어서 순서 바꾸기·오른쪽으로 옮기기" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="9" cy="6" r="1.4"/><circle cx="15" cy="6" r="1.4"/><circle cx="9" cy="12" r="1.4"/><circle cx="15" cy="12" r="1.4"/><circle cx="9" cy="18" r="1.4"/><circle cx="15" cy="18" r="1.4"/></svg></span>`;
    const done = choreDone(it) && !it.graduated && it.cycle !== "tickets";  // 입장권은 남아 있어도 '할 만큼 함'이라 줄 긋지 않음
    return `<div class="chore ${done ? "done" : ""} ${it.graduated ? "grad" : ""}" data-id="${esc(it.id)}" data-sec="${secOf(it)}">
      ${grip}${it.graduated ? `<span class="grad-badge">졸업</span>` : ctl}
      <div class="c-body"><div class="c-name">${esc(it.name)}${inSide ? ` <span class="tag cyc">${cyc}</span>` : ""}</div><div class="c-info">${info}</div></div>
      <div class="c-acts">${grad}<button type="button" class="icon-btn edit" data-act="edit" aria-label="편집">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg></button></div>
    </div>`;
  }

  function renderChores() {
    const items = CH.items;
    const active = items.filter((x) => !x.graduated);
    const main = active.filter((x) => x.col !== "side");
    const side = active.filter((x) => x.col === "side");
    const sections = [
      ["daily", "일일", "매일 오전 9시 초기화", main.filter((x) => secOf(x) === "daily")],
      ["hours", "시간마다", "체크한 때부터 시간을 세요", main.filter((x) => secOf(x) === "hours")],
      ["wex", "주간 교환", "월요일 오전 9시 초기화", main.filter((x) => secOf(x) === "wex")],
      ["wmi", "주간 미션", "월요일 오전 9시 초기화", main.filter((x) => secOf(x) === "wmi")],
    ];
    let html = sections.filter((s) => s[3].length).map(([key, t, sub, list]) => {
      const done = list.filter(choreDone).length;
      return `<section class="panel chore-sec"><div class="panel-head"><h2>${t} <small>${sub}</small></h2><span class="panel-sub">${done}/${list.length}</span></div>
        <div class="chore-list" data-list="${key}">${list.map((it) => choreRow(it)).join("")}</div></section>`;
    }).join("");
    const grads = items.filter((x) => x.graduated);
    if (grads.length) {
      html += `<details class="panel chore-sec grad-sec" ${store.get("wfms.gradOpen") === "1" ? "open" : ""}><summary><h2>졸업한 항목 <small>${grads.length}개 · 할 일에서 빠져 있습니다</small></h2></summary>
        ${grads.map((it) => choreRow(it)).join("")}</details>`;
    }
    if (!items.length) html = `<div class="muted-box">항목이 없습니다. [+ 항목 추가]로 넣거나 <button class="linklike" type="button" data-act="reset">기본 목록 되돌리기</button></div>`;
    else html += `<div class="fine center"><button class="linklike" type="button" data-act="reset">기본 목록으로 되돌리기</button></div>`;
    $("#choreLists").innerHTML = html;
    const sdone = side.filter(choreDone).length;
    $("#choreSide").innerHTML = `<div class="panel-head"><h2>자주 보는 숙제</h2><span class="panel-sub">${side.length ? `${sdone}/${side.length}` : ""}</span></div>
      <div class="chore-list" data-list="side">${side.map((it) => choreRow(it, true)).join("")}</div>
      <div class="fine side-hint">${side.length ? "왼쪽 숙제의 점 6개(⋮⋮)를 끌어다 놓으면 여기로 옮겨집니다." : "왼쪽 숙제의 점 6개(⋮⋮)를 끌어다 여기에 놓으면 따로 모아 볼 수 있습니다."}</div>`;
    const sm = CH.summary;
    $("#choresSummary").textContent = `일일 ${sm.daily.done}/${sm.daily.total} · 주간 ${sm.weekly.done + sm.tickets.done}/${sm.weekly.total + sm.tickets.total}`;
    $("#resetLine").innerHTML = `<span>일일 초기화 <b>${esc(clock(CH.reset.daily))}</b> (${until(CH.reset.daily)} 뒤)</span>
      <span>주간 초기화 <b>${esc(clock(CH.reset.weekly))}</b> (${until(CH.reset.weekly)} 뒤)</span>`;
    renderPulses();
    renderBadge();
    tick();
  }

  // ------------------------------------------------------------------ 숙제 끌어서 옮기기
  let dragEl = null;
  const dropLine = document.createElement("div");
  dropLine.className = "drop-line";

  function canDrop(row, list) {
    const target = list.dataset.list;
    const fromSide = !!row.closest('[data-list="side"]');
    if (target === "side") return true;                // 어디서든 오른쪽으로
    if (fromSide) return true;                         // 오른쪽 → 왼쪽(원래 칸으로 돌아감)
    return row.dataset.sec === target;                 // 왼쪽 안에서는 같은 칸끼리만
  }

  function bindDrag() {
    const roots = [$("#choreLists"), $("#choreSide")];
    roots.forEach((root) => {
      root.addEventListener("mousedown", (e) => {
        const g = e.target.closest("[data-grip]");
        if (g) g.closest(".chore").draggable = true;
      });
      root.addEventListener("dragstart", (e) => {
        const row = e.target.closest(".chore");
        if (!row || !row.draggable) return;
        dragEl = row;
        e.dataTransfer.effectAllowed = "move";
        try { e.dataTransfer.setData("text/plain", row.dataset.id); } catch { /* 무시 */ }
        setTimeout(() => row.classList.add("dragging"), 0);
        document.body.classList.add("chore-dragging");
      });
      root.addEventListener("dragend", () => {
        if (dragEl) { dragEl.classList.remove("dragging"); dragEl.draggable = false; }
        dragEl = null;
        dropLine.remove();
        document.body.classList.remove("chore-dragging");
        $$(".chore-list.drop-ok, .chore-list.drop-no").forEach((l) => l.classList.remove("drop-ok", "drop-no"));
      });
      root.addEventListener("dragover", (e) => {
        if (!dragEl) return;
        const list = e.target.closest(".chore-list");
        $$(".chore-list.drop-ok, .chore-list.drop-no").forEach((l) => l !== list && l.classList.remove("drop-ok", "drop-no"));
        if (!list) return;
        if (!canDrop(dragEl, list)) { list.classList.add("drop-no"); dropLine.remove(); return; }
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        list.classList.add("drop-ok");
        const rows = [...list.querySelectorAll(".chore:not(.dragging)")];
        const after = rows.find((r) => { const b = r.getBoundingClientRect(); return e.clientY < b.top + b.height / 2; });
        if (after) list.insertBefore(dropLine, after); else list.appendChild(dropLine);
      });
      root.addEventListener("drop", async (e) => {
        if (!dragEl || !dropLine.parentElement) return;
        e.preventDefault();
        dropLine.replaceWith(dragEl);
        const order = [...$("#choreLists").querySelectorAll(".chore[data-id]"), ...$("#choreSide").querySelectorAll(".chore[data-id]")].map((r) => r.dataset.id);
        const side = [...$("#choreSide").querySelectorAll(".chore[data-id]")].map((r) => r.dataset.id);
        await choreAction("/api/chores/order", { order, side });
      });
    });
  }

  function renderPulses() {
    const p = CH.pulses;
    const pips = [];
    for (let i = 0; i < p.netracell; i++) pips.push("net");
    if (p.deepArchimedea) pips.push("deep", "deep");
    if (p.temporalArchimedea) pips.push("temp", "temp");
    while (pips.length < p.total) pips.push("");
    const L = p.left;
    const ideas = [];
    if (L > 0) ideas.push(`네트라셀 ${L}번`);
    if (L >= 2 && (p.canDeep || p.canTemporal)) ideas.push(`아르키메디아 1개 해금${L - 2 ? ` + 네트라셀 ${L - 2}번` : ""}`);
    if (L >= 4 && p.canDeep && p.canTemporal) ideas.push(`아르키메디아 둘 다${L - 4 ? ` + 네트라셀 ${L - 4}번` : ""}`);
    const arch = (key, doneKey, name, can) => `<div class="p-row">
      <div><b>${name}</b><div class="fine">해금할 때 펄스 2개</div></div>
      <div class="p-ctl">
        <button type="button" class="tog ${p[key] ? "on" : ""}" data-pulse="${key}" ${!p[key] && !can ? "disabled" : ""}><span class="box"></span>해금</button>
        <button type="button" class="tog ${p[doneKey] ? "on" : ""}" data-pulse="${doneKey}"><span class="box"></span>클리어</button>
      </div></div>`;
    $("#pulsePanel").innerHTML = `
      <div class="panel-head"><h2>탐색 펄스</h2><span class="panel-sub"><b>${L}</b>/${p.total} 남음</span></div>
      <div class="pips">${pips.map((c) => `<i class="${c}"></i>`).join("")}</div>
      <div class="pip-legend"><span><i class="net"></i>네트라셀</span><span><i class="deep"></i>딥 아르키메디아</span><span><i class="temp"></i>템포럴 아르키메디아</span></div>
      <div class="p-row">
        <div><b>네트라셀</b><div class="fine">끝낼 때 펄스 1개</div></div>
        <div class="counter"><button type="button" data-pulse="net-" ${p.netracell <= 0 ? "disabled" : ""}>−</button><span class="cnt"><b>${p.netracell}</b>번</span><button type="button" data-pulse="net+" ${L < 1 ? "disabled" : ""}>+</button></div>
      </div>
      ${arch("deepArchimedea", "deepDone", "딥 아르키메디아", p.canDeep)}
      ${arch("temporalArchimedea", "temporalDone", "템포럴 아르키메디아", p.canTemporal)}
      <div class="ideas">${L ? `남은 ${L}개로 할 수 있는 것<ul>${ideas.map((x) => `<li>${x}</li>`).join("")}</ul>` : "이번 주 펄스를 다 썼습니다. 월요일 오전 9시에 5개로 돌아옵니다."}</div>`;
  }

  async function choreAction(path, body) {
    const r = await api(path, body);
    if (r.ok === false) return toast(esc(r.message || "저장하지 못했습니다."), "warn");
    CH = r;
    renderChores();
  }

  function onChoreClick(e) {
    const pulse = e.target.closest("[data-pulse]");
    if (pulse) {
      const k = pulse.dataset.pulse;
      const p = CH.pulses;
      const change = k === "net+" ? { netracell: 1 } : k === "net-" ? { netracell: -1 } : { [k]: !p[k] };
      if (k === "deepArchimedea" && p.deepArchimedea) change.deepDone = false;
      if (k === "temporalArchimedea" && p.temporalArchimedea) change.temporalDone = false;
      return choreAction("/api/chores/pulses", change);
    }
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const row = b.closest(".chore");
    const id = row?.dataset.id;
    const it = CH.items.find((x) => x.id === id);
    switch (b.dataset.act) {
      case "toggle": return choreAction("/api/chores/bump", { id, delta: it.count ? -1 : 1 });
      case "bump": return choreAction("/api/chores/bump", { id, delta: Number(b.dataset.d) });
      case "grad": toast(`'${esc(it.name)}' 졸업! 할 일 목록에서 뺐습니다.`, "ok"); return choreAction("/api/chores/graduate", { id, on: true });
      case "ungrad": return choreAction("/api/chores/graduate", { id, on: false });
      case "edit": return openChoreForm(it);
      case "reset":
        if (b.dataset.armed) return choreAction("/api/chores/reset", {});
        b.dataset.armed = "1";
        b.textContent = "한 번 더 누르면 기본 목록으로 바뀝니다 (진행 기록도 지워집니다)";
        return undefined;
      default: return undefined;
    }
  }

  function openChoreForm(it) {
    const f = $("#choreForm");
    f.reset();
    const v = it || { cycle: "weekly", max: 1, hours: 8, perWeek: 3, cap: 6, group: "mission", canGraduate: false, note: "", name: "" };
    f.id.value = it?.id || "";
    f.name.value = v.name;
    f.cycle.value = v.cycle;
    f.max.value = v.max || 1;
    f.hours.value = v.hours || 8;
    f.perWeek.value = v.perWeek || 3;
    f.cap.value = v.cap || 6;
    f.group.value = v.group === "exchange" ? "exchange" : "mission";
    f.canGraduate.checked = !!v.canGraduate;
    f.side.checked = v.col === "side";
    f.note.value = v.note || "";
    $("#choreTitle").textContent = it ? "항목 편집" : "항목 추가";
    const del = $("#choreDelete");
    del.hidden = !it;
    del.textContent = "지우기";
    delete del.dataset.armed;
    syncCycleFields();
    showModal("#choreModal");
    setTimeout(() => f.name.focus(), 30);
  }
  function syncCycleFields() {
    const c = $("#choreForm").cycle.value;
    $$("#choreForm [data-for]").forEach((el) => (el.hidden = !el.dataset.for.split(" ").includes(c)));
  }

  // ================================================================== 새 버전
  async function checkUpdate() {
    let u;
    try { u = await api("/api/update"); } catch { return; }
    if (!u || !u.available) return;
    const bar = $("#updateBar");
    bar.hidden = false;
    bar.innerHTML = `<span>새 버전 <b>v${esc(u.latest)}</b>이 나왔습니다 (지금 v${esc(u.current)})</span>
      ${u.notes ? `<details><summary>바뀐 점</summary><pre>${esc(u.notes)}</pre></details>` : ""}
      <span class="spacer"></span>
      ${u.canInstall ? `<button class="btn primary small" type="button" id="updGo">업데이트</button>` : ""}
      <button class="btn small" type="button" id="updPage">${u.canInstall ? "다운로드 페이지" : "받으러 가기"}</button>`;
    $("#updPage").onclick = () => window.open(u.page, "_blank", "noopener");
    if (u.canInstall) $("#updGo").onclick = installUpdate;
  }

  async function installUpdate() {
    const bar = $("#updateBar");
    const r = await api("/api/update/install", {});
    if (!r.ok) return toast(esc(r.message), "warn");
    bar.innerHTML = `<span id="updMsg">새 버전을 받는 중…</span>`;
    const t = setInterval(async () => {
      let p;
      try { p = await api("/api/update/status"); } catch { p = { state: "restart" }; }
      const msg = $("#updMsg");
      if (p.state === "download" && p.total) msg.textContent = `새 버전을 받는 중… ${Math.round((p.done / p.total) * 100)}%`;
      else if (p.state === "prepare") msg.textContent = "설치 준비 중…";
      else if (p.state === "restart") {
        clearInterval(t);
        msg.textContent = "새 버전으로 다시 켜는 중입니다. 새 창이 뜨면 이 창은 닫아도 됩니다.";
        setTimeout(() => window.close(), 6000);
      } else if (p.state === "error") {
        clearInterval(t);
        msg.textContent = p.message || "업데이트하지 못했습니다.";
      }
    }, 600);
  }

  // ------------------------------------------------------------------ 시작
  function bind() {
    $$("#tabs button").forEach((b) => (b.onclick = () => setView(b.dataset.view)));
    $("#worldRefresh").onclick = () => loadWorld(true);
    $("#relicBox").onclick = onRelicClick;
    $("#rpPanel").onclick = onRelicPickClick;
    $("#rpPanel").onchange = (e) => {
      if (e.target.id !== "rpVault") return;
      RP.vaulted = e.target.checked;
      RP.more = 0;
      store.set("wfms.rpVault", RP.vaulted ? "1" : "0");
      renderRelicPicks();
    };
    $("#fissureSeg").onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      fisKind = b.dataset.v;
      store.set("wfms.fis", fisKind);
      renderFissures();
      tick();
    };
    $("#choreLists").onclick = onChoreClick;
    $("#choreLists").addEventListener("toggle", (e) => {
      if (e.target.classList?.contains("grad-sec")) store.set("wfms.gradOpen", e.target.open ? "1" : "0");
    }, true);
    $("#pulsePanel").onclick = onChoreClick;
    $("#choreSide").onclick = onChoreClick;
    bindDrag();
    $("#choreAdd").onclick = () => openChoreForm(null);
    $("#choreForm").cycle.onchange = syncCycleFields;
    $("#choreForm").onsubmit = async (e) => {
      e.preventDefault();
      const f = e.target;
      const body = {
        id: f.id.value || undefined, name: f.name.value.trim(), cycle: f.cycle.value, max: Number(f.max.value) || 1,
        hours: Number(f.hours.value) || 8, perWeek: Number(f.perWeek.value) || 3, cap: Number(f.cap.value) || 6,
        group: f.group.value, canGraduate: f.canGraduate.checked, note: f.note.value.trim(), col: f.side.checked ? "side" : "main",
      };
      if (!body.name) return;
      if (body.cycle === "tickets" && body.cap < body.perWeek) return toast("최대 보관은 매주 받는 장수보다 커야 합니다.", "warn");
      hideModals();
      await choreAction("/api/chores/upsert", body);
    };
    $("#choreDelete").onclick = async (e) => {
      const b = e.currentTarget;
      if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "한 번 더 누르면 지워집니다"; return; }
      const id = $("#choreForm").id.value;
      hideModals();
      await choreAction("/api/chores/remove", { id });
    };
  }

  bind();
  setInterval(tick, 1000);
  // 월드는 열려 있을 때 1분마다, 숙제는 5분마다 (초기화 시각이 지나면 저절로 0으로)
  setInterval(() => { if (view === "world" || WORLD?.error || (WORLD && !WORLD.ok)) loadWorld(false); }, 60000);
  window.addEventListener("wf-synced", () => { if (view === "chores") loadChores(); else api("/api/chores").then((r) => { CH = r; renderBadge(); }); });
  setInterval(() => { if (view === "chores") loadChores(); else api("/api/chores").then((r) => { CH = r; renderBadge(); }); }, 300000);
  api("/api/chores").then((r) => { CH = r; renderBadge(); }).catch(() => {});
  setTimeout(checkUpdate, 1500);
  setInterval(() => { if ($("#updateBar").hidden) checkUpdate(); }, 3600 * 1000);  // 켜 둔 동안에도 1시간마다
  const saved = store.get("wfms.view");
  if (saved && saved !== "collection" && (saved === "build" || $(`#view-${saved}`))) setView(saved);
})();
