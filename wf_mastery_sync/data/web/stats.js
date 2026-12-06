"use strict";
// 친구 통계: 공개한 친구들의 컬렉션 (마스터 완료한 것만) 비교 — /api/stats (stats.py, 설정 v19)
(() => {
  const { api, toast, esc, $, $$ } = window.WF;
  let S = null;       // /api/stats 결과
  let pick = "";      // 비교할 친구 (닉네임 소문자)
  let slot = "all";   // 비교 칸
  let seq = 0;

  const low = (s) => String(s || "").toLowerCase();
  const pct = (a, b) => (b ? Math.floor((a / b) * 100) : 0);
  function ago(ms) {
    const d = Math.max(0, Math.floor((Date.now() - Number(ms)) / 1000));
    if (!ms) return "";
    if (d < 3600) return d < 60 ? "방금" : `${Math.floor(d / 60)}분 전`;
    if (d < 86400) return `${Math.floor(d / 3600)}시간 전`;
    return `${Math.floor(d / 86400)}일 전`;
  }
  const slotName = (s) => (S.slots.find((x) => x[0] === s) || [s, s])[1];
  const meName = () => (S.people.find((p) => p.me) || {}).name || "나";
  const friends = () => S.people.filter((p) => !p.me);

  async function load() {
    const my = ++seq;
    $("#fsRefresh").classList.add("busy");
    if (!S) $("#fsPeople").innerHTML = `<div class="fs-none">불러오는 중입니다…</div>`;
    let r;
    try {
      r = await api("/api/stats");
    } catch {
      r = { ok: false, message: "프로그램과 연결이 끊겼습니다." };
    }
    if (my !== seq) return;
    $("#fsRefresh").classList.remove("busy");
    S = r.ok ? r : null;
    if (S && pick && !friends().some((p) => low(p.name) === pick)) pick = "";
    if (S && !pick && friends().length) pick = low(friends()[0].name);
    render(r);
  }

  function render(r = S) {
    const msg = $("#fsMsg");
    const ok = !!(r && r.ok);
    $$("#view-stats .fs-body").forEach((el) => (el.hidden = !ok));
    $("#fsPublicWrap").hidden = !ok;
    if (!ok) {
      msg.hidden = false;
      msg.textContent = r?.message || "통계를 불러오지 못했습니다.";
      return;
    }
    const notes = [];
    if (!S.linked) notes.push("게임 동기화를 한 번 하면 내 컬렉션도 친구 목록에 올라갑니다.");
    if (!S.public) notes.push("내 컬렉션 공개가 꺼져 있어서 친구들은 내 진행 상황을 볼 수 없습니다.");
    msg.hidden = !notes.length;
    msg.textContent = notes.join(" ");
    $("#fsPublic").checked = !!S.public;
    renderPeople();
    renderCompare();
    renderItem();
  }

  // ------------------------------------------------------------------ 사람 목록
  function renderPeople() {
    const el = $("#fsPeople");
    if (!S.people.length) {
      el.innerHTML = `<div class="fs-none">아직 컬렉션을 공개한 사람이 없습니다. 친구들이 새 버전으로 게임 동기화를 하면 여기에 보입니다.</div>`;
      return;
    }
    const head = S.slots.map(([, n]) => `<th class="num">${esc(n)}</th>`).join("");
    const rows = S.people.map((p) => {
      const on = !p.me && low(p.name) === pick;
      const cells = S.slots.map(([s]) => {
        const [a, b] = p.slots[s] || [0, 0];
        return `<td class="num ${a && a === b ? "full" : ""}" title="${a}/${b}">${a}<small>/${b}</small></td>`;
      }).join("");
      const per = pct(p.all, p.total);
      return `<tr class="${p.me ? "fs-me" : "fs-row"} ${on ? "on" : ""}" data-name="${esc(low(p.name))}">
        <td class="fs-name">${esc(p.name)}${p.me ? ` <span class="fs-tag">나</span>` : ""}</td>
        <td class="num">${p.mr ?? ""}</td>
        <td class="fs-all"><div class="fs-bar"><i style="width:${per}%"></i></div><b>${per}%</b> <small>${p.all}/${p.total}</small></td>
        ${cells}
        <td class="fs-when">${ago(p.at)}</td></tr>`;
    }).join("");
    el.innerHTML = `<div class="panel-head"><h2>공개한 사람 <small>${S.people.length}명 · 마스터 완료 기준</small></h2>
      <span class="panel-sub">줄을 누르면 나와 비교합니다</span></div>
      <div class="fs-scroll"><table class="fs-table"><thead><tr><th>이름</th><th class="num">MR</th><th>전체</th>${head}<th>게임 동기화</th></tr></thead>
      <tbody>${rows}</tbody></table></div>`;
  }

  // ------------------------------------------------------------------ 나 ↔ 친구
  function byName(keys) {
    const order = S.slots.map((x) => x[0]);
    return keys.filter((k) => S.items[k]).sort((a, b) => {
      const x = S.items[a], y = S.items[b];
      return order.indexOf(x.slot) - order.indexOf(y.slot) || x.name.localeCompare(y.name, "ko");
    });
  }
  const chips = (keys, cls) => keys.length
    ? keys.map((k) => `<span class="fs-chip ${cls}" title="${esc(slotName(S.items[k].slot))}">${esc(S.items[k].name)}</span>`).join("")
    : `<span class="fs-none">없음</span>`;

  function renderCompare() {
    const el = $("#fsCompare");
    const f = friends().find((p) => low(p.name) === pick);
    if (!f) {
      el.innerHTML = `<div class="panel-head"><h2>나와 비교</h2></div><div class="fs-none">${friends().length ? "위 목록에서 친구를 누르면 비교합니다." : "비교할 친구가 아직 없습니다."}</div>`;
      return;
    }
    const inSlot = (k) => S.items[k] && (slot === "all" || S.items[k].slot === slot);
    const mine = new Set(S.mine.filter(inSlot));
    const theirs = new Set(f.done.filter(inSlot));
    const onlyThem = byName([...theirs].filter((k) => !mine.has(k)));
    const onlyMe = byName([...mine].filter((k) => !theirs.has(k)));
    const both = [...mine].filter((k) => theirs.has(k)).length;
    const all = Object.keys(S.items).filter(inSlot).length;
    const neither = all - mine.size - theirs.size + both;
    const seg = [["all", "전체"], ...S.slots].map(([s, n]) => `<button type="button" data-s="${s}" class="${s === slot ? "on" : ""}">${esc(n)}</button>`).join("");
    el.innerHTML = `<div class="panel-head"><h2>${esc(meName())} ↔ ${esc(f.name)}</h2>
        <span class="panel-sub">둘 다 완료 ${both} · 둘 다 아직 ${neither}</span></div>
      <div class="seg fs-seg" id="fsSlotSeg" role="group" aria-label="비교할 종류">${seg}</div>
      <div class="fs-two">
        <div><h3>${esc(f.name)}만 완료 <b>${onlyThem.length}</b></h3><div class="fs-chips">${chips(onlyThem, "them")}</div></div>
        <div><h3>나만 완료 <b>${onlyMe.length}</b></h3><div class="fs-chips">${chips(onlyMe, "me")}</div></div>
      </div>`;
  }

  // ------------------------------------------------------------------ 아이템으로 찾기: 누가 마스터했나
  function renderItem() {
    const out = $("#fsItemOut");
    const q = low($("#fsQ").value.trim());
    if (!q) {
      out.innerHTML = `<div class="fs-none">이름을 넣으면 누가 마스터를 끝냈고 누가 아직인지 보여 줍니다.</div>`;
      return;
    }
    const hits = byName(Object.keys(S.items).filter((k) => k.includes(q) || low(S.items[k].name).includes(q))).slice(0, 8);
    if (!hits.length) {
      out.innerHTML = `<div class="fs-none">찾는 이름이 없습니다.</div>`;
      return;
    }
    const mine = new Set(S.mine);
    const ppl = [{ name: meName(), me: true, has: (k) => mine.has(k) },
      ...friends().map((p) => { const d = new Set(p.done); return { name: p.name, has: (k) => d.has(k) }; })];
    const tag = (p, cls) => `<span class="fs-chip ${cls} ${p.me ? "self" : ""}">${esc(p.name)}</span>`;
    out.innerHTML = hits.map((k) => {
      const yes = ppl.filter((p) => p.has(k)), no = ppl.filter((p) => !p.has(k));
      return `<div class="fs-item"><div class="fs-item-name">${esc(S.items[k].name)} <small>${esc(slotName(S.items[k].slot))}</small></div>
        <div class="fs-item-row"><span class="fs-lab ok">완료 ${yes.length}</span>${yes.map((p) => tag(p, "them")).join("") || `<span class="fs-none">없음</span>`}</div>
        <div class="fs-item-row"><span class="fs-lab">아직 ${no.length}</span>${no.map((p) => tag(p, "")).join("") || `<span class="fs-none">없음</span>`}</div></div>`;
    }).join("");
  }

  // ------------------------------------------------------------------ 이벤트
  $("#fsRefresh").onclick = () => load();
  $("#fsPeople").onclick = (e) => {
    const tr = e.target.closest("tr.fs-row");
    if (!tr) return;
    pick = tr.dataset.name;
    renderPeople();
    renderCompare();
  };
  $("#fsCompare").onclick = (e) => {
    const b = e.target.closest("#fsSlotSeg button");
    if (!b) return;
    slot = b.dataset.s;
    renderCompare();
  };
  $("#fsQ").oninput = () => S && renderItem();
  $("#fsPublic").onchange = async (e) => {
    const on = e.target.checked;
    e.target.disabled = true;
    let r;
    try {
      r = await api("/api/stats/public", { on });
    } catch {
      r = { ok: false, message: "프로그램과 연결이 끊겼습니다." };
    }
    e.target.disabled = false;
    if (r.ok) {
      S = r;
      toast(on ? "내 컬렉션을 친구들에게 공개했습니다." : "내 컬렉션을 친구 목록에서 내렸습니다.", "ok");
      render(r);
    } else {
      e.target.checked = !on;
      toast(esc(r.message || "바꾸지 못했습니다."), "warn");
    }
  };
  document.addEventListener("wf:view", (e) => { if (e.detail === "stats") load(); });
  if (!$("#view-stats").hidden) load();  // 켤 때 이 탭이 열려 있었으면 (extra.js 가 먼저 setView 함)
  window.addEventListener("wf-synced", () => { if (!$("#view-stats").hidden) setTimeout(load, 4000); });  // 올린 뒤에 다시
})();
