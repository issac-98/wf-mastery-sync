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
    $$(".view").forEach((el) => (el.hidden = el.id !== `view-${v}`));
    $("#syncBtn").hidden = v !== "collection";
    store.set("wfms.view", v);
    if (v === "world") loadWorld(false);
    if (v === "riven" && !loaded.riven) initRiven();
    if (v === "riven") loadSession();
    if (v === "chores") loadChores();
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
      WORLD = { ok: false, message: "프로그램과 연결이 끊겼어요." };
    }
    btn.classList.remove("busy");
    renderWorld();
  }

  function renderWorld() {
    const w = WORLD;
    const err = $("#worldError");
    $(".world-grid").hidden = !w || !w.ok;
    if (!w || !w.ok) {
      err.hidden = false;
      err.textContent = w?.message || "월드 정보를 받지 못했어요. 인터넷 연결을 확인해 주세요.";
      return;
    }
    err.hidden = !w.error;
    if (w.error) err.textContent = `${w.error} (마지막으로 받은 정보를 보여 줘요)`;
    $("#worldWhen").textContent = `${new Date(w.fetchedAt).toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" })} 기준`;
    renderFissures();
    renderArb();
    renderAlerts();
    renderSortie();
    renderArchon();
    renderBaro();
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
      $("#fissureList").innerHTML = `<div class="muted-box">지금은 열린 균열이 없어요.</div>`;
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

  function renderArb() {
    const a = WORLD.arbitration || {};
    let body;
    if (!a.current) {
      body = `<div class="muted-box">${WORLD.arbysOk ? "지금 중재 정보가 없어요." : "중재 일정을 받지 못했어요. 잠시 뒤 새로 고침해 주세요."}</div>`;
    } else {
      const c = a.current;
      body = `<div class="big-line"><b>${esc(c.mission)}</b> <span>${esc(c.node)}</span> <span class="tag">${esc(c.enemy)}</span></div>
        <div class="next-list">${(a.next || []).map((n) => `<div><span class="time">${new Date(n.start).toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" })}</span> ${esc(n.mission)} · ${esc(n.node)}</div>`).join("")}</div>`;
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
      : `<div class="muted-box">지금은 얼럿이 없어요.</div>`;
    $("#alertPanel").innerHTML = panel("얼럿", list.length ? `${list.length}개` : "", body);
  }

  function renderSortie() {
    const s = WORLD.sortie;
    const body = s
      ? `<div class="boss">${esc(s.boss)}${s.faction ? ` <span class="tag">${esc(s.faction)}</span>` : ""}</div>
        <ol class="stage-list">${s.missions.map((m) => `<li><b>${esc(m.mission)}</b> · ${esc(m.node)}<div class="mod" title="${esc(m.desc)}">${esc(m.modifier)}</div></li>`).join("")}</ol>`
      : `<div class="muted-box">소티 정보가 없어요.</div>`;
    $("#sortiePanel").innerHTML = panel("소티", s ? until(s.expiry) : "", body);
  }

  function renderArchon() {
    const s = WORLD.archon;
    const body = s
      ? `<div class="boss">${esc(s.boss)}</div>
        <ol class="stage-list">${s.missions.map((m) => `<li><b>${esc(m.mission)}</b> · ${esc(m.node)}</li>`).join("")}</ol>`
      : `<div class="muted-box">아르콘 사냥 정보가 없어요.</div>`;
    $("#archonPanel").innerHTML = panel("아르콘 사냥", s ? until(s.expiry) : "", body);
  }

  function renderBaro() {
    const b = WORLD.baro;
    let body;
    if (!b) body = `<div class="muted-box">바로 키티어 정보가 없어요.</div>`;
    else if (!b.active) {
      body = `<div class="big-line">${until(b.activation)} 뒤 도착 <span class="tag">${esc(b.location)}</span></div>
        <div class="fine">도착: ${esc(clock(b.activation))}</div>`;
    } else {
      body = `<div class="big-line">지금 와 있어요 · <b>${esc(b.location)}</b></div>
        <table class="baro"><thead><tr><th>물건</th><th>두캇</th><th>크레딧</th></tr></thead><tbody>
        ${b.items.map((i) => `<tr><td>${esc(i.name)}</td><td>${i.ducats ?? ""}</td><td>${i.credits ? Number(i.credits).toLocaleString("ko-KR") : ""}</td></tr>`).join("")}
        </tbody></table>`;
    }
    $("#baroPanel").innerHTML = panel("바로 키티어", b?.active ? `떠나기까지 ${until(b.expiry)}` : "", body);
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
    $("#rivenRec").onchange = (e) => { if (e.target.id === "needSel") saveSession({ need: Number(e.target.value) }); };
    $("#overlayPanel").onclick = onOverlayClick;
  }

  const norm = (s) => String(s || "").toLowerCase().replace(/[\s\-·'’]/g, "");
  function renderPick(text) {
    const n = norm(text);
    const list = (n ? WEAPONS.filter((w) => norm(w.ko).includes(n) || norm(w.name).includes(n)) : WEAPONS).slice(0, 40);
    pickIdx = -1;
    $("#rivenList").innerHTML = list.length
      ? list.map((w) => `<div class="pick" role="option" data-name="${esc(w.name)}"><b>${esc(w.ko)}</b><span>${esc(w.name)} · ${esc(WT[w.wtype] || w.wtype)}</span></div>`).join("")
      : `<div class="pick-empty">찾는 무기가 없어요</div>`;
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

  function renderRiven() {
    const wEl = $("#rivenWeapon");
    if (!INFO) {
      wEl.innerHTML = `<div class="muted-box">무기를 고르면 그 무기에 맞는 추천 옵션과 판정 기준이 나와요.</div>`;
      $("#rivenRec").hidden = true;
      $("#rivenManual").hidden = true;
    } else {
      const w = INFO.weapon;
      const rec = INFO.recommend;
      const pct = (v) => `${Math.round((v || 0) * 1000) / 10}%`;
      wEl.innerHTML = `<div class="r-name"><b>${esc(w.ko)}</b><span>${esc(w.name)}</span></div>
        <div class="r-stats">
          <span class="tag">${esc(WT[w.wtype] || w.wtype)}</span>
          ${rec.crit ? `<span class="tag hot">치명타 무기</span>` : ""}${rec.status ? `<span class="tag hot">상태이상 무기</span>` : ""}
          <span>치명타 ${pct(w.cc)} · ${w.cd ? `${Math.round(w.cd * 10) / 10}배` : "-"}</span>
          <span>상태이상 ${pct(w.sc)}</span>
        </div>`;
      $("#rivenRec").hidden = false;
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
    const rec = INFO.recommend;
    const t = new Set(SESSION.targets);
    const av = new Set(SESSION.avoid);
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
          나오면 <b>목표 달성</b>으로 알려 줘요.` : `<span class="muted">목표를 고르면 판정 창에서 '목표 달성'을 알려 줘요.</span>`}
      </div>
      <div class="sub-h">괜찮은 마이너스 <small>있어도 거의 손해 없음</small></div>
      <div class="chips">${chips(rec.okNeg, "ok", null)}</div>
      <div class="sub-h">피할 마이너스 <small>켜 둔 것이 나오면 경고해요</small></div>
      <div class="chips">${chips(rec.badNeg, "avoid", av)}</div>`;
  }

  function onRecClick(e) {
    const c = e.target.closest(".chip");
    if (!c || c.dataset.kind === "ok") return;
    const tag = c.dataset.tag;
    if (c.dataset.kind === "target") {
      const t = new Set(SESSION.targets);
      if (t.has(tag)) t.delete(tag);
      else { if (t.size >= 6) return toast("목표는 6개까지 고를 수 있어요.", "warn"); t.add(tag); }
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
      if (Number.isNaN(num)) return toast(`'${esc(raw)}'는 숫자가 아니에요.`, "warn");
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
    if (!g.ok) return `<div class="grade-box bad">${title ? `<div class="gb-title">${esc(title)}</div>` : ""}${esc(g.message || "판정하지 못했어요.")}</div>`;
    const rows = g.rows.map((r) => {
      if (r.error) return `<tr class="err"><td colspan="4">${esc(r.label)} — ${esc(r.error)}</td></tr>`;
      const mark = r.target ? `<span class="mk hit" title="목표">✓</span>` : r.unwanted ? `<span class="mk bad" title="피할 마이너스">!</span>` : "";
      return `<tr class="${r.curse ? "curse" : ""}">
        <td>${mark}${r.curse ? "−" : "+"} ${esc(r.label)}${r.warn ? `<div class="warn-t">${esc(r.warn)}</div>` : ""}</td>
        <td class="num">${esc(valText(r))}<div class="rng">${esc(rangeText(r))}</div></td>
        <td class="pbar"><div class="bar"><i style="width:${r.pct}%"></i></div></td>
        <td><span class="g ${gClass[r.grade]}" ${r.approx ? `title="값이 작아서 게임 표시(소수 첫째 자리)로는 정확히 알기 어려워요"` : ""}>${r.approx ? "≈" : ""}${esc(r.grade)}${r.warn ? "" : ` ${r.pct}`}</span></td></tr>`;
    }).join("");
    return `<div class="grade-box ${g.goal ? "goal" : ""}">
      ${title ? `<div class="gb-title">${esc(title)}</div>` : ""}
      <div class="gb-meta">랭크 ${g.rank}${g.rankGuessed ? " (값으로 추정)" : ""} · 좋은 옵션 ${g.buffs}개${g.curse ? " + 마이너스" : ""}</div>
      <table class="grade-t"><tbody>${rows}</tbody></table>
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
        <li>리벤 순환 화면에서 <kbd>F9</kbd> → 옵션을 읽어 등급을 띄워요</li>
      </ol>
      <div class="state-line ${ocrOk ? "ok" : "warn"}"><span class="dot"></span>${ocrOk ? "글자 인식 준비됨" : esc(s.ocr?.message || "확인 중…")}</div>
      ${s.overlay ? `<div class="state-line ${s.hotkey ? "ok" : "warn"}"><span class="dot"></span>${s.hotkey ? "판정 창 켜짐 · F9 단축키 사용 중" : "판정 창 켜짐 · F9 등록 실패 (창의 [읽기] 버튼을 쓰세요)"}</div>` : ""}
      <div class="btn-row">
        ${s.overlay
          ? `<button class="btn" type="button" data-act="close">판정 창 닫기</button>`
          : `<button class="btn primary" type="button" data-act="open" ${ocrOk ? "" : "disabled"}>판정 창 띄우기</button>`}
        <button class="btn ghost" type="button" data-act="folder">인식 기록 폴더</button>
      </div>
      <p class="fine">화면에 보이는 글자만 읽어요. 게임 파일이나 메모리는 건드리지 않고, 게임에 키 입력도 보내지 않아요.</p>`;
  }

  async function onOverlayClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    if (b.dataset.act === "folder") return api("/api/open-folder", { sub: "ocr" });
    b.disabled = true;
    SESSION = await api(b.dataset.act === "open" ? "/api/overlay/open" : "/api/overlay/close", {});
    if (b.dataset.act === "open" && SESSION.overlay) toast("판정 창을 띄웠어요. 게임으로 돌아가 리벤 순환 화면에서 F9를 누르세요.", "ok", 6000);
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

  function choreRow(it) {
    let ctl;
    let info = it.note ? `<span class="note">${esc(it.note)}</span>` : "";
    if (it.cycle === "tickets") {
      ctl = `<div class="counter"><button type="button" data-act="bump" data-d="-1" ${it.left <= 0 ? "disabled" : ""} title="한 장 썼어요">−</button>
        <span class="cnt"><b>${it.left}</b>/${it.cap}</span><button type="button" data-act="bump" data-d="1" ${it.left >= it.cap ? "disabled" : ""} title="개수 바로잡기">+</button></div>`;
      const msg = !it.calibrated
        ? `<span class="hint warn">처음 한 번은 게임에 보이는 입장권 개수로 맞춰 주세요</span>`
        : it.mustUse
          ? `<span class="hint warn">다음 초기화 전에 ${it.mustUse}장은 써야 안 버려져요</span>`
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
      : it.canGraduate ? `<button type="button" class="btn small ghost" data-act="grad" title="보상을 다 모았으면 목록에서 빼요">졸업</button>` : "";
    return `<div class="chore ${choreDone(it) && !it.graduated ? "done" : ""} ${it.graduated ? "grad" : ""}" data-id="${esc(it.id)}">
      ${it.graduated ? `<span class="grad-badge">졸업</span>` : ctl}
      <div class="c-body"><div class="c-name">${esc(it.name)}</div><div class="c-info">${info}</div></div>
      <div class="c-acts">${grad}<button type="button" class="icon-btn edit" data-act="edit" aria-label="편집">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg></button></div>
    </div>`;
  }

  function renderChores() {
    const items = CH.items;
    const active = items.filter((x) => !x.graduated);
    const sections = [
      ["일일", "매일 오전 9시 초기화", active.filter((x) => x.cycle === "daily")],
      ["시간마다", "체크한 때부터 시간을 세요", active.filter((x) => x.cycle === "hours")],
      ["주간 교환", "월요일 오전 9시 초기화", active.filter((x) => (x.cycle === "weekly" || x.cycle === "tickets") && x.group === "exchange")],
      ["주간 미션", "월요일 오전 9시 초기화", active.filter((x) => (x.cycle === "weekly" || x.cycle === "tickets") && x.group !== "exchange")],
    ];
    let html = sections.filter((s) => s[2].length).map(([t, sub, list]) => {
      const done = list.filter(choreDone).length;
      return `<section class="panel chore-sec"><div class="panel-head"><h2>${t} <small>${sub}</small></h2><span class="panel-sub">${done}/${list.length}</span></div>
        ${list.map(choreRow).join("")}</section>`;
    }).join("");
    const grads = items.filter((x) => x.graduated);
    if (grads.length) {
      html += `<details class="panel chore-sec grad-sec" ${store.get("wfms.gradOpen") === "1" ? "open" : ""}><summary><h2>졸업한 항목 <small>${grads.length}개 · 할 일에서 빠져 있어요</small></h2></summary>
        ${grads.map(choreRow).join("")}</details>`;
    }
    if (!items.length) html = `<div class="muted-box">항목이 없어요. [+ 항목 추가]로 넣거나 <button class="linklike" type="button" data-act="reset">기본 목록 되돌리기</button></div>`;
    else html += `<div class="fine center"><button class="linklike" type="button" data-act="reset">기본 목록으로 되돌리기</button></div>`;
    $("#choreLists").innerHTML = html;
    const sm = CH.summary;
    $("#choresSummary").textContent = `일일 ${sm.daily.done}/${sm.daily.total} · 주간 ${sm.weekly.done + sm.tickets.done}/${sm.weekly.total + sm.tickets.total}`;
    $("#resetLine").innerHTML = `<span>일일 초기화 <b>${esc(clock(CH.reset.daily))}</b> (${until(CH.reset.daily)} 뒤)</span>
      <span>주간 초기화 <b>${esc(clock(CH.reset.weekly))}</b> (${until(CH.reset.weekly)} 뒤)</span>`;
    renderPulses();
    renderBadge();
    tick();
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
      <div class="ideas">${L ? `남은 ${L}개로 할 수 있는 것<ul>${ideas.map((x) => `<li>${x}</li>`).join("")}</ul>` : "이번 주 펄스를 다 썼어요. 월요일 오전 9시에 5개로 돌아와요."}</div>`;
  }

  async function choreAction(path, body) {
    const r = await api(path, body);
    if (r.ok === false) return toast(esc(r.message || "저장하지 못했어요."), "warn");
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
      case "grad": toast(`'${esc(it.name)}' 졸업! 할 일 목록에서 뺐어요.`, "ok"); return choreAction("/api/chores/graduate", { id, on: true });
      case "ungrad": return choreAction("/api/chores/graduate", { id, on: false });
      case "edit": return openChoreForm(it);
      case "reset":
        if (b.dataset.armed) return choreAction("/api/chores/reset", {});
        b.dataset.armed = "1";
        b.textContent = "한 번 더 누르면 기본 목록으로 바뀌어요 (진행 기록도 지워져요)";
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
    bar.innerHTML = `<span>새 버전 <b>v${esc(u.latest)}</b>이 나왔어요 (지금 v${esc(u.current)})</span>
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
        msg.textContent = "새 버전으로 다시 켜는 중이에요. 새 창이 뜨면 이 창은 닫아도 돼요.";
        setTimeout(() => window.close(), 6000);
      } else if (p.state === "error") {
        clearInterval(t);
        msg.textContent = p.message || "업데이트하지 못했어요.";
      }
    }, 600);
  }

  // ------------------------------------------------------------------ 시작
  function bind() {
    $$("#tabs button").forEach((b) => (b.onclick = () => setView(b.dataset.view)));
    $("#worldRefresh").onclick = () => loadWorld(true);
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
    $("#choreAdd").onclick = () => openChoreForm(null);
    $("#choreForm").cycle.onchange = syncCycleFields;
    $("#choreForm").onsubmit = async (e) => {
      e.preventDefault();
      const f = e.target;
      const body = {
        id: f.id.value || undefined, name: f.name.value.trim(), cycle: f.cycle.value, max: Number(f.max.value) || 1,
        hours: Number(f.hours.value) || 8, perWeek: Number(f.perWeek.value) || 3, cap: Number(f.cap.value) || 6,
        group: f.group.value, canGraduate: f.canGraduate.checked, note: f.note.value.trim(),
      };
      if (!body.name) return;
      if (body.cycle === "tickets" && body.cap < body.perWeek) return toast("최대 보관은 매주 받는 장수보다 커야 해요.", "warn");
      hideModals();
      await choreAction("/api/chores/upsert", body);
    };
    $("#choreDelete").onclick = async (e) => {
      const b = e.currentTarget;
      if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "한 번 더 누르면 지워져요"; return; }
      const id = $("#choreForm").id.value;
      hideModals();
      await choreAction("/api/chores/remove", { id });
    };
  }

  bind();
  setInterval(tick, 1000);
  // 월드는 열려 있을 때 1분마다, 숙제는 5분마다 (초기화 시각이 지나면 저절로 0으로)
  setInterval(() => { if (view === "world") loadWorld(false); }, 60000);
  setInterval(() => { if (view === "chores") loadChores(); else api("/api/chores").then((r) => { CH = r; renderBadge(); }); }, 300000);
  api("/api/chores").then((r) => { CH = r; renderBadge(); }).catch(() => {});
  setTimeout(checkUpdate, 1500);
  const saved = store.get("wfms.view");
  if (saved && saved !== "collection" && $(`#view-${saved}`)) setView(saved);
})();
