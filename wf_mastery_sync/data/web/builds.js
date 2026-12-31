"use strict";
// 커뮤니티 탭 (빌드 · 질문·답변 · 공략·팁) + 상세 패널의 '커뮤니티 글'
(() => {
  const { api, toast, esc, josa, $, $$, showModal, hideModals } = window.WF;
  const SLOT_KO = { warframe: "워프레임", primary: "주무기", secondary: "보조무기", melee: "근접무기",
    companion: "동반자", companion_weapon: "동반자 무기", archwing: "아크윙", archweapon: "아크건", archmelee: "아크 근접" };
  const BOARD_KO = { build: "빌드", qna: "질문·답변", tips: "공략·팁", bug: "버그 신고", give: "나눔", idea: "건의", free: "자유" };
  // 게시판 맨 위 안내 (설정 v15: idea = 건의함, free = 자유게시판)
  const BOARD_GUIDE = { idea: "필요한 기능이나 추가했으면 하는 것이 있다면 여기 적어 주세요. 버그는 '버그 신고'에 올려 주세요.",
    free: "워프레임 이야기든 잡담이든 자유롭게 적는 곳입니다." };
  const POL = { mad: "V", vaz: "D", nar: "—", zen: "Z", una: "Ω", pen: "Y", umb: "U", any: "✱", uni: "✱", aur: "✱" };
  const POL_KO = { "": "극성 없음", mad: "마두라이", vaz: "바자린", nar: "나라몬", zen: "제누릭", una: "우나이루", pen: "펜자가", umb: "움브라", any: "만능 (옴니)" };
  const SLOT_POLS = ["", "mad", "vaz", "nar", "zen", "una", "pen", "umb", "any"];
  const NORMAL = ["0", "1", "2", "3", "4", "5", "6", "7"];
  const NORMAL10 = [...NORMAL, "8", "9"];
  // 동반자·아크(서버 설정 v11): 오라·엑실러스·아케인 없이 일반 칸만 (동반자 10칸, 나머지 8칸)
  const PLAIN = new Set(["companion", "companion_weapon", "archwing", "archweapon", "archmelee"]);
  const normalKeys = (kind) => (kind === "companion" ? NORMAL10 : NORMAL);
  const SLOT_NAME = { aura: "오라", stance: "스탠스", exilus: "엑실러스", arc0: "아케인", arc1: "아케인" };
  let ST = null;          // {enabled, me:{id, author:{name,mr}|null, mode:"pc"|"account"}, admin}
  let MODS = null;        // {mods, arcanes, shards}
  const feed = { mode: "community", cboard: "", board: "", slot: "", q: "", sort: "new", mine: false, fav: false, offset: 0, rows: [], seq: 0 };
  // 맨 위 탭 '빌드' = 빌드 게시판만 (종류 칸), '커뮤니티' = 빌드를 뺀 나머지 게시판 (전체 = 빌드 빼고 모두, 서버에는 board=-build)
  function setMode(m) {
    feed.mode = m === "build" ? "build" : "community";
    feed.board = feed.mode === "build" ? "build" : feed.cboard;
    $("#bBoard").hidden = feed.mode === "build";
    $("#bSlot").hidden = feed.mode !== "build";
    $("#bHead").innerHTML = feed.mode === "build" ? "빌드 <small>워프레임 · 무기 · 익절 무기 · 동반자 · 아크</small>"
      : "커뮤니티 <small>질문·답변 · 공략·팁 · 나눔 · 자유 · 건의함 · 버그 신고</small>";
  }
  const FAV = new Set();  // 즐겨찾기한 글 (favs.py, 여러 PC에서 쓰기를 켜면 휴대폰과 맞춤)
  async function loadFavs() {
    const r = await api("/api/favs");
    if (r?.ok) { FAV.clear(); r.ids.forEach((i) => FAV.add(i)); }
  }
  let current = null;     // 열린 글 {post, comments}
  let edit = null;        // 편집 중 {id?, board, item, mods, arcanes, shards}

  const ago = (iso) => {
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return "방금";
    if (s < 3600) return `${Math.floor(s / 60)}분 전`;
    if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
    if (s < 86400 * 30) return `${Math.floor(s / 86400)}일 전`;
    return new Date(iso).toLocaleDateString("ko-KR");
  };
  const norm = (s) => String(s || "").toLowerCase().replace(/[\s\-·'’]/g, "");
  const heart = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-9-9a5 5 0 0 1 9-3 5 5 0 0 1 9 3c-2 4.6-9 9-9 9z"/></svg>`;
  const bubble = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v11H9l-5 4z"/></svg>`;
  const utag = (x) => (x.tag ? `<span class="utag c-${esc(x.tag_color || "blue")}">${esc(x.tag)}</span>` : "");  // 관리자가 붙인 이름 태그 (설정 v14)
  const who = (x) => `<span class="author">${esc(x.author)}${utag(x)}${x.author_mr ? `<span class="mr">MR ${x.author_mr}</span>` : ""}${x.is_admin ? `<span class="admin-badge">관리자</span>` : ""}</span>`;

  // ------------------------------------------------------------------ 데이터
  async function status(fresh = false) {
    if (!ST || fresh) ST = await api(`/api/share/status${fresh ? "?fresh=1" : ""}`);
    renderWho();
    return ST;
  }
  async function modData() {
    if (!MODS) MODS = await api("/api/share/mods");
    return MODS;
  }
  const modByName = (n) => MODS?.mods.find((m) => m.n === n);
  const arcByName = (n) => MODS?.arcanes.find((m) => m.n === n);
  const shardColor = (id) => MODS?.shards.colors.find((c) => c.id === id);
  const shardStat = (c, s) => (MODS?.shards.stats[c] || []).find((x) => x.id === s);

  // ------------------------------------------------------------------ 모드 칸 (게임 화면처럼: 오라/스탠스 · 엑실러스 · 일반 8칸 · 아케인)
  // 칸 모양(kind): 보통은 글의 slot 그대로. 익절 근접 무기(스탠스 칸 없음)는 "melee-x" — 스탠스가 되는 가루다 탈론즈는 보통 근접
  const topKind = (itemSlot) => (itemSlot === "warframe" ? "aura" : itemSlot === "melee" ? "stance" : null);
  const exaltedRow = (key) => (window.WF.items() || []).find((r) => r.key === key && r.slot === "exalted");
  const kindOf = (slot, key) => (slot === "melee" && exaltedRow(key) && !exaltedRow(key).stance ? "melee-x" : slot);
  const exaltedKeys = () => (window.WF.items() || []).filter((r) => r.slot === "exalted" || r.frame?.key).map((r) => r.key);
  // 워프레임 ↔ 익절 무기 빌드 (컬렉션 행의 exalted·frame 바로 가기): 워프레임 글이면 그 익절 무기들, 익절 무기 글이면 그 워프레임
  //  write = 아직 빌드가 없을 때 [+ ○○ 빌드 쓰기] (익절 무기는 기본형만 — 프라임도 모드는 같음)
  function relatedOf(key) {
    const row = (window.WF.items() || []).find((r) => r.key === key);
    if (!row) return null;
    if ((row.exalted || []).length) {
      const base = row.exalted.filter((x) => x.variant === "기본");
      const write = (base.length ? base : row.exalted).slice(0, 3).map((x) => ({ key: x.key, ko: x.ko }));
      return { title: `익절 무기 빌드 · ${write.map((x) => x.ko).join(" · ")}`, tag: true, keys: row.exalted.map((x) => x.key),
        name: write.map((x) => x.ko).join(" · "), write };
    }
    if (row.frame?.key) return { title: `워프레임 빌드 · ${row.frame.ko}`, keys: [row.frame.key], name: row.frame.ko, write: [{ key: row.frame.key, ko: row.frame.ko }] };
    return null;
  }
  const relCardHtml = (p, tag, attr = "data-id") => `<button type="button" class="d-build" ${attr}="${esc(p.id)}"><b>${tag && p.item_name ? `<span class="tag">${esc(p.item_name)}</span> ` : ""}${esc(p.title)}</b>
      <span>${esc(p.author)} · ${ago(p.created_at)}</span><span class="b-stat ${p.liked ? "liked" : ""}">${heart}${p.likes}</span><span class="b-stat">${bubble}${p.comment_count}</span></button>`;
  async function loadRelated(p) {
    const rel = p.board === "build" ? relatedOf(p.item_key) : null;
    if (!rel) return;
    const r = await api(`/api/share/posts?board=build&items=${encodeURIComponent(rel.keys.join(","))}&sort=likes&limit=6`).catch(() => null);
    if (current?.post?.id !== p.id) return;
    current.related = { ...rel, posts: r?.ok ? r.posts.filter((x) => x.id !== p.id) : null, more: !!r?.more };
    if (pick.open && !pick.q) pickSearch("");
    const el = $("#bdRelated");
    if (el) el.outerHTML = relatedHtml();
  }
  function relatedHtml() {
    const r0 = current?.related;
    if (!r0) return `<div id="bdRelated"></div>`;
    const paired = new Set((current.post.pairs || []).map((x) => x.id));  // 같이 쓰는 빌드로 이어 둔 것은 위에 이미 보임
    if (r0.posts?.length && r0.posts.every((x) => paired.has(x.id))) return `<div id="bdRelated"></div>`;  // 다 위에 있음
    const rel = { ...r0, posts: r0.posts && r0.posts.filter((x) => !paired.has(x.id)) };
    const list = rel.posts == null ? `<div class="fine">불러오지 못했습니다.</div>`
      : rel.posts.length ? rel.posts.map((x) => relCardHtml(x, rel.tag)).join("") + (rel.more ? `<div class="fine">더 있습니다 — 목록에서 '${esc(rel.name)}'(으)로 찾아보세요.</div>` : "")
      : `<div class="fine">아직 올라온 빌드가 없습니다.</div>`;
    const write = rel.posts && !rel.posts.length && (rel.write || []).length
      ? `<div class="btn-row">${rel.write.map((x) => `<button type="button" class="btn small" data-rel-write="${esc(x.key)}">+ ${esc(x.ko)} 빌드 쓰기</button>`).join("")}</div>` : "";
    return `<div class="d-sec" id="bdRelated"><h3>${esc(rel.title)}</h3><div class="d-builds">${list}</div>${write}</div>`;
  }
  // 같이 쓰는 빌드 (설정 v17 post_pairs): 글쓴이가 직접 이어 둔 빌드. 양쪽 글 위쪽에 보임.
  //  둘 중 하나는 내 빌드여야 이을 수 있음 (관리자는 아무 글이나) → 남의 글에서는 내 빌드만 고를 수 있게
  const pick = { open: false, q: "", rows: null, seq: 0 };
  const ownsCur = () => !!(current?.post?.mine || ST?.admin);
  function pairsHtml() {
    const p = current?.post;
    const list = p?.pairs;
    if (p?.board !== "build" || list == null) return `<div id="bdPairs"></div>`;  // 설정 v17 전 서버
    const can = !!ST?.me?.author;
    if (!list.length && !can) return `<div id="bdPairs"></div>`;
    const cards = list.map((x) => `<div class="pair-card">${relCardHtml(x, true)}${ownsCur() || x.mine
      ? `<button type="button" class="pair-x" data-unpair="${esc(x.id)}" title="같이 쓰기에서 빼기" aria-label="같이 쓰기에서 빼기">×</button>` : ""}</div>`).join("");
    return `<div class="d-sec pairs" id="bdPairs"><h3>🔗 같이 쓰는 빌드${list.length ? ` ${list.length}` : ""}</h3>
      ${list.length ? `<div class="d-builds">${cards}</div>` : `<div class="fine">워프레임 빌드에 익절 무기·주무기 빌드처럼 같이 쓰는 빌드를 이어 두면 양쪽 글에 다 보입니다.</div>`}
      ${can && list.length < 8 ? `<button type="button" class="btn small" data-act="pair-open">${pick.open ? "닫기" : "+ 같이 쓰는 빌드 잇기"}</button>` : ""}
      ${pick.open ? `<div class="pair-pick"><input type="search" id="pairQ" value="${esc(pick.q)}" placeholder="${ownsCur() ? "빌드 이름·제목·글쓴이로 찾기" : "내 빌드 중에서 찾기"}" autocomplete="off">
        <div class="fine">${ownsCur() ? "" : "남의 글에는 <b>내 빌드</b>만 이을 수 있습니다. "}누르면 바로 이어집니다.</div>
        <div class="d-builds" id="pairRes">${pickResHtml()}</div></div>` : ""}</div>`;
  }
  function pickResHtml() {
    if (pick.rows == null) return `<div class="fine">불러오는 중…</div>`;
    const skip = new Set([current.post.id, ...(current.post.pairs || []).map((x) => x.id)]);
    const rows = pick.rows.filter((x) => !skip.has(x.id));
    return rows.length ? rows.map((x) => relCardHtml(x, true, "data-pair")).join("") : `<div class="fine">${pick.q ? "찾는 빌드가 없습니다." : "고를 빌드가 없습니다. 이름으로 찾아보세요."}</div>`;
  }
  async function pickSearch(q) {
    pick.q = q;
    const seq = ++pick.seq;
    const mine = ownsCur() ? "" : "&mine=1";
    let rows;
    if (q.trim()) {
      const r = await api(`/api/share/posts?board=build&sort=likes&limit=15&q=${encodeURIComponent(q.trim())}${mine}`).catch(() => null);
      rows = r?.ok ? r.posts : [];
    } else {  // 처음: (내 글이면) 워프레임 ↔ 익절 무기 빌드 + 내 빌드
      const r = await api(`/api/share/posts?board=build&limit=20${mine || "&mine=1"}`).catch(() => null);
      const rel = ownsCur() ? (current?.related?.posts || []) : [];
      const seen = new Set();
      rows = [...rel, ...(r?.ok ? r.posts : [])].filter((x) => !seen.has(x.id) && seen.add(x.id));
    }
    if (seq !== pick.seq) return;
    pick.rows = rows;
    const el = $("#pairRes");
    if (el) el.innerHTML = pickResHtml();
  }
  async function setPair(other, on) {
    const id = current.post.id;
    const r = await api("/api/share/pair", { a: id, b: other, on });
    if (!r?.ok) { toast(esc(r?.message || "저장하지 못했습니다."), "warn", 6000); return; }
    if (current?.post?.id !== id) return;
    current.post.pairs = r.pairs ?? current.post.pairs;
    if (on) { pick.open = false; toast("같이 쓰는 빌드로 이었습니다. 저쪽 글에도 보입니다.", "ok"); }
    renderPost();
  }
  const arcCount = (itemSlot) => (PLAIN.has(itemSlot) ? 0 : itemSlot === "warframe" ? 2 : 1);
  const slotKeys = (itemSlot) => (PLAIN.has(itemSlot) ? normalKeys(itemSlot)
    : [...(topKind(itemSlot) ? [topKind(itemSlot)] : []), "exilus", ...NORMAL]);
  const slotLabel = (k) => SLOT_NAME[k] || `${Number(k) + 1}번 칸`;

  // 이 칸에 이 모드를 넣을 수 있나
  function fits(k, d) {
    if (!d) return false;
    const isTop = !!d.a || d.g === "stance";
    if (k === "aura") return !!d.a;
    if (k === "stance") return d.g === "stance";
    if (k === "exilus") return !!d.x && !isTop;
    return !isTop;
  }

  // ------------------------------------------------------------------ 리벤 추천 옵션 (2.24.0)
  //  리벤 모드 칸의 rv = {p: [좋은 옵션], n: [괜찮은 마이너스]} (마켓 리벤 옵션 slug, data/riven_attrs.json).
  //  글쓰기에서 옵션을 누를 때마다 + → − → 빼기. PC builds.js ↔ 휴대폰 docs/app.js 같은 규칙 (저장 정리는 share.py clean_payload)
  const RV_MAX = { p: 4, n: 2 };
  const RV_SLUG = /^[a-z_/]{1,60}$/;
  const RV_FIRST = ["critical_chance", "critical_damage", "multishot", "base_damage_/_melee_damage", "status_chance", "fire_rate_/_attack_speed",
    "range", "toxin_damage", "heat_damage", "cold_damage", "electric_damage", "slash_damage", "impact_damage", "puncture_damage"];
  const isRiven = (e) => e?.n === "Riven Mod";
  // 근접 모드를 끼는 동반자 무기: 하운드 무기(라세르텐·아카텐·바토텐)와 디컨스트럭터 (나머지는 소총·산탄총 모드)
  const petMelee = (it) => it?.slot === "companion_weapon" && (/하운드/.test(it.wtype || "") || /^deconstructor/.test(it.key || ""));
  function rivenType(slot, wtype) {  // 마켓 리벤 옵션의 무기 종류
    if (slot === "melee" || slot === "melee-x") return "melee";
    if (slot === "archweapon") return "archgun";
    if (slot === "secondary") return "pistol";
    if (slot === "primary" || slot === "companion_weapon") return /산탄/.test(wtype || "") ? "shotgun" : "rifle";
    return "";
  }
  function rvTidy(rv) {  // 모양만 정리 (모르는 옵션도 그대로: 새 옵션이 생겨도 지우지 않게)
    if (!rv || typeof rv !== "object") return null;
    const seen = new Set(), out = { p: [], n: [] };
    for (const side of ["p", "n"]) {
      for (const s of Array.isArray(rv[side]) ? rv[side] : []) {
        if (typeof s === "string" && RV_SLUG.test(s) && !seen.has(s) && out[side].length < RV_MAX[side]) { seen.add(s); out[side].push(s); }
      }
    }
    return out.p.length || out.n.length ? out : null;
  }
  function rvChoices(attrs, type) {
    const all = Object.keys(attrs || {}).filter((s) => { const ex = attrs[s][2] || ""; return !ex || ex.split(",").includes(type); });
    const rank = (s) => { const i = RV_FIRST.indexOf(s); return i < 0 ? 99 : i; };
    return all.sort((a, b) => rank(a) - rank(b) || (attrs[a][0] < attrs[b][0] ? -1 : attrs[a][0] > attrs[b][0] ? 1 : 0));
  }
  function rvNext(rv, slug, attrs) {  // 누를 때마다: 없음 → + → − → 없음 (+만·−만 되는 옵션, 꽉 찬 쪽은 건너뜀)
    const cur = rvTidy(rv) || { p: [], n: [] };
    const st = cur.p.includes(slug) ? "p" : cur.n.includes(slug) ? "n" : "";
    const flag = attrs?.[slug]?.[3] || "";
    const okP = flag !== "-" && cur.p.length < RV_MAX.p, okN = flag !== "+" && cur.n.length < RV_MAX.n;
    const next = st === "" ? (okP ? "p" : okN ? "n" : "") : st === "p" ? (okN ? "n" : "") : "";
    const out = { p: cur.p.filter((s) => s !== slug), n: cur.n.filter((s) => s !== slug) };
    if (next) out[next].push(slug);
    return rvTidy(out);
  }
  const rvName = (attrs, s) => attrs?.[s]?.[0] || s.replace(/_/g, " ");
  function rvEditHtml(rv, attrs, type) {
    const cur = rvTidy(rv) || { p: [], n: [] };
    const chips = rvChoices(attrs, type).map((s) => {
      const st = cur.p.includes(s) ? "p" : cur.n.includes(s) ? "n" : "";
      return `<button type="button" class="rv-chip ${st}" data-rv="${esc(s)}" aria-pressed="${!!st}">${st === "p" ? "+ " : st === "n" ? "− " : ""}${esc(rvName(attrs, s))}</button>`;
    }).join("");
    return `<div class="rv-head"><b>리벤 추천 옵션</b> <span class="fine">누를 때마다 <b class="rv-p">+ 좋은 옵션</b> → <b class="rv-n">− 괜찮은 마이너스</b> → 빼기 (+ ${RV_MAX.p}개, − ${RV_MAX.n}개까지)</span></div>
      <div class="rv-chips">${chips || `<span class="fine">옵션 목록을 불러오지 못했습니다.</span>`}</div>`;
  }
  function rvViewHtml(rv, attrs) {
    const cur = rvTidy(rv);
    if (!cur) return "";
    return `<div class="rv-rec"><span class="rv-t">리벤 추천</span>${cur.p.map((s) => `<span class="rv-chip p">+ ${esc(rvName(attrs, s))}</span>`).join("")}${cur.n.map((s) => `<span class="rv-chip n">− ${esc(rvName(attrs, s))}</span>`).join("")}</div>`;
  }

  // 글의 mods 목록 → 칸. 예전 글(칸 정보 없음)은 오라·스탠스는 맨 위, 나머지는 차례대로.
  function toSlots(mods, itemSlot) {
    const keys = slotKeys(itemSlot);
    const top = topKind(itemSlot);
    const slots = {}, pol = {}, extra = [], rest = [];
    for (const m of mods || []) {
      const k = m.s === undefined || m.s === null ? null : String(m.s);
      if (k !== null && keys.includes(k) && !slots[k]) {
        slots[k] = { n: m.n, r: m.r, ...(m.rv ? { rv: m.rv } : {}) };
        if (m.sp) pol[k] = m.sp;
      } else rest.push(m);
    }
    for (const m of rest) {
      const d = modByName(m.n);
      let k = null;
      if (top && d && fits(top, d) && !slots[top]) k = top;
      else if (!(d?.a || d?.g === "stance")) k = normalKeys(itemSlot).find((x) => !slots[x]) || (!PLAIN.has(itemSlot) && !slots.exilus && d?.x ? "exilus" : null);
      if (k) { slots[k] = { n: m.n, r: m.r, ...(m.rv ? { rv: m.rv } : {}) }; if (m.sp) pol[k] = m.sp; } else extra.push(m);
    }
    return { slots, pol, extra };
  }

  function fromSlots(slots, pol, itemSlot) {
    return slotKeys(itemSlot).filter((k) => slots[k]).map((k) => {
      const e = { n: slots[k].n, s: /^\d$/.test(k) ? Number(k) : k };
      if (slots[k].r !== undefined && slots[k].r !== null) e.r = slots[k].r;
      if (pol[k]) e.sp = pol[k];
      const rv = isRiven(slots[k]) ? rvTidy(slots[k].rv) : null;
      if (rv) e.rv = rv;  // 리벤 추천 옵션
      return e;
    });
  }

  // 모드 하나의 소모량 (+ 칸 극성). 오라·스탠스는 수용량을 늘려 줌 (gain)
  //  극성이 맞으면 소모 절반(올림)·늘려 주는 양 2배, 안 맞으면 소모 +25%·늘려 주는 양 −25% (반올림)
  function drain(entry, slotPol) {
    const d = modByName(entry.n);
    if (!d || typeof d.d !== "number") return null;
    const r = entry.r ?? d.m ?? 0;
    const gain = d.d < 0;
    const v = gain ? -d.d + r : d.d + r;
    const mp = d.p;
    const state = !slotPol ? "" : slotPol === "any" || slotPol === mp || mp === "uni" || mp === "aur" ? "match" : "mis";
    const q = Math.floor(v / 4 + 0.5);
    if (gain) return { gain: state === "match" ? v * 2 : state === "mis" ? v - q : v, state };
    return { cost: state === "match" ? Math.ceil(v / 2) : state === "mis" ? v + q : v, state };
  }

  // 수용량 = 최대 랭크 (쿠바·테넷 등 40랭크 무기는 40) × 리액터·카탈리스트면 2
  function capacity(slots, pol, itemSlot, reactor = true, maxRank = 30) {
    let total = (reactor ? 2 : 1) * (maxRank || 30), used = 0, known = true;
    for (const k of slotKeys(itemSlot)) {
      if (!slots[k]) continue;
      const x = drain(slots[k], pol[k]);
      if (!x) { known = false; continue; }
      if (x.gain !== undefined) total += x.gain; else used += x.cost;
    }
    return { total, used, left: total - used, known };
  }

  function polBadge(p, k, editable) {
    const g = POL[p] || "";
    const title = `${slotLabel(k)} 극성: ${POL_KO[p || ""]}${editable ? " (눌러서 바꾸기)" : ""}`;
    return editable
      ? `<button type="button" class="s-pol ${p ? "on" : ""}" data-act="pol" title="${title}" aria-label="${title}">${g || ""}</button>`
      : `<span class="s-pol ${p ? "on" : ""}" title="${title}">${g}</span>`;
  }

  function slotHtml(k, entry, p, editable, active) {
    const d = entry ? modByName(entry.n) : null;
    const isTop = k === "aura" || k === "stance";
    if (!entry) {
      return `<div class="slot empty ${isTop ? "top" : ""} ${k === "exilus" ? "exi" : ""} ${active ? "active" : ""}" data-k="${k}" ${editable ? `tabindex="0" role="button" aria-label="${slotLabel(k)}에 모드 넣기"` : ""}>
        ${polBadge(p, k, editable)}<div class="s-name">${editable ? `+ ${slotLabel(k)}` : slotLabel(k)}</div>
        <div class="s-sub">${isTop || k === "exilus" ? slotLabel(k) : editable ? "비어 있음" : ""}</div></div>`;
    }
    const x = drain(entry, p);
    const r = entry.r ?? d?.m;
    const num = x ? (x.gain !== undefined ? `+${x.gain}` : `${x.cost}`) : "";
    return `<div class="slot filled ${isTop ? "top" : ""} ${k === "exilus" ? "exi" : ""} ${d?.r ? `r-${d.r}` : ""} ${active ? "active" : ""}" data-k="${k}"
        ${editable ? `draggable="true" tabindex="0" role="button" aria-label="${esc(d ? d.k : entry.n)} (${slotLabel(k)}) 바꾸기"` : ""} title="${esc((d?.s || entry.n) + (d?.c ? ` · ${d.c} 전용` : ""))}">
      ${polBadge(p, k, editable)}
      <span class="s-cost ${x?.state || ""}" title="${x?.gain !== undefined ? "수용량을 늘려 줍니다" : "소모량"}">${num}<i>${esc(POL[d?.p] || "")}</i></span>
      <div class="s-name">${esc(d ? d.k : entry.n)}</div>
      <div class="s-sub">${editable
        ? `<span class="s-rank"><button type="button" data-act="rk-" aria-label="랭크 내리기">−</button><span>랭크 ${r ?? "?"}${d?.m !== undefined ? `/${d.m}` : ""}</span><button type="button" data-act="rk+" aria-label="랭크 올리기">+</button></span>`
        : `랭크 ${r ?? "?"}${d?.m !== undefined ? `/${d.m}` : ""}`}${isTop || k === "exilus" ? ` <span class="s-kind">${slotLabel(k)}</span>` : ""}</div>
      ${editable ? `<button type="button" class="s-x" data-act="slot-x" aria-label="빼기">×</button>` : ""}
    </div>`;
  }

  function arcHtml(i, a, editable, active) {
    const d = a ? arcByName(a.n) : null;
    const k = `arc${i}`;
    if (!a) {
      return `<div class="slot arc empty ${active ? "active" : ""}" data-k="${k}" ${editable ? `tabindex="0" role="button" aria-label="아케인 넣기"` : ""}>
        <div class="s-name">${editable ? "+ 아케인" : "아케인"}</div><div class="s-sub">아케인</div></div>`;
    }
    return `<div class="slot arc filled ${active ? "active" : ""}" data-k="${k}" ${editable ? `tabindex="0" role="button"` : ""} title="${esc(d?.s || a.n)}">
      <div class="s-name">${esc(d ? d.k : a.n)}</div><div class="s-sub"><span class="s-kind">아케인</span></div>
      ${editable ? `<button type="button" class="s-x" data-act="slot-x" aria-label="빼기">×</button>` : ""}</div>`;
  }

  // 게임 화면처럼: 윗줄 = 오라/스탠스 · 엑실러스 | 아케인, 아래 두 줄 = 일반 8칸
  function boardHtml(slots, pol, arcs, itemSlot, editable, activeKey) {
    const top = topKind(itemSlot);
    const n = arcCount(itemSlot);
    if (PLAIN.has(itemSlot)) return normalKeys(itemSlot).map((k) => slotHtml(k, slots[k], pol[k], editable, activeKey === k)).join("");
    const cells = [
      top ? slotHtml(top, slots[top], pol[top], editable, activeKey === top) : `<div class="slot spacer" aria-hidden="true"></div>`,
      slotHtml("exilus", slots.exilus, pol.exilus, editable, activeKey === "exilus"),
      ...[0, 1].map((i) => (i < n ? arcHtml(i, arcs[i], editable, activeKey === `arc${i}`) : `<div class="slot spacer" aria-hidden="true"></div>`)),
      ...NORMAL.map((k) => slotHtml(k, slots[k], pol[k], editable, activeKey === k)),
    ];
    return cells.join("");
  }

  function capHtml(cap, editable, reactor) {
    if (!cap.known && !editable) return "";
    const pct = Math.max(0, Math.min(100, (cap.used / Math.max(cap.total, 1)) * 100));
    const over = cap.left < 0;
    return `<div class="cap-row"><span>수용량</span><b class="${over ? "over" : ""}">${cap.left}</b><span>/ ${cap.total} ${over ? `<b class="over">${-cap.left} 넘침</b>` : "남음"}</span>
      ${cap.known ? "" : `<span class="fine-inline">(소모량을 모르는 모드가 있습니다)</span>`}
      <span class="spacer"></span>
      ${editable ? `<label class="check"><input type="checkbox" id="beReactor" ${reactor ? "checked" : ""}> 오로킨 리액터·카탈리스트 (×2)</label>` : `<span class="fine-inline">리액터·카탈리스트 기준</span>`}</div>
      <div class="cap-bar ${over ? "over" : ""}"><i style="width:${pct}%"></i></div>`;
  }

  function renderWho() {
    const el = $("#shareWho");
    if (!ST?.enabled) { el.innerHTML = ""; return; }
    const a = ST.me.author;
    const linked = ST.me.mode === "account";
    el.innerHTML = a
      ? `글쓴이 ${who({ author: a.name, author_mr: a.mr, is_admin: ST.admin })}
         <button type="button" class="acct-chip ${linked ? "on" : ""}" id="shareAcct"
           title="${linked ? "워프레임 계정 + 커뮤니티 비밀번호로 묶여 있습니다. 다른 PC에서도 같은 비밀번호로 쓸 수 있습니다." : "지금은 이 PC에서만 '내 글'로 알아봅니다. 눌러서 여러 PC에서 쓰기"}">${linked ? "여러 PC ✓" : "이 PC 전용"}</button>`
      : `<span class="muted">계정 연결·동기화 후 글쓰기 가능</span>`;
    const b = $("#shareAcct");
    if (b) b.onclick = openAcct;
  }

  // 글쓰기·댓글·추천은 계정 연결(워프레임 닉네임)한 사람만
  async function needAuthor() {
    await status();
    if (ST.me.author) return true;
    toast("컬렉션 탭에서 <b>계정 연결</b> 후 <b>[동기화]</b>를 한 번 하면 글을 쓸 수 있습니다. 글쓴이는 워프레임 닉네임으로 표시됩니다.", "warn", 6000);
    return false;
  }

  // ------------------------------------------------------------------ 목록
  async function loadFeed(reset = true) {
    await status();
    const err = $("#shareError");
    if (!ST.enabled) {
      err.hidden = false;
      err.textContent = "커뮤니티가 설정돼 있지 않습니다.";
      return;
    }
    if (reset) { feed.offset = 0; feed.rows = []; }
    const seq = ++feed.seq;
    if (reset) await loadFavs();  // 게시판을 바꾸면 늦게 온 예전 목록은 버림
    // '익절 무기' 칸: 글의 slot 은 모드 종류(근접·주무기…)라서 익절 무기 이름들로 거름 (가루다 탈론즈처럼 워프레임이 정해진 보통 무기도)
    const exk = feed.board === "build" && feed.slot === "exalted" ? exaltedKeys() : null;
    const qs = new URLSearchParams({ board: feed.mode === "community" && !feed.board ? "-build" : feed.board, slot: feed.board === "build" && !exk ? feed.slot : "", q: feed.q, sort: feed.sort,
      mine: feed.mine ? "1" : "0", fav: feed.fav ? "1" : "0", offset: feed.offset, limit: 30 });
    if (exk) qs.set("items", exk.join(","));
    const r = await api(`/api/share/posts?${qs}`);
    if (seq !== feed.seq) return;
    if (!r.ok) {
      err.hidden = false;
      err.textContent = r.message;
      if (reset) $("#bList").innerHTML = "";
      return;
    }
    err.hidden = true;
    await modData();
    if (seq !== feed.seq) return;
    feed.rows = feed.rows.concat(r.posts);
    feed.offset += r.posts.length;
    $("#bMore").hidden = !r.more;
    $("#bList").innerHTML = (BOARD_GUIDE[feed.board] ? `<div class="d-box board-guide">${BOARD_GUIDE[feed.board]}</div>` : "") + (feed.rows.length
      ? feed.rows.map(cardHtml).join("")
      : `<div class="muted-box">${feed.fav ? "즐겨찾기한 글이 없습니다. 글을 열고 [☆ 즐겨찾기]를 누르면 여기 모입니다." : feed.mine ? "아직 쓴 글이 없습니다." : feed.q || feed.slot ? "조건에 맞는 글이 없습니다." : "아직 글이 없습니다. 첫 글을 써 보세요!"}</div>`);
  }

  const modLabel = (m) => modByName(m.n)?.k || m.n;

  function shardDots(shards) {
    if (!shards?.length) return "";
    return `<span class="s-dots">${shards.map((s) => `<i style="--c:${shardColor(s.c)?.hex || "#888"}" class="${s.t ? "tau" : ""}" title="${esc(shardStat(s.c, s.s)?.name || "")}"></i>`).join("")}</span>`;
  }

  function tags(p, newNotice = false) {  // 안 읽은 공지는 '새 공지' 하나만
    return `${p.pinned && !newNotice ? `<span class="tag pin">공지</span>` : ""}<span class="tag b-${p.board}">${BOARD_KO[p.board] || ""}</span>`
      + (p.board === "qna" ? (p.solved ? `<span class="tag solved">해결됨</span>` : `<span class="tag open">답변 대기</span>`) : "")
      + (p.board === "give" ? (p.solved ? `<span class="tag done">나눔 완료</span>` : `<span class="tag open">나눔 중</span>`) : "")
      + (p.board === "bug" ? (p.solved ? `<span class="tag solved">해결됨</span>` : `<span class="tag open">처리 전</span>`) : "");  // 설정 v22
  }

  function cardHtml(p) {
    let mid = "";
    if (p.board === "build") {
      const mods = (p.mods || []).slice(0, 6).map((m) => `<span class="mchip">${esc(modLabel(m))}</span>`).join("");
      const more = (p.mods || []).length > 6 ? `<span class="mchip extra">+${p.mods.length - 6}</span>` : "";
      mid = `<div class="b-mods">${mods}${more}</div>`;
    } else {
      mid = `<div class="b-excerpt">${esc(p.body)}</div>`;
    }
    const nNew = NT.byPost[p.id] || 0, newBug = NT.bugs.has(p.id), newNotice = NT.loaded && p.pinned && !NT.noticeRead.has(p.id);
    const unread = (newNotice ? `<span class="tag unread notice">새 공지</span>` : "")
      + (nNew ? `<span class="tag unread">새 ${p.board === "qna" ? "답변" : "댓글"} ${nNew}</span>` : "") + (newBug ? `<span class="tag unread">새 신고</span>` : "");
    return `<article class="bcard ${p.pinned ? "pinned" : ""} ${newNotice ? "unread-notice" : nNew || newBug ? "unread" : ""}" tabindex="0" data-id="${esc(p.id)}">
      <div class="b-top">${FAV.has(p.id) ? `<span class="tag fav" title="즐겨찾기">★</span>` : ""}${unread}${tags(p, newNotice)}${p.item_name ? `<b class="b-item">${esc(p.item_name)}</b>` : ""}${p.board === "build" ? shardDots(p.shards) : ""}${p.image_count ? `<span class="tag img">이미지 ${p.image_count}</span>` : ""}${p.file_count ? `<span class="tag img">기록 ${p.file_count}</span>` : ""}</div>
      <div class="b-title">${esc(p.title)}</div>
      ${mid}
      <div class="b-foot"><span class="b-by">${who(p)}${p.mine ? ` <span class="tag hot">나</span>` : ""} · ${ago(p.created_at)}</span>
        <span class="b-stat ${p.liked ? "liked" : ""}">${heart}${p.likes}</span><span class="b-stat">${bubble}${p.comment_count}</span></div>
    </article>`;
  }

  // ------------------------------------------------------------------ 글 보기
  async function openPost(id) {
    const r = await api(`/api/share/post?id=${encodeURIComponent(id)}`);
    if (!r.ok) return toast(esc(r.message), "warn");
    await modData();
    await status();
    current = r;
    Object.assign(pick, { open: false, q: "", rows: null });
    renderPost();
    showModal("#buildModal");
    loadRelated(r.post);
    loadNotify();  // 열어 본 글은 읽음 (서버가 기록) → 숫자·강조 새로
  }

  // ------------------------------------------------------------------ 알림 (새 댓글·채택·버그 신고, 안 읽은 공지)
  let NT = { loaded: false, items: [], count: 0, byPost: {}, bugs: new Set(), noticeRead: new Set(), popup: true };
  const NT_ICON = {
    comment: bubble,
    mention: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.6"/><path d="M15.6 12v1.6a2.4 2.4 0 0 0 4.8 0V12a8.4 8.4 0 1 0-3.3 6.7"/></svg>`,
    accepted: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`,
    bug: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 8a4 4 0 0 1 4 4v3a4 4 0 0 1-8 0v-3a4 4 0 0 1 4-4zM9 6l1.5 2M15 6l-1.5 2M4 12h4M16 12h4M5 18l3-1.5M19 18l-3-1.5"/></svg>`,
    edited: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4"/></svg>`,
    news: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l2.5 5.5L20 9.5l-4 4 1 6-5-3-5 3 1-6-4-4 5.5-1z"/></svg>`,
  };
  const newsUnread = () => !!window.wfNews?.unread();  // 안 읽은 업데이트 소식 (app.js)
  const newsItemHtml = () => `<button type="button" class="np-item news" data-news="1">
      <span class="np-ico">${NT_ICON.news}</span>
      <span class="np-title"><span class="tag hot">업데이트 소식</span> v${esc(window.wfNews.version())}</span>
      <span class="np-sub">새 버전에서 바뀐 것을 확인해 보세요</span></button>`;
  // 수정 기록 한 줄: "샤드 추가, 모드 변경" (notify.py 의 edit_text 와 같게)
  const EDIT_F = { title: "제목", body: "내용", mods: "모드", arcanes: "아케인", shards: "샤드", forma: "포르마", link: "링크", images: "사진" };
  const EDIT_OP = { add: "추가", mod: "변경", del: "삭제" };
  const editText = (changes) => (Array.isArray(changes) ? changes : []).map((c) => `${EDIT_F[c.f] || esc(c.f)} ${EDIT_OP[c.op] || "변경"}`).join(", ");
  async function loadNotify(fresh = false) {
    let r;
    try { r = await api(`/api/notify${fresh ? "?fresh=1" : ""}`); } catch { return; }
    if (!r?.ok) return;
    NT = { ...r, loaded: true, bugs: new Set(r.bugs || []), noticeRead: new Set(r.noticeRead || []) };
    renderNotify();
    if (!$("#view-builds").hidden && feed.rows.length) $("#bList").innerHTML = feed.rows.map(cardHtml).join("");
  }
  function notifyItemHtml(it) {
    const when = `<time>${ago(new Date(it.at).toISOString())}</time>`;
    let label, sub;
    if (it.kind === "accepted") {
      label = `<span class="tag solved">채택</span>`;
      sub = "내 답이 채택되었습니다";
    } else if (it.kind === "bug") {
      label = it.board === "idea" ? `<span class="tag b-idea">건의</span>` : `<span class="tag b-bug">버그 신고</span>`;
      sub = `${esc(it.lastWho)} 님이 올렸습니다`;
    } else if (it.kind === "mention") {  // 나를 태그함 (@내이름)
      label = `<span class="tag hot">@ 태그</span>`;
      sub = `<b>${esc(it.lastWho)}</b> 님이 나를 태그했습니다${it.count > 1 ? ` (${it.count}개)` : ""}: ${esc(it.last)}`;
    } else if (it.kind === "edited") {
      label = `<span class="tag hot">내 글 수정됨</span>`;
      sub = `관리자 <b>${esc(it.lastWho)}</b> 님이 내 글을 수정했습니다 · ${esc(editText(it.changes))}`;
    } else {
      label = `<span class="tag ${it.mine ? "hot" : ""}">${it.mine ? "내 글" : "댓글 단 글"}</span>`;
      const others = it.who.length > 1 ? ` 외 ${it.who.length - 1}명` : "";
      sub = `새 ${it.board === "qna" ? "답변" : "댓글"}${it.count > 1 ? ` ${it.count}개` : ""} · <b>${esc(it.lastWho)}</b>${others}: ${esc(it.last)}`;
    }
    return `<button type="button" class="np-item ${it.kind}" data-post="${esc(it.post_id)}">
      <span class="np-ico">${NT_ICON[it.kind] || ""}</span>
      <span class="np-title">${label} ${esc(it.title)}</span>
      <span class="np-sub">${sub}${when}</span></button>`;
  }
  function renderNotify() {
    const news = newsUnread(), n = (NT.count || 0) + (news ? 1 : 0);
    for (const el of [$("#notifyBadge"), $("#notifyN")]) {
      el.hidden = !n;
      el.textContent = n > 99 ? "99+" : String(n);
    }
    $("#notifyBtn").classList.toggle("has", n > 0);
    $("#notifyBtn").title = n ? `읽지 않은 알림 ${n}개` : "새 알림 없음";
    $("#notifyPopup").checked = NT.popup !== false;
    $("#notifyAdminNote").hidden = !NT.admin;
    $("#notifyAll").hidden = !n;
    $("#notifyWhen").textContent = NT.error ? "확인하지 못했습니다" : NT.checked ? `${ago(new Date(NT.checked).toISOString())} 확인` : "";
    $("#notifyList").innerHTML = NT.items.length || news ? (news ? newsItemHtml() : "") + NT.items.map(notifyItemHtml).join("")
      : `<div class="np-empty">${NT.error ? esc(NT.error) : NT.enabled === false ? "커뮤니티가 설정돼 있지 않습니다." : "새 알림이 없습니다."}</div>`;
  }
  function openNotify(on = true) {
    const panel = $("#notifyPanel");
    panel.hidden = !on;
    $("#notifyBtn").setAttribute("aria-expanded", String(on));
    if (on) { renderNotify(); loadNotify(true); loadAlerts(); }
  }
  // 월드·숙제 알림 설정 (alerts.py, 휴대폰·안드로이드·아이폰 알림과 같이 씀)
  async function loadAlerts() {
    const r = await api("/api/alerts");
    if (!r.ok) return;
    $("#alArb").value = r.prefs.arb;
    $("#alReward").checked = r.prefs.reward;
    $("#alBaro").checked = r.prefs.baro;
    $("#alCircuit").checked = r.prefs.circuit !== false;
    $("#alVendor").checked = r.prefs.vendor !== false;
    $("#alChores").checked = r.prefs.chores;
  }
  function saveAlerts() {
    api("/api/alerts", { arb: $("#alArb").value, reward: $("#alReward").checked, baro: $("#alBaro").checked, chores: $("#alChores").checked, circuit: $("#alCircuit").checked, vendor: $("#alVendor").checked });
  }

  function renderPost() {
    const p = current.post;
    const admin = !!ST?.admin;
    const qnaOwner = p.board === "qna" && (p.mine || admin);
    let board = "";
    if (p.board === "build" && ((p.mods || []).length || (p.arcanes || []).length)) {
      const kind = kindOf(p.slot, p.item_key);
      const b = toSlots(p.mods, kind);
      const arcs = (p.arcanes || []).slice(0, 2);
      const cap = capacity(b.slots, b.pol, kind, true, (window.WF.items() || []).find((r) => r.key === p.item_key)?.maxRank);
      const keys = slotKeys(kind).filter((k) => b.slots[k]);
      const effects = [...keys.map((k) => ({ k: modByName(b.slots[k].n)?.k || b.slots[k].n, s: modByName(b.slots[k].n)?.s })),
        ...b.extra.map((m) => ({ k: modByName(m.n)?.k || m.n, s: modByName(m.n)?.s })),
        ...arcs.map((a) => ({ k: arcByName(a.n)?.k || a.n, s: arcByName(a.n)?.s }))].filter((e) => e.s);
      board = `<div class="d-sec"><h3>모드 ${keys.length + b.extra.length}개${arcs.length ? ` · 아케인 ${arcs.length}개` : ""}</h3>
        ${keys.length ? `<div class="capbar">${capHtml(cap, false)}</div>` : ""}
        <div class="slotboard view">${boardHtml(b.slots, b.pol, arcs, kind, false, null)}</div>
        ${rvViewHtml(Object.values(b.slots).find((x) => isRiven(x) && x.rv)?.rv, MODS?.rivenAttrs)}
        ${b.extra.length ? `<div class="fine">칸에 다 못 들어간 모드: ${b.extra.map((m) => esc(modByName(m.n)?.k || m.n)).join(", ")}</div>` : ""}
        ${effects.length ? `<details class="effects"><summary>모드·아케인 효과 보기</summary><ul>${effects.map((e) => `<li><b>${esc(e.k)}</b> ${esc(e.s)}</li>`).join("")}</ul></details>` : ""}</div>`;
    }
    const shards = (p.shards || []).map((s) => {
      const c = shardColor(s.c);
      const st = shardStat(s.c, s.s);
      return `<div class="shard-row"><i class="sdot ${s.t ? "tau" : ""}" style="--c:${c?.hex || "#888"}"></i>
        <span>${esc(st ? st.name : s.s || "")}</span><b>${st ? esc(st.v[s.t ? 1 : 0]) : ""}</b>${s.t ? `<span class="tag">타우포지드</span>` : ""}</div>`;
    }).join("");
    // 대댓글 (설정 v18): 맨 위 댓글 아래에 답글을 모아서. 서버가 parent_id 를 안 주면(v17 이하) 예전처럼 한 줄로
    const canReply = current.comments.some((c) => "parent_id" in c);
    const ids = new Set(current.comments.map((c) => c.id));
    const isTop = (c) => !c.parent_id || !ids.has(c.parent_id);
    const cmtHtml = (c, reply) => `<div class="cmt ${c.accepted ? "accepted" : ""} ${reply ? "reply" : ""}" data-cid="${esc(c.id)}" data-who="${esc(c.author)}">
        <div class="cmt-head">${reply ? `<span class="re">↳</span>` : ""}${who(c)}<span>${ago(c.created_at)}</span>${c.accepted ? `<span class="tag solved">채택된 답</span>` : ""}
          <span class="spacer"></span>
          ${canReply ? `<button type="button" class="linklike" data-act="reply">답글</button>` : ""}
          ${qnaOwner && !c.accepted && !reply ? `<button type="button" class="linklike" data-act="accept">이 답 채택</button>` : ""}
          ${c.mine || admin ? `<button type="button" class="linklike" data-act="cdel">${c.mine ? "지우기" : "관리자 삭제"}</button>` : ""}</div>
        <div class="cmt-body">${withTags(c.body)}</div></div>`;
    const comments = current.comments.filter(isTop).map((t) => `<div class="cmt-thread" data-top="${esc(t.id)}">${cmtHtml(t, false)}${
      current.comments.filter((c) => !isTop(c) && c.parent_id === t.id).map((c) => cmtHtml(c, true)).join("")}</div>`).join("");
    const edited = p.updated_at && p.updated_at.slice(0, 16) !== p.created_at.slice(0, 16);
    $("#buildCard").innerHTML = `
      <button class="icon-btn close" type="button" data-act="close" aria-label="닫기"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
      <div class="bd-top">${tags(p)}${p.slot ? `<span class="tag">${SLOT_KO[p.slot] || ""}</span>` : ""}${p.item_name ? `<span class="bd-item">${esc(p.item_name)}</span>` : ""}</div>
      <h2 class="bd-title">${esc(p.title)}</h2>
      <div class="bd-meta">${who(p)} · ${ago(p.created_at)}${edited ? " · 고침" : ""}${p.forma ? ` · 포르마 ${p.forma}개` : ""}</div>
      <div class="bd-actions">
        <button type="button" class="btn small ${p.liked ? "liked" : ""}" data-act="like" aria-pressed="${p.liked}">${heart}<span>추천 ${p.likes}</span></button>
        <button type="button" class="btn small ${FAV.has(p.id) ? "faved" : ""}" data-act="fav" aria-pressed="${FAV.has(p.id)}">${FAV.has(p.id) ? "★ 즐겨찾기 해제" : "☆ 즐겨찾기"}</button>
        ${p.link ? `<button type="button" class="btn small ghost" data-act="link">참고 링크 열기</button>` : ""}
        ${qnaOwner ? `<button type="button" class="btn small" data-act="solve">${p.solved ? "해결 안 됨으로" : "해결됨으로 표시"}</button>` : ""}
        ${p.board === "give" && (p.mine || admin) ? `<button type="button" class="btn small" data-act="solve">${p.solved ? "다시 나눔 중으로" : "나눔 완료로 표시"}</button>` : ""}
        ${p.board === "bug" && (p.mine || admin) ? `<button type="button" class="btn small" data-act="solve">${p.solved ? "처리 전으로" : "해결됨으로 표시"}</button>` : ""}
        <span class="spacer"></span>
        ${admin ? `<button type="button" class="btn small" data-act="pin">${p.pinned ? "공지 해제" : "공지로 고정"}</button>` : ""}
        ${p.mine || admin ? `<button type="button" class="btn small" data-act="edit">수정</button>` : ""}
        ${p.mine || admin ? `<button type="button" class="btn small ghost danger" data-act="del">${p.mine ? "지우기" : "관리자 삭제"}</button>` : ""}
      </div>
      ${pairsHtml()}
      ${(p.files || []).length ? `<div class="d-sec"><h3>첨부 기록 ${p.files.length}개</h3><div class="d-box bd-files">
        ${p.files.map((f) => `<span class="tag">${esc(f.name)}</span>`).join(" ")}
        <button type="button" class="btn small" data-act="files-zip">기록·사진 모두 받기 (zip)</button></div></div>` : ""}
      ${(p.images || []).length ? `<div class="bd-imgs">${p.images.map((src, i) => `<img src="${src}" alt="이미지 ${i + 1}" data-zoom="${i}" loading="lazy">`).join("")}</div>` : ""}
      ${p.body && p.board !== "build" ? `<div class="d-sec"><div class="d-box bd-desc">${withTags(p.body)}</div></div>` : ""}
      ${board}
      ${shards ? `<div class="d-sec"><h3>집정관 샤드</h3><div class="shard-list">${shards}</div></div>` : ""}
      ${p.body && p.board === "build" ? `<div class="d-sec"><h3>설명</h3><div class="d-box bd-desc">${withTags(p.body)}</div></div>` : ""}
      ${p.board === "build" ? relatedHtml() : ""}
      ${(current.edits || []).length ? `<details class="d-sec bd-edits" ${current.edits.some((e) => e.by_admin) ? "open" : ""}><summary>수정 기록 ${current.edits.length}</summary>
        <ul>${current.edits.slice().reverse().map((e) => `<li><time>${esc(new Date(e.created_at).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }))}</time>
          <b>${esc(e.editor)}</b>${e.by_admin ? ` <span class="tag hot">관리자</span>` : ""} · ${esc(editText(e.changes))}</li>`).join("")}</ul></details>` : ""}
      <div class="d-sec"><h3>${p.board === "qna" ? "답변" : "댓글"} ${current.comments.length}</h3>
        <div class="cmts">${comments || `<div class="fine">아직 ${p.board === "qna" ? "답변" : "댓글"}이 없습니다.</div>`}</div>
        <form class="cmt-form" id="cmtForm"><textarea name="body" rows="2" maxlength="2000" placeholder="${p.board === "qna" ? "답변 남기기" : "댓글 남기기"} (@로 사람 태그)"></textarea><button class="btn primary" type="submit">작성</button></form>
      </div>`;
  }

  // ------------------------------------------------------------------ 사람 태그 (@이름, 2.23.0)
  //  쓰는 칸에서 '@' → 최근에 글·댓글을 쓴 사람 고르기, 본문의 @이름은 강조. 태그된 사람에게는 알림 (notify 의 'mention')
  //  이름 글자는 notify.py TAG_CH 와 같게
  const TAG_RE = /(^|[^0-9A-Za-z가-힣_.\-@])@([0-9A-Za-z가-힣_.\-]{2,24})/g;
  const withTags = (t) => esc(t).replace(TAG_RE, '$1<b class="at-tag">@$2</b>');
  const TAG_Q = /(^|[^0-9A-Za-z가-힣_.\-])@([0-9A-Za-z가-힣_.\-]{0,24})$/;
  const tagPeople = { names: null, at: 0 };
  let tagBox = null;  // 열린 이름 고르기 {ta, el, start}
  function tagClose() { tagBox?.el.remove(); tagBox = null; }
  async function tagInput(ta) {
    const before = ta.value.slice(0, ta.selectionStart);
    const m = TAG_Q.exec(before);
    if (!m) { tagClose(); return; }
    const q = m[2].toLowerCase();
    const names = (await tagNameList()).filter((n) => n.toLowerCase().includes(q))
      .sort((a, b) => b.toLowerCase().startsWith(q) - a.toLowerCase().startsWith(q)).slice(0, 6);
    if (ta.value.slice(0, ta.selectionStart) !== before) return;  // 기다리는 사이 더 침
    if (!names.length) { tagClose(); return; }
    if (tagBox?.ta !== ta) {
      tagClose();
      const el = document.createElement("div");
      el.className = "at-pop";
      (ta.closest(".cmt-form, label.field") || ta).after(el);
      tagBox = { ta, el };
    }
    tagBox.start = before.length - m[2].length - 1;
    tagBox.el.innerHTML = names.map((n) => `<button type="button" data-at="${esc(n)}">@${esc(n)}</button>`).join("")
      + `<span class="fine">사람 태그 — 그 사람에게 알림이 갑니다</span>`;
  }
  function tagPick(n) {
    const { ta, start } = tagBox;
    const end = ta.selectionStart;
    ta.value = ta.value.slice(0, start) + "@" + n + " " + ta.value.slice(end);
    const c = start + n.length + 2;
    tagClose();
    ta.focus();
    ta.setSelectionRange(c, c);
  }
  async function tagNameList() {
    if (!tagPeople.names || Date.now() - tagPeople.at > 300000) {
      const r = await api("/api/share/tagnames").catch(() => null);
      if (r?.ok) Object.assign(tagPeople, { names: r.names, at: Date.now() });
    }
    return tagPeople.names || [];
  }
  const TAG_AREAS = "#cmtForm textarea, #replyForm textarea, #buildForm textarea[name=body]";
  document.addEventListener("input", (e) => { if (e.target.matches?.(TAG_AREAS)) tagInput(e.target); });
  document.addEventListener("mousedown", (e) => {
    const b = e.target.closest?.(".at-pop [data-at]");
    if (b) { e.preventDefault(); tagPick(b.dataset.at); } else if (tagBox && !e.target.closest?.(".at-pop")) tagClose();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && tagBox) { e.stopPropagation(); tagClose(); } }, true);

  async function act(path, body, okMsg) {
    const r = await api(path, body);
    if (!r.ok) { toast(esc(r.message), "warn"); return null; }
    if (okMsg) toast(okMsg, "ok");
    return r;
  }

  async function onPostClick(e) {
    const rel = e.target.closest("#bdRelated .d-build");
    if (rel) { openPost(rel.dataset.id); return; }  // 워프레임 ↔ 익절 무기 빌드
    const rw = e.target.closest("[data-rel-write]");  // 아직 없을 때: 그 익절 무기(또는 워프레임) 빌드 쓰기
    if (rw) {
      const row = (window.WF.items() || []).find((r) => r.key === rw.dataset.relWrite);
      if (row) { hideModals(); openEditor(row, null, "build"); }
      return;
    }
    const pr = e.target.closest("#bdPairs .d-build[data-id]");
    if (pr) { openPost(pr.dataset.id); return; }  // 같이 쓰는 빌드
    const pk = e.target.closest("[data-pair]");
    if (pk) { pk.disabled = true; await setPair(pk.dataset.pair, true); return; }
    const up = e.target.closest("[data-unpair]");
    if (up) {
      if (!up.dataset.armed) { up.dataset.armed = "1"; up.textContent = "빼기"; up.classList.add("armed"); return; }
      await setPair(up.dataset.unpair, false);
      return;
    }
    const z = e.target.closest("[data-zoom]");
    if (z) {  // 이미지 크게 보기
      const lb = $("#lightbox");
      lb.querySelector("img").src = z.src;
      lb.hidden = false;
      return;
    }
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const pid = current?.post?.id;
    switch (b.dataset.act) {
      case "close": hideModals(); break;
      case "files-zip": {
        const r = await api("/api/share/files-zip", { id: current.post.id });
        toast(r.ok ? `<b>${esc(r.name)}</b>로 받았습니다 (${esc(r.folder)}).` : esc(r.message), r.ok ? "ok" : "warn", 9000);
        break;
      }
      case "link": window.open(current.post.link, "_blank", "noopener"); break;
      case "pair-open": {
        if (!pick.open && !(await needAuthor())) return;
        pick.open = !pick.open;
        renderPost();
        if (pick.open) { $("#pairQ")?.focus(); pickSearch(""); }
        break;
      }
      case "fav": {  // 즐겨찾기 (이 PC + 내 저장 공간)
        const on = !FAV.has(pid);
        const r = await api("/api/favs", { id: pid, on });
        if (!r?.ok) { toast(esc(r?.message || "저장하지 못했습니다."), "warn"); return; }
        FAV.clear(); r.ids.forEach((i) => FAV.add(i));
        toast(on ? "즐겨찾기에 넣었습니다. 목록의 '즐겨찾기만'에서 모아 볼 수 있습니다." : "즐겨찾기에서 뺐습니다.", "ok");
        renderPost();
        patchCard(current.post);
        if (feed.fav && !on) loadFeed(true);
        break;
      }
      case "like": {
        if (!(await needAuthor())) return;
        const r = await act("/api/share/like", { post_id: pid });
        if (!r) return;
        Object.assign(current.post, { liked: r.liked, likes: r.likes });
        renderPost();
        patchCard(current.post);
        break;
      }
      case "edit": hideModals(); openEditor(null, current.post); break;
      case "pin":
        if (await act("/api/share/pin", { post_id: pid, on: !current.post.pinned }, current.post.pinned ? "공지에서 내렸습니다." : "공지로 고정했습니다.")) {
          await openPost(pid); refreshAll();
        }
        break;
      case "solve":
        if (await act("/api/share/solve", { post_id: pid, on: !current.post.solved })) { await openPost(pid); refreshAll(); }
        break;
      case "reply": {  // 답글 칸 열기: 맨 위 댓글 묶음 끝에. 답글에 답하면 앞에 '@이름'
        const c = b.closest(".cmt"), th = b.closest(".cmt-thread");
        $("#replyForm")?.remove();
        const f = document.createElement("form");
        f.className = "cmt-form reply-form";
        f.id = "replyForm";
        f.dataset.parent = th.dataset.top;
        f.innerHTML = `<textarea name="body" rows="2" maxlength="2000" placeholder="${esc(c.dataset.who)} 님에게 답글"></textarea>
          <button class="btn primary" type="submit">답글</button><button class="btn ghost" type="button" data-act="reply-cancel">취소</button>`;
        th.appendChild(f);
        const ta = f.querySelector("textarea");
        if (c.classList.contains("reply")) ta.value = `@${c.dataset.who} `;
        ta.focus();
        ta.setSelectionRange(ta.value.length, ta.value.length);
        break;
      }
      case "reply-cancel": $("#replyForm")?.remove(); break;
      case "accept": {
        const cid = b.closest(".cmt").dataset.cid;
        if (await act("/api/share/solve", { post_id: pid, on: true, comment_id: cid }, "답을 채택했습니다.")) { await openPost(pid); refreshAll(); }
        break;
      }
      case "del":
        if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "한 번 더 누르면 지워집니다"; return; }
        if (await act("/api/share/delete", { id: pid }, "글을 지웠습니다.")) { hideModals(); refreshAll(); }
        break;
      case "cdel": {
        if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "한 번 더 누르면 지워집니다"; return; }
        const cid = b.closest(".cmt").dataset.cid;
        if (await act("/api/share/comment/delete", { id: cid })) { await openPost(pid); patchCard(current.post); }
        break;
      }
      default: break;
    }
  }

  function patchCard(p) {
    const row = feed.rows.find((x) => x.id === p.id);
    if (row) Object.assign(row, { liked: p.liked, likes: p.likes, comment_count: p.comment_count, solved: p.solved, pinned: p.pinned });
    const el = $(`.bcard[data-id="${p.id}"]`);
    if (el && row) el.outerHTML = cardHtml(row);
  }

  async function onCommentSubmit(e) {
    if (e.target.id !== "cmtForm" && e.target.id !== "replyForm") return;
    e.preventDefault();
    const body = e.target.body.value.trim();
    if (!body || !(await needAuthor())) return;
    const parent = e.target.dataset.parent || null;  // 답글 (설정 v18)
    if (await act("/api/share/comment", { post_id: current.post.id, body, parent }, parent ? "답글을 달았습니다." : null)) {
      await openPost(current.post.id);
      patchCard(current.post);
    }
  }

  // ------------------------------------------------------------------ 글쓰기·고치기
  function itemInfo(row) {
    if (row.slot === "exalted") {  // 익절 무기: 글의 slot 은 모드 종류(melee·primary·secondary, 아크건 → archweapon), 수용량은 워프레임 랭크(30)
      const slot = row.group === "archgun" ? "archweapon" : row.group;
      return { key: row.key, name: row.ko || row.en, slot, kind: kindOf(slot, row.key), en: row.en, wtype: row.wtype || "",
        maxRank: 30, exalted: true, stance: !!row.stance, frame: row.frame?.ko || "" };
    }
    const slot = row.slot === "archweapon" && row.wtype === "아크 근접" ? "archmelee" : row.slot;  // 아크 근접은 모드가 달라서 따로
    return { key: row.key, name: row.ko || row.en, slot, kind: kindOf(slot, row.key), en: row.en, wtype: row.wtype || "",
      maxRank: row.maxRank || 30 };
  }

  // ------------------------------------------------------------------ 이미지 (화면에서 줄여서 올린다)
  const MAX_IMG = 4;
  async function shrinkImage(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });
      for (const [w, q] of [[1600, 0.82], [1600, 0.7], [1280, 0.7], [1024, 0.65]]) {
        const scale = Math.min(1, w / img.naturalWidth);
        const c = document.createElement("canvas");
        c.width = Math.round(img.naturalWidth * scale);
        c.height = Math.round(img.naturalHeight * scale);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        const d = c.toDataURL("image/jpeg", q);
        if (d.length - d.indexOf(",") - 1 <= 680000) return d;
      }
      return null;
    } catch { return null; } finally { URL.revokeObjectURL(url); }
  }
  async function addImageFiles(files) {
    const list = [...files].filter((f) => /^image\/(png|jpeg|webp|bmp|gif)$/.test(f.type));
    if (!list.length) return false;
    let added = 0;
    for (const f of list) {
      if (edit.images.length >= MAX_IMG) { toast(`이미지는 ${MAX_IMG}장까지입니다.`, "warn"); break; }
      const d = await shrinkImage(f);
      if (!d) { toast("이미지를 읽지 못했습니다.", "warn"); continue; }
      edit.images.push(d);
      edit.imagesChanged = true;
      added++;
    }
    renderImgs();
    if (added) toast(`이미지 ${added}장을 넣었습니다.`, "ok");
    return true;
  }
  function renderImgs() {
    $("#beImgCount").textContent = `${edit.images.length}/${MAX_IMG}`;
    $("#beImgs").innerHTML = edit.images.map((src, i) => `<div class="be-img" data-i="${i}"><img src="${src}" alt="이미지 ${i + 1}">
      <button type="button" class="s-x" data-act="img-x" aria-label="이미지 빼기">×</button></div>`).join("");
    $("#beImgAdd").disabled = edit.images.length >= MAX_IMG;
  }

  function clearBuild() {
    Object.assign(edit, { slots: {}, pol: {}, arcs: [], extra: [], shards: [], active: null });
  }

  async function openEditor(itemRow, post, board) {
    await status();
    if (!ST.enabled) return toast("커뮤니티가 설정돼 있지 않습니다.", "warn");
    if (!(await needAuthor())) return;
    await modData();
    const f = $("#buildForm");
    f.reset();
    if (post) {
      const row = (window.WF.items() || []).find((r) => r.key === post.item_key);
      const b = toSlots(post.mods, kindOf(post.slot, post.item_key));
      edit = { id: post.id, board: post.board,
        item: post.item_key ? (row ? itemInfo(row) : { key: post.item_key, name: post.item_name, slot: post.slot, kind: post.slot, en: post.item_key, wtype: "" }) : null,
        slots: b.slots, pol: b.pol, extra: b.extra, arcs: (post.arcanes || []).slice(0, 2).map((a) => ({ n: a.n })),
        shards: (post.shards || []).map((s) => ({ ...s })), reactor: true, active: null,
        images: [...(post.images || [])], imagesChanged: false };
      f.title.value = post.title;
      f.forma.value = post.forma || 0;
      f.link.value = post.link || "";
      f.body.value = post.body || "";
    } else {
      edit = { board: board || feed.board || (feed.mode === "build" ? "build" : "qna"), item: itemRow ? itemInfo(itemRow) : null, reactor: true,
        images: [], imagesChanged: false };
      clearBuild();
    }
    $("#beItemSlot").value = "";
    renderItemFilters();
    $("#beScan").hidden = true;
    $("#beSlotPick").hidden = true;
    $("#bePolPop").hidden = true;
    stopScanPoll();
    $("#beTitle").textContent = post ? "글 수정" : "글쓰기";
    const others = !!post && !post.mine;  // 관리자가 남의 글을 고침
    $("#beAdminNote").hidden = !others;
    if (others) $("#beAdminNote").textContent = `관리자로 ${post.author} 님의 글을 수정합니다. 글쓴이는 그대로이고, 수정 기록이 남고 글쓴이에게 알림이 갑니다.`;
    $("#beSave").textContent = post ? "저장" : "올리기";
    $("#beAs").innerHTML = `글쓴이: ${who({ author: ST.me.author.name, author_mr: ST.me.author.mr, is_admin: ST.admin })}`;
    renderEditor();
    renderImgs();
    showModal("#buildEditModal");
    setTimeout(() => (edit.item || edit.board !== "build" ? f.title : $("#beItemQ")).focus(), 30);
  }

  function modGroups() {
    const it = edit.item;
    if (!it) return [];
    if (it.exalted) {  // 익절 무기: 리벤 없음, 스탠스는 가루다 탈론즈처럼 되는 것만
      if (it.slot === "melee") return it.stance ? ["melee", "stance"] : ["melee"];
      if (it.slot === "archweapon") return ["archgun"];
      return [it.slot];
    }
    if (it.slot === "warframe") return ["warframe"];
    if (it.slot === "companion") return ["companion"];
    if (petMelee(it)) return ["melee", "riven"];
    if (it.slot === "companion_weapon") return /산탄/.test(it.wtype) ? ["shotgun", "riven"] : ["primary", "shotgun", "riven"];
    if (it.slot === "archwing") return ["archwing"];
    if (it.slot === "archweapon") return ["archgun", "riven"];
    if (it.slot === "archmelee") return ["archmelee"];
    if (it.slot === "secondary") return ["secondary", "riven"];
    if (it.slot === "melee") return ["melee", "stance", "riven"];
    if (/산탄/.test(it.wtype)) return ["shotgun", "riven"];
    if (it.wtype) return ["primary", "riven"];
    return ["primary", "shotgun", "riven"];
  }

  function renderEditor() {
    const it = edit.item;
    const isBuild = edit.board === "build";
    $$("#beBoard button").forEach((b) => {
      b.classList.toggle("on", b.dataset.v === edit.board);
      b.disabled = !!edit.id && b.dataset.v !== edit.board;  // 올린 뒤에는 게시판을 못 바꿈
    });
    $$("#buildForm .be-build").forEach((el) => (el.hidden = !isBuild));
    $("#beItemLabel").textContent = isBuild ? "워프레임·무기" : "관련 워프레임·무기 (선택)";
    $("#beBodyLabel").textContent = isBuild ? "설명" : "내용";
    $("#buildForm").body.placeholder = isBuild ? "어떻게 쓰는지, 어디서 쓰기 좋은지, 대체 모드 등"
      : edit.board === "qna" ? "궁금한 걸 자세히 적어 주세요. 답이 달리면 '채택'할 수 있습니다."
      : edit.board === "bug" ? "무엇을 하다가 어떻게 이상했는지 적어 주세요. 게임 화면 캡처도 넣어 주면 좋습니다. (화면 읽기 문제는 ⋯ 메뉴의 '버그 신고'가 기록까지 같이 올립니다)"
      : edit.board === "give" ? "나눔할 것(아이템·부품·모드 등), 개수, 받는 방법(게임 닉네임으로 귓속말 등)을 적어 주세요. 다 나눴으면 글에서 '나눔 완료'를 눌러 주세요."
      : edit.board === "idea" ? "필요한 기능, 추가했으면 하는 것, 불편한 점을 적어 주세요." : edit.board === "free" ? "자유롭게 적어 주세요."
      : "파밍 루트, 공략 순서, 알아 두면 좋은 것";
    $("#buildForm").title.placeholder = isBuild ? "예: 스포어 강철의 길 빌드" : edit.board === "qna" ? "예: 쿠바 빨리 모으는 법?"
      : edit.board === "bug" ? "예: 리벤 읽기에서 마이너스 옵션이 안 잡힙니다" : edit.board === "give" ? "예: 쿠바 브라모 리벤 나눔합니다"
      : edit.board === "idea" ? "예: 숙제 목록에 서킷도 넣어 주세요" : edit.board === "free" ? "예: 오늘 리벤 대박 났습니다"
      : "예: 집정관 사냥 빠르게 도는 법";
    $("#beItem").innerHTML = it
      ? `<span class="tag">${it.exalted ? `익절 · ${esc(it.frame)}` : SLOT_KO[it.slot]}</span> <b>${esc(it.name)}</b> <span class="fine-inline">${esc(it.en)}</span>${edit.id ? "" : ` <button type="button" class="linklike" data-act="item-clear">${isBuild ? "바꾸기" : "빼기"}</button>`}`
      : "";
    $("#beItemQ").parentElement.hidden = !!it || (!!edit.id);
    renderSlots();
    const frame = isBuild && it?.slot === "warframe";
    $("#beShardField").hidden = !frame;
    if (frame) {
      const colors = MODS.shards.colors;
      $("#beShards").innerHTML = [0, 1, 2, 3, 4].map((i) => {
        const s = edit.shards[i] || {};
        const stats = MODS.shards.stats[s.c] || [];
        return `<div class="be-shard" data-i="${i}">
          <i class="sdot" style="--c:${shardColor(s.c)?.hex || "transparent"}"></i>
          <select data-sc="${i}" aria-label="샤드 ${i + 1} 색"><option value="">비어 있음</option>${colors.map((c) => `<option value="${c.id}" ${c.id === s.c ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
          <select data-ss="${i}" aria-label="샤드 ${i + 1} 효과" ${s.c ? "" : "disabled"}>${stats.map((x) => `<option value="${x.id}" ${x.id === s.s ? "selected" : ""}>${esc(x.name)} ${esc(x.v[s.t ? 1 : 0])}</option>`).join("")}</select>
          <label class="check"><input type="checkbox" data-st="${i}" ${s.t ? "checked" : ""} ${s.c ? "" : "disabled"}> 타우포지드</label>
        </div>`;
      }).join("");
    }
  }

  function renderSlots() {
    const it = edit.item;
    if (!it || edit.board !== "build") {
      $("#beSlots").innerHTML = `<div class="fine slot-off">먼저 워프레임·무기를 고르면 게임과 같은 모드 칸이 나옵니다.</div>`;
      $("#beCap").innerHTML = "";
      $("#beModCount").textContent = "";
      $("#beSlotPick").hidden = true;
      $("#beHowto").hidden = true;
      $("#beRiven").hidden = true;
      return;
    }
    const keys = slotKeys(it.kind);
    $("#beModCount").textContent = `${keys.filter((k) => edit.slots[k]).length}/${keys.length}`;
    $("#beSlots").innerHTML = boardHtml(edit.slots, edit.pol, edit.arcs, it.kind, true, edit.active);
    $("#beCap").innerHTML = capHtml(capacity(edit.slots, edit.pol, it.kind, edit.reactor, it.maxRank), true, edit.reactor);
    $("#beHowto").hidden = false;
    $("#beHowto").innerHTML = edit.extra.length
      ? `<span class="warn-text">예전에 올린 모드 중 ${edit.extra.map((m) => esc(modByName(m.n)?.k || m.n)).join(", ")}${josa(modByName(edit.extra[edit.extra.length - 1].n)?.k || edit.extra[edit.extra.length - 1].n, "은/는")} 칸이 모자라 저장할 때 빠집니다.</span>`
      : "칸을 누르면 그 칸에 맞는 모드만 보입니다. 칸 왼쪽 위 동그라미로 극성(포르마)을 정하고, 모드를 끌어다 놓으면 칸을 바꿉니다.";
    const rk = keys.find((k) => isRiven(edit.slots[k]));  // 리벤 모드를 넣으면 추천 옵션 고르기
    $("#beRiven").hidden = !rk;
    $("#beRiven").innerHTML = rk ? rvEditHtml(edit.slots[rk].rv, MODS?.rivenAttrs, rivenType(petMelee(it) ? "melee" : it.slot, it.wtype)) : "";
  }

  function pickList(listEl, rows, render) {
    listEl.innerHTML = rows.length ? rows.map(render).join("") : `<div class="pick-empty">찾는 것이 없습니다</div>`;
    listEl.hidden = false;
  }

  // 빌드 대상: 워프레임·주무기·보조무기·근접무기·동반자·동반자 무기·아크윙·아크건·아크 근접 + 모드를 끼는 익절 무기. 워프레임 이름으로도 찾음 (예: '발키르' → 발키르 탈론즈)
  const buildable = (r) => SLOT_KO[r.slot] || (r.slot === "exalted" && r.group);
  const kindLabel = (r) => (r.slot === "exalted" ? `익절 · ${r.frame?.ko || ""}` : r.slot === "archweapon" && r.wtype === "아크 근접" ? SLOT_KO.archmelee : SLOT_KO[r.slot]);
  function renderItemFilters() {
    const sel = $("#beItemType");
    const slot = $("#beItemSlot").value;
    const types = [...new Set((window.WF.items() || []).filter((r) => buildable(r) && r.slot !== "warframe" && (!slot || r.slot === slot))
      .map((r) => r.wtype).filter(Boolean))].sort((a, b) => a.localeCompare(b, "ko"));
    const keep = types.includes(sel.value) ? sel.value : "";
    sel.innerHTML = `<option value="">유형: 전체</option>${types.map((t) => `<option ${t === keep ? "selected" : ""}>${esc(t)}</option>`).join("")}`;
    sel.disabled = slot === "warframe" || !types.length;
  }
  function searchItems(text) {
    const n = norm(text);
    const slot = $("#beItemSlot").value, type = $("#beItemType").value;
    const hit = (r) => !n || norm(r.ko).includes(n) || norm(r.en).includes(n) || (r.alias || []).some((a) => norm(a).includes(n))
      || (r.frame && (norm(r.frame.ko).includes(n) || norm(r.frame.en).includes(n)));
    let rows = (window.WF.items() || []).filter((r) => buildable(r) && (!slot || r.slot === slot) && (!type || r.wtype === type) && hit(r));
    if (!n) rows = [...rows].sort((a, b) => (a.ko || a.en).localeCompare(b.ko || b.en, "ko"));
    pickList($("#beItemList"), rows.slice(0, 60), (r) => `<div class="pick" data-key="${esc(r.key)}"><b>${esc(r.ko || r.en)}</b><span>${esc(r.en)} · ${esc(kindLabel(r))}${r.wtype && r.slot !== "warframe" ? ` · ${esc(r.wtype)}` : ""}</span></div>`);
  }

  // ------------------------------------------------------------------ 칸 고르기
  function openPick(k) {
    if (!edit.item) return;
    edit.active = k;
    $("#beSlotPick").hidden = false;
    $("#beSlotPickTitle").textContent = k.startsWith("arc") ? "아케인 고르기" : `${slotLabel(k)}에 넣을 모드${edit.slots[k] ? " (바꾸기)" : ""}`;
    $("#beModQ").value = "";
    searchSlot("");
    renderSlots();
    $("#beModQ").focus();
  }

  function closePick() {
    edit.active = null;
    $("#beSlotPick").hidden = true;
    renderSlots();
  }

  function searchSlot(text) {
    const k = edit.active;
    if (!k || !edit.item) return;
    const n = norm(text);
    const list = $("#beModList");
    if (k.startsWith("arc")) {
      const have = new Set(edit.arcs.filter(Boolean).map((a) => a.n));
      const rows = MODS.arcanes.filter((a) => a.g === edit.item.slot && !have.has(a.n)
        && (!n || norm(a.k).includes(n) || norm(a.n).includes(n))).slice(0, 60);
      return pickList(list, rows, (a) => `<div class="pick" data-arc="${esc(a.n)}"><b>${esc(a.k)}</b><span>${esc(a.s || a.n)}</span></div>`);
    }
    const groups = modGroups();
    const en = norm(edit.item.en);
    const have = new Set(Object.values(edit.slots).map((m) => m.n));
    const rows = MODS.mods.filter((m) => groups.includes(m.g) && fits(k, m) && !have.has(m.n)
      && (!n || norm(m.k).includes(n) || norm(m.n).includes(n)));
    const score = (m) => (m.c ? (en && en.includes(norm(m.c)) ? 0 : 2) : 1);
    rows.sort((a, b) => score(a) - score(b));
    const cost = (m) => (typeof m.d !== "number" ? "" : m.d < 0 ? `수용량 +${-m.d + m.m} · ` : `소모 ${m.d + m.m} · `);
    pickList(list, rows.slice(0, 60), (m) => `<div class="pick" data-mod="${esc(m.n)}"><b><span class="pp">${esc(POL[m.p] || "")}</span>${esc(m.k)}${m.x && k !== "exilus" ? ` <span class="tag">엑실러스 가능</span>` : ""}</b>
      <span>${cost(m)}${esc(m.s || m.n)}${m.c ? ` · ${esc(m.c)} 전용` : ""}</span></div>`);
  }

  function placeMod(n) {
    const k = edit.active;
    const d = modByName(n);
    if (!k || !fits(k, d)) return;
    edit.slots[k] = { n, r: d?.m ?? undefined };
    const ks = normalKeys(edit.item.kind);
    const next = ks.includes(k) ? ks.find((x) => !edit.slots[x]) : null;
    if (next) openPick(next);  // 일반 칸이면 다음 빈 칸으로 이어서
    else closePick();
  }

  function placeArc(n) {
    const i = Number(String(edit.active).slice(3));
    edit.arcs[i] = { n };
    closePick();
  }

  function openPol(btn, k) {
    const pop = $("#bePolPop");
    pop.dataset.k = k;
    pop.innerHTML = `<div class="pp-title">${esc(slotLabel(k))} 극성</div>` + SLOT_POLS.map((v) =>
      `<button type="button" class="${(edit.pol[k] || "") === v ? "on" : ""}" data-act="pol-set" data-v="${v}"><span class="s-pol ${v ? "on" : ""}">${POL[v] || ""}</span>${esc(POL_KO[v])}</button>`).join("");
    const form = $("#buildForm");
    const fr = form.getBoundingClientRect();
    const br = btn.getBoundingClientRect();
    pop.hidden = false;
    const left = Math.min(br.left - fr.left, fr.width - pop.offsetWidth - 12);
    pop.style.left = `${Math.max(8, left)}px`;
    pop.style.top = `${br.bottom - fr.top + form.scrollTop + 4}px`;
    pop.querySelector("button.on")?.focus();
  }

  function canSwap(a, b) {
    if (!a || !b || a === b || a.startsWith("arc") || b.startsWith("arc")) return false;
    const A = edit.slots[a], B = edit.slots[b];
    return !!A && fits(b, modByName(A.n)) && (!B || fits(a, modByName(B.n)));
  }

  async function savePost(e) {
    e.preventDefault();
    const isBuild = edit.board === "build";
    if (isBuild && !edit.item) return toast("워프레임이나 무기를 골라 주세요.", "warn");
    const f = e.target;
    const body = {
      id: edit.id, board: edit.board, item_key: edit.item?.key || "", item_name: edit.item?.name || "", slot: edit.item?.slot || "",
      title: f.title.value.trim(), body: f.body.value, forma: isBuild ? Number(f.forma.value) || 0 : 0, link: f.link.value.trim(),
      mods: isBuild ? fromSlots(edit.slots, edit.pol, edit.item.kind) : [],
      arcanes: isBuild ? edit.arcs.filter(Boolean).slice(0, arcCount(edit.item.kind)).map((a) => ({ n: a.n })) : [],
      shards: isBuild ? edit.shards.filter((s) => s && s.c && s.s) : [],
      images: !edit.id || edit.imagesChanged ? edit.images : undefined,  // 고칠 때 이미지를 안 건드렸으면 그대로
    };
    if (!body.title) return toast("제목을 넣어 주세요.", "warn");
    $("#beSave").disabled = true;
    const r = await api("/api/share/save", body);
    $("#beSave").disabled = false;
    if (!r.ok) return toast(esc(r.message), "warn");
    hideModals();
    toast(edit.id ? "글을 수정했습니다." : "글을 올렸습니다!", "ok");
    if (r.imageError) toast(esc(r.imageError), "warn", 7000);
    refreshAll();
    openPost(r.id);
  }

  function bindEditor() {
    const f = $("#buildForm");
    f.onsubmit = savePost;
    $("#beImgAdd").onclick = () => $("#beImgFile").click();
    $("#beImgFile").onchange = async (e) => { await addImageFiles(e.target.files); e.target.value = ""; };
    f.addEventListener("paste", async (e) => {
      const files = [...(e.clipboardData?.files || [])];
      if (files.some((x) => x.type.startsWith("image/"))) { e.preventDefault(); await addImageFiles(files); }
    });
    f.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); $("#beImgField").classList.add("drop"); } });
    f.addEventListener("dragleave", (e) => { if (e.target === f) $("#beImgField").classList.remove("drop"); });
    f.addEventListener("drop", async (e) => {
      if (!e.dataTransfer.files?.length) return;
      e.preventDefault();
      $("#beImgField").classList.remove("drop");
      await addImageFiles(e.dataTransfer.files);
    });
    $("#beScanBtn").onclick = () => startScan(false);
    $("#beScanLater").onclick = () => startScan(true);
    $("#beBoard").onclick = (e) => {
      const b = e.target.closest("button");
      if (!b || b.disabled || edit.id) return;
      edit.board = b.dataset.v;
      if (edit.board !== "build") clearBuild();
      renderEditor();
    };
    $("#beItemQ").oninput = (e) => searchItems(e.target.value);
    $("#beItemQ").onfocus = (e) => searchItems(e.target.value);
    $("#beItemSlot").onchange = () => { renderItemFilters(); searchItems($("#beItemQ").value); };
    $("#beItemType").onchange = () => searchItems($("#beItemQ").value);
    $("#beItemList").onclick = (e) => {
      const p = e.target.closest(".pick[data-key]");
      if (!p) return;
      const row = window.WF.items().find((r) => r.key === p.dataset.key);
      edit.item = itemInfo(row);
      clearBuild();
      $("#beItemList").hidden = true;
      $("#beItemQ").value = "";
      renderEditor();
      f.title.focus();
    };
    $("#beModQ").oninput = (e) => searchSlot(e.target.value);
    $("#beModQ").onkeydown = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePick(); }
      if (e.key === "Enter") {
        e.preventDefault();
        const first = $("#beModList .pick");
        if (first) first.click();
      }
    };
    $("#beModList").onclick = (e) => {
      const p = e.target.closest(".pick");
      if (!p) return;
      if (p.dataset.arc) placeArc(p.dataset.arc);
      else if (p.dataset.mod) placeMod(p.dataset.mod);
    };
    f.addEventListener("click", (e) => {
      const b = e.target.closest("[data-act]");
      const slotEl = e.target.closest("#beSlots .slot[data-k]");
      if (!e.target.closest("#bePolPop") && b?.dataset.act !== "pol") $("#bePolPop").hidden = true;
      if (!e.target.closest(".picker")) $$("#buildForm .picker .pick-list").forEach((l) => (l.hidden = true));
      if (b) {
        const act = b.dataset.act;
        if (act === "scan-add") return addScanned();
        if (act === "scan-close") { $("#beScan").hidden = true; return undefined; }
        if (act === "scan-cancel") { stopScanPoll(); api("/api/scan/cancel", {}); $("#beScan").hidden = true; return undefined; }
        if (act === "pick-close") return closePick();
        if (act === "scan-report") {  // 편집 창은 그대로 두고 바로 올린다
          const got = (scanPick?.mods || []).map((m) => m.k).join(", ");
          return window.WF.openReport(`빌드 읽기가 이상합니다: ${edit.item ? edit.item.name : "?"}\n찾은 모드: ${got || "없음"}`, true);
        }
        if (act === "img-x") {
          edit.images.splice(Number(b.closest("[data-i]").dataset.i), 1);
          edit.imagesChanged = true;
          return renderImgs();
        }
        if (act === "item-clear") { edit.item = null; clearBuild(); $("#beSlotPick").hidden = true; return renderEditor(); }
        if (act === "pol-set") {
          const k = $("#bePolPop").dataset.k;
          if (b.dataset.v) edit.pol[k] = b.dataset.v; else delete edit.pol[k];
          $("#bePolPop").hidden = true;
          return renderSlots();
        }
        if (!slotEl) return undefined;
        const k = slotEl.dataset.k;
        if (act === "pol") return openPol(b, k);
        if (act === "slot-x") {
          if (k.startsWith("arc")) edit.arcs[Number(k.slice(3))] = null; else delete edit.slots[k];
          return renderSlots();
        }
        if (act === "rk+" || act === "rk-") {
          const m = edit.slots[k];
          const max = modByName(m.n)?.m ?? 10;
          m.r = Math.max(0, Math.min(max, (m.r ?? max) + (act === "rk+" ? 1 : -1)));
          return renderSlots();
        }
        return undefined;
      }
      if (slotEl && !slotEl.classList.contains("spacer")) openPick(slotEl.dataset.k);
      return undefined;
    });
    // 리벤 추천 옵션: 누를 때마다 + → − → 빼기
    $("#beRiven").addEventListener("click", (e) => {
      const b = e.target.closest("[data-rv]");
      const rk = b && edit?.item ? slotKeys(edit.item.kind).find((k) => isRiven(edit.slots[k])) : null;
      if (!rk) return;
      const rv = rvNext(edit.slots[rk].rv, b.dataset.rv, MODS?.rivenAttrs);
      if (rv) edit.slots[rk].rv = rv; else delete edit.slots[rk].rv;
      renderSlots();
      $(`#beRiven [data-rv="${CSS.escape(b.dataset.rv)}"]`)?.focus();
    });
    // 칸에서 Enter/Space = 고르기, Delete = 빼기
    $("#beSlots").addEventListener("keydown", (e) => {
      const s = e.target.closest(".slot[data-k]");
      if (!s || e.target !== s) return;
      const k = s.dataset.k;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openPick(k); }
      if ((e.key === "Delete" || e.key === "Backspace") && (edit.slots[k] || k.startsWith("arc"))) {
        e.preventDefault();
        if (k.startsWith("arc")) edit.arcs[Number(k.slice(3))] = null; else delete edit.slots[k];
        renderSlots();
        $(`#beSlots .slot[data-k="${k}"]`)?.focus();
      }
    });
    // 끌어다 놓아서 칸 바꾸기
    let dragKey = null;
    const board = $("#beSlots");
    board.addEventListener("dragstart", (e) => {
      const s = e.target.closest(".slot.filled[data-k]");
      if (!s || s.dataset.k.startsWith("arc")) { e.preventDefault(); return; }
      dragKey = s.dataset.k;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", dragKey);
      s.classList.add("dragging");
    });
    board.addEventListener("dragover", (e) => {
      const t = e.target.closest(".slot[data-k]");
      if (t && canSwap(dragKey, t.dataset.k)) { e.preventDefault(); t.classList.add("drop"); }
    });
    board.addEventListener("dragleave", (e) => e.target.closest?.(".slot")?.classList.remove("drop"));
    board.addEventListener("drop", (e) => {
      const t = e.target.closest(".slot[data-k]");
      if (!t || !canSwap(dragKey, t.dataset.k)) return;
      e.preventDefault();
      const b2 = t.dataset.k;
      const A = edit.slots[dragKey], B = edit.slots[b2];
      edit.slots[b2] = A;
      if (B) edit.slots[dragKey] = B; else delete edit.slots[dragKey];
      dragKey = null;
      renderSlots();
    });
    board.addEventListener("dragend", () => { dragKey = null; renderSlots(); });
    f.addEventListener("change", (e) => {
      const t = e.target;
      if (t.id === "beReactor") {
        edit.reactor = t.checked;
        renderSlots();
      } else if (t.dataset.sc !== undefined) {
        const i = Number(t.dataset.sc);
        edit.shards[i] = t.value ? { c: t.value, s: MODS.shards.stats[t.value][0].id, t: false } : null;
        renderEditor();
      } else if (t.dataset.ss !== undefined) {
        edit.shards[Number(t.dataset.ss)].s = t.value;
      } else if (t.dataset.st !== undefined) {
        edit.shards[Number(t.dataset.st)].t = t.checked;
        renderEditor();
      }
    });
  }

  // ------------------------------------------------------------------ 게임 화면에서 모드 읽기
  let scanTimer = null;
  let scanPick = null;   // 찾은 결과 {mods:[...], arcanes:[...], item}

  function stopScanPoll() { clearInterval(scanTimer); scanTimer = null; }

  async function startScan(later) {
    const groups = edit.item ? modGroups() : null;
    const st = await api(later ? "/api/scan/later" : "/api/scan/start", { groups, delay: 5 });
    renderScan(st);
    stopScanPoll();
    if (st.state === "waiting" || st.state === "reading") {
      scanTimer = setInterval(async () => {
        const s2 = await api("/api/scan/status");
        renderScan(s2);
        if (s2.state !== "waiting" && s2.state !== "reading") stopScanPoll();
      }, 700);
    }
  }

  function renderScan(st) {
    const box = $("#beScan");
    box.hidden = false;
    if (st.state === "waiting" || st.state === "reading") {
      box.innerHTML = `<div class="scan-wait"><span class="dot"></span><span>${esc(st.message)}${st.state === "waiting" && st.remaining ? ` (${st.remaining}초)` : ""}</span>
        <button type="button" class="linklike" data-act="scan-cancel">그만</button></div>`;
      return;
    }
    if (st.state === "error" || (st.state === "idle" && st.message)) {
      box.innerHTML = `<div class="scan-wait err"><span>${esc(st.message)}</span></div>`;
      return;
    }
    if (st.state !== "done" || !st.result) { box.hidden = true; return; }
    scanPick = st.result;
    const have = new Set(Object.values(edit.slots).map((m) => m.n));
    const haveArc = new Set(edit.arcs.filter(Boolean).map((a) => a.n));
    const mods = st.result.mods || [];
    const arcs = st.result.arcanes || [];
    const itemNote = st.result.item && !edit.item ? `<div class="fine">화면에서 <b>${esc(st.result.item.ko)}</b>${josa(st.result.item.ko, "을/를")} 찾았습니다. 넣으면 이 항목으로 골라집니다.</div>` : "";
    const row = (m, i, attr, has) => `<label class="scan-row"><input type="checkbox" ${attr}="${i}" ${has ? "disabled" : "checked"}>
          <b>${esc(m.k)}</b><span>${m.kind === "arcane" ? "아케인" : "모드"}${has ? " · 이미 넣음" : ""}</span></label>`;
    box.innerHTML = `<div class="scan-head">${esc(st.message)}</div>${itemNote}
      ${mods.length || arcs.length ? `<div class="scan-list">${mods.map((m, i) => row(m, i, "data-si", have.has(m.n))).join("")}${arcs.map((a, i) => row(a, i, "data-sa", haveArc.has(a.n))).join("")}</div>
        ${st.shot && edit.images.length < MAX_IMG ? `<label class="scan-row scan-shot"><input type="checkbox" id="scanShot" checked><b>찍은 게임 화면도 이미지로 넣기</b><span>글에 사진으로 들어갑니다</span></label>` : ""}
        <div class="btn-row"><button class="btn small primary" type="button" data-act="scan-add">고른 것 넣기</button>
          <button class="btn small ghost" type="button" data-act="scan-close">닫기</button></div>
        <div class="fine">장착 칸만 읽었습니다 (아래쪽 모드 목록은 뺍니다). 못 찾은 모드는 직접 넣어 주세요. 랭크는 최대로 들어가니 필요하면 고쳐 주세요.
          잘 안 읽혔다면 <button type="button" class="linklike" data-act="scan-report">신고용 파일 만들기</button></div>`
      : `<div class="btn-row"><button class="btn small ghost" type="button" data-act="scan-close">닫기</button>
          <button class="btn small ghost" type="button" data-act="scan-report">신고용 파일 만들기</button></div>`}`;
  }

  function addScanned() {
    if (!scanPick) return;
    if (scanPick.item && !edit.item) {
      const row = (window.WF.items() || []).find((r) => r.key === scanPick.item.key);
      if (row) { edit.item = itemInfo(row); clearBuild(); }
    }
    if (!edit.item) return toast("먼저 워프레임·무기를 골라 주세요. (어느 칸에 넣을지 정해야 하기 때문입니다)", "warn");
    const picks = $$("#beScan input[data-si]:checked").map((c) => scanPick.mods[Number(c.dataset.si)]);
    const arcPicks = $$("#beScan input[data-sa]:checked").map((c) => scanPick.arcanes[Number(c.dataset.sa)]);
    const top = topKind(edit.item.kind);
    const weapon = edit.item.slot !== "warframe";
    // 맨 윗줄(오라·엑실러스)을 읽었는지: 줄이 셋 이상이거나, 첫 줄에 오라·스탠스가 있을 때만
    const all = scanPick.mods || [];
    const later = new Set(all.map((m) => m.row)).size >= 3
      || all.some((m) => m.row === 0 && (modByName(m.n)?.a || modByName(m.n)?.g === "stance"));
    let added = 0, addedArc = 0;
    const left = [];
    for (const m of picks) {
      const d = modByName(m.n);
      if (Object.values(edit.slots).some((x) => x.n === m.n)) continue;
      let k = null;
      if (top && fits(top, d) && !edit.slots[top]) k = top;                                   // 오라·스탠스
      else if (weapon ? m.side && fits("exilus", d) && !edit.slots.exilus                    // 무기: 아케인 아래 오른쪽 칸 = 엑실러스
        : m.row === 0 && later && fits("exilus", d) && !edit.slots.exilus) k = "exilus";        // 워프레임: 맨 윗줄 = 엑실러스
      else if (fits("0", d)) k = normalKeys(edit.item.kind).find((x) => !edit.slots[x]) || (!PLAIN.has(edit.item.kind) && fits("exilus", d) && !edit.slots.exilus ? "exilus" : null);
      if (k) { edit.slots[k] = { n: m.n, r: m.m ?? undefined }; added++; } else left.push(d?.k || m.n);
    }
    for (const a of arcPicks) {
      if (edit.arcs.some((x) => x && x.n === a.n)) continue;
      const i = [0, 1].slice(0, arcCount(edit.item.kind)).find((x) => !edit.arcs[x]);
      if (i === undefined) break;
      edit.arcs[i] = { n: a.n };
      addedArc++;
    }
    const wantShot = $("#scanShot")?.checked;
    $("#beScan").hidden = true;
    scanPick = null;
    renderEditor();
    if (wantShot && edit.images.length < MAX_IMG) {
      api("/api/scan/shot").then((s) => {
        if (s.ok && s.image) { edit.images.push(s.image); edit.imagesChanged = true; renderImgs(); }
      });
    }
    toast(`모드 ${added}개${addedArc ? `, 아케인 ${addedArc}개` : ""}를 칸에 넣었습니다.${left.length ? ` (칸이 모자라 뺀 것: ${esc(left.join(", "))})` : ""} 극성(포르마)은 칸 동그라미에서 정해 주세요.`, "ok", 6000);
  }

  // ------------------------------------------------------------------ 관리자 등록
  async function openAdmin() {
    await status(true);
    if (!ST.enabled) return toast("커뮤니티가 설정돼 있지 않습니다.", "warn");
    const w = $("#adminWatch");
    w.className = `watch ${ST.admin ? "ok" : ""}`;
    w.innerHTML = `<span class="dot"></span><span>${ST.admin ? "이미 관리자입니다" : "아직 관리자가 아닙니다"}</span>`;
    renderAccts(); renderPeople();
    $("#adminTitle").textContent = ST.admin ? "커뮤니티 관리자" : "커뮤니티 관리자 등록";
    $("#adminAcctHint").innerHTML = ST.me.mode === "account"
      ? "(워프레임 계정 + 커뮤니티 비밀번호로 묶여 있어서 다른 PC에서도 관리자입니다)"
      : "(지금은 이 PC 전용입니다. 메뉴의 <b>여러 PC에서 쓰기</b>로 비밀번호를 정하면 관리자 권한도 함께 옮겨집니다 — 등록 전이든 후든 괜찮습니다)";
    showModal("#adminModal");
  }

  // 휴대폰에서 보기: QR + 주소 (비밀번호를 정한 뒤에만)
  async function renderMobile(linked) {
    const box = $("#acctMobile");
    box.hidden = true;
    if (!linked) return;
    let m;
    try { m = await api("/api/mobile"); } catch { return; }
    if (!m.ok || !m.url) return;
    box.hidden = false;
    try {
      const qr = window.qrcode(0, "M");
      qr.addData(m.url);
      qr.make();
      $("#acctQr").innerHTML = qr.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
    } catch { $("#acctQr").innerHTML = ""; }
    $("#acctMobileCopy").onclick = async () => {
      try { await navigator.clipboard.writeText(m.url); toast("주소를 복사했습니다. 휴대폰으로 보내서 열어 주세요.", "ok"); }
      catch { toast(esc(m.url), "", 10000); }
    };
  }

  // (관리자) 비밀번호 초기화 목록
  async function renderAccts() {
    const box = $("#adminAccts");
    box.hidden = !ST.admin;
    if (!ST.admin) return;
    const list = $("#adminAcctList");
    list.innerHTML = `<div class="fine">불러오는 중…</div>`;
    const r = await api("/api/share/accounts");
    if (!r.ok) { list.innerHTML = `<div class="fine">${esc(r.message)}</div>`; return; }
    list.innerHTML = r.accounts.length ? r.accounts.map((a) => `<div class="acct-row" data-acct="${esc(a.account)}">
        <b>${esc(a.name || "(이름 없음)")}</b>
        <span class="tag ${a.reset ? "open" : ""}">${a.reset ? "초기화됨 · 새 비밀번호 기다리는 중" : "비밀번호 사용 중"}</span>
        <span class="fine-inline">글 ${a.posts}개 · ${ago(a.updated_at)}</span>
        <span class="spacer"></span>
        ${a.reset ? "" : `<button type="button" class="btn small ghost danger" data-act="reset-acct">초기화</button>`}
      </div>`).join("") : `<div class="fine">아직 비밀번호를 정한 계정이 없습니다.</div>`;
  }
  // (관리자) 사람 관리: 이름 태그 + (최고 관리자) 관리자 지정·해제
  const COLOR_KO = { blue: "파랑", green: "초록", purple: "보라", orange: "주황", red: "빨강", pink: "분홍", gray: "회색" };
  async function renderPeople() {
    const box = $("#adminPeople");
    box.hidden = !ST.admin;
    if (!ST.admin) return;
    const list = $("#adminPeopleList");
    list.innerHTML = `<div class="fine">불러오는 중…</div>`;
    const r = await api("/api/share/people");
    if (!r.ok) { list.innerHTML = `<div class="fine">${esc(r.message)}</div>`; return; }
    $("#adminPeopleHint").textContent = r.owner
      ? "최고 관리자라서 다른 사람을 관리자로 정하거나 해제할 수 있습니다."
      : "관리자 지정·해제는 최고 관리자만 할 수 있습니다. 태그는 붙일 수 있습니다.";
    const colors = r.colors || Object.keys(COLOR_KO);
    list.innerHTML = r.people.length ? r.people.map((p) => `<div class="acct-row person" data-pid="${esc(p.id)}">
        <b>${esc(p.name || "(이름 없음)")}</b>${p.tag ? `<span class="utag c-${esc(p.color || "blue")}">${esc(p.tag)}</span>` : ""}
        ${p.owner ? `<span class="admin-badge">최고 관리자</span>` : p.admin ? `<span class="admin-badge">관리자</span>` : ""}${p.me ? `<span class="tag">나</span>` : ""}
        <span class="fine-inline">글 ${p.posts} · 댓글 ${p.comments}${p.last ? ` · ${ago(p.last)}` : ""}</span>
        <div class="p-edit"><input class="tag-in" type="text" maxlength="10" placeholder="태그 (10글자)" value="${esc(p.tag || "")}" aria-label="태그">
        <select class="tag-color" aria-label="태그 색">${colors.map((c) => `<option value="${c}" ${c === (p.color || "blue") ? "selected" : ""}>${COLOR_KO[c] || c}</option>`).join("")}</select>
        <button type="button" class="btn small" data-act="save-tag">태그 저장</button>
        ${r.owner && !p.owner ? `<button type="button" class="btn small ${p.admin ? "ghost danger" : ""}" data-act="toggle-admin" data-on="${p.admin ? "0" : "1"}">${p.admin ? "관리자 해제" : "관리자로"}</button>` : ""}</div>
      </div>`).join("") : `<div class="fine">아직 글·댓글을 쓰거나 친구 통계에 올라온 사람이 없습니다.</div>`;
  }
  async function onPeopleClick(e) {
    const b = e.target.closest("[data-act]");
    const row = b?.closest("[data-pid]");
    if (!row) return;
    const name = row.querySelector("b").textContent;
    if (b.dataset.act === "save-tag") {
      const tag = row.querySelector(".tag-in").value.trim();
      const r = await api("/api/share/set-tag", { id: row.dataset.pid, tag, color: row.querySelector(".tag-color").value });
      toast(r.ok ? (tag ? `<b>${esc(name)}</b>에게 태그 <b>${esc(tag)}</b>를 붙였습니다.` : `<b>${esc(name)}</b>의 태그를 지웠습니다.`) : esc(r.message || "저장하지 못했습니다."), r.ok ? "ok" : "warn");
    } else if (b.dataset.act === "toggle-admin") {
      const on = b.dataset.on === "1";
      if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = on ? "한 번 더 누르면 관리자로" : "한 번 더 누르면 해제"; return; }
      const r = await api("/api/share/set-admin", { id: row.dataset.pid, on });
      toast(r.ok ? `<b>${esc(name)}</b>${on ? "을(를) 관리자로 정했습니다." : "의 관리자를 해제했습니다."}` : esc(r.message || "바꾸지 못했습니다."), r.ok ? "ok" : "warn");
    } else return;
    renderPeople();
    refreshAll();
  }
  async function onAcctListClick(e) {
    const b = e.target.closest('[data-act="reset-acct"]');
    if (!b) return;
    if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "한 번 더 누르면 초기화"; return; }
    const row = b.closest("[data-acct]");
    const r = await api("/api/share/reset-account", { account: row.dataset.acct });
    toast(r.ok ? `<b>${esc(row.querySelector("b").textContent)}</b>의 비밀번호를 초기화했습니다. 새 비밀번호를 정하라고 알려 주세요.` : esc(r.message || "초기화하지 못했습니다."), r.ok ? "ok" : "warn", 7000);
    renderAccts(); renderPeople();
  }

  // ------------------------------------------------------------------ 여러 PC에서 쓰기
  function acctWatch(kind, text) {
    const w = $("#acctWatch");
    w.className = `watch ${kind}`;
    w.innerHTML = `<span class="dot"></span><span>${text}</span>`;
  }
  async function openAcct() {
    await status(true);
    if (!ST.enabled) return toast("커뮤니티가 설정돼 있지 않습니다.", "warn");
    const linked = ST.me.mode === "account";
    const f = $("#acctForm");
    f.reset();
    acctWatch(linked ? "ok" : "", linked
      ? "워프레임 계정 + 비밀번호로 묶여 있습니다. 비밀번호를 바꾸려면 새 비밀번호를 넣으세요."
      : "지금은 이 PC 전용입니다.");
    $("#acctUnlink").hidden = !linked;
    renderMobile(linked);
    delete $("#acctUnlink").dataset.armed;
    $("#acctUnlink").textContent = "이 PC에서 해제";
    $("#acctSave").textContent = linked ? "비밀번호 바꾸기" : "비밀번호 정하기";
    showModal("#acctModal");
    setTimeout(() => f.pw.focus(), 50);
  }
  async function saveAcct(e) {
    e.preventDefault();
    const f = e.target;
    if (f.pw.value !== f.pw2.value) { acctWatch("err", "두 비밀번호가 다릅니다. 다시 넣어 주세요."); return; }
    const btn = $("#acctSave");
    btn.disabled = true;
    acctWatch("", "확인하는 중…");
    try {
      const r = await api("/api/share/link", { password: f.pw.value });
      if (!r.ok) { acctWatch("err", esc(r.message)); return; }
      f.reset();
      ST = null;
      await status(true);
      const what = `글 ${r.posts}개 · 댓글 ${r.comments}개${r.admin ? " · 관리자" : ""}`;
      const msg = {
        new: `비밀번호를 정했습니다. (${what}) 다른 PC에서도 같은 계정 연결 + 같은 비밀번호를 넣으면 됩니다.`,
        same: `같은 비밀번호로 쓰던 계정을 불러왔습니다. (${what})`,
        changed: `비밀번호를 바꿨습니다. (${what}) 다른 PC에서도 새 비밀번호를 넣어 주세요.`,
        reset: `초기화된 계정에 새 비밀번호를 정했습니다. 예전 글·체크도 그대로 이어집니다. (${what})`,
      }[r.state] || `연결했습니다. (${what})`;
      acctWatch("ok", msg + " 체크·숙제도 이 계정에 저장해서 다른 PC와 맞춥니다.");
      $("#acctUnlink").hidden = false;
      $("#acctSave").textContent = "비밀번호 바꾸기";
      renderMobile(true);
      refreshAll();
    } finally {
      btn.disabled = false;
    }
  }
  async function unlinkAcct(e) {
    const b = e.currentTarget;
    if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "한 번 더 누르면 해제됩니다"; return; }
    const r = await api("/api/share/unlink", {});
    if (!r.ok) return toast(esc(r.message), "warn");
    ST = null;
    await status(true);
    hideModals();
    toast("이 PC에서 커뮤니티 계정을 해제했습니다. 쓴 글은 그대로 있고, 같은 비밀번호를 다시 넣으면 이어집니다.", "ok", 6000);
    refreshAll();
  }

  // ------------------------------------------------------------------ 컬렉션 상세 패널: 커뮤니티 글
  document.addEventListener("wf:detail", async (e) => {
    const row = e.detail;
    const still = () => $("#drawerBody").dataset.key === row.key && !$("#drawerBody .d-builds-sec");
    await status();
    if (!ST.enabled || !still()) return;
    const sec = document.createElement("div");
    sec.className = "d-sec d-builds-sec";
    sec.innerHTML = `<h3>커뮤니티 글</h3><div class="d-builds"><div class="fine">불러오는 중…</div></div>
      <div class="btn-row"><button class="btn small" type="button" data-b="build">+ 빌드 올리기</button>
      <button class="btn small ghost" type="button" data-b="qna">질문하기</button></div>`;
    $("#drawerBody").appendChild(sec);
    sec.querySelectorAll("[data-b]").forEach((b) => (b.onclick = () => openEditor(row, null, b.dataset.b)));
    const exk = row.slot === "warframe" ? (row.exalted || []).map((x) => x.key) : [];  // 워프레임이면 익절 무기 글도 같이
    const r = await api(exk.length ? `/api/share/posts?items=${encodeURIComponent([row.key, ...exk].join(","))}&sort=likes&limit=8`
      : `/api/share/posts?item=${encodeURIComponent(row.key)}&sort=likes&limit=6`);
    const box = sec.querySelector(".d-builds");
    if (!r.ok) { box.innerHTML = `<div class="fine">${esc(r.message)}</div>`; return; }
    box.innerHTML = r.posts.length
      ? r.posts.map((p) => `<button type="button" class="d-build" data-id="${esc(p.id)}"><b><span class="tag b-${p.board}">${BOARD_KO[p.board]}</span>${p.item_key !== row.key && p.item_name ? ` <span class="tag">${esc(p.item_name)}</span>` : ""} ${esc(p.title)}</b>
          <span>${esc(p.author)} · ${ago(p.created_at)}</span><span class="b-stat ${p.liked ? "liked" : ""}">${heart}${p.likes}</span><span class="b-stat">${bubble}${p.comment_count}</span></button>`).join("")
        + (r.more ? `<div class="fine">더 있습니다 — 커뮤니티 탭에서 '${esc(row.ko || row.en)}'로 찾아보세요.</div>` : "")
      : `<div class="fine">아직 글이 없습니다.</div>`;
    box.onclick = (ev) => { const b = ev.target.closest(".d-build"); if (b) openPost(b.dataset.id); };
  });

  // ------------------------------------------------------------------ 시작
  function refreshAll() {
    if (!$("#view-builds").hidden) loadFeed(true);
  }
  function refreshCards() {
    if (!$("#view-builds").hidden && feed.rows.length) $("#bList").innerHTML = feed.rows.map(cardHtml).join("");
  }

  function bind() {
    let t = null;
    $("#bq").oninput = (e) => { clearTimeout(t); t = setTimeout(() => { feed.q = e.target.value.trim(); loadFeed(true); }, 300); };
    $("#bBoard").onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      feed.board = feed.cboard = b.dataset.v;
      $$("#bBoard button").forEach((x) => x.classList.toggle("on", x === b));
      loadFeed(true);
    };
    $("#bSlot").onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      feed.slot = b.dataset.v;
      $$("#bSlot button").forEach((x) => x.classList.toggle("on", x === b));
      loadFeed(true);
    };
    $("#bSort").onchange = (e) => { feed.sort = e.target.value; loadFeed(true); };
    $("#bMine").onchange = (e) => { feed.mine = e.target.checked; loadFeed(true); };
    $("#bFav").onchange = (e) => { feed.fav = e.target.checked; loadFeed(true); };
    $("#bMore").onclick = () => loadFeed(false);
    $("#bList").onclick = (e) => { const c = e.target.closest(".bcard"); if (c) openPost(c.dataset.id); };
    $("#bList").onkeydown = (e) => { if (e.key === "Enter") { const c = e.target.closest(".bcard"); if (c) openPost(c.dataset.id); } };
    $("#buildNew").onclick = () => openEditor(null);
    $("#buildCard").addEventListener("click", onPostClick);
    $("#buildCard").addEventListener("submit", onCommentSubmit);
    let pairT = 0;
    $("#buildCard").addEventListener("input", (e) => {  // 같이 쓰는 빌드 찾기
      if (e.target.id !== "pairQ") return;
      clearTimeout(pairT);
      pairT = setTimeout(() => pickSearch(e.target.value), 250);
    });
    $("#menuAdmin").addEventListener("click", openAdmin);
    $("#menuAcct").addEventListener("click", openAcct);
    $("#acctForm").addEventListener("submit", saveAcct);
    $("#acctUnlink").onclick = unlinkAcct;
    $("#adminCopy").onclick = async () => {
      const r = await api("/api/share/admin-sql");
      if (!r.ok) return toast(esc(r.message), "warn");
      try { await navigator.clipboard.writeText(r.sql); } catch {
        const ta = document.createElement("textarea");
        ta.value = r.sql; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
      }
      $("#adminCopy").textContent = "복사했습니다 ✓";
      setTimeout(() => ($("#adminCopy").textContent = "등록 명령 복사"), 2500);
    };
    $("#adminAcctList").addEventListener("click", onAcctListClick);
    $("#adminPeopleList").addEventListener("click", onPeopleClick);
    $("#adminCheck").onclick = async () => {
      await status(true);
      const w = $("#adminWatch");
      w.className = `watch ${ST.admin ? "ok" : "err"}`;
      w.innerHTML = `<span class="dot"></span><span>${ST.admin ? "관리자로 등록되었습니다! 글마다 공지 고정·삭제 버튼이 생깁니다." : "아직 등록이 안 되었습니다. SQL Editor에서 Run을 눌렀는지 확인해 주세요."}</span>`;
      if (ST.admin) { refreshAll(); renderAccts(); renderPeople(); }
    };
    bindEditor();
    $("#lightbox").onclick = () => { $("#lightbox").hidden = true; };
    $("#notifyBtn").onclick = () => openNotify($("#notifyPanel").hidden);
    $("#notifyList").onclick = (e) => {
      if (e.target.closest("[data-news]")) { openNotify(false); window.wfNews?.open(); return; }
      const b = e.target.closest("[data-post]");
      if (!b) return;
      openNotify(false);
      openPost(b.dataset.post);
    };
    $("#notifyAll").onclick = async () => {
      if (newsUnread()) await window.wfNews.seen();
      const r = await api("/api/notify/read-all", {});
      if (r?.ok) { NT = { ...r, loaded: true, bugs: new Set(r.bugs || []), noticeRead: new Set(r.noticeRead || []) }; renderNotify(); refreshCards(); }
    };
    $("#notifyPopup").onchange = (e) => api("/api/notify/popup", { on: e.target.checked });
    document.addEventListener("click", (e) => {  // 알림 창 바깥을 누르면 닫기
      if (!$("#notifyPanel").hidden && !e.target.closest(".notify-wrap")) openNotify(false);
    });
    window.addEventListener("wf-news", renderNotify);
    for (const id of ["#alArb", "#alReward", "#alBaro", "#alChores", "#alCircuit", "#alVendor"]) $(id).onchange = saveAlerts;
    let ntSeq = null, focusSeq = null;
    window.addEventListener("wf-notify", (e) => {  // app.js 의 신호(5초마다)에 알림 번호가 같이 온다
      const d = e.detail || {};
      if (d.seq !== ntSeq) { ntSeq = d.seq; loadNotify(); }
      if (focusSeq !== null && d.focus !== focusSeq) {  // 윈도우 알림을 눌렀다 → 커뮤니티 알림 열기
        const tab = $('#tabs button[data-view="builds"]');
        if (tab && $("#view-builds").hidden) tab.click();
        openNotify(true);
      }
      focusSeq = d.focus ?? focusSeq;
    });
    window.WF.onReported = () => { if (feed.mode === "community" && (!feed.board || feed.board === "bug")) loadFeed(true); };  // 버그 신고를 올리면 목록 새로
    document.addEventListener("keydown", (e) => {  // Esc: 크게 본 이미지만 닫기 (글 창은 그대로)
      if (e.key === "Escape" && !$("#lightbox").hidden) { $("#lightbox").hidden = true; e.stopImmediatePropagation(); e.preventDefault(); }
      else if (e.key === "Escape" && !$("#notifyPanel").hidden) { openNotify(false); e.stopImmediatePropagation(); e.preventDefault(); }
    }, true);
  }

  bind();
  loadNotify();
  document.addEventListener("wf:view", (e) => { if (e.detail === "builds" || e.detail === "build") { setMode(e.detail); loadFeed(true); loadNotify(true); } });
  if (!$("#view-builds").hidden) { setMode($('#tabs button.on')?.dataset.view); loadFeed(true); }
})();
