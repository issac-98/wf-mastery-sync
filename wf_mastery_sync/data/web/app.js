"use strict";
(() => {
  const TOKEN = new URLSearchParams(location.search).get("t") || "";
  const SLOTS = [
    { id: "warframe", name: "워프레임" },
    { id: "primary", name: "주무기" },
    { id: "secondary", name: "보조무기" },
    { id: "melee", name: "근접무기" },
    { id: "companion", name: "동반자" },
    { id: "companion_weapon", name: "동반자 무기" },
    { id: "archwing", name: "아크윙" },
    { id: "archweapon", name: "아크윙 총기" },
    { id: "archmelee", name: "아크윙 근접" },  // 2.27.2부터 게임처럼 따로 (예전엔 archweapon 에 같이)
    { id: "amp", name: "앰프" },  // 2.34.0 조립 장비 (마스터리는 부품 하나로: 앰프 = 프리즘, 키트건 = 약실, 조우 = 타격부, K-드라이브 = 덱)
    { id: "kitgun", name: "키트건" },
    { id: "zaw", name: "조우" },
    { id: "kdrive", name: "K-드라이브" },
    { id: "necramech", name: "네크라메크" },
    { id: "exalted", name: "익절 무기" },  // 워프레임 고유 무기 (숙련도 없음)
    { id: "honoria", name: "아너리아" },  // 칭호 체크리스트 (서버 honoria.py, 열쇠 'honoria:<id>')
  ];
  const HON_GROUPS = ["마스터리 랭크", "도전 과제", "신디케이트", "로스 상점", "헌하우 상점", "포커스", "이벤트", "기타"];
  const honDone = (r) => !!(r.auto || r.owned);
  const GROUP_KO = { melee: "근접 모드", primary: "주무기 모드", secondary: "보조무기(권총) 모드", archgun: "아크건 모드" };
  const MAIN_SLOTS = new Set(["warframe", "primary", "secondary", "melee"]);
  const CATS = ["프라임", "인카논", "쿠바", "코다", "일반", "신규"];
  const TIER_ORDER = { "S+": 0, S: 1, A: 2, B: 3, C: 4, D: 5 };
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const ui = { slot: "warframe", status: "all", own: "all", cat: "all", hel: "all", sort: "default", q: "" };
  let STATE = null;
  let ITEMS = [];
  let byKey = new Map();
  let openKey = null;

  // ------------------------------------------------------------------ API
  async function api(path, body) {
    const opt = { headers: { "X-Token": TOKEN } };
    if (body !== undefined) {
      opt.method = "POST";
      opt.headers["Content-Type"] = "application/json";
      opt.body = JSON.stringify(body);
    }
    const res = await fetch(path, opt);
    return res.json();
  }

  function toast(html, kind = "", ms = 4200) {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.innerHTML = html;
    $("#toasts").appendChild(el);
    setTimeout(() => el.remove(), ms);
  }

  // ------------------------------------------------------------------ 상태
  function ago(sec) {
    const d = Math.max(0, Math.floor(Date.now() / 1000 - sec));
    if (d < 60) return "방금";
    if (d < 3600) return `${Math.floor(d / 60)}분 전`;
    if (d < 86400) return `${Math.floor(d / 3600)}시간 전`;
    return `${Math.floor(d / 86400)}일 전`;
  }

  function renderHeader() {
    const s = STATE;
    let line = "계정 연결 전";
    if (s.account.connected) {
      const name = s.lastSync?.name || s.account.nickname;
      const parts = [];
      parts.push(name ? esc(name) : `계정 ${esc(s.account.short)}`);
      if (s.lastSync?.mr) parts.push(`MR ${s.lastSync.mr}`);
      parts.push(s.lastSync ? `${ago(s.lastSync.time)} 동기화` : "아직 동기화 안 함");
      line = parts.join(" · ");
    }
    $("#accountLine").innerHTML = line;
    $("#menuFoot").textContent = `v${s.version} · 목록 ${s.catalog.date} (${s.catalog.source})`;
    const banner = $("#banner");
    const sync = $("#syncBtn");
    sync.classList.toggle("pulse", s.account.connected && !s.synced);
    if (!s.account.connected) {
      banner.hidden = false;
      banner.innerHTML = `<span>먼저 <b>계정 연결</b>을 해 주세요. 처음 한 번만 하면 됩니다.</span><button class="btn" type="button" id="bannerConnect">계정 연결</button>`;
      $("#bannerConnect").onclick = openConnect;
    } else if (!s.synced) {
      banner.hidden = false;
      banner.innerHTML = `<span>오른쪽 위 <b>동기화</b>를 누르면 마스터리 완료가 자동으로 채워집니다.</span>`;
    } else {
      banner.hidden = true;
    }
  }

  function renderStats() {
    renderMxp();
    const sum = STATE.summary;
    $("#stats").innerHTML = SLOTS.map(({ id, name }) => {
      const s = sum[id] || { total: 0, mastered: 0, owned: 0 };
      if (id === "honoria") {  // 아너리아: 얻은 수 (게임 기록 자동 + 직접 체크)
        const h = sum.honoria || { total: 0, done: 0 };
        const pct = h.total ? Math.round((h.done / h.total) * 100) : 0;
        return `<button type="button" class="stat ${ui.slot === id ? "on" : ""}" data-slot="${id}">
          <div class="stat-top"><span class="stat-name">${name}</span><span class="stat-pct">${pct}%</span></div>
          <div class="stat-sub">얻음 ${h.done} / ${h.total} · 칭호</div>
          <div class="bar ${pct === 100 ? "ok" : ""}"><i style="width:${pct}%"></i></div></button>`;
      }
      if (id === "exalted") {
        return `<button type="button" class="stat ${ui.slot === id ? "on" : ""}" data-slot="${id}">
          <div class="stat-top"><span class="stat-name">${name}</span><span class="stat-pct">${s.count || 0}개</span></div>
          <div class="stat-sub">워프레임 고유 무기 · 숙련도 없음</div><div class="bar"><i style="width:0%"></i></div></button>`;
      }
      const pct = s.total ? Math.round((s.mastered / s.total) * 100) : 0;
      return `<button type="button" class="stat ${ui.slot === id ? "on" : ""}" data-slot="${id}">
        <div class="stat-top"><span class="stat-name">${name}</span><span class="stat-pct">${STATE.synced ? pct + "%" : "–"}</span></div>
        <div class="stat-sub">마스터리 ${s.mastered} / ${s.total} · 보유 ${s.owned}</div>
        <div class="bar ${pct === 100 ? "ok" : ""}"><i style="width:${STATE.synced ? pct : 0}%"></i></div>
      </button>`;
    }).join("");
    $$(".stat").forEach((b) => (b.onclick = () => setSlot(b.dataset.slot)));
  }

  // ------------------------------------------------------------------ 다음 MR까지 (서버 mxp.py — 휴대폰 docs/app.js mxp… 와 같은 계산)
  const fmtN = (n) => Number(n || 0).toLocaleString("ko-KR");
  const mrLabel = (mr) => (mr > 30 ? `MR ${mr} (전설 ${mr - 30})` : `MR ${mr}`);
  function renderMxp() {
    const m = STATE?.mxp, box = $("#mxpBar");
    box.hidden = !m;
    if (!m) return;
    box.innerHTML = `<div class="mxp-top"><span><b>${mrLabel(m.mr)}</b> · 마스터리 XP ${fmtN(m.total)}</span>
        <span class="mxp-need">${m.need > 0 ? `다음 ${mrLabel(m.mr + 1)}까지 <b>${fmtN(m.need)}</b>` : "다음 랭크 시험을 볼 수 있습니다"}</span>
        <button class="btn small" type="button" id="mxpOpen">자세히 · 쉽게 채울 것</button></div>
      <div class="bar ${m.need > 0 ? "" : "ok"}"><i style="width:${m.need > 0 ? m.pct : 100}%"></i></div>`;
    $("#mxpOpen").onclick = openMxp;
  }
  async function openMxp() {
    $("#mxpBody").innerHTML = `<p class="muted">불러오는 중…</p>`;
    showModal("#mxpModal");
    const r = await api("/api/mxp");
    const m = r?.mxp;
    if (!m) { $("#mxpBody").innerHTML = `<p class="muted">게임 동기화를 하면 볼 수 있습니다.</p>`; return; }
    const p = m.parts, rec = { lv: [], get: [], hard: [], ...(m.rec || {}) };
    // 위에서부터 몇 개면 다음 랭크인지 (레벨만 올리면 되는 것 → 새로 얻을 것 순)
    let acc = 0, cnt = 0;
    for (const x of [...rec.lv, ...rec.get]) { if (acc >= m.need) break; acc += x.gain; cnt++; }
    const item = (x, extra) => `<li>${x.key.startsWith("kdrive:") ? `<span>${esc(x.name)}</span>`  // K-드라이브는 컬렉션에 없음
        : `<button type="button" class="linklike" data-mxp-key="${esc(x.key.replace(/:prime$/, ""))}">${esc(x.name)}</button>`}
        <span class="mxp-gain">+${fmtN(x.gain)}</span>${extra}</li>`;
    // 행성별 노드 진행도 (mxp.node_view): 초록 = 깬 노드, '강' 초록 = 강철의 길도 깸
    const planets = m.planets || [];
    const nd = planets.reduce((a, g) => a + g.done, 0), sd = planets.reduce((a, g) => a + g.steel, 0), nt = planets.reduce((a, g) => a + g.total, 0);
    const nodes = planets.map((g) => `<details><summary>${esc(g.planet || "기타")} · 노드 <b>${g.done}/${g.total}</b> · 강철의 길 <b>${g.steel}/${g.total}</b>${
        g.left + g.sleft ? ` <span class="mxp-gain">+${fmtN(g.left + g.sleft)}</span>` : ""}</summary>
        <div class="mxp-nodes">${g.nodes.map(([n, d, s]) => `<span class="mxp-node ${d ? "on" : ""}">${esc(n)}<i class="${s ? "on" : ""}" title="강철의 길">강</i></span>`).join("")}</div></details>`).join("");
    $("#mxpBody").innerHTML = `
      <div class="mxp-sum"><b>${mrLabel(m.mr)}</b> · 마스터리 XP ${fmtN(m.total)} ·
        ${m.need > 0 ? `다음 ${mrLabel(m.mr + 1)}(${fmtN(m.next)})까지 <b>${fmtN(m.need)}</b>` : "다음 랭크 시험을 볼 수 있습니다"}</div>
      <div class="mxp-parts">장비 ${fmtN(p.eq)} · 노드 해금 ${fmtN(p.sc)} · 강철의 길 ${fmtN(p.sp)} · 인트린직 ${fmtN(p.ir)}</div>
      ${m.need > 0 && cnt && acc >= m.need ? `<p class="mxp-hint">아래 '레벨만 올리면 되는 것'부터 차례로 <b>${cnt}개</b>를 마스터하면 다음 랭크에 닿습니다.</p>` : ""}
      <h3>레벨만 올리면 되는 것 <small>${rec.lv.length}개 · 경험치가 있거나 '보유' 체크한 것 (팔았으면 다시 구해야 합니다)</small></h3>
      <ul class="mxp-list">${rec.lv.slice(0, 40).map((x) => item(x, `<span class="muted">랭크 ${x.rank} / ${x.cap}</span>`)).join("") || `<li class="muted">없습니다.</li>`}</ul>
      <h3>새로 얻을 것 (쉬운 순) <small>${rec.get.length}개 · 설계도와 부품 중 가장 얻기 어려운 것 기준 · 크레딧 설계도 → 도장 연구 → 보스 암살·퀘스트·평판 상점 → 오래 걸림(현상금·로테이션 C·성유물·확률 10~20%) → 어려움(확률 10% 아래·기간 한정), 내 MR로 쓸 수 있는 것만</small></h3>
      <ul class="mxp-list">${rec.get.slice(0, 60).map((x) => item(x, `<span class="muted">${esc(x.how)}</span>`)).join("") || `<li class="muted">없습니다.</li>`}</ul>
      <h3>얻기 쉽지만 랭크 올리기 어려운 것 <small>${rec.hard.length}개 · 아크윙·아크윙 총기·아크윙 근접·K-드라이브 (가진 것 먼저)</small></h3>
      <ul class="mxp-list">${rec.hard.slice(0, 60).map((x) => item(x, `<span class="muted">${x.how ? esc(x.how) : `랭크 ${x.rank} / ${x.cap}`} · ${esc(x.why)}</span>`)).join("") || `<li class="muted">없습니다.</li>`}</ul>
      <h3>노드 해금·인트린직</h3>
      ${nt ? `<p>노드 해금 <b>${nd}/${nt}</b>${m.nodes.left ? ` · 안 깬 노드 ${m.nodes.left}곳 <span class="mxp-gain">+${fmtN(m.nodes.xp)}</span> (처음 완료하면 마스터리, 교차점은 1,000)` : " · 모두 깼습니다"}</p>
        <p>강철의 길 <b>${sd}/${nt}</b>${m.steel.left ? ` · 안 깬 노드 ${m.steel.left}곳 <span class="mxp-gain">+${fmtN(m.steel.xp)}</span>` : " · 모두 깼습니다"}</p>` : ""}
      ${m.intr.left ? `<p>인트린직(레일잭·드리프터) 남은 랭크 ${m.intr.left}개 <span class="mxp-gain">+${fmtN(m.intr.xp)}</span> (랭크당 1,500)</p>` : ""}
      ${nt ? `<p class="muted small mxp-legend">행성을 누르면 노드마다 봅니다. <span class="mxp-node on">깬 노드<i class="on">강</i></span> = 강철의 길까지 깸 ·
        <span class="mxp-node on">깬 노드<i>강</i></span> = 일반만 · <span class="mxp-node">안 깬 노드<i>강</i></span></p>${nodes}` : ""}
      <p class="muted small">추정치입니다. 공식 프로필의 장비 경험치·노드 완료·인트린직으로 계산합니다. 랭크 40 장비는 '40 찍음'으로 체크한 것만 40으로 세고,
        키트건·조우·앰프는 도금한 뒤 올린 랭크만 마스터리가 됩니다.</p>`;
    $$("#mxpBody [data-mxp-key]").forEach((b) => (b.onclick = () => { hideModals(); openDetail(b.dataset.mxpKey); }));
  }

  function setSlot(slot) {
    ui.slot = slot;
    ui.cat = "all";
    ui.hel = "all";
    renderStats();
    renderCatSelect();
    renderGrid();
  }

  function renderCatSelect() {
    const sel = $("#catSel");
    $("#helSel").hidden = ui.slot !== "warframe";  // 워프레임: 분류 대신 헬민스
    $("#helSel").value = ui.hel;
    if (ui.slot === "warframe") {
      sel.hidden = true;
      return;
    }
    sel.hidden = false;
    const present = new Set(ITEMS.filter((r) => r.slot === ui.slot && !r.founder).map((r) => r.category));
    sel.innerHTML = `<option value="all">분류: 전체</option>` +
      (ui.slot === "honoria" ? HON_GROUPS : CATS).filter((c) => present.has(c)).map((c) => `<option value="${c}" ${ui.cat === c ? "selected" : ""}>${c}</option>`).join("");
  }

  // ------------------------------------------------------------------ 목록
  function frameDone(r) {
    return r.base.status === "mastered" && (!r.prime || r.prime.status === "mastered");
  }
  function itemState(r) {
    if (r.slot === "honoria") return honDone(r) ? "done" : "todo";
    if (r.slot === "warframe") return frameDone(r) ? "done" : "todo";
    if (r.status === "mastered") return "done";
    if (r.status === "check40") return "check";
    if (r.status === "excluded" || r.status === "unknown" || r.status === "nomastery") return "other";
    return "todo";
  }
  function progressOf(r) {
    const m = r.slot === "warframe" ? r.base : r;
    if (!m || !m.maxRank) return 0;
    if (m.status === "mastered") return 1;
    return Math.min(1, (m.rank || 0) / m.maxRank);
  }

  // 검색어가 있으면 모든 탭에서 찾는다. 익절 무기는 워프레임 이름으로도 (예: '발키르' → 발키르 탈론즈)
  function baseRows() {
    const q = ui.q.trim().toLowerCase();
    const items = ITEMS.filter((r) => !r.founder);  // '파운더리 제외' (서버 library.hide_founder 가 표시)
    if (!q) return items.filter((r) => r.slot === ui.slot);
    return items.filter((r) => (r.ko || "").toLowerCase().includes(q) || r.en.toLowerCase().includes(q)
      || (r.alias || []).some((a) => a.toLowerCase().includes(q))
      || (r.frame && ((r.frame.ko || "").toLowerCase().includes(q) || (r.frame.en || "").toLowerCase().includes(q))));
  }
  // 워프레임 ↔ 고유 무기 바로 가기
  const frameLink = (r) => (r.frame?.key
    ? `<button type="button" class="linklike" data-goto="${esc(r.frame.key)}">${esc(r.frame.ko)}${r.frame.variant && r.frame.variant !== "기본" ? ` ${esc(r.frame.variant)}` : ""}</button>`
    : esc(r.frame?.ko || ""));

  function filtered() {
    let rows = baseRows();
    if (ui.status !== "all") rows = rows.filter((r) => itemState(r) === ui.status);
    const has = (r) => r.owned || r.auto || (r.slot === "warframe" && r.prime && r.primeOwned);  // 워프레임: 기본·프라임 중 하나라도, 아너리아: 자동 포함
    if (ui.own === "own") rows = rows.filter(has);
    if (ui.own === "not") rows = rows.filter((r) => !has(r));
    if (ui.hel !== "all" && !$("#helSel").hidden) rows = rows.filter((r) => r.slot !== "warframe" || !!r.helminth === (ui.hel === "yes"));
    if (ui.cat !== "all") rows = rows.filter((r) => r.category === ui.cat);
    const by = {
      name: (a, b) => (a.ko || a.en).localeCompare(b.ko || b.en, "ko"),
      tier: (a, b) => (TIER_ORDER[a.tier] ?? 9) - (TIER_ORDER[b.tier] ?? 9),
      mr: (a, b) => (a.mr ?? 99) - (b.mr ?? 99),
      rank: (a, b) => progressOf(b) - progressOf(a),
    }[ui.sort];
    if (by) rows = [...rows].sort(by);
    return rows;
  }

  function counts() {
    const rows = baseRows();
    const c = { all: rows.length, todo: 0, done: 0, check: 0 };
    rows.forEach((r) => { const s = itemState(r); if (s in c) c[s]++; });
    $$("#statusSeg button").forEach((b) => {
      const n = c[b.dataset.v];
      b.innerHTML = `${{ all: "전체", todo: "미완료", done: "완료", check: "확인 필요" }[b.dataset.v]}<span class="n">${n}</span>`;
      b.hidden = b.dataset.v === "check" && !n;
    });
  }

  function thumb(img, label, cls = "thumb") {
    const ch = esc((label || "?").trim().charAt(0));
    return img
      ? `<div class="${cls}"><img src="${esc(img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.replaceWith(document.createTextNode('${ch}'))"></div>`
      : `<div class="${cls}">${ch}</div>`;
  }

  // 다른 무기의 재료인데 그 무기를 아직 완료 안 했으면 '팔지 마세요'
  const pendingFor = (r) => (r.neededFor || []).filter((n) => !n.done);
  // 받침에 맞는 조사 ('은/는', '을/를', '이/가', '과/와'). 한글이 아니면 '은(는)' 처럼 둘 다
  function josa(word, pair) {
    const [a, b] = pair.split("/");
    const c = String(word || "").trim().slice(-1).charCodeAt(0);
    if (c >= 0xac00 && c <= 0xd7a3) return (c - 0xac00) % 28 ? a : b;
    return `${a}(${b})`;
  }
  function keepBadge(r) {
    const p = pendingFor(r);
    if (!p.length) return "";
    const names = p.map((n) => n.ko).join(", ");
    return `<span class="tag keep" title="${esc(names)} 만들 때 재료로 들어갑니다. 아직 완료하지 않았으니 팔지 마세요.">재료 · 팔지 마세요</span>`;
  }
  function ingredientHTML(r) {
    const p = pendingFor(r);
    const done = (r.neededFor || []).filter((n) => n.done);
    const needs = r.needs || [];
    if (!p.length && !done.length && !needs.length) return "";
    const link = (n) => `<button type="button" class="linklike" data-goto="${esc(n.key)}">${esc(n.ko)}</button>`;
    return `<div class="d-sec"><h3>다른 무기와의 관계</h3>
      ${p.length ? `<div class="d-box keep-box"><b>팔지 마세요</b> — ${p.map((n) => `${link(n)}${n.count > 1 ? ` (${n.count}개)` : ""}`).join(", ")} 만들 때 재료로 들어갑니다. 아직 완료(마스터리)하지 않았습니다.</div>` : ""}
      ${done.length ? `<div class="fine">${done.map(link).join(", ")}${josa(done[done.length - 1].ko, "은/는")} 이미 완료해서 이 무기를 재료로 남겨 둘 필요는 없습니다.</div>` : ""}
      ${needs.length ? `<div class="d-box">만들려면 이 무기가 필요합니다: ${needs.map((n) => `${link(n)}${n.count > 1 ? ` ${n.count}개` : ""}${n.owned ? " <span class=\"tag\">보유</span>" : ""}`).join(", ")}<div class="fine">완성하면 재료 무기는 없어집니다. 재료 무기를 먼저 마스터리해 두면 좋습니다.</div></div>` : ""}
    </div>`;
  }

  function statusPill(m, synced) {
    if (!m) return "";
    if (!synced) return `<span class="pill none">동기화 전</span>`;
    switch (m.status) {
      case "mastered": return `<span class="pill done">✔ 완료${m.manual40 ? " (직접)" : ""}</span>`;
      case "check40": return `<span class="pill check">30랭크 이상 · 40?</span>`;
      case "progress": return `<span class="pill prog">랭크 ${m.rank}/${m.maxRank}</span>`;
      case "excluded": return `<span class="pill none">대상 아님</span>`;
      case "nomastery": return `<span class="pill none">숙련도 없음</span>`;
      case "unknown": return `<span class="pill none">정보 없음</span>`;
      default: return `<span class="pill none">경험치 없음</span>`;
    }
  }

  function tog(key, field, on, label) {
    return `<span class="tog ${on ? "on" : ""}" role="checkbox" tabindex="0" aria-checked="${on}" data-key="${esc(key)}" data-field="${field}"><span class="box"></span>${label}</span>`;
  }

  // 랭크 40 무기: 자동으로 완료가 아니면 카드에서 바로 '40 찍음'을 누를 수 있게
  function r40Tog(r) {
    if (r.maxRank !== 40 || !STATE.synced) return "";
    if (r.status === "mastered" && !r.manual40) return "";
    if (!r.xp && !r.rank40Confirmed) return "";  // 한 번도 안 쓴 무기는 40일 수 없다
    return tog(r.key, "rank40", r.rank40Confirmed, "40 찍음").replace('class="tog', 'class="tog r40');
  }

  function tierBadge(t) {
    if (!t || t === "미평가") return "";
    const cls = t.startsWith("S") ? "S" : t.charAt(0);
    return `<span class="tier ${cls}">${esc(t)}</span>`;
  }

  function cardHTML(r) {
    const synced = STATE.synced;
    const state = itemState(r);
    if (r.slot === "warframe") {
      const row = (label, m) => {
        if (!m) return `<div class="frame-row"><span>${label}</span><span class="c-rank">없음</span><span></span></div>`;
        const pct = !synced ? 0 : m.status === "mastered" ? 100 : Math.round(((m.rank || 0) / m.maxRank) * 100);
        return `<div class="frame-row"><span>${label}</span><div class="bar ${pct === 100 ? "ok" : ""}"><i style="width:${pct}%"></i></div>${statusPill(m, synced)}</div>`;
      };
      return `<article class="card ${state === "done" && synced ? "done" : ""}" tabindex="0" data-key="${esc(r.key)}">
        ${thumb(r.base.image, r.ko || r.en)}
        <div>
          <div class="c-title"><span class="ko">${esc(r.ko || r.en)}</span>${r.new ? `<span class="tag new">신규</span>` : ""}</div>
          <div class="c-sub">${ui.q.trim() ? "워프레임 · " : ""}${esc(r.en)}${r.desc ? " · " + esc(r.desc) : ""}</div>
          <div class="frame-rows">${row("기본", r.base)}${row("프라임", r.prime)}</div>
          <div class="c-foot"><div class="toggles">${tog(r.key, "owned", r.owned, "보유")}${r.prime ? tog(r.key, "primeOwned", r.primeOwned, "프라임") : ""}${tog(r.key, "helminth", r.helminth, "헬민스")}</div></div>
        </div>
      </article>`;
    }
    if (r.slot === "honoria") {  // 카드를 누르면 '얻음' 체크 (게임 기록으로 자동 체크된 것은 그대로)
      const prog = r.need > 1 && r.prog != null && !r.auto ? `<span class="pill prog">진행 ${r.prog}/${r.need}</span>`
        : r.prog != null && !r.need && !r.auto ? `<span class="pill prog">진행 ${r.prog}</span>` : "";
      return `<article class="card hon ${honDone(r) ? "done" : ""}" tabindex="0" data-key="${esc(r.key)}">
        ${thumb(null, r.ko)}
        <div>
          <div class="c-title"><span class="ko">${esc(r.ko)}</span></div>
          <div class="c-sub">${ui.q.trim() ? "아너리아 · " : ""}${esc(r.en)} · ${esc(r.category)}</div>
          <div class="hon-how">${esc(r.how)}</div>
          <div class="c-foot">${r.auto ? `<span class="pill done" title="게임 동기화 기록으로 확인했습니다">✔ 게임 기록</span>` : prog}
            <div class="toggles">${r.auto ? "" : tog(r.key, "owned", r.owned, "얻음")}</div></div>
        </div>
      </article>`;
    }
    if (r.slot === "exalted") {
      return `<article class="card" tabindex="0" data-key="${esc(r.key)}">
        ${thumb(r.image, r.ko || r.en)}
        <div>
          <div class="c-title"><span class="ko">${esc(r.ko || r.en)}</span></div>
          <div class="c-sub">${ui.q.trim() ? "익절 무기 · " : ""}${esc(r.en)} · ${esc(r.wtype || "")}</div>
          <div class="c-foot"><span class="pill none">${r.group ? esc(GROUP_KO[r.group]) : esc(r.note || "모드 없음")}</span>
            <div class="toggles">${r.frame?.key ? `<span class="fine-inline">워프레임</span> ${frameLink(r)}` : esc(r.frame?.ko || "")}</div></div>
        </div>
      </article>`;
    }
    const pct = !synced ? 0 : r.status === "mastered" ? 100 : r.maxRank ? Math.round(((r.rank || 0) / r.maxRank) * 100) : 0;
    const slotName = ui.q.trim() ? SLOTS.find((s) => s.id === r.slot)?.name : "";
    const sub = [slotName, r.en, MAIN_SLOTS.has(r.slot) ? r.category : r.wtype || r.category, r.mr ? `MR ${r.mr}` : ""].filter(Boolean).map(esc).join(" · ");
    return `<article class="card ${state === "done" && synced ? "done" : ""}" tabindex="0" data-key="${esc(r.key)}">
      ${thumb(r.image, r.ko || r.en)}
      <div>
        <div class="c-title"><span class="ko">${esc(r.ko || r.en)}</span>${tierBadge(r.tier)}${r.new ? `<span class="tag new">신규</span>` : ""}${keepBadge(r)}</div>
        <div class="c-sub">${sub}</div>
        <div class="bar ${pct === 100 ? "ok" : ""}"><i style="width:${pct}%"></i></div>
        <div class="c-foot">${statusPill(r, synced)}<div class="toggles">${r40Tog(r)}${tog(r.key, "owned", r.owned, "보유")}</div></div>
      </div>
    </article>`;
  }

  function renderGrid() {
    counts();
    const rows = filtered();
    $("#grid").classList.toggle("frames", !ui.q.trim() && ui.slot === "warframe");
    $("#grid").innerHTML = rows.map(cardHTML).join("");
    $("#empty").hidden = rows.length > 0;
    $("#count").textContent = ui.q.trim() ? `전체에서 ${rows.length}개 찾음` : `${rows.length}개`;
  }

  // ------------------------------------------------------------------ 체크 토글
  async function toggleFlag(el) {
    const key = el.dataset.key;
    const field = el.dataset.field;
    const value = !el.classList.contains("on");
    const r = byKey.get(key);
    const res = await api("/api/flag", { key, field, value });
    if (!res.ok) return toast(esc(res.message || "저장하지 못했습니다."), "err");
    if (field === "rank40") {
      await reloadAll();
      if (value) toast(`<b>${esc(r ? r.ko || r.en : "")}</b> 랭크 40 완료로 표시했습니다.`, "ok", 2500);
    } else {
      if (r) r[field] = value;
      await refreshState();
      renderGrid();
    }
    if (openKey === key) openDetail(key, true);
  }

  // ------------------------------------------------------------------ 상세
  function srcTable(sources) {
    if (!sources.length) return `<div class="d-box">드롭 정보 없음</div>`;
    const live = sources.filter((s) => s.kind !== "relic" || s.available);
    const vault = sources.filter((s) => s.kind === "relic" && !s.available);
    const row = (s) => `<tr class="${s.kind === "relic" && !s.available ? "vault" : ""}">
      <td>${esc(s.where)}${s.kind === "relic" ? (s.available ? `<span class="badge live">지금 나옴</span>` : `<span class="badge vaulted">볼트</span>`) : ""}${s.note ? `<div class="src-note">${esc(s.note)}</div>` : ""}</td>
      <td class="r">${esc(s.rarity || "")}</td>
      <td class="p">${s.chance != null ? s.chance + "%" : ""}</td></tr>`;
    const shown = live.length ? live : vault.slice(0, 6);
    const hidden = live.length ? vault : vault.slice(6);
    return `<table class="src"><tbody>${shown.map(row).join("")}</tbody>
      ${hidden.length ? `<tbody hidden>${hidden.map(row).join("")}</tbody>` : ""}</table>
      ${hidden.length ? `<button type="button" class="more">볼트된 성유물 ${hidden.length}개 더 보기</button>` : ""}`;
  }

  // 제작 재료 (설계도 하나로 만드는 데 드는 부품·자원·크레딧)
  const num = (n) => Number(n).toLocaleString("ko-KR");
  function buildTime(sec) {
    if (!sec) return "";
    if (sec >= 86400 && sec % 86400 === 0) return `${sec / 86400}일`;
    if (sec >= 3600) return `${Math.round(sec / 360) / 10}시간`;
    return `${Math.max(1, Math.round(sec / 60))}분`;
  }
  function recipeHTML(rc, dropParts) {
    if (!rc || !(rc.parts || []).length) return "";
    const isPart = new Set((dropParts || []).map((p) => (p.en || "").toLowerCase()));
    const head = ["설계도", rc.credits ? `크레딧 ${num(rc.credits)}` : "", rc.time ? `제작 ${buildTime(rc.time)}` : ""].filter(Boolean).join(" · ");
    const rows = rc.parts.map((p) => {
      const comp = p.item || p.sub || isPart.has((p.en || "").toLowerCase());
      const name = p.item ? `<button type="button" class="linklike" data-goto="${esc(p.item)}">${esc(p.ko)}</button>` : esc(p.ko);
      const sub = p.sub ? `<div class="rc-sub">${p.sub.map(([k, n]) => `${esc(k)} ${num(n)}`).join(" · ")}${p.subCredits ? ` · 크레딧 ${num(p.subCredits)}` : ""}</div>` : "";
      return `<li class="${comp ? "comp" : "res"}"><div class="rc-main"><span class="rc-name">${name}</span>
        ${comp && p.n > 1 ? `<span class="tag multi">${p.n}개 필요</span>` : `<span class="rc-n">×${num(p.n)}</span>`}</div>${sub}</li>`;
    }).join("");
    return `<div class="d-sec"><h3>제작 재료 <span class="h-note">${esc(head)}</span></h3><div class="d-box"><ul class="recipe">${rows}</ul></div></div>`;
  }

  function acqHTML(d) {
    const need = {}, official = {};  // 부품 개수, 게임 공식 부품 이름 (제작 재료와 같은 이름으로)
    for (const p of d.recipe?.parts || []) if (p.en) { need[p.en.toLowerCase()] = p.n; official[p.en.toLowerCase()] = p.ko; }
    const parts = (d.parts || []).map((p) => {
      const live = p.sources.some((s) => s.kind !== "relic" || s.available);
      const top = p.sources[0];
      const meta = top ? `${esc(top.where)}${top.chance != null ? " " + top.chance + "%" : ""}${p.sources.length > 1 ? ` 외 ${p.sources.length - 1}곳` : ""}` : "";
      return `<details class="part" ${live && d.parts.length <= 4 ? "open" : ""}>
        <summary><span>${esc(official[(p.en || "").toLowerCase()] || p.name)}${need[(p.en || "").toLowerCase()] > 1 ? ` <span class="tag multi">${need[p.en.toLowerCase()]}개 필요</span>` : ""}</span><span class="meta">${meta}</span></summary>${srcTable(p.sources)}</details>`;
    }).join("");
    const direct = (d.direct || []).length
      ? `<details class="part" open><summary><span>완제품·설계도 받는 곳</span></summary>${srcTable(d.direct)}</details>` : "";
    return `<div class="d-sec"><h3>얻는 법</h3><div class="d-box"><ul class="how">${d.how.map((h) => `<li>${esc(h)}</li>`).join("")}</ul></div></div>
      ${recipeHTML(d.recipe, d.parts)}
      ${parts || direct ? `<div class="d-sec"><h3>부품별 드롭 위치·확률</h3>${direct}${parts}</div>` : ""}
      <div class="wiki-row">${d.wiki ? `<a class="btn" href="${esc(d.wiki)}" target="_blank" rel="noopener">위키에서 자세히 보기 ↗</a>` : ""}
        ${d.market === false ? "" : `<button class="btn" type="button" data-market="${esc(d.en)}">워프레임 마켓 ↗</button>
          <button class="btn" type="button" data-prices="${esc(JSON.stringify([d.en, ...(d.parts || []).map((p) => p.en).filter(Boolean)]))}">시세 보기</button>`}</div>
      <div class="d-sec mk-prices" hidden></div>`;
  }

  async function openDetail(key, keepTab) {
    const res = await api(`/api/item?key=${encodeURIComponent(key)}`);
    if (!res.ok) return toast(esc(res.message), "err");
    openKey = key;
    const r = res.item;
    const d = res.detail;
    const synced = STATE.synced;
    let body = "";
    if (r.slot === "warframe") {
      const tab = keepTab && $("#drawer").dataset.tab ? $("#drawer").dataset.tab : "base";
      const cur = tab === "prime" && d.prime ? d.prime : d.base;
      const m = tab === "prime" && r.prime ? r.prime : r.base;
      body = `<div class="d-head">${thumb(m.image, r.ko || r.en)}
          <div><div class="d-title">${esc(r.ko || r.en)}${tab === "prime" ? " 프라임" : ""}</div><div class="d-en">${esc(cur.en)}</div>
          <div class="d-tags">${statusPill(m, synced)}${m.vaulted ? `<span class="tag">볼트됨</span>` : ""}</div></div></div>
        ${r.desc ? `<div class="d-box d-desc">${esc(r.desc)}</div>` : ""}
        <div class="d-sec"><h3>내 체크</h3><div class="toggles">${tog(r.key, "owned", r.owned, "워프레임 보유")}${r.prime ? tog(r.key, "primeOwned", r.primeOwned, "프라임 보유") : ""}${tog(r.key, "helminth", r.helminth, "헬민스 흡수")}</div></div>
        ${r.exalted?.length ? `<div class="d-sec"><h3>고유 무기 (익절)</h3><div class="d-box">${r.exalted.map((x) => `<button type="button" class="linklike" data-goto="${esc(x.key)}">${esc(x.ko)}</button>`).join(", ")}</div></div>` : ""}
        ${d.prime ? `<div class="d-sec"><div class="tabs"><button type="button" data-tab="base" class="${tab === "base" ? "on" : ""}">기본</button><button type="button" data-tab="prime" class="${tab === "prime" ? "on" : ""}">프라임</button></div></div>` : ""}
        ${acqHTML(cur)}`;
      $("#drawer").dataset.tab = tab;
    } else if (r.slot === "exalted") {
      const kv = [["워프레임", frameLink(r)], ["무기 유형", esc(r.wtype)], ["모드", r.group ? esc(GROUP_KO[r.group]) : esc(r.note || "모드 없음")],
        ["숙련도", "없음 (워프레임 랭크를 따라갑니다)"]];
      body = `<div class="d-head">${thumb(r.image, r.ko || r.en)}
          <div><div class="d-title">${esc(r.ko || r.en)}</div><div class="d-en">${esc(r.en)}</div>
          <div class="d-tags">${statusPill(r, synced)}<span class="tag">익절 무기</span></div></div></div>
        <div class="d-sec"><h3>정보</h3><dl class="kv">${kv.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl></div>
        ${acqHTML(d.base)}`;
    } else {
      const kv = [
        ["분류", [r.category, r.family && r.family !== r.category ? r.family : ""].filter(Boolean).join(" · ")],
        [/weapon|primary|secondary|melee/.test(r.slot) ? "무기 유형" : "종류", r.wtype], ["인카논", r.incarnon], ["MR", r.mr], ["등급", r.tier ? `${r.tier}${r.tierSource ? " · " + r.tierSource : ""}` : ""],
        ["경험치", synced ? Number(r.xp || 0).toLocaleString() : ""],
      ].filter(([, v]) => v !== undefined && v !== null && v !== "");
      body = `<div class="d-head">${thumb(r.image, r.ko || r.en)}
          <div><div class="d-title">${esc(r.ko || r.en)}</div><div class="d-en">${esc(r.en)}</div>
          <div class="d-tags">${statusPill(r, synced)}${tierBadge(r.tier)}${r.vaulted ? `<span class="tag">볼트됨</span>` : ""}</div></div></div>
        <div class="d-sec"><h3>내 체크</h3><div class="toggles">${tog(r.key, "owned", r.owned, "보유")}
          ${r40Tog(r)}</div>
          ${r.maxRank === 40 ? `<p class="fine">프로필의 경험치는 최대 랭크를 찍은 뒤에도 계속 쌓여서, 30랭크까지만 정확히 알 수 있습니다. 31~40랭크는 게임에서 확인하고 '40 찍음'을 눌러 주세요. 카드에서 바로 눌러도 됩니다.</p>` : ""}</div>
        ${ingredientHTML(r)}
        ${r.frame?.key ? `<div class="d-sec"><h3>워프레임 고유 무기</h3><div class="d-box">${frameLink(r)}의 고유 무기입니다.</div></div>` : ""}
        ${r.pair?.length ? `<div class="d-sec"><h3>${r.slot === "companion" ? "쓰는 무기" : "이 무기를 쓰는 동반자"}</h3><div class="d-box">${r.pair.map((x) => `<button type="button" class="linklike" data-goto="${esc(x.key)}">${esc(x.ko)}</button>`).join(", ")}</div></div>` : ""}
        <div class="d-sec"><h3>정보</h3><dl class="kv">${kv.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>
        ${acqHTML(d.base)}`;
    }
    $("#drawerBody").innerHTML = body;
    $("#drawerBody").dataset.key = key;
    document.dispatchEvent(new CustomEvent("wf:detail", { detail: r }));
    $$("#drawerBody .tabs button").forEach((b) => (b.onclick = () => { $("#drawer").dataset.tab = b.dataset.tab; openDetail(key, true); }));
    $$("#drawerBody .more").forEach((b) => (b.onclick = () => { b.previousElementSibling.querySelector("tbody[hidden]").hidden = false; b.remove(); }));
    if (!$("#drawer").classList.contains("open")) {
      $("#drawer").classList.add("open");
      $("#drawer").setAttribute("aria-hidden", "false");
      $("#scrim").hidden = false;
      $("#drawer").scrollTop = 0;
    }
  }
  function closeDetail() {
    openKey = null;
    $("#drawer").classList.remove("open");
    $("#drawer").setAttribute("aria-hidden", "true");
    $("#drawer").dataset.tab = "";
    $("#scrim").hidden = true;
  }

  // ------------------------------------------------------------------ 복사 감지 창
  let watchTimer = null;
  function stopWatch() { clearInterval(watchTimer); watchTimer = null; }

  function showModal(id) {
    $$(".modal").forEach((m) => (m.hidden = true));
    $(id).hidden = false;
  }
  function hideModals() {
    $$(".modal").forEach((m) => (m.hidden = true));
    stopWatch();
    if (loginTimer) { stopLoginPoll(); api("/api/login/stop", {}); }
  }

  function setWatch(el, text, kind = "") {
    el.className = `watch ${kind}`;
    el.innerHTML = `<span class="dot"></span><span>${esc(text)}</span>`;
  }

  async function startWatch(mode, watchEl, onDone) {
    stopWatch();
    setWatch(watchEl, mode === "account" ? "계정 번호를 기다리는 중…" : "복사하기를 기다리는 중…");
    await api("/api/clipboard/watch", {});
    watchTimer = setInterval(async () => {
      try {
        const r = await api(`/api/clipboard?mode=${mode}`);
        if (r.found) { stopWatch(); onDone(r); }
        else if (r.copied) cmdCopied();
        else if (r.hint) setWatch(watchEl, r.hint, "err");
        else if (r.message && r.ok === false) setWatch(watchEl, r.message, "err");
      } catch { /* 다음에 다시 */ }
    }, 1000);
  }

  let loginTimer = null;
  function stopLoginPoll() { clearInterval(loginTimer); loginTimer = null; }

  // 명령을 복사한 뒤 한참 연결이 안 되면 '붙여넣기 허용' 안내를 크게 보여 준다
  let pasteHintTimer = null;
  function cmdCopied() {
    setWatch($("#connectWatch"), "명령을 복사했습니다. 홈페이지 화면에서 F12 → 콘솔 → Ctrl+V → Enter 하세요.");
    $("#altConnect").open = true;
    clearTimeout(pasteHintTimer);
    pasteHintTimer = setTimeout(() => {
      if ($("#connectModal").hidden || STATE?.account?.connected) return;
      setWatch($("#connectWatch"), "붙여넣기가 막혔습니까? 콘솔 입력 칸에 '붙여넣기 허용'(영어면 allow pasting)을 직접 치고 Enter → 다시 Ctrl+V → Enter 하세요.", "err");
      $("#pasteWarn").classList.add("flash");
      $("#pasteWarn").scrollIntoView({ block: "nearest", behavior: "smooth" });
    }, 15000);
  }

  function openConnect() {
    $("#connectPaste").value = "";
    $("#connectLead").textContent = STATE.account.connected
      ? "다른 계정으로 바꾸거나 다시 연결할 때 씁니다. 워프레임 홈페이지에 로그인만 하면 됩니다."
      : "워프레임 홈페이지에 로그인만 하면 자동으로 연결됩니다.";
    showModal("#connectModal");
    // 다른 방법(콘솔 명령)으로 복사해도 알아채도록 클립보드도 같이 본다
    startWatch("account", $("#connectWatch"), connected).then(() =>
      setWatch($("#connectWatch"), "[로그인 창 열기]를 눌러 주세요"));
  }

  async function startLogin() {
    const r = await api("/api/login/start", {});
    if (!r.ok) {
      setWatch($("#connectWatch"), r.message, "err");
      $("#altConnect").open = true;
      return;
    }
    setWatch($("#connectWatch"), "로그인 창을 여는 중…");
    stopLoginPoll();
    loginTimer = setInterval(async () => {
      const st = await api("/api/login/status");
      if (st.state === "waiting") setWatch($("#connectWatch"), "새 창에서 로그인해 주세요. 로그인하면 자동으로 연결됩니다. (창이 안 보이면 작업 표시줄의 Edge·Chrome 아이콘을 눌러 보세요)");
      else if (st.state === "done" || (st.connected && st.state !== "waiting" && st.state !== "starting")) {
        stopLoginPoll(); stopWatch(); connected({});
      } else if (st.state === "closed" || st.state === "error") {
        stopLoginPoll();
        setWatch($("#connectWatch"), `${st.message} 다시 [로그인 창 열기]를 누르거나 아래 '다른 방법'을 써 주세요.`, "err");
      }
    }, 1000);
  }

  async function connected(res) {
    clearTimeout(pasteHintTimer);
    $("#pasteWarn").classList.remove("flash");
    if (loginTimer) api("/api/login/stop", {});  // 다른 방법으로 먼저 연결되면 로그인 창은 닫는다
    stopLoginPoll();
    setWatch($("#connectWatch"), "연결되었습니다!", "ok");
    setTimeout(hideModals, 600);
    toast(`<b>계정을 연결했습니다.</b> 이제 동기화를 누르면 마스터리가 채워집니다.`, "ok");
    await reloadAll();
    syncNow();
  }

  function openBrowserSync(message) {
    $("#browserPaste").value = "";
    $("#browserLead").textContent = `워프레임 서버에서 바로 받지 못했습니다${message ? ` (${message})` : ""}. 브라우저로 열어서 복사해 오면 됩니다.`;
    showModal("#browserModal");
    startWatch("profile", $("#browserWatch"), (res) => { hideModals(); afterSync(res); });
  }

  // ------------------------------------------------------------------ 동기화
  let syncing = false;
  async function syncNow(auto) {
    auto = auto === true;  // 켤 때 저절로 (실패해도 창을 띄우지 않음)
    if (syncing) return;
    if (!STATE.account.connected) return openConnect();
    syncing = true;
    const btn = $("#syncBtn");
    btn.disabled = true;
    btn.classList.add("busy");
    $("span", btn).textContent = "받는 중…";
    try {
      const res = await api("/api/sync", {});
      if (res.ok) await afterSync(res);
      else if (res.kind === "no_account") openConnect();
      else if (auto) return;
      else if (res.canBrowser) openBrowserSync(res.message);
      else toast(esc(res.message), "err", 6000);
    } catch (e) {
      if (!auto) toast("동기화 중 문제가 생겼습니다.", "err");
    } finally {
      syncing = false;
      btn.disabled = false;
      btn.classList.remove("busy");
      $("span", btn).textContent = "동기화";
    }
  }

  async function afterSync(res) {
    await reloadAll();
    if (!res.ok) return toast(esc(res.message), "err");
    if (res.source === "cache") {
      toast(`30분 안에 다시 눌러서 <b>방금 받은 정보</b>로 보여 드립니다. (서버 보호)`, "", 4500);
    } else if (res.first) {
      toast(`<b>동기화 완료!</b> 마스터리 완료 ${res.mastered}개를 불러왔습니다.`, "ok", 5000);
    } else if (res.newly.length) {
      const names = res.newly.slice(0, 6).map(esc).join(", ") + (res.newly.length > 6 ? ` 외 ${res.newly.length - 6}개` : "");
      toast(`<b>새로 마스터리 완료 ${res.newly.length}개</b> · ${names}`, "ok", 7000);
    } else {
      toast(`<b>동기화 완료.</b> 새로 완료된 항목은 없습니다.`, "ok");
    }
  }

  // ------------------------------------------------------------------ 메뉴
  function toggleMenu(show) {
    const m = $("#menu");
    m.hidden = show === undefined ? !m.hidden : !show;
    if (!m.hidden) renderSync();
  }
  // 여러 PC 체크 맞추기 상태 (메뉴 안 한 줄)
  async function renderSync() {
    let s;
    try { s = await api("/api/sync/status"); } catch { return; }
    const el = $("#menuSync");
    el.hidden = false;
    if (!s.enabled) { el.textContent = "체크 동기화 꺼짐 — 위에서 비밀번호를 정하면 켜집니다"; el.className = "menu-sync"; return; }
    const ago = s.lastOk ? Math.max(0, Math.round((Date.now() - s.lastOk) / 60000)) : null;
    el.className = `menu-sync ${s.state === "error" ? "err" : "on"}`;
    el.textContent = s.state === "error" ? `체크 동기화 오류: ${s.error}`
      : s.state === "syncing" ? "체크 동기화 중…" : `체크 동기화 켜짐 · ${ago === null ? "곧 맞춥니다" : ago < 1 ? "방금 맞춤" : `${ago}분 전 맞춤`}`;
  }
  async function menuAction(act) {
    toggleMenu(false);
    if (act === "connect") openConnect();
    if (act === "folder") api("/api/open-folder", {});
    if (act === "market") openMarket("home", "");
    if (act === "report") openReport();
    if (act === "news") openNews();
    if (act === "import") $("#importFile").click();
    if (act === "catalog") {
      toast("최신 목록을 받는 중… (몇 초 걸립니다)", "", 3000);
      const r = await api("/api/catalog/update", {});
      toast(esc(r.message), r.ok ? "ok" : "err", 5000);
      if (r.ok) await reloadAll();
    }
  }
  // 문제 신고용 파일 (zip) — 메뉴, 빌드·리벤 읽기 결과에서
  async function makeReport(note, mode = "post") {
    toast(mode === "post" ? "버그 신고를 올리는 중…" : "파일을 만드는 중…", "", 2500);
    const r = await api("/api/diag/report", { note, mode });
    if (!r.ok) { toast(esc(r.message || "신고를 만들지 못했습니다."), "err"); return false; }
    if (r.posted) {
      toast(`커뮤니티 <b>버그 신고</b> 게시판에 올렸습니다 (사진 ${r.images}장 · 기록 파일 ${r.files}개).`
        + (r.warnings?.length ? `<br>${r.warnings.map(esc).join("<br>")}` : ""), r.warnings?.length ? "warn" : "ok", 9000);
      window.WF.onReported?.(r.id);
      return true;
    }
    toast((r.postError ? `커뮤니티에 올리지 못해서 파일로 만들었습니다: ${esc(r.postError)}<br>` : "")
      + `<b>${esc(r.name)}</b> 파일을 만들었습니다 (${esc(r.folder)}).<br>탐색기에서 골라 둔 그 파일을 만든 사람에게 보내 주세요.`,
      r.postError ? "warn" : "ok", 15000);
    return true;
  }
  // direct: 창을 띄우지 않고 바로 (빌드 편집 창처럼 다른 창이 열려 있을 때)
  function openReport(note = "", direct = false) {
    if (direct) return makeReport(note);
    const f = $("#reportForm");
    f.note.value = note;
    showModal("#reportModal");
    f.onsubmit = async (e) => {
      e.preventDefault();
      $("#reportGo").disabled = true;
      const ok = await makeReport(f.note.value, "post");
      $("#reportGo").disabled = false;
      if (ok) hideModals();
    };
    $("#reportZip").onclick = async () => { if (await makeReport(f.note.value, "zip")) hideModals(); };
  }
  async function importExcel(file) {
    const buf = await file.arrayBuffer();
    let bin = "";
    const bytes = new Uint8Array(buf);
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    const r = await api("/api/import", { name: file.name, data: btoa(bin) });
    toast(esc(r.message), r.ok ? "ok" : "err", 5000);
    if (r.ok) await reloadAll();
  }

  // ------------------------------------------------------------------ 시작
  async function refreshState() {
    STATE = await api("/api/state");
    renderHeader();
    renderStats();
  }
  async function reloadAll() {
    const [st, items] = await Promise.all([api("/api/state"), api("/api/items")]);
    STATE = st;
    applyTheme(st.settings?.theme);
    // 아너리아는 따로 오지만 목록·검색·필터는 같이 쓰려고 행 모양을 맞춤 (slot·category)
    ITEMS = [...items.items, ...(items.honoria || []).map((h) => ({ ...h, slot: "honoria", category: h.group }))];
    byKey = new Map(ITEMS.map((r) => [r.key, r]));
    window.dispatchEvent(new Event("wf-items"));  // extra.js 코다·테넷 상인 이름·마스터리 다시 그림
    $("#founderChk").checked = !!st.settings?.founderOff;
    renderHeader();
    renderStats();
    renderCatSelect();
    renderGrid();
  }

  // ------------------------------------------------------------------ 화면 테마
  function applyTheme(t) {
    if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
    else delete document.documentElement.dataset.theme;
    $$("#themeSeg button").forEach((b) => b.classList.toggle("on", b.dataset.v === (t || "auto")));
  }

  function bind() {
    $("#themeSeg").addEventListener("click", async (e) => {
      e.stopPropagation();
      const b = e.target.closest("button");
      if (!b) return;
      applyTheme(b.dataset.v);
      const r = await api("/api/settings", { theme: b.dataset.v });
      if (r.ok && STATE) STATE.settings = r.settings;
    });
    $("#syncBtn").onclick = syncNow;
    $("#menuBtn").onclick = (e) => { e.stopPropagation(); toggleMenu(); };
    document.addEventListener("click", (e) => { if (!e.target.closest(".menu-wrap")) toggleMenu(false); });
    $$("#menu button").forEach((b) => (b.onclick = () => menuAction(b.dataset.act)));
    $("#importFile").onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) importExcel(f); };

    let t = null;
    $("#q").oninput = (e) => { clearTimeout(t); t = setTimeout(() => { ui.q = e.target.value; renderGrid(); }, 120); };
    $$("#statusSeg button").forEach((b) => (b.onclick = () => {
      ui.status = b.dataset.v;
      $$("#statusSeg button").forEach((x) => x.classList.toggle("on", x === b));
      renderGrid();
    }));
    $("#ownSel").onchange = (e) => { ui.own = e.target.value; renderGrid(); };
    $("#catSel").onchange = (e) => { ui.cat = e.target.value; renderGrid(); };
    $("#helSel").onchange = (e) => { ui.hel = e.target.value; renderGrid(); };  // 워프레임 헬민스 흡수 여부
    $("#sortSel").onchange = (e) => { ui.sort = e.target.value; renderGrid(); };
    $("#founderChk").onchange = async (e) => {  // 파운더리 제외: 컬렉션 합계·목록·친구 통계에서 뺌
      const r = await api("/api/settings", { founderOff: e.target.checked });
      if (!r.ok) { e.target.checked = !e.target.checked; return; }
      await reloadAll();
      window.dispatchEvent(new Event("wf-founder"));
    };

    const onToggle = (e) => {
      const el = e.target.closest(".tog");
      if (!el) return false;
      e.stopPropagation();
      toggleFlag(el);
      return true;
    };
    $("#grid").addEventListener("click", (e) => {
      if (onToggle(e)) return;
      if (e.target.closest("[data-goto]")) return;  // 카드 안의 바로 가기는 아래 문서 전체 처리에서
      const card = e.target.closest(".card");
      if (card?.classList.contains("hon")) { const t = $(".tog", card); if (t) toggleFlag(t); return; }  // 아너리아: 상세 없음
      if (card) openDetail(card.dataset.key);
    });
    $("#grid").addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      if (e.target.closest(".tog")) { e.preventDefault(); onToggle(e); return; }
      const card = e.target.closest(".card");
      if (card?.classList.contains("hon")) { e.preventDefault(); const t = $(".tog", card); if (t) toggleFlag(t); return; }
      if (card) { e.preventDefault(); openDetail(card.dataset.key); }
    });
    $("#drawerBody").addEventListener("click", onToggle);
    $("#drawerClose").onclick = closeDetail;
    $("#scrim").onclick = closeDetail;
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { if ($$(".modal").some((m) => !m.hidden)) hideModals(); else closeDetail(); }
    });

    $$("[data-close]").forEach((b) => (b.onclick = hideModals));
    $("#loginBtn").onclick = startLogin;
    $("#copyCmd").onclick = async () => {
      const cmd = STATE.consoleCommand;
      try {
        await navigator.clipboard.writeText(cmd);
      } catch {
        const ta = document.createElement("textarea");
        ta.value = cmd; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
      }
      $("#copyCmd").textContent = "복사했습니다 ✓";
      setTimeout(() => ($("#copyCmd").textContent = "명령 한 줄 복사"), 2500);
      cmdCopied();
    };
    $$("[data-open]").forEach((b) => (b.onclick = () => {
      const url = STATE.links[b.dataset.open];
      if (url) window.open(url, "_blank", "noopener");
    }));
    $("#connectPaste").addEventListener("paste", () => setTimeout(async () => {
      const r = await api("/api/account", { text: $("#connectPaste").value });
      if (r.ok) { stopWatch(); connected(r); } else setWatch($("#connectWatch"), r.message, "err");
    }, 30));
    $("#browserPaste").addEventListener("paste", () => setTimeout(async () => {
      const r = await api("/api/sync/paste", { text: $("#browserPaste").value });
      if (r.ok) { hideModals(); afterSync(r); } else setWatch($("#browserWatch"), r.message, "err");
    }, 30));
  }

  // 창이 열려 있다는 신호. 끊기면 프로그램이 스스로 종료한다.
  let misses = 0;
  let syncSeq = null;
  let syncErr = "";
  async function ping() {
    try {
      const r = await fetch("/api/ping", { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" }, body: "{}" });
      misses = r.ok ? 0 : misses + 1;
      if (r.ok) {  // 다른 PC의 체크가 들어오면 화면 새로
        const j = await r.json();
        if (syncSeq !== null && j.syncSeq !== syncSeq) {
          await reloadAll();
          window.dispatchEvent(new Event("wf-synced"));
          toast("다른 PC의 체크를 가져왔습니다.", "ok", 3000);
        }
        syncSeq = j.syncSeq ?? syncSeq;
        if (j.syncError && j.syncError !== syncErr && /비밀번호/.test(j.syncError)) {  // 비밀번호가 바뀌었거나 초기화됨
          toast(`체크 동기화를 멈췄습니다: ${esc(j.syncError)}`, "warn", 12000);
        }
        syncErr = j.syncError || "";
        // 커뮤니티 알림 (builds.js 가 받아서 숫자·목록을 새로)
        window.dispatchEvent(new CustomEvent("wf-notify", { detail: { seq: j.notifySeq, n: j.notifyN, focus: j.focusSeq } }));
      }
    } catch { misses++; }
    $("#offline").hidden = misses < 2;
  }
  window.addEventListener("pagehide", () => navigator.sendBeacon(`/api/bye?t=${encodeURIComponent(TOKEN)}`));

  // 워프레임 마켓 열기 (kind: item / riven / home)
  async function openMarket(kind, en, label) {
    const r = await api("/api/market/open", { kind, en });
    if (!r.ok) return toast(esc(r.message || "마켓을 열지 못했습니다."), "warn");
    if (!r.found && kind !== "home") {
      toast(kind === "riven" ? `${esc(label || en)} 리벤을 마켓에서 못 찾아서 리벤 경매 첫 화면을 열었습니다.`
        : `${esc(label || en)}${josa(label || en, "은/는")} 마켓에서 거래하는 아이템이 아니라 마켓 첫 화면을 열었습니다.`, "", 5000);
    }
  }
  // 워프레임 마켓 시세: 세트·부품마다 지금 접속 중인 사람의 가장 싼 판매가 / 비싼 구매가
  async function showPrices(btn) {
    const box = btn.closest(".wiki-row")?.nextElementSibling;
    if (!box) return;
    btn.disabled = true;
    btn.textContent = "시세 불러오는 중…";
    const r = await api("/api/market/prices", { names: JSON.parse(btn.dataset.prices) });
    btn.disabled = false;
    btn.textContent = "시세 다시 보기";
    if (!r.ok) return toast(esc(r.message || "시세를 불러오지 못했습니다."), "warn");
    if (!r.rows.length) { btn.remove(); return toast("마켓에서 거래하는 아이템이 아닙니다.", "", 4000); }
    const p = (v) => (v == null ? `<span class="fine">없음</span>` : `<b>${num(v)}</b> 플래티넘`);
    box.hidden = false;
    box.innerHTML = `<h3>워프레임 마켓 시세 <span class="h-note">지금 접속 중인 사람 기준</span></h3>
      <div class="d-box"><table class="mk"><thead><tr><th></th><th>가장 싸게 팜</th><th>가장 비싸게 삼</th><th></th></tr></thead><tbody>
      ${r.rows.map((x) => `<tr><td>${esc(x.en.replace(/(^|\s)\S/g, (c) => c.toUpperCase()))}</td><td>${x.error ? `<span class="fine">못 불러옴</span>` : p(x.sell)}</td>
        <td>${x.error ? "" : p(x.buy)}</td><td><a class="linklike" href="${esc(x.url)}" target="_blank" rel="noopener">마켓 ↗</a></td></tr>`).join("")}
      </tbody></table><p class="fine">사고팔기는 마켓에서 직접 합니다. 시세는 10분마다 새로 받습니다.</p></div>`;
  }
  document.addEventListener("click", (e) => {
    const pb = e.target.closest("[data-prices]");
    if (pb) showPrices(pb);
    const b = e.target.closest("[data-market]");
    if (b) openMarket(b.dataset.marketKind || "item", b.dataset.market, b.dataset.marketLabel);
    const g = e.target.closest("[data-goto]");
    if (g) openDetail(g.dataset.goto);  // 재료·완성 무기로 바로 가기
  });

  window.WF = { api, toast, esc, josa, openReport, $, $$, showModal, hideModals, items: () => ITEMS, state: () => STATE, closeDetail, openMarket };
  bind();
  ping();
  setInterval(ping, 5000);
  setInterval(() => STATE && renderHeader(), 60000);
  // ------------------------------------------------------------------ 업데이트 소식 (data/changelog.json). 새 버전이면 한 번 띄움
  async function openNews(auto = false) {
    let r;
    try { r = await api("/api/changelog"); } catch { return; }
    if (!r?.ok || !r.items.length) return;
    const seen = STATE?.settings?.newsSeen || "";
    $("#newsBody").innerHTML = r.items.map((it) => `<section class="news-item ${it.version === r.version ? "now" : ""}">
      <h3>${/^\d/.test(it.version) ? `v${esc(it.version)}` : esc(it.version)}<span>${esc(it.date || "")}</span>${it.version === r.version ? `<span class="tag hot">지금 버전</span>` : ""}</h3>
      <ul>${(it.notes || []).map((n) => `<li>${esc(n)}</li>`).join("")}</ul></section>`).join("");
    if (auto && seen === r.version) return;
    showModal("#newsModal");
    if (seen !== r.version) {
      await api("/api/settings", { newsSeen: r.version });
      if (STATE?.settings) STATE.settings.newsSeen = r.version;
      window.dispatchEvent(new Event("wf-news"));  // builds.js 알림 목록에서 '업데이트 소식' 빼기
    }
  }
  // 안 읽은 업데이트 소식 → 커뮤니티 알림 목록에도 (builds.js 가 씀)
  window.wfNews = {
    unread: () => !!STATE?.version && (STATE.settings?.newsSeen || "") !== STATE.version,
    version: () => STATE?.version || "",
    open: () => openNews(),
    async seen() {  // '모두 읽음' — 창은 안 띄우고 본 것으로만
      if (!STATE?.version) return;
      await api("/api/settings", { newsSeen: STATE.version });
      if (STATE.settings) STATE.settings.newsSeen = STATE.version;
      window.dispatchEvent(new Event("wf-news"));
    },
  };

  reloadAll().then(() => {
    window.dispatchEvent(new Event("wf-news"));
    if (!STATE.account.connected) openConnect();
    else if ((STATE.settings?.newsSeen || "") !== STATE.version) openNews(true);  // 업데이트한 뒤 처음 켤 때
    // 게임 기록이 6시간보다 오래됐으면 켤 때 한 번 받아 옴 (2.40.1 — [동기화]를 안 누르면 새로 키운 브리스코 랭크가 안 보였음,
    // 공식 서버 30분 쿨다운은 그대로 지킴)
    if (STATE.account.connected && !STATE.cooldown && Date.now() / 1000 - (STATE.lastSync?.time || 0) > 6 * 3600) syncNow(true);
  });
})();
