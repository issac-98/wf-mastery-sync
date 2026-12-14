"use strict";
// 모드·아케인·자원 도감 (2.32.0, 자원 2.33.0): 찾아보기 + 얻는 곳(확률) — /api/codex (codex.py, data/codex.json)
// 찾기·얻는 곳 줄 그리기(cxMatch·cxSrcHtml …)는 휴대폰 docs/app.js 의 도감과 글자 하나까지 같은 코드 (CLAUDE.md '같은 규칙')
(() => {
  const { api, esc, $, toast } = window.WF;

  // ------------------------------------------------------------------ 같은 규칙 (PC data/web/codex.js ↔ 휴대폰 docs/app.js)
  const CX_RARITY = { c: "일반", u: "고급", r: "희귀", l: "전설", p: "특수" };
  const CX_KIND = { mission: "미션", enemy: "적 처치", bounty: "현상금", shop: "상점", quest: "퀘스트", relic: "성유물", other: "기타" };
  const CX_SPECIAL = { baro: "바로 키티어가 가끔 가져옵니다.", pet: "동반자를 얻을 때 같이 오는 기본 모드입니다.",
    none: "알려진 얻는 곳이 없습니다.", event: "기간 한정 이벤트 때만 얻을 수 있습니다." };
  const CX_POL = { mad: "마두라이", vaz: "바자린", nar: "나라몬", zen: "제누릭", una: "우나이루", pen: "펜자가", umb: "움브라", any: "만능" };
  const cxNorm = (s) => String(s || "").toLowerCase().replace(/\s+/g, "");
  function cxMatch(row, q, g, r) {
    if (g && row.g !== g && !(row.pl || []).includes(g)) return false;  // 자원은 g = 장소(행성별 보기)
    if (r && row.r !== r) return false;
    if (!q) return true;
    return cxNorm(row.k).includes(q) || cxNorm(row.n).includes(q);
  }
  // 효과로 찾기 (모드·아케인): 띄어 쓴 낱말이 모두 효과 글에 있으면 ('위력', '근접 치명타') — 이름으로 맞은 것 뒤에 붙임
  const cxWords = (s) => String(s || "").toLowerCase().split(/\s+/).filter(Boolean);
  function cxEff(row, words, g, r) {
    if (g && row.g !== g) return false;
    if (r && row.r !== r) return false;
    const s = cxNorm(row.s);
    return words.length > 0 && words.every((w) => s.includes(w));
  }
  // 한글 자음 뼈대 (소리 없는 ㅇ 빼고): '세레이션'·'서레이션', '챔버'·'체임버'가 같아짐. 정확히 맞는 것이 없을 때만 씀 ('비슷한 이름')
  const CX_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ", CX_JONG = " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ";
  function cxSkel(s) {
    let o = "";
    for (const ch of String(s || "")) {
      const c = ch.charCodeAt(0) - 0xac00;
      if (c < 0 || c > 11171) continue;
      const cho = CX_CHO[Math.floor(c / 588)], jong = CX_JONG[c % 28];
      if (cho !== "ㅇ") o += cho;
      if (jong !== " ") o += jong;
    }
    return o;
  }
  function cxLoose(row, sk, g, r) {
    if (g && row.g !== g && !(row.pl || []).includes(g)) return false;  // 자원은 g = 장소(행성별 보기)
    if (r && row.r !== r) return false;
    return sk.length >= 3 && cxSkel(row.k).includes(sk);
  }
  const CX_KINDS = { mods: "모드", arcanes: "아케인", res: "자원" };
  const cxChipList = (d, kind) => (kind === "res" ? d.places || [] : d.groups[kind]);  // 자원은 종류 대신 장소 칩
  const cxPct = (c) => (c == null ? "" : `${Number(Number(c).toFixed(2))}%`);
  function cxSrcHtml(x, esc) {
    const names = x.u ? `<details class="cx-u"><summary>이름 보기</summary>${x.u.map(esc).join(", ")}</details>` : "";
    return `<li class="cx-src${x.e ? " ev" : ""}"><span class="cx-k">${CX_KIND[x.k] || ""}</span><span class="cx-w">${esc(x.w)}</span>`
      + (x.c != null ? `<b class="cx-c">${cxPct(x.c)}</b>` : "")
      + (x.x ? `<span class="cx-x">${esc(x.x)}</span>` : "")
      + (x.e ? `<span class="cx-ev">이벤트 때만</span>` : "") + names + `</li>`;
  }
  function cxMeta(row, groups) {
    const g = (groups.find((x) => x[0] === row.g) || [row.g, row.g])[1];
    return [g, CX_RARITY[row.r], row.p !== undefined ? (CX_POL[row.p] || "극성 없음") : "", row.d !== undefined ? `소모 ${row.d}` : "",
      row.m ? `최대 랭크 ${row.m}` : ""].filter(Boolean).join(" · ");
  }
  // ------------------------------------------------------------------ 여기까지 같은 규칙

  let D = null;            // /api/codex
  let kind = "mods";       // mods | arcanes | res
  let grp = "", rar = "", q = "", limit = 200, pick = null, seq = 0;
  const full = {};         // 영문 소문자 → 전체 얻는 곳

  async function load() {
    if (D) return render();
    $("#cxList").innerHTML = `<div class="cx-none">불러오는 중입니다…</div>`;
    let r;
    try {
      r = await api("/api/codex");
    } catch {
      r = { ok: false };
    }
    if (!r.ok) { $("#cxList").innerHTML = `<div class="cx-none">도감 자료를 불러오지 못했습니다.</div>`; return; }
    D = r;
    render();
  }

  let loose = false, effN = 0;  // 정확히 맞는 것이 없어서 비슷한 이름을 보여 주는 중 / 효과로 찾은 수
  function rows() {
    const qq = cxNorm(q), words = cxWords(q);
    const exact = D[kind].filter((x) => cxMatch(x, qq, grp, rar));
    const eff = !qq || kind === "res" ? [] : D[kind].filter((x) => !exact.includes(x) && cxEff(x, words, grp, rar));
    loose = false;
    effN = eff.length;
    if (exact.length || eff.length || !qq) return exact.concat(eff);
    const sk = cxSkel(qq), near = D[kind].filter((x) => cxLoose(x, sk, grp, rar));
    loose = near.length > 0;
    return near;
  }

  function render() {
    if (!D) return;
    $$cx(".cx-kind button").forEach((b) => b.classList.toggle("on", b.dataset.kind === kind));
    $("#cxRar").hidden = kind === "res";  // 자원은 희귀도 없음
    $("#cxQ").placeholder = kind === "res" ? "이름으로 찾기 (한글·영문)" : "이름·효과로 찾기 (예: 위력, 근접 치명타)";
    $("#cxChips").innerHTML = [["", "전체"], ...cxChipList(D, kind)].map(([id, name]) =>
      `<button type="button" class="chip${grp === id ? " target on" : ""}" data-cxg="${id}">${esc(name)}</button>`).join("");
    const list = rows();
    $("#cxCount").textContent = `${loose ? "비슷한 이름 " : ""}${list.length.toLocaleString()}개${effN ? ` (효과로 찾은 것 ${effN.toLocaleString()}개)` : ""}`;
    $("#cxList").innerHTML = list.length
      ? list.slice(0, limit).map((x) => `<button type="button" class="cx-row${pick === x ? " on" : ""}" data-cxn="${esc(x.n)}">
          <span class="cx-name"><b>${esc(x.k)}</b><span class="cx-rar r-${x.r}">${esc(CX_RARITY[x.r] || "")}</span></span>
          <span class="cx-eff">${esc(x.s || "")}</span></button>`).join("")
        + (list.length > limit ? `<button type="button" class="btn cx-more" data-cxmore>더 보기 (${(list.length - limit).toLocaleString()}개 남음)</button>` : "")
      : `<div class="cx-none">찾는 ${CX_KINDS[kind]}${kind === "mods" ? "가" : "이"} 없습니다.</div>`;
    renderDetail();
  }

  function renderDetail() {
    const box = $("#cxDetail");
    if (!pick) { box.innerHTML = `<div class="cx-none">왼쪽에서 하나를 고르면 효과와 얻는 곳이 나옵니다.</div>`; return; }
    const x = pick;
    const src = full[x.n.toLowerCase()] || x.src;
    box.innerHTML = `<div class="cx-d-head"><h2>${esc(x.k)}</h2><span class="cx-en">${esc(x.n)}</span></div>
      <div class="cx-meta">${esc(cxMeta(x, D.groups[kind]))}</div>
      ${x.s ? `<p class="cx-s">${kind === "res" ? "<b>획득 가능 장소</b> " : ""}${esc(x.s)}</p>` : ""}
      <h3>얻는 곳${x.ns ? ` <span class="h-note">${x.ns > 5 && !full[x.n.toLowerCase()] ? "확률 높은 5곳" : `${x.ns}곳`}</span>` : ""}</h3>
      ${src.length ? `<ul class="cx-srcs">${src.map((s) => cxSrcHtml(s, esc)).join("")}</ul>` : ""}
      ${x.h ? `<p class="cx-h">${esc(CX_SPECIAL[x.h] || "")}</p>` : ""}
      ${x.ns > 5 && !full[x.n.toLowerCase()] ? `<button type="button" class="btn" data-cxall>전부 보기 (${x.ns}곳)</button>` : ""}
      ${x.t ? `<div class="cx-price"><button type="button" class="btn" data-cxprice>시세 보기</button><span id="cxPriceOut"></span></div>` : ""}
      <p class="fine">확률은 공식 드롭표 기준입니다. 미션은 로테이션 한 번, 적은 한 마리, 현상금은 한 단계마다의 확률입니다.</p>`;
  }

  async function showAll() {
    const x = pick, my = ++seq;
    const r = await api(`/api/codex/src?n=${encodeURIComponent(x.n.toLowerCase())}`);
    if (my !== seq || pick !== x) return;
    if (!r.ok) return toast("얻는 곳을 불러오지 못했습니다.", "warn");
    full[x.n.toLowerCase()] = r.src;
    renderDetail();
  }

  async function showPrice() {
    const x = pick, out = $("#cxPriceOut");
    out.textContent = "시세 불러오는 중…";
    const r = await api("/api/market/prices", { names: [x.n] });
    if (pick !== x) return;
    const row = r.ok && r.rows[0];
    if (!row) { out.textContent = "마켓에서 찾지 못했습니다."; return; }
    out.innerHTML = row.error ? "시세를 불러오지 못했습니다."
      : `판매 최저가 <b>${row.sell == null ? "없음" : `${row.sell} 플래티넘`}</b> <a class="linklike" href="${esc(row.url)}" target="_blank" rel="noopener">마켓 ↗</a>`;
  }

  const $$cx = (s) => document.querySelectorAll(`#view-codex ${s}`);

  document.addEventListener("click", (e) => {
    if (!e.target.closest("#view-codex")) return;
    const k = e.target.closest("[data-kind]");
    if (k && k.dataset.kind !== kind) { kind = k.dataset.kind; grp = ""; rar = ""; $("#cxRar").value = ""; limit = 200; pick = null; return render(); }
    const g = e.target.closest("[data-cxg]");
    if (g) { grp = g.dataset.cxg; limit = 200; return render(); }
    if (e.target.closest("[data-cxmore]")) { limit += 200; return render(); }
    const n = e.target.closest("[data-cxn]");
    if (n) { pick = D[kind].find((x) => x.n === n.dataset.cxn) || null; seq++; return render(); }
    if (e.target.closest("[data-cxall]")) return showAll();
    if (e.target.closest("[data-cxprice]")) return showPrice();
  });
  document.addEventListener("input", (e) => {
    if (e.target.id === "cxQ") { q = e.target.value; limit = 200; render(); }
    if (e.target.id === "cxRar") { rar = e.target.value; limit = 200; render(); }
  });
  document.addEventListener("change", (e) => {
    if (e.target.id === "cxRar") { rar = e.target.value; limit = 200; render(); }
  });
  document.addEventListener("wf:view", (e) => { if (e.detail === "codex") load(); });
  if (!$("#view-codex").hidden) load();
})();
