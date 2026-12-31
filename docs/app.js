"use strict";
// 워프레임 도우미 — 휴대폰 웹앱
// · 로그인: 게임 닉네임(또는 워프레임 계정 번호) + 커뮤니티 비밀번호 → PC와 같은 열쇠(PBKDF2)를 이 휴대폰에서 만든다 (비밀번호는 저장 안 함)
//   닉네임은 서버(설정 v12 wf_find_login)에서 계정 번호로 바꾼다. 등록은 PC 동기화나 이 휴대폰의 첫 로그인 뒤 wf_set_login
// · 데이터: Supabase 의 내 저장 공간 하나 {collection(체크), chores(숙제), snapshot(PC가 게임 동기화한 마스터리)}
// · 맞추기 규칙은 PC와 같다: 체크는 항목마다 나중 것, 숙제는 통째로 나중 것, 마스터리는 PC가 나중에 받은 것,
//   커뮤니티 알림 읽음 기록은 늘기만 하는 규칙으로 합치기 (PC notify.py 와 같음)
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (n) => Number(n).toLocaleString("ko-KR");
  // 안드로이드 앱(WebView)에서 열렸을 때만 있는 연결. 앱을 닫아도 알림을 보내려고 로그인 열쇠·읽음 기록을 앱에 넘긴다
  //  (브라우저에서는 window.WfmAndroid 가 없어서 아무것도 안 함)
  const appCall = (name, ...args) => { try { const a = window.WfmAndroid; if (a && typeof a[name] === "function") return a[name](...args); } catch { /* 무시 */ } return undefined; };
  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } },
    set(k, v) {
      try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* 저장 안 돼도 화면은 동작 */ }
      if (k === "wfm.notify") appCall("setNotify", JSON.stringify(v));  // 이 휴대폰에서 읽은 것 → 앱의 알림도 맞춤
      if (k === "wfm.newsSeen") appCall("setNews", String(v || ""));  // 본 업데이트 소식 → 앱이 같은 소식을 다시 안 알림
    },
    del(k) { try { localStorage.removeItem(k); } catch { /* 무시 */ } },
  };
  const FIELDS = ["owned", "primeOwned", "helminth", "rank40"];
  const SLOT_KO = { warframe: "워프레임", primary: "주무기", secondary: "보조무기", melee: "근접무기", companion: "동반자",
    companion_weapon: "동반자 무기", archwing: "아크윙", archweapon: "아크윙 총기", archmelee: "아크윙 근접",
    amp: "앰프", kitgun: "키트건", zaw: "조우", kdrive: "K-드라이브", necramech: "네크라메크", exalted: "익절 무기", honoria: "아너리아",
    node: "노드 해금", steel: "강철의 길" };
  const GROUP_KO = { melee: "근접 모드", primary: "주무기 모드", secondary: "보조무기(권총) 모드", archgun: "아크건 모드" };
  const MAIN = new Set(["warframe", "primary", "secondary", "melee"]);

  let META = null, ITEMS = [], BYKEY = {}, DETAIL = null;
  let HON = [];  // 아너리아 (data/honoria.json): {s: "honoria", k: "honoria:<id>", ko, en, c: 분류, how, ch, need, mr, fd}
  let LOGIN = store.get("wfm.login");    // {id, secret, acct}
  const S = { rev: 0, data: null, loaded: false, saving: false, dirty: false, timer: 0, error: "" };
  const ui = { view: "collection", slot: "warframe", filter: "all", hel: "all", q: "", limit: 60 };

  // ------------------------------------------------------------------ 알림
  function toast(html, kind = "", ms = 3500) {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.innerHTML = html;
    $("#toasts").appendChild(el);
    setTimeout(() => el.remove(), ms);
  }
  function banner(html) {
    const b = $("#banner");
    b.hidden = !html;
    b.innerHTML = html || "";
  }

  // ------------------------------------------------------------------ 서버 (Supabase PostgREST)
  function restUrl() {
    const sb = META.supabase || {};
    return sb.rest || `${String(sb.url || "").replace(/\/$/, "")}/rest/v1`;
  }
  async function rpc(name, args) {
    let r;
    try {
      r = await fetch(`${restUrl()}/rpc/${name}`, {
        method: "POST",
        headers: { apikey: META.supabase.key, "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(args),
      });
    } catch {
      throw new Error("서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.");
    }
    const text = await r.text();
    if (!r.ok) {
      let msg = "";
      try { const j = JSON.parse(text); msg = j.message || j.hint || ""; } catch { /* 무시 */ }
      const missing = r.status === 404 || /could not find the function/i.test(msg);
      if (missing) msg = "서버 설정이 아직 안 되었습니다. 만든 사람이 새 setup.sql(v10)을 실행해야 합니다.";
      throw Object.assign(new Error(msg || `서버 오류 (HTTP ${r.status})`), { missing });
    }
    return text ? JSON.parse(text) : null;
  }

  // ------------------------------------------------------------------ 열쇠 (PC 프로그램과 똑같이 만든다)
  const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
  async function sha256(text) {
    return hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  }
  async function accountSecret(id, pw) {
    const enc = new TextEncoder();
    const key = await crypto.subtle.importKey("raw", enc.encode(pw.normalize("NFC").trim()), "PBKDF2", false, ["deriveBits"]);
    const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", iterations: 200000,
      salt: enc.encode("wf-mastery-sync/community/v1/" + id.trim().toLowerCase()) }, key, 256);
    return hex(bits);
  }
  const accountHash = (id) => sha256("wf-mastery-sync/account/v1/" + id.trim().toLowerCase());
  const findId = (text) => (String(text || "").match(/[0-9a-f]{24}/i) || [""])[0].toLowerCase();

  // ------------------------------------------------------------------ 맞추기
  function mergeFlags(a, b) {
    const out = {};
    for (const key of new Set([...Object.keys(a || {}), ...Object.keys(b || {})])) {
      const x = a?.[key], y = b?.[key];
      if (!x || !y) { out[key] = { ...(x || y) }; continue; }
      const tx = Number(x.t || 0), ty = Number(y.t || 0);
      if (tx !== ty) { out[key] = { ...(tx > ty ? x : y) }; continue; }
      const m = {};
      for (const f of FIELDS) if (x[f] || y[f]) m[f] = true;
      if (tx) m.t = tx;
      out[key] = m;
    }
    return out;
  }
  function mergeData(local, remote) {
    if (!remote) return local;
    const lt = Number(local.chores?.t || 0), rt = Number(remote.chores?.t || 0);
    const ls = Number(local.snapshot?.at || 0), rs = Number(remote.snapshot?.at || 0);
    return {
      ...remote, ...local,
      collection: mergeFlags(local.collection, remote.collection),
      chores: (rt > lt || (!lt && rt)) ? remote.chores : local.chores,
      snapshot: rs >= ls ? remote.snapshot : local.snapshot,
      notify: nMerge(local.notify, remote.notify),
      alerts: alMerge(local.alerts, remote.alerts),
      favs: favMerge(local.favs, remote.favs),
    };
  }
  function normalize(d) {
    const out = d && typeof d === "object" ? { ...d } : {};
    out.collection = out.collection && typeof out.collection === "object" ? out.collection : {};
    if (!out.chores || !Array.isArray(out.chores.items)) {
      out.chores = { items: META.chores.map((x) => ({ ...x })), progress: {}, pulses: {}, layoutVersion: 1 };
    }
    out.chores.progress ||= {};
    out.chores.pulses ||= {};
    return out;
  }
  async function load(quiet) {
    if (!LOGIN) return;
    $("#refreshBtn").classList.add("busy");
    try {
      const r = await rpc("wf_load_data", { p_secret: LOGIN.secret, p_account: LOGIN.acct, p_name: S.data?.snapshot?.name || "" });
      const remote = normalize(r?.data);
      S.data = S.dirty && S.data ? mergeData(S.data, remote) : remote;
      S.rev = Number(r?.rev || 0);
      const nt = nMerge(S.data.notify, store.get("wfm.notify"));  // 이 휴대폰에서 읽은 것 (예전 버전 PC가 빼고 저장했을 수도)
      store.set("wfm.notify", nt);
      if (nCanon(nt) !== nCanon(nPrune(nClean(S.data.notify)))) { S.data.notify = nt; S.dirty = true; }
      S.loaded = true;
      S.error = "";
      regLogin();
      collKick(4000);  // 친구 통계 (바뀌었을 때만 올림)
      banner("");
      store.set("wfm.cache", { rev: S.rev, data: S.data, at: Date.now() });
      if (S.dirty) scheduleSave(200);
      if (Date.now() - Number(S.data.snapshot?.at || 0) > 24 * 3600000) gameSync(false);  // 하루 넘게 안 불러왔으면 저절로
    } catch (e) {
      S.error = e.message;
      if (/비밀번호|초기화/.test(e.message)) {
        banner(`${esc(e.message)}<br><button class="btn small" type="button" data-act="relogin">다시 연결</button>`);
      } else if (!quiet) {
        banner(`${esc(e.message)}${S.data ? " (마지막으로 받은 것을 보여 줍니다)" : ""}`);
      }
    } finally {
      $("#refreshBtn").classList.remove("busy");
    }
    render();
  }
  // [정보 새로 고침]·위 새로 고침: 체크·숙제 + 알림 + 월드 + 커뮤니티 목록. 화면(웹앱) 새 버전이 올라왔으면 페이지를 새로 불러옴
  const REF = { busy: false };
  async function refreshAll(manual) {
    if (REF.busy || !LOGIN) return;
    REF.busy = true;
    if (ui.view === "settings") renderSettings();
    try {
      const m = await fetch("data/meta.json", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
      if (m?.version && (m.version !== META.version || m.built !== META.built)) {
        toast("새 버전 화면을 불러옵니다…", "ok");
        setTimeout(() => location.reload(), 700);
        return;
      }
      await Promise.all([load(), nPoll(true), loadWorld()]);
      if (ui.view === "community") loadPosts();
      if (manual) toast(S.error ? esc(S.error) : "정보를 새로 받았습니다.", S.error ? "warn" : "ok", 2500);
    } finally {
      REF.busy = false;
      if (ui.view === "settings") renderSettings();
    }
  }
  function changed() {
    S.dirty = true;
    store.set("wfm.cache", { rev: S.rev, data: S.data, at: Date.now() });
    scheduleSave(1200);
  }
  function scheduleSave(ms) {
    clearTimeout(S.timer);
    S.timer = setTimeout(save, ms);
  }
  async function save() {
    if (S.saving) { scheduleSave(800); return; }
    if (!S.dirty || !LOGIN) return;
    S.saving = true;
    try {
      for (let i = 0; i < 3; i++) {
        const payload = { ...S.data, v: 1, at: Date.now() };
        const r = await rpc("wf_save_data", { p_secret: LOGIN.secret, p_account: LOGIN.acct, p_rev: S.rev, p_data: payload });
        if (r?.ok) { S.rev = r.rev; S.dirty = false; break; }
        // 그 사이 PC(또는 다른 휴대폰)가 먼저 저장함 → 합쳐서 다시
        S.data = mergeData(S.data, normalize(r?.data));
        S.rev = Number(r?.rev || 0);
      }
      S.error = "";
      banner("");
      store.set("wfm.cache", { rev: S.rev, data: S.data, at: Date.now() });
    } catch (e) {
      S.error = e.message;
      banner(`저장하지 못했습니다: ${esc(e.message)} — 잠시 뒤 다시 시도합니다.`);
      if (!/비밀번호|초기화/.test(e.message)) scheduleSave(15000);
    } finally {
      S.saving = false;
    }
    render();
  }

  // ------------------------------------------------------------------ 마스터리 (PC가 받은 결과 + 내 체크)
  const flagsOf = (key) => S.data?.collection?.[key] || {};
  const CODE = { m: "mastered", p: "progress", n: "none", c: "check40", x: "excluded", u: "unknown" };
  // 파운더 팩 전용 (지금은 얻을 수 없음) — '파운더리 제외'를 켜면 컬렉션·친구 통계에서 뺌 (PC library.FOUNDER·hide_founder)
  const FOUNDER = ["excalibur prime", "lato prime", "skana prime"];
  const founderOff = () => store.get("wfm.founder") === true;
  const isFounder = (it) => (it.s === "honoria" ? !!it.fd : it.s !== "warframe" && FOUNDER.includes(it.k)) && founderOff();
  // 아너리아 (칭호) — PC honoria.py 와 같은 규칙. 자동: mr 이 있으면 MR ≥ mr, need 가 있으면 ch 중 하나라도 진행도 ≥ need
  //  (진행도 = snapshot.hon, 게임 동기화한 PC 나 휴대폰 '게임 기록 불러오기'가 넣음). 직접 체크 = 컬렉션 체크 'honoria:<id>'.owned
  function honAuto(h) {
    const snap = S.data?.snapshot;
    if (h.mr) return typeof snap?.mr === "number" && snap.mr >= h.mr;
    const hon = snap?.hon || {};
    return !!h.need && (h.ch || []).some((c) => Number(hon[c] || 0) >= h.need);
  }
  function honProg(h) {
    const hon = S.data?.snapshot?.hon || {};
    const ps = (h.ch || []).filter((c) => c in hon).map((c) => Number(hon[c]) || 0);
    return ps.length ? Math.max(...ps) : null;
  }
  const honDone = (h) => honAuto(h) || !!flagsOf(h.k).owned;
  function part(it, which, raw) {   // which: null(무기 등) / "b" / "p", raw: '파운더리 제외'와 상관없이 (친구 통계 올리기)
    if (it.s === "exalted") return { status: "nomastery" };  // 익절 무기: 숙련도 없음
    if (which === "p" && !raw && FOUNDER.includes(`${it.k} prime`) && founderOff()) return null;
    const snap = S.data?.snapshot?.items?.[it.k];
    let mx, code, rank;
    if (it.s === "warframe") {
      const info = it[which];
      if (!info) return null;
      mx = info.mx;
      const pr = snap ? snap[which === "b" ? 0 : 1] : null;
      code = pr?.[0]; rank = pr?.[1];
      if (!info.ex) code = "u";
    } else {
      mx = it.mx;
      code = snap?.[0]; rank = snap?.[1];
      if (!snap && it.x) code = it.x === "excluded" ? "x" : "u";
    }
    let status = code ? CODE[code] || "unknown" : null;  // null = 아직 PC 동기화 결과 없음
    let manual = false;
    if (mx === 40 && status && status !== "mastered" && status !== "excluded" && flagsOf(it.k).rank40) { status = "mastered"; manual = true; }
    if (status === "mastered") rank = mx;
    return { status, rank, mx, manual };
  }
  function isDone(it) {
    if (it.s === "honoria") return honDone(it);
    if (it.s === "warframe") {
      const b = part(it, "b"), p = part(it, "p");
      return b?.status === "mastered" && (!p || p.status === "mastered" || p.status === "unknown");
    }
    return part(it, null)?.status === "mastered";
  }
  function summary(slot) {
    let total = 0, done = 0;
    if (slot === "honoria") {
      for (const h of HON) if (!isFounder(h)) { total++; done += honDone(h); }
      return { total, done };
    }
    for (const it of ITEMS) {
      if (it.s !== slot || isFounder(it)) continue;
      if (slot === "warframe") {
        for (const w of ["b", "p"]) {
          const m = part(it, w);
          if (!m || m.status === "unknown") continue;
          total++; done += m.status === "mastered";
        }
      } else {
        const m = part(it, null);
        if (m.status === "excluded" || m.status === "nomastery") continue;
        total++; done += m.status === "mastered";
      }
    }
    return { total, done };
  }
  function pill(m) {
    if (!m) return "";
    switch (m.status) {
      case null: return `<span class="pill">동기화 전</span>`;
      case "mastered": return `<span class="pill done">✔ 완료${m.manual ? " (직접)" : ""}</span>`;
      case "check40": return `<span class="pill check">30랭크 이상 · 40?</span>`;
      case "progress": return `<span class="pill prog">랭크 ${m.rank}/${m.mx}</span>`;
      case "excluded": return `<span class="pill">대상 아님</span>`;
      case "nomastery": return `<span class="pill">숙련도 없음</span>`;
      case "unknown": return `<span class="pill">정보 없음</span>`;
      default: return `<span class="pill">경험치 없음</span>`;
    }
  }
  const pct = (m) => (!m || !m.status ? 0 : m.status === "mastered" ? 100 : m.mx ? Math.round(((m.rank || 0) / m.mx) * 100) : 0);

  // ------------------------------------------------------------------ 게임 기록 불러오기 (PC 없이)
  //  공식 프로필(무기별 경험치)을 Edge Function 'profile' 이 대신 받아 오고(30분에 한 번), PC server.mastery_snapshot 과
  //  같은 snapshot 을 여기서 만든다. 계산 규칙 = PC library._mastery · mastery.judge (자료는 data/mastery.json, build_mobile.py)
  const GAME = { busy: false, msg: "" };
  const SYNC_GAP = 30 * 60000;
  let MX = null;
  function mxJudge(spec, xpOf) {  // → [코드, 랭크]  (m 완료 · p 진행 · n 안 함 · c 40랭크 확인 · x 대상 아님 · u 모름)
    if (!spec) return ["u", null];
    const [names, max, unit, ok] = spec;
    if (!ok) return ["x", null];
    const xp = Math.max(0, ...names.map((n) => xpOf[n] || 0));
    const rank = xp <= 0 ? 0 : Math.min(Math.floor(Math.sqrt(xp / unit)), max);
    if (max <= 30) return xp >= unit * max * max ? ["m", max] : [xp > 0 ? "p" : "n", rank];
    if (xp >= unit * 900) return ["c", 30];
    return [xp > 0 ? "p" : "n", rank];
  }
  function snapFromProfile(p, mx) {
    const items = {};
    for (const [k, v] of Object.entries(mx)) {
      if (v && !Array.isArray(v)) items[k] = [mxJudge(v.b, p.xp), "p" in v ? mxJudge(v.p, p.xp) : null];
      else items[k] = mxJudge(v, p.xp);
    }
    const names = new Set(HON.flatMap((h) => h.ch || []));  // 아너리아에 쓰는 도전 과제 진행도만 (PC honoria.progress)
    const hon = Object.fromEntries(Object.entries(p.ch || {}).filter(([k, v]) => names.has(k) && typeof v === "number").map(([k, v]) => [k, Math.trunc(v)]));
    // 마스터리 XP (예전 Edge Function 이면 ms 가 없어서 안 넣음 — 노드를 다 안 깬 것으로 보이지 않게)
    const mxp = MXPD && p.ms && typeof p.ms === "object" ? { mxp: mxpCalc(p.xp, p.ms, p.sk) } : {};
    return { at: Number(p.at) || Date.now(), name: p.name || "", mr: p.mr ?? null, items, src: "phone", ...(Object.keys(hon).length ? { hon } : {}), ...mxp };
  }
  // ------------------------------------------------------------------ 다음 MR까지 (PC mxp.py 와 같은 계산 — 한쪽을 바꾸면 다른 쪽도)
  //  snapshot.mxp = {eq 장비, sc 노드 해금, sp 강철의 길, ir 인트린직, il 남은 인트린직 랭크, nl/sl 안 깬 노드, kd K-드라이브 덱 랭크}
  //  (PC 가 올리거나 휴대폰 게임 기록 불러오기). 자료 data/mxp.json (x: 장비 예외 [최대 랭크, 단위] / 0, n: 노드 [마스터리, 이름, 행성],
  //  k: K-드라이브 덱 [이름, 쉬움 단계, 얻는 법])
  let MXPD = null;
  const MXP_FRAME = ["/lotus/powersuits/", "/lotus/types/sentinels/", "/lotus/types/friendly/pets/",
    "/lotus/types/vehicles/hoverboard/", "/lotus/types/game/crewship/railjack/defaultharness"];
  const MXP_NO = ["/kavat/khorakavatpowersuit", "/kavat/khoraprimekavatpowersuit"];  // 베나리 (순서도 PC default_spec 과 같게)
  const MXP_FRAME_SLOTS = ["warframe", "companion", "archwing", "kdrive", "necramech"];
  const MXP_HARD = { archwing: "아크윙 미션에서만 경험치", archweapon: "아크윙 미션에서 경험치 (지상은 아크건 배치기)",
    archmelee: "아크윙 미션에서만 경험치", kdrive: "K-드라이브 트릭·레이스로만 경험치" };  // PC mxp.HARD
  function mxpSpec(u) {
    if (u in MXPD.x) return MXPD.x[u];
    if (MXP_NO.some((p) => u.includes(p))) return 0;
    if (MXP_FRAME.some((p) => u.startsWith(p))) return [30, 1000];
    if (u.startsWith("/lotus/types/game/crewship/")) return 0;
    return [30, 500];
  }
  function mxpCalc(xp, ms, sk) {
    let eq = 0, sc = 0, sp = 0;
    const kd = {};
    for (const [u, v] of Object.entries(xp || {})) {
      const spec = mxpSpec(u);
      if (!spec || !v || v <= 0) continue;
      const [mx, unit] = spec, rank = Math.min(Math.floor(Math.sqrt(v / unit)), mx, 30);
      eq += rank * unit / 5;
      if (MXPD.k && u in MXPD.k) kd[u] = rank;
    }
    const nl = [], sl = [];
    for (const [tag, [exp]] of Object.entries(MXPD.n)) {
      if (tag in (ms || {})) { sc += exp; if (ms[tag] === 1) sp += exp; else sl.push(tag); }
      else { nl.push(tag); sl.push(tag); }
    }
    const ranks = Object.entries(sk || {}).filter(([k]) => k.startsWith("LPS_")).map(([, v]) => Math.min(Math.max(Math.trunc(Number(v) || 0), 0), 10));
    const sum = ranks.reduce((a, b) => a + b, 0);
    return { eq, sc, sp, ir: sum * 1500, il: ranks.length ? ranks.length * 10 - sum : 0, nl, sl, kd };
  }
  function mxpNodes(m) {  // 행성마다 노드 진행도 (PC mxp.node_view 와 같게)
    if (!MXPD || !m || !Array.isArray(m.nl) || !Array.isArray(m.sl)) return [];
    const nl = new Set(m.nl), sl = new Set(m.sl), by = new Map();
    for (const [tag, [exp, name, planet]] of Object.entries(MXPD.n)) {
      if (!by.has(planet)) by.set(planet, { planet, total: 0, done: 0, steel: 0, left: 0, sleft: 0, nodes: [] });
      const g = by.get(planet), dn = !nl.has(tag), st = !sl.has(tag);
      g.total++; g.done += dn; g.steel += st; g.left += dn ? 0 : exp; g.sleft += st ? 0 : exp;
      g.nodes.push([name, dn, st]);
    }
    const order = MXPD.p || [], at = (p) => (order.includes(p) ? order.indexOf(p) : order.length);
    return [...by.values()].sort((a, b) => at(a.planet) - at(b.planet));
  }
  const mxpTh = (n) => (n <= 30 ? 2500 * n * n : 2250000 + 147500 * (n - 30));
  function mxpAdj40(items) {  // '40 찍음' 체크한 랭크 40 무기 (PC mxp.adjust40)
    let add = 0;
    for (const [k, f] of Object.entries(S.data?.collection || {})) {
      const it = BYKEY[k];
      if (!f?.rank40 || !it || it.s === "warframe" || it.s === "exalted" || it.mx !== 40) continue;
      const r = items?.[k];
      const rank = Array.isArray(r) && Number.isInteger(r[1]) ? r[1] : 0;
      add += (40 - Math.min(rank, 30)) * (MXP_FRAME_SLOTS.includes(it.s) ? 200 : 100);  // 네크라메크는 200
    }
    return add;
  }
  // 기록에 mxp 가 없으면(2.28 전 PC 프로그램이 올린 게임 기록) Edge Function profile 에서 받아 계산 — 화면에만 (올리지 않음, 친구 통계 노드도 안 셈).
  //  profile 함수는 계정마다 30분 기억이라 공식 서버를 더 자주 부르지 않음
  const MXP_FILL = { id: "", mxp: null, busy: false };
  const mxpOf = (snap) => snap?.mxp || (LOGIN && MXP_FILL.id === LOGIN.id ? MXP_FILL.mxp : null);
  async function mxpFill() {
    if (!MXPD || !LOGIN || MXP_FILL.busy || MXP_FILL.id === LOGIN.id) return;
    MXP_FILL.busy = true;
    const id = LOGIN.id;
    let mxp = null;
    try {
      const base = String(META.supabase.url || "").replace(/\/$/, "");
      const r = await fetch(`${base}/functions/v1/profile?id=${id}`).then((x) => x.json());
      if (r?.xp && r.ms && typeof r.ms === "object") mxp = mxpCalc(r.xp, r.ms, r.sk);
    } catch { /* 못 받으면 안내 문구 */ }
    Object.assign(MXP_FILL, { id, mxp, busy: false });
    if (ui.view === "collection") renderCollection();
    renderMxp();
  }
  function mxpSummary() {
    const snap = S.data?.snapshot, m = mxpOf(snap);
    if (!m || !Number.isInteger(snap.mr)) return null;
    const adj = mxpAdj40(snap.items);
    const total = (m.eq || 0) + (m.sc || 0) + (m.sp || 0) + (m.ir || 0) + adj;
    const cur = mxpTh(snap.mr), next = mxpTh(snap.mr + 1);
    const nx = (tags) => (tags || []).reduce((a, t) => a + (MXPD?.n[t]?.[0] || 0), 0);
    return { mr: snap.mr, total, cur, next, need: Math.max(0, next - total),
      pct: next > cur ? Math.max(0, Math.min(100, Math.round(((total - cur) * 100) / (next - cur)))) : 100,
      parts: { eq: (m.eq || 0) + adj, sc: m.sc || 0, sp: m.sp || 0, ir: m.ir || 0 },
      nodes: { left: (m.nl || []).length, xp: nx(m.nl) }, steel: { left: (m.sl || []).length, xp: nx(m.sl) },
      intr: { left: m.il || 0, xp: (m.il || 0) * 1500 } };
  }
  function mxpRec(myMr) {  // PC mxp.recommend 와 같은 순서
    const lv = [], get = [], hard = [], inv = { mastered: "m", progress: "p", none: "n", check40: "c", excluded: "x", unknown: "u" };
    const add = (key, name, slot, m, mr, owned, ez) => {
      const code = inv[m?.status];
      if (code !== "p" && code !== "n") return;
      const per = MXP_FRAME_SLOTS.includes(slot) ? 200 : 100, cap = Math.min(m.mx || 30, 30), rank = m.rank || 0, gain = (cap - rank) * per;
      if (gain <= 0) return;
      const row = { key, name, slot, gain, rank, cap }, why = MXP_HARD[slot];
      if (code === "p" || owned) { if (why) hard.push({ ...row, tier: 0, how: "", why }); else lv.push(row); }
      else if (ez && (!Number.isInteger(mr) || !Number.isInteger(myMr) || mr <= myMr)) {
        if (why) hard.push({ ...row, tier: ez[0], how: ez[1], why }); else get.push({ ...row, tier: ez[0], how: ez[1] });
      }
    };
    for (const it of ITEMS) {
      if (it.s === "exalted" || it.s === "kdrive" || isFounder(it)) continue;  // K-드라이브는 아래 덱 목록으로 (PC 와 같게)
      const f = flagsOf(it.k);
      if (it.s === "warframe") {
        add(it.k, it.ko, "warframe", part(it, "b"), null, !!f.owned, it.b?.ez);
        if (it.p) add(`${it.k}:prime`, `${it.ko} 프라임`, "warframe", part(it, "p"), null, !!f.primeOwned, it.p?.ez);
      } else add(it.k, it.ko, it.s, part(it, null), it.mr, !!f.owned, it.ez);
    }
    // K-드라이브 덱 (컬렉션에 없음, PC mxp.kdrive_cands) — snapshot 에 kd 가 없으면(예전 기록) 안 넣음
    const kd = mxpOf(S.data?.snapshot)?.kd;
    if (kd && typeof kd === "object" && MXPD?.k) {
      for (const [u, [name, tier, how]] of Object.entries(MXPD.k)) {
        const rank = Math.trunc(Number(kd[u]) || 0);
        add(`kdrive:${u.split("/").pop()}`, name, "kdrive", { status: rank >= 30 ? "mastered" : u in kd ? "progress" : "none", rank, mx: 30 },
          null, false, tier ? [tier, how] : null);
      }
    }
    const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
    lv.sort((a, b) => (a.cap - a.rank) - (b.cap - b.rank) || b.gain - a.gain || cmp(a.key, b.key));
    get.sort((a, b) => a.tier - b.tier || b.gain - a.gain || cmp(a.key, b.key));
    hard.sort((a, b) => a.tier - b.tier || (a.cap - a.rank) - (b.cap - b.rank) || b.gain - a.gain || cmp(a.key, b.key));
    return { lv, get, hard };
  }
  const fmtN = (n) => Number(n || 0).toLocaleString("ko-KR");
  const mrLabel = (mr) => (mr > 30 ? `MR ${mr} (전설 ${mr - 30})` : `MR ${mr}`);
  function mxpBar() {
    const snap = S.data?.snapshot;
    if (!MXPD || !snap || !Number.isInteger(snap.mr)) return "";
    if (!mxpOf(snap)) {
      mxpFill();
      return MXP_FILL.busy || !LOGIN || MXP_FILL.id !== LOGIN.id
        ? `<div class="mxp-bar"><span class="fine">다음 MR까지 계산하는 중…</span></div>`
        : `<div class="mxp-bar"><span class="fine">다음 MR까지: PC 프로그램을 2.28 이상으로 업데이트하거나 내 정보에서 [게임 기록 불러오기]를 하면 보입니다.</span></div>`;
    }
    const m = mxpSummary();
    if (!m) return "";
    return `<button type="button" class="mxp-bar" data-act="mxp">
      <span><b>${mrLabel(m.mr)}</b> · ${m.need > 0 ? `다음까지 <b class="acc">${fmtN(m.need)}</b>` : "다음 랭크 시험 가능"}</span><span class="fine">자세히 ›</span>
      <div class="bar ${m.need > 0 ? "" : "ok"}"><i style="width:${m.need > 0 ? m.pct : 100}%"></i></div></button>`;
  }
  function openMxp() {
    const sh = $("#sheet");
    delete sh.dataset.post; delete sh.dataset.key; delete sh.dataset.tab; delete sh.dataset.notify; delete sh.dataset.stats;
    sh.dataset.mxp = "1";
    renderMxp();
    showSheet(true);
  }
  function renderMxp() {
    if (!$("#sheet").dataset.mxp) return;
    const head = `<div class="sh-row"><h2 id="sheetTitle">다음 MR까지</h2><button class="close" type="button" data-act="close" aria-label="닫기">×</button></div>`;
    const m = MXPD && mxpSummary();
    if (!m) { $("#sheetBody").innerHTML = `${head}<div class="empty">내 정보에서 [게임 기록 불러오기]를 하면 볼 수 있습니다.</div>`; return; }
    const snap = S.data.snapshot, p = m.parts, rec = mxpRec(m.mr);
    let acc = 0, cnt = 0;
    for (const x of [...rec.lv, ...rec.get]) { if (acc >= m.need) break; acc += x.gain; cnt++; }
    const planets = mxpNodes(mxpOf(snap));
    const nd = planets.reduce((a, g) => a + g.done, 0), sd = planets.reduce((a, g) => a + g.steel, 0), nt = planets.reduce((a, g) => a + g.total, 0);
    const nodes = planets.map((g) => `<details class="mxp-g"><summary>${esc(g.planet || "기타")} · 노드 <b>${g.done}/${g.total}</b> · 강철의 길 <b>${g.steel}/${g.total}</b>${
      g.left + g.sleft ? ` <span class="mxp-gain">+${fmtN(g.left + g.sleft)}</span>` : ""}</summary>
      <div class="mxp-nodes">${g.nodes.map(([n, d, s]) => `<span class="mxp-node ${d ? "on" : ""}">${esc(n)}<i class="${s ? "on" : ""}">강</i></span>`).join("")}</div></details>`).join("");
    const item = (x, extra) => x.key.startsWith("kdrive:")  // K-드라이브는 컬렉션에 없음
      ? `<div class="mxp-it"><span>${esc(x.name)} <span class="mxp-gain">+${fmtN(x.gain)}</span></span><span class="fine">${extra}</span></div>`
      : `<button type="button" class="mxp-it" data-goto="${esc(x.key.replace(/:prime$/, ""))}"><span>${esc(x.name)} <span class="mxp-gain">+${fmtN(x.gain)}</span></span><span class="fine">${extra}</span></button>`;
    $("#sheetBody").innerHTML = `${head}
      <p class="mxp-sum"><b>${mrLabel(m.mr)}</b> · 마스터리 XP ${fmtN(m.total)}<br>
        ${m.need > 0 ? `다음 ${mrLabel(m.mr + 1)}(${fmtN(m.next)})까지 <b class="acc">${fmtN(m.need)}</b>` : "다음 랭크 시험을 볼 수 있습니다"}</p>
      <p class="fine">장비 ${fmtN(p.eq)} · 노드 해금 ${fmtN(p.sc)} · 강철의 길 ${fmtN(p.sp)} · 인트린직 ${fmtN(p.ir)}</p>
      ${m.need > 0 && cnt && acc >= m.need ? `<p class="mxp-hint">아래 '레벨만 올리면 되는 것'부터 차례로 <b>${cnt}개</b>를 마스터하면 다음 랭크에 닿습니다.</p>` : ""}
      <h3>레벨만 올리면 되는 것 · ${rec.lv.length}개</h3>
      <p class="fine">경험치가 있거나 '보유' 체크한 것 (팔았으면 다시 구해야 합니다)</p>
      <div class="mxp-list">${rec.lv.slice(0, 40).map((x) => item(x, `랭크 ${x.rank} / ${x.cap}`)).join("") || `<div class="fine">없습니다.</div>`}</div>
      <h3>새로 얻을 것 (쉬운 순) · ${rec.get.length}개</h3>
      <p class="fine">설계도와 부품 중 가장 얻기 어려운 것 기준 · 크레딧 설계도 → 도장 연구 → 보스 암살·퀘스트·평판 상점 → 오래 걸림(현상금·로테이션 C·성유물·확률 10~20%) → 어려움(확률 10% 아래·기간 한정), 내 MR로 쓸 수 있는 것만</p>
      <div class="mxp-list">${rec.get.slice(0, 60).map((x) => item(x, esc(x.how))).join("") || `<div class="fine">없습니다.</div>`}</div>
      <h3>얻기 쉽지만 랭크 올리기 어려운 것 · ${rec.hard.length}개</h3>
      <p class="fine">아크윙·아크윙 총기·아크윙 근접·K-드라이브 (가진 것 먼저)</p>
      <div class="mxp-list">${rec.hard.slice(0, 60).map((x) => item(x, `${x.how ? esc(x.how) : `랭크 ${x.rank} / ${x.cap}`} · ${esc(x.why)}`)).join("") || `<div class="fine">없습니다.</div>`}</div>
      <h3>노드 해금·인트린직</h3>
      ${nt ? `<p>노드 해금 <b>${nd}/${nt}</b>${m.nodes.left ? ` · 안 깬 ${m.nodes.left}곳 <span class="mxp-gain">+${fmtN(m.nodes.xp)}</span>` : " · 모두 깼습니다"}</p>
        <p>강철의 길 <b>${sd}/${nt}</b>${m.steel.left ? ` · 안 깬 ${m.steel.left}곳 <span class="mxp-gain">+${fmtN(m.steel.xp)}</span>` : " · 모두 깼습니다"}</p>` : ""}
      ${m.intr.left ? `<p>인트린직 남은 랭크 ${m.intr.left}개 <span class="mxp-gain">+${fmtN(m.intr.xp)}</span> (랭크당 1,500)</p>` : ""}
      ${nt ? `<p class="fine">행성을 누르면 노드마다 봅니다. 초록 = 깬 노드, 초록 '강' = 강철의 길도 깸</p>${nodes}` : ""}
      <p class="fine" style="margin-top:14px">추정치입니다. 공식 프로필의 장비 경험치·노드 완료·인트린직으로 계산합니다. 랭크 40 장비는 '40 찍음'으로 체크한 것만 40으로 세고,
        키트건·조우·앰프는 도금한 뒤 올린 랭크만 마스터리가 됩니다.</p>`;
  }
  // 바로 키티어 물건 → 내 마스터리 (PC server.baro_marks 와 같은 규칙, 이름 맞추기는 data/mastery.json)
  let BARO_U = null;
  function baroMark(u) {
    if (!u || !S.data?.snapshot) return {};
    if (!MX) {  // 처음 한 번 받아 오고 다시 그림
      if (!BARO_U) { BARO_U = {}; fetch("data/mastery.json").then((x) => x.json()).then((mx) => { MX = MX || mx; BARO_U = null; renderWorld(); }).catch(() => {}); }
      return {};
    }
    if (!BARO_U || !Object.keys(BARO_U).length) {
      BARO_U = {};
      for (const [k, v] of Object.entries(MX)) {
        if (v && !Array.isArray(v)) { for (const w of ["b", "p"]) for (const n of v[w]?.[0] || []) BARO_U[n] = [k, w]; }
        else for (const n of v?.[0] || []) BARO_U[n] = [k, null];
      }
    }
    const hit = BARO_U[u], it = hit && BYKEY[hit[0]];
    if (!it || it.s === "exalted" || isFounder(it)) return {};
    const m = part(it, hit[1]);
    if (!m || !["mastered", "progress", "none", "check40"].includes(m.status)) return {};
    return { name: hit[1] === "p" ? `${it.ko} 프라임` : it.ko, key: it.k, m: m.status === "mastered" || m.status === "check40" ? "done" : m.status === "progress" ? "prog" : "todo", rank: m.rank };
  }
  async function gameSync(manual) {
    if (!LOGIN || GAME.busy || !S.data) return;
    const last = Number(S.data.snapshot?.at || 0), wait = last + SYNC_GAP - Date.now();
    if (wait > 0) {
      if (manual) { GAME.msg = `서버 보호를 위해 ${Math.ceil(wait / 60000)}분 뒤에 다시 할 수 있습니다.`; renderSettings(); }
      return;
    }
    GAME.busy = true; GAME.msg = manual ? "불러오는 중…" : "";
    if (ui.view === "settings") renderSettings();
    try {
      const base = String(META.supabase.url || "").replace(/\/$/, "");
      const [r, mx] = await Promise.all([
        fetch(`${base}/functions/v1/profile?id=${LOGIN.id}`).then((x) => x.json()),
        MX ? MX : fetch("data/mastery.json").then((x) => x.json()),
      ]);
      MX = mx;
      if (r?.error || !r?.xp) throw new Error(r?.error || "게임 기록을 받지 못했습니다");
      const snap = snapFromProfile(r, mx);
      if (snap.at > Number(S.data.snapshot?.at || 0)) {
        S.data.snapshot = snap;
        changed();
        regLogin();
        collKick(1500);
      }
      GAME.msg = manual ? "불러왔습니다." : "";
    } catch (e) {
      GAME.msg = manual ? `불러오지 못했습니다: ${e.message}` : "";
    } finally {
      GAME.busy = false;
    }
    render();
  }

  // ------------------------------------------------------------------ 친구 통계 (설정 v19·v20 wf_collections, PC stats.py 와 같은 규칙)
  //  올리는 것: 게임 닉네임·MR·게임 동기화 시각 + 마스터 완료한 것 목록만 ('40 찍음' 포함). 무조건 공개 (v20: 끄기 없음,
  //  서버가 user_data 의 게임 동기화 결과로 예전 버전 사람도 보여 줌).
  //  같은 닉네임이 열쇠 두 개로 올라왔으면 게임 동기화가 나중인 것만 (PC 와 열쇠가 다를 수 있음)
  //  아너리아(2.27.0)는 'honoria:<id>' 열쇠로 같은 완료 목록에 (예전 버전은 모르는 열쇠라 안 셈). 전체(all·total)는 마스터 완료만
  //  노드(2.28.1)는 'node:<태그>'·'steel:<태그>' (PC mxp.node_keys ↔ stNodeKeys), 전체 %·비교 '전체'에서 뺌 (ST_EXTRA)
  const ST_SLOTS = ["warframe", "primary", "secondary", "melee", "companion", "companion_weapon", "archwing", "archweapon", "archmelee",
    "amp", "kitgun", "zaw", "kdrive", "necramech", "honoria", "node", "steel"];  // 조립 장비 5칸은 2.34.0 (예전 버전은 안 올림)
  const ST_EXTRA = ["honoria", "node", "steel"];
  function stNodeKeys() {  // 깬 노드 (snapshot.mxp 의 안 깬 노드 nl·sl 로)
    const m = S.data?.snapshot?.mxp;
    if (!MXPD || !m || !Array.isArray(m.nl) || !Array.isArray(m.sl)) return [];
    const nl = new Set(m.nl), sl = new Set(m.sl), out = [];
    for (const t of Object.keys(MXPD.n)) { if (!nl.has(t)) out.push(`node:${t}`); if (!sl.has(t)) out.push(`steel:${t}`); }
    return out;
  }
  const ST = { list: null, err: "", pick: "", slot: "all", q: "", timer: 0, cat: null };
  function stCatalog() {  // 마스터할 수 있는 것 → {열쇠: [이름, slot]} (워프레임 프라임은 '<열쇠> prime')
    if (ST.cat) return ST.cat;
    const out = {};
    for (const it of ITEMS) {
      if (!ST_SLOTS.includes(it.s) || isFounder(it)) continue;
      if (it.s === "warframe") {
        if (it.b?.ex) out[it.k] = [it.ko, it.s];
        if (it.p?.ex && part(it, "p")) out[`${it.k} prime`] = [`${it.ko} 프라임`, it.s];
      } else if (!it.x) out[it.k] = [it.ko, it.s];
    }
    for (const h of HON) if (!isFounder(h)) out[h.k] = [h.ko, "honoria"];
    for (const [t, [, name, planet]] of Object.entries(MXPD?.n || {})) {
      const nm = planet === "교차점" ? name : `${name} (${planet})`;
      out[`node:${t}`] = [nm, "node"]; out[`steel:${t}`] = [nm, "steel"];
    }
    return (ST.cat = out);
  }
  function stMine() {  // 내 마스터 완료 목록 (PC library.mastered_keys)
    const cat = stCatalog(), out = [];
    for (const it of ITEMS) {
      if (!ST_SLOTS.includes(it.s)) continue;
      if (it.s === "warframe") {
        if (part(it, "b")?.status === "mastered") out.push(it.k);
        if (it.p && part(it, "p", true)?.status === "mastered") out.push(`${it.k} prime`);
      } else if (part(it, null)?.status === "mastered") out.push(it.k);
    }
    for (const h of HON) if (honDone(h)) out.push(h.k);
    out.push(...stNodeKeys());
    return out.filter((k) => cat[k]).sort();
  }
  function stUpload() {  // 올리는 목록: '파운더리 제외'와 상관없이 (PC 도 rows() 그대로 올림)
    const keep = new Set();
    for (const it of ITEMS) {
      if (!ST_SLOTS.includes(it.s)) continue;
      if (it.s === "warframe") { if (it.b?.ex) keep.add(it.k); if (it.p?.ex) keep.add(`${it.k} prime`); } else if (!it.x) keep.add(it.k);
    }
    const out = [];
    for (const it of ITEMS) {
      if (!ST_SLOTS.includes(it.s)) continue;
      if (it.s === "warframe") {
        if (part(it, "b")?.status === "mastered") out.push(it.k);
        if (it.p && part(it, "p", true)?.status === "mastered") out.push(`${it.k} prime`);
      } else if (part(it, null)?.status === "mastered") out.push(it.k);
    }
    for (const h of HON) if (honDone(h)) { keep.add(h.k); out.push(h.k); }
    for (const k of stNodeKeys()) { keep.add(k); out.push(k); }
    return out.filter((k) => keep.has(k)).sort();
  }
  function stCount(done) {  // → {all, total, slots: {slot: [완료, 전체]}}
    const cat = stCatalog(), slots = Object.fromEntries(ST_SLOTS.map((x) => [x, [0, 0]]));
    for (const v of Object.values(cat)) slots[v[1]][1]++;
    const have = new Set(done.filter((k) => cat[k]));
    for (const k of have) slots[cat[k][1]][0]++;
    const mx = (ks) => ks.filter((k) => !ST_EXTRA.includes(cat[k][1])).length;
    return { all: mx([...have]), total: mx(Object.keys(cat)), slots };
  }
  function collKick(ms = 3000) {
    clearTimeout(ST.timer);
    ST.timer = setTimeout(() => collUpload(false), ms);
  }
  async function collUpload(force) {  // 바뀌었을 때만 (wfm.coll 에 마지막으로 올린 것). 서버가 v19 전이면 6시간 뒤 다시
    const snap = S.data?.snapshot;
    if (!LOGIN || !snap?.at || !snap.name) return;
    const done = stUpload();
    const sig = await sha256(JSON.stringify([LOGIN.id, snap.name, snap.mr ?? null, Math.floor(Number(snap.at)), done]));
    const prev = store.get("wfm.coll") || {};
    if (!force && prev.sig === sig && (["ok", "old", "hidden"].includes(prev.res) || Date.now() - Number(prev.t || 0) < 6 * 3600000)) return;
    let res;
    try {
      res = await rpc("wf_put_collection", { p_secret: LOGIN.secret, p_name: snap.name, p_mr: snap.mr ?? null,
        p_at: Math.floor(Number(snap.at)), p_done: done });
    } catch (e) {
      res = e.missing ? "nov19" : "error";
    }
    store.set("wfm.coll", { sig, res, t: Date.now() });
  }
  function stPeople() {  // 사람들 + 칸별 완료 수. 닉네임이 같으면 나중 것만 (PC stats.people)
    const best = {};
    for (const p of ST.list || []) {
      const k = String(p.name || "").toLowerCase();
      if (!k) continue;
      if (!best[k] || Number(p.at || 0) > Number(best[k].at || 0)) best[k] = p;
    }
    const my = String(S.data?.snapshot?.name || "").toLowerCase();
    return Object.values(best).map((p) => {
      const done = (Array.isArray(p.done) ? p.done : []).filter((x) => typeof x === "string");
      return { ...p, done, me: (!!C.myId && p.id === C.myId) || (!!my && p.name.toLowerCase() === my), ...stCount(done) };
    }).sort((a, b) => (b.me - a.me) || (b.all - a.all) || (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : 1));
  }
  async function openStats() {
    const sh = $("#sheet");
    sh.dataset.stats = "1";
    delete sh.dataset.post; delete sh.dataset.key; delete sh.dataset.tab; delete sh.dataset.notify;
    ST.err = "";
    renderStats();
    showSheet(true);
    await collUpload(false).catch(() => {});
    try {
      ST.list = await rpc("wf_list_collections", {});
    } catch (e) {
      ST.err = e.missing ? "만든 사람이 새 setup.sql(v19)을 실행해야 친구 통계를 볼 수 있습니다." : e.message;
    }
    renderStats();
  }
  const stPct = (a, b) => (b ? Math.floor((a / b) * 100) : 0);
  const stName = (k) => (stCatalog()[k] || [k])[0];
  function stSort(keys) {
    const cat = stCatalog();
    return keys.filter((k) => cat[k]).sort((a, b) => ST_SLOTS.indexOf(cat[a][1]) - ST_SLOTS.indexOf(cat[b][1]) || cat[a][0].localeCompare(cat[b][0], "ko"));
  }
  function renderStats() {
    if (!$("#sheet").dataset.stats) return;
    const head = `<div class="sh-row"><h2 id="sheetTitle">친구 통계</h2><button class="close" type="button" data-act="close" aria-label="닫기">×</button></div>
      <p class="fine st-note">친구들의 마스터 완료·아너리아·노드 해금을 비교합니다 (전체 %는 마스터 완료만).</p>
      <label class="st-founder st-founder-sh"><input type="checkbox" data-stfounder ${founderOff() ? "checked" : ""}> 파운더리 제외</label>`;
    if (ST.err || !ST.list) {
      $("#sheetBody").innerHTML = `${head}<div class="empty">${esc(ST.err || "불러오는 중…")}</div>`;
      return;
    }
    const ppl = stPeople(), fr = ppl.filter((p) => !p.me);
    if (ST.pick && !fr.some((p) => p.name.toLowerCase() === ST.pick)) ST.pick = "";
    if (!ST.pick && fr.length) ST.pick = fr[0].name.toLowerCase();
    const rows = ppl.map((p) => {
      const pc = stPct(p.all, p.total), on = !p.me && p.name.toLowerCase() === ST.pick;
      return `<button type="button" class="st-p ${p.me ? "me" : ""} ${on ? "on" : ""}" ${p.me ? "" : `data-stpick="${esc(p.name.toLowerCase())}"`}>
        <span class="st-n">${esc(p.name)}${p.me ? ` <i class="st-tag">나</i>` : ""}<small>MR ${esc(p.mr ?? "?")} · ${p.at ? ago(Number(p.at)) : ""}</small></span>
        <span class="st-v"><b>${pc}%</b><small>${p.all}/${p.total}</small></span>
        <div class="bar ${pc === 100 ? "ok" : ""}"><i style="width:${pc}%"></i></div></button>`;
    }).join("");
    let cmp = "";
    const f = fr.find((p) => p.name.toLowerCase() === ST.pick);
    if (f) {
      const cat = stCatalog(), inSlot = (k) => cat[k] && (ST.slot === "all" ? !ST_EXTRA.includes(cat[k][1]) : cat[k][1] === ST.slot);
      const mine = new Set(stMine().filter(inSlot)), theirs = new Set(f.done.filter(inSlot));
      const onlyThem = stSort([...theirs].filter((k) => !mine.has(k))), onlyMe = stSort([...mine].filter((k) => !theirs.has(k)));
      const total = Object.keys(cat).filter(inSlot).length;
      const chips = (keys, cls) => (keys.length ? keys.map((k) => `<span class="st-chip ${cls}">${esc(stName(k))}</span>`).join("") : `<span class="fine">없음</span>`);
      cmp = `<h3>나 ↔ ${esc(f.name)}</h3>
        <div class="chips st-slots">${[["all", "전체"], ...ST_SLOTS.map((x) => [x, SLOT_KO[x] || x])].map(([k, l]) =>
          `<button type="button" class="chip ${ST.slot === k ? "on" : ""}" data-stslot="${k}">${esc(l)}</button>`).join("")}</div>
        <p class="fine">나 ${mine.size}/${total} · ${esc(f.name)} ${theirs.size}/${total}${S.data?.snapshot ? "" : " · 내 정보에서 [게임 기록 불러오기]를 하면 나와 비교할 수 있습니다."}</p>
        <div class="st-h">${esc(f.name)}만 완료 <b>${onlyThem.length}</b></div><div class="st-chips">${chips(onlyThem, "them")}</div>
        <div class="st-h">나만 완료 <b>${onlyMe.length}</b></div><div class="st-chips">${chips(onlyMe, "me")}</div>`;
    } else {
      cmp = `<p class="fine">${fr.length ? "" : "아직 비교할 친구가 없습니다. 친구들이 게임 동기화를 하면 여기에 보입니다."}</p>`;
    }
    $("#sheetBody").innerHTML = `${head}<div class="st-list">${rows || `<div class="empty">아직 게임 동기화 결과를 올린 사람이 없습니다.</div>`}</div>${cmp}
      <h3>누가 마스터했나</h3>
      <input id="stQ" class="st-q" type="search" placeholder="이름으로 찾기 (한글·영문)" autocomplete="off" value="${esc(ST.q)}">
      <div id="stItem"></div>`;
    renderStatsItem();
  }
  function renderStatsItem() {
    const out = $("#stItem");
    if (!out) return;
    const q = norm(ST.q);
    if (!q) { out.innerHTML = `<p class="fine">이름을 넣으면 누가 마스터를 끝냈고 누가 아직인지 보여 줍니다.</p>`; return; }
    const cat = stCatalog();
    const hits = stSort(Object.keys(cat).filter((k) => norm(k).includes(q) || norm(cat[k][0]).includes(q))).slice(0, 8);
    if (!hits.length) { out.innerHTML = `<p class="fine">찾는 이름이 없습니다.</p>`; return; }
    const mine = new Set(stMine()), ppl = stPeople().filter((p) => !p.me);
    const all = [{ name: S.data?.snapshot?.name || "나", me: true, has: (k) => mine.has(k) },
      ...ppl.map((p) => { const d = new Set(p.done); return { name: p.name, has: (k) => d.has(k) }; })];
    const tag = (p, cls) => `<span class="st-chip ${cls} ${p.me ? "self" : ""}">${esc(p.name)}</span>`;
    out.innerHTML = hits.map((k) => {
      const yes = all.filter((p) => p.has(k)), no = all.filter((p) => !p.has(k));
      return `<div class="st-item"><b>${esc(cat[k][0])}</b> <small>${esc(SLOT_KO[cat[k][1]] || "")}</small>
        <div class="st-chips"><span class="st-lab ok">완료 ${yes.length}</span>${yes.map((p) => tag(p, "them")).join("")}</div>
        <div class="st-chips"><span class="st-lab">아직 ${no.length}</span>${no.map((p) => tag(p, "")).join("")}</div></div>`;
    }).join("");
  }

  // ------------------------------------------------------------------ 화면: 위·탭
  function renderTop() {
    const snap = S.data?.snapshot;
    if (!LOGIN) { $("#who").textContent = "연결 전"; return; }
    const when = snap?.at ? ago(snap.at) : null;
    $("#who").textContent = snap ? `${snap.name || "?"} · MR ${snap.mr ?? "?"} · 게임 동기화 ${when}` : "내 정보 → [게임 기록 불러오기]로 마스터리를 볼 수 있습니다";
  }
  function ago(ms) {
    const m = Math.max(0, Math.round((Date.now() - ms) / 60000));
    if (m < 1) return "방금";
    if (m < 60) return `${m}분 전`;
    const h = Math.round(m / 60);
    return h < 48 ? `${h}시간 전` : `${Math.round(h / 24)}일 전`;
  }
  // 맨 아래 탭 '빌드'와 '커뮤니티'는 같은 화면 (ui.view = "community"), C.mode 로 게시판을 나눔 (PC builds.js setMode 와 같게):
  // 빌드 = 빌드 게시판만 (전체 빌드·익절 무기 빌드·즐겨찾기), 커뮤니티 = 빌드를 뺀 나머지 (전체 = board=neq.build)
  function setMode(m, load = true) {
    m = m === "build" ? "build" : "community";
    $$("#boardChips [data-m]").forEach((b) => { b.hidden = b.dataset.m !== m; });
    if (C.mode === m) return;
    C.boards[C.mode] = C.board;
    C.mode = m;
    C.board = C.boards[m];
    if (load) loadPosts(true);
  }
  const curTab = () => (ui.view === "community" && C.mode === "build" ? "build" : ui.view);
  function setView(v) {
    if (v === "build" || v === "community") setMode(v);
    if (v === "build") v = "community";
    ui.view = v;
    if (v === "world" && (!W.loaded || Date.now() - W.at > 5 * 60000)) loadWorld();
    if (v === "community" && !C.posts.length && !C.loading) loadPosts(true);
    if (v === "community") nPoll(false);
    $$(".view").forEach((el) => (el.hidden = el.id !== `view-${v}`));
    $$("#tabbar button").forEach((b) => b.classList.toggle("on", b.dataset.view === curTab()));
    render();
    window.scrollTo(0, 0);
  }
  function render() {
    renderTop();
    if (!LOGIN) return;
    if (ui.view === "codex") renderCodex();  // 도감은 게임 기록이 없어도 봄
    if (!S.data) { $("#list").innerHTML = `<div class="empty">불러오는 중…</div>`; return; }
    if (ui.view === "collection") renderCollection();
    if (ui.view === "settings") renderSettings();
    if (ui.view === "world") renderWorld();
    if (ui.view === "community") renderPosts();
  }

  // ------------------------------------------------------------------ 화면: 컬렉션
  const norm = (s) => String(s || "").toLowerCase().replace(/[\s·\-_'"().]/g, "");
  function renderCollection() {
    $("#mxpBox").innerHTML = S.data.snapshot ? mxpBar() : "";
    $("#slots").innerHTML = [...META.slots, ...(HON.length ? ["honoria"] : [])].map((s) => {
      const sm = summary(s);
      const p = sm.total ? Math.round((sm.done / sm.total) * 100) : 0;
      const on = !ui.q && ui.slot === s;  // 검색 중에는 모든 종류에서 찾으니 칸 표시를 끈다
      const shown = S.data.snapshot || s === "honoria";  // 아너리아는 직접 체크도 있어서 늘 보임
      const sub = s === "exalted" ? `${ITEMS.filter((it) => it.s === s).length}개 · 숙련도 없음`
        : shown ? `${sm.done}/${sm.total} · ${p}%` : `${sm.total}개`;
      return `<button type="button" class="slot ${on ? "on" : ""}" data-slot="${s}" role="tab" aria-selected="${on}">
        <b>${SLOT_KO[s] || s}</b><span>${sub}</span>
        <div class="bar ${p === 100 ? "ok" : ""}"><i style="width:${shown ? p : 0}%"></i></div></button>`;
    }).join("");
    const q = norm(ui.q);
    $("#founderChk").checked = founderOff();
    const pool = q ? [...ITEMS, ...HON] : ui.slot === "honoria" ? HON : ITEMS;
    let rows = pool.filter((it) => (q ? hitName(it, q) : it.s === ui.slot) && !isFounder(it));
    $("#helSel").hidden = !!q || ui.slot !== "warframe";  // 워프레임 칸: 헬민스 흡수 여부 (전체·미완료·완료 수에도)
    $("#helSel").value = ui.hel;
    if (ui.hel !== "all" && !$("#helSel").hidden) rows = rows.filter((it) => !!flagsOf(it.k).helminth === (ui.hel === "yes"));
    const counts = { all: rows.length, done: rows.filter(isDone).length };
    counts.todo = counts.all - counts.done;
    $$("#filterSeg button").forEach((b) => {
      b.classList.toggle("on", b.dataset.v === ui.filter);
      b.innerHTML = `${{ all: "전체", todo: "미완료", done: "완료" }[b.dataset.v]}<span class="n">${counts[b.dataset.v]}</span>`;
    });
    $("#filterSeg").hidden = !q && ui.slot === "exalted";  // 익절 무기는 숙련도가 없어서 완료·미완료가 없음
    if (ui.filter !== "all" && !$("#filterSeg").hidden) rows = rows.filter((it) => (ui.filter === "done") === isDone(it));
    const shown = rows.slice(0, ui.limit);
    $("#list").innerHTML = shown.length ? shown.map(itemHtml).join("")
      + (rows.length > shown.length ? `<div class="more"><button class="btn" type="button" data-act="more">더 보기 (${rows.length - shown.length}개)</button></div>` : "")
      : `<div class="empty">${q ? "찾는 이름이 없습니다." : "없습니다."}</div>`;
  }
  // 이름으로 찾기. 고유 무기는 워프레임 이름으로도 (예: '발키르' → 발키르 탈론즈)
  function hitName(it, q) {
    if (norm(it.ko).includes(q) || norm(it.en).includes(q)) return true;
    if (!it.fr) return false;
    const f = BYKEY[it.fr[0]];
    return norm(it.fr[1]).includes(q) || (!!f && norm(f.en).includes(q));
  }
  const frameBtn = (it) => (it.fr?.[0] && BYKEY[it.fr[0]]
    ? `<button type="button" class="btn small" data-goto="${esc(it.fr[0])}">${esc(it.fr[1])}${it.fr[2] && it.fr[2] !== "기본" ? ` ${esc(it.fr[2])}` : ""} ›</button>`
    : it.fr ? `<span class="fine">${esc(it.fr[1])}</span>` : "");
  function thumb(src, name, cls = "thumb") {
    return src ? `<img class="${cls}" src="${esc(src)}" alt="" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'${cls}',textContent:'${esc(String(name).slice(0, 1))}'}))">`
      : `<div class="${cls}">${esc(String(name).slice(0, 1))}</div>`;
  }
  function tog(key, field, label) {
    const on = !!flagsOf(key)[field];
    return `<button type="button" class="tog ${on ? "on" : ""}" data-key="${esc(key)}" data-field="${field}" aria-pressed="${on}"><span class="box"></span>${label}</button>`;
  }
  function r40(it, m) {   // 40랭크 무기: PC 결과로 완료가 아니면 '40 찍음'을 바로 누를 수 있게
    if (it.mx !== 40 || !m || !m.status) return "";
    if (m.status === "mastered" && !m.manual) return "";
    if (!flagsOf(it.k).rank40 && (m.status === "none" || !m.rank)) return "";
    return tog(it.k, "rank40", "40 찍음");
  }
  function keepTag(it) {
    const pending = (it.nf || []).filter(([k]) => BYKEY[k] && !isDone(BYKEY[k]));
    return pending.length ? `<span class="tag keep">재료 · 팔지 마세요</span>` : "";
  }
  function honHtml(h) {  // 아너리아 카드: 누르면 '얻음' 체크 (게임 기록으로 자동 체크된 것은 그대로)
    const auto = honAuto(h), pr = honProg(h);
    const prog = auto ? `<span class="pill done">✔ 게임 기록</span>`
      : pr != null && h.need > 1 ? `<span class="pill prog">진행 ${pr}/${h.need}</span>` : pr != null && !h.need ? `<span class="pill prog">진행 ${pr}</span>` : "";
    return `<article class="item hon ${honDone(h) ? "done" : ""}" data-hon="${esc(h.k)}">
      ${thumb(null, h.ko)}
      <div><div class="i-title"><b>${esc(h.ko)}</b></div>
        <div class="i-sub">${[ui.q ? "아너리아" : "", h.en, h.c].filter(Boolean).map(esc).join(" · ")}</div>
        <div class="hon-how">${esc(h.how)}</div>
        <div class="toggles">${prog}${auto ? "" : tog(h.k, "owned", "얻음")}</div></div>
    </article>`;
  }
  function itemHtml(it) {
    if (it.s === "honoria") return honHtml(it);
    const done = isDone(it);
    const tier = it.t ? `<span class="tier ${it.t.startsWith("S") ? "S" : it.t[0]}">${esc(it.t)}</span>` : "";
    const sub = [ui.q ? SLOT_KO[it.s] : "", it.en, MAIN.has(it.s) && it.s !== "warframe" ? it.c : it.w || it.c, it.mr ? `MR ${it.mr}` : ""].filter(Boolean).map(esc).join(" · ");
    if (it.s === "warframe") {
      const row = (label, m) => (!m ? "" : `<div class="prog"><span>${label}</span><div class="bar ${pct(m) === 100 ? "ok" : ""}"><i style="width:${pct(m)}%"></i></div>${pill(m)}</div>`);
      return `<article class="item ${done ? "done" : ""}" data-key="${esc(it.k)}">
        ${thumb(it.b?.img, it.ko)}
        <div><div class="i-title"><b>${esc(it.ko)}</b>${it.new ? `<span class="tag">신규</span>` : ""}</div>
          <div class="i-sub">${esc(it.en)}${it.d ? " · " + esc(it.d) : ""}</div>
          ${row("기본", part(it, "b"))}${row("프라임", part(it, "p"))}
          <div class="toggles">${tog(it.k, "owned", "보유")}${it.p && part(it, "p") ? tog(it.k, "primeOwned", "프라임") : ""}${tog(it.k, "helminth", "헬민스")}</div></div>
      </article>`;
    }
    if (it.s === "exalted") {
      return `<article class="item" data-key="${esc(it.k)}">
        ${thumb(it.img, it.ko)}
        <div><div class="i-title"><b>${esc(it.ko)}</b></div>
          <div class="i-sub">${[ui.q ? "익절 무기" : "", it.en, it.w].filter(Boolean).map(esc).join(" · ")}</div>
          <div class="toggles"><span class="pill">${it.g ? esc(GROUP_KO[it.g]) : esc(it.nt || "모드 없음")}</span>${frameBtn(it)}</div></div>
      </article>`;
    }
    const m = part(it, null);
    return `<article class="item ${done ? "done" : ""}" data-key="${esc(it.k)}">
      ${thumb(it.img, it.ko)}
      <div><div class="i-title"><b>${esc(it.ko)}</b>${tier}${it.new ? `<span class="tag">신규</span>` : ""}${keepTag(it)}</div>
        <div class="i-sub">${sub}</div>
        <div class="prog single"><div class="bar ${pct(m) === 100 ? "ok" : ""}"><i style="width:${pct(m)}%"></i></div>${pill(m)}</div>
        <div class="toggles">${tog(it.k, "owned", "보유")}${r40(it, m)}</div></div>
    </article>`;
  }
  function setFlag(key, field, value) {
    const c = S.data.collection;
    const e = { ...(c[key] || {}) };
    if (value) e[field] = true; else delete e[field];
    e.t = Date.now();
    c[key] = e;
    changed();
  }

  // ------------------------------------------------------------------ 상세 (얻는 법·제작 재료·부품 드롭)
  async function openDetail(key) {
    const it = BYKEY[key];
    if (!it) return;
    $("#sheetBody").innerHTML = `<div class="empty">불러오는 중…</div>`;
    showSheet(true);
    if (!DETAIL) {
      try { DETAIL = await (await fetch("data/detail.json")).json(); } catch { $("#sheetBody").innerHTML = `<div class="empty">정보를 불러오지 못했습니다.</div>`; return; }
    }
    if (!MARKET) MARKET = await fetch("data/market.json").then((r) => r.json()).catch(() => null);
    const d = DETAIL[key] || {};
    const tabs = d.prime ? [["base", "기본"], ["prime", "프라임"]] : [["base", ""]];
    const which = $("#sheet").dataset.tab === "prime" && d.prime ? "prime" : "base";
    const info = d[which] || {};
    const m = it.s === "warframe" ? part(it, which === "prime" ? "p" : "b") : part(it, null);
    const img = it.s === "warframe" ? (which === "prime" ? it.p?.img : it.b?.img) : it.img;
    const title = which === "prime" ? `${it.ko} 프라임` : it.ko;
    $("#sheetBody").innerHTML = `
      <div class="sh-head">${thumb(img, it.ko)}<div><h2 id="sheetTitle">${esc(title)}</h2>
        <div class="i-sub">${esc(which === "prime" ? `${it.en} Prime` : it.en)}</div><div style="margin-top:4px">${pill(m)}</div></div>
        <button class="close" type="button" data-act="close" aria-label="닫기">×</button></div>
      ${tabs.length > 1 ? `<div class="seg" style="margin-top:12px">${tabs.map(([k, l]) => `<button type="button" data-tab="${k}" class="${which === k ? "on" : ""}">${l}</button>`).join("")}</div>` : ""}
      ${it.s === "exalted" ? `<div class="toggles"><span class="pill">${it.g ? esc(GROUP_KO[it.g]) : esc(it.nt || "모드 없음")}</span></div>`
        : `<div class="toggles">${it.s === "warframe" ? tog(it.k, "owned", "보유") + (it.p ? tog(it.k, "primeOwned", "프라임 보유") : "") + tog(it.k, "helminth", "헬민스 흡수")
        : tog(it.k, "owned", "보유") + (it.mx === 40 ? tog(it.k, "rank40", "40 찍음") : "")}</div>`}
      ${relHtml(it)}
      <h3>얻는 법</h3><div class="dbox"><ul class="how">${(info.how || ["정보가 없습니다."]).map((h) => `<li>${esc(h)}</li>`).join("")}</ul></div>
      ${recipeHtml(info.recipe, info.parts)}
      ${partsHtml(info)}
      <div class="links">
        ${info.wiki ? `<a class="btn small" href="${esc(info.wiki)}" target="_blank" rel="noopener">위키 ↗</a>` : ""}
        ${marketUrl(it, which) ? `<a class="btn small" href="${esc(marketUrl(it, which))}" target="_blank" rel="noopener">워프레임 마켓 ↗</a>
          <button type="button" class="btn small" data-prices="${esc(JSON.stringify([which === "prime" ? `${it.en} Prime` : it.en, ...(info.parts || []).map((p) => p.en).filter(Boolean)]))}">시세 보기</button>` : ""}
        ${RIVEN_SLOTS.has(it.s) && it.en ? `<button type="button" class="btn small" data-riven="${esc(it.en)}">리벤 시세</button>` : ""}
      </div>
      <div id="mkPrices" hidden></div>
      <div id="rvPrices" hidden></div>
      <div id="itBuilds"></div>`;
    loadItemBuilds(it);
  }
  // 상세 화면 '커뮤니티 빌드': 워프레임이면 그 익절 무기 빌드도 같이 (PC builds.js 'wf:detail' 과 같게)
  async function loadItemBuilds(it) {
    if (!META?.supabase?.url || !(it.s === "warframe" || buildable(it))) return;
    const keys = [it.k, ...(it.s === "warframe" ? (it.ex || []).map(([k]) => k).filter(Boolean) : [])];
    let rows;
    try { rows = await relPosts(keys, 6); } catch { return; }
    const box = $("#itBuilds");
    if (!box || $("#sheet").dataset.key !== it.k || $("#sheet").dataset.post) return;
    box.innerHTML = `<h3>커뮤니티 빌드${keys.length > 1 ? ` <span class="fine">익절 무기 포함</span>` : ""}</h3>
      ${relListHtml(rows, 6, it.k)}
      <div class="toggles" style="padding-top:6px"><button type="button" class="btn small" data-act="rel-write" data-key="${esc(it.k)}">+ ${esc(it.ko || it.en)} 빌드 쓰기</button></div>`;
  }
  // 워프레임 ↔ 익절 무기 빌드 (PC builds.js relatedOf 와 같게): 워프레임 글이면 그 익절 무기들, 익절 무기 글이면 그 워프레임
  function relatedOf(key) {
    const it = BYKEY[key];
    if (!it) return null;
    const ex = (it.ex || []).filter(([k]) => k);
    if (it.s === "warframe" && ex.length) {  // write = 아직 빌드가 없을 때 [+ ○○ 빌드 쓰기] (기본형만 — 프라임도 모드는 같음)
      const base = ex.filter(([k]) => BYKEY[k]?.fr?.[2] === "기본");
      const write = (base.length ? base : ex).slice(0, 3).map(([k, ko]) => ({ key: k, ko }));
      return { title: `익절 무기 빌드 · ${write.map((x) => x.ko).join(" · ")}`, keys: ex.map(([k]) => k), write, many: true };
    }
    if (it.fr?.[0]) return { title: `워프레임 빌드 · ${it.fr[1]}`, keys: [it.fr[0]], write: [{ key: it.fr[0], ko: it.fr[1] }] };
    return null;
  }
  const relPosts = (keys, n) => rest("posts", { select: POST_COLS, board: "eq.build", item_key: `in.(${keys.map((k) => `"${String(k).replace(/["\\]/g, "")}"`).join(",")})`,
    order: "likes.desc,created_at.desc", limit: String(n + 1) });
  function relListHtml(rows, n, selfKey, selfId) {
    rows = (rows || []).filter((p) => p.id !== selfId);
    if (!rows.length) return `<div class="dbox fine">아직 올라온 빌드가 없습니다.</div>`;
    return `<div class="rel-posts">${rows.slice(0, n).map((p) => `<button type="button" class="rel-post" data-open-post="${esc(p.id)}">
        <span class="rp-t">${p.item_key !== selfKey && p.item_name ? `<span class="tag">${esc(p.item_name)}</span> ` : ""}${esc(p.title)}</span>
        <span class="fine">${esc(p.author)} · ${isoAgo(p.created_at)} · ♥ ${p.likes}</span></button>`).join("")}</div>
      ${rows.length > n ? `<div class="fine" style="padding-top:4px">더 있습니다 — 커뮤니티 탭에서 찾아보세요.</div>` : ""}`;
  }
  function relHtml(it) {
    const pending = (it.nf || []).filter(([k]) => BYKEY[k] && !isDone(BYKEY[k]));
    const needs = it.nd || [];
    // 워프레임 ↔ 고유 무기(익절) 바로 가기
    const frameRel = it.fr ? `<h3>워프레임</h3><div class="toggles">${frameBtn(it)}<span class="fine">의 고유 무기입니다${it.s === "exalted" ? " (숙련도 없음, 워프레임 랭크를 따라갑니다)" : ""}.</span></div>` : "";
    const exRel = (it.ex || []).filter(([k]) => BYKEY[k]).length
      ? `<h3>고유 무기 (익절)</h3><div class="toggles">${it.ex.filter(([k]) => BYKEY[k]).map(([k, ko]) => `<button type="button" class="btn small" data-goto="${esc(k)}">${esc(ko)} ›</button>`).join("")}</div>` : "";
    // 동반자 ↔ 동반자 무기 바로 가기
    const prRel = (it.pr || []).filter(([k]) => BYKEY[k]).length
      ? `<h3>${it.s === "companion" ? "쓰는 무기" : "이 무기를 쓰는 동반자"}</h3><div class="toggles">${it.pr.filter(([k]) => BYKEY[k]).map(([k, ko]) => `<button type="button" class="btn small" data-goto="${esc(k)}">${esc(ko)} ›</button>`).join("")}</div>` : "";
    if (!pending.length && !needs.length) return frameRel + exRel + prRel;
    const link = ([k, ko, n]) => `<button type="button" class="btn small" data-goto="${esc(k)}">${esc(ko)}${n > 1 ? ` ×${n}` : ""}</button>`;
    return `${frameRel}${exRel}${prRel}<h3>다른 무기와의 관계</h3>
      ${pending.length ? `<div class="keep-box"><b>팔지 마세요</b> — ${pending.map(([, ko, n]) => esc(ko) + (n > 1 ? ` (${n}개)` : "")).join(", ")} 만들 때 재료로 들어갑니다.</div>` : ""}
      ${needs.length ? `<div class="toggles">만들려면: ${needs.map(link).join("")}</div>` : ""}`;
  }
  function buildTime(sec) {
    if (!sec) return "";
    if (sec >= 86400 && sec % 86400 === 0) return `${sec / 86400}일`;
    if (sec >= 3600) return `${Math.round(sec / 360) / 10}시간`;
    return `${Math.max(1, Math.round(sec / 60))}분`;
  }
  function recipeHtml(rc, parts) {
    if (!rc || !(rc.parts || []).length) return "";
    const isPart = new Set((parts || []).map((p) => (p.en || "").toLowerCase()));
    const head = ["설계도", rc.credits ? `크레딧 ${num(rc.credits)}` : "", rc.time ? `제작 ${buildTime(rc.time)}` : ""].filter(Boolean).join(" · ");
    return `<h3>제작 재료 <span class="fine">${esc(head)}</span></h3><div class="dbox"><ul class="recipe">${rc.parts.map((p) => {
      const comp = p.item || p.sub || isPart.has((p.en || "").toLowerCase());
      const sub = p.sub ? `<div class="rc-sub">${p.sub.map(([k, n]) => `${esc(k)} ${num(n)}`).join(" · ")}</div>` : "";
      return `<li><div class="rc-main"><span>${comp ? `<b>${esc(p.ko)}</b>` : esc(p.ko)}</span>${comp && p.n > 1 ? `<span class="tag multi">${p.n}개 필요</span>` : `<span class="fine">×${num(p.n)}</span>`}</div>${sub}</li>`;
    }).join("")}</ul></div>`;
  }
  function srcRows(list) {
    return `<table class="src"><tbody>${list.map(([where, chance, rarity, kind, avail, note]) =>
      `<tr class="${kind === "relic" && !avail ? "vault" : ""}"><td>${esc(where)}${kind === "relic" ? (avail ? `<span class="badge live">지금 나옴</span>` : `<span class="badge vaulted">볼트</span>`) : ""}${note ? `<div class="src-note">${esc(note)}</div>` : ""}</td>
        <td class="p">${esc(rarity || "")}${chance != null ? ` ${chance}%` : ""}</td></tr>`).join("")}</tbody></table>`;
  }
  function partsHtml(info) {
    const parts = info.parts || [];
    if (!parts.length && !(info.direct || []).length) return "";
    return `<h3>부품별 드롭 위치·확률</h3>
      ${(info.direct || []).length ? `<details class="part" open><summary><span>완제품·설계도 받는 곳</span></summary>${srcRows(info.direct)}</details>` : ""}
      ${parts.map((p) => {
        const top = p.src[0];
        const meta = top ? `${top[0]}${top[1] != null ? " " + top[1] + "%" : ""}` : "";
        return `<details class="part"><summary><span>${esc(p.name)}</span><span class="meta">${esc(meta)}</span></summary>${srcRows(p.src)}${p.more ? `<div class="fine" style="padding:6px 12px">외 ${p.more}곳</div>` : ""}</details>`;
      }).join("")}`;
  }
  // 워프레임 마켓: 주소는 data/market.json (영문 이름 소문자 → slug, 세트가 있으면 세트)
  //  시세는 Supabase Edge Function market-price 가 대신 받아 줌 (마켓은 브라우저에서 바로 못 부름). [시세 보기]를 누를 때만.
  let MARKET = null;
  const MK_SITE = "https://warframe.market/ko/items/";
  function mkSlug(en) {
    if (!MARKET || !en) return null;
    const n = en.trim().toLowerCase();
    for (const c of [`${n} set`, n, `${n} blueprint`]) if (MARKET[c]) return [c, MARKET[c]];
    return null;
  }
  function marketUrl(it, which) {
    if (it.s === "exalted") return "";  // 익절 무기는 마켓에서 안 팖
    const hit = mkSlug(which === "prime" ? `${it.en} Prime` : it.en);
    return hit ? MK_SITE + hit[1] : "";
  }
  async function showPrices(btn) {
    const names = JSON.parse(btn.dataset.prices);
    const rows = [], seen = new Set();
    for (const en of names) { const h = mkSlug(en); if (h && !seen.has(h[1])) { seen.add(h[1]); rows.push(h); } }
    const box = $("#mkPrices");
    if (!rows.length || !box) return;
    btn.disabled = true;
    btn.textContent = "불러오는 중…";
    let res = {};
    try {
      const base = String(META.supabase.url || "").replace(/\/$/, "");
      const r = await fetch(`${base}/functions/v1/market-price?s=${rows.slice(0, 12).map((h) => h[1]).join(",")}`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      res = (await r.json()).prices || {};
    } catch {
      btn.disabled = false;
      btn.textContent = "시세 보기";
      return toast("시세를 불러오지 못했습니다. 잠시 뒤 다시 해 주세요.");
    }
    btn.disabled = false;
    btn.textContent = "시세 다시 보기";
    const p = (v) => (v == null ? `<span class="fine">없음</span>` : `<b>${num(v)}</b>p`);
    const cap = (s) => s.replace(/(^|\s)\S/g, (c) => c.toUpperCase());
    box.hidden = false;
    box.innerHTML = `<h3>마켓 시세 <span class="fine">지금 접속 중인 사람 기준 · 팜/삼</span></h3>
      <div class="dbox"><table class="src mk"><tbody>${rows.slice(0, 12).map(([en, slug]) => {
        const x = res[slug];
        return `<tr><td><a href="${MK_SITE + slug}" target="_blank" rel="noopener">${esc(cap(en))}</a></td>
          <td class="p">${x ? `${p(x.sell)} / ${p(x.buy)}` : `<span class="fine">못 불러옴</span>`}</td></tr>`;
      }).join("")}</tbody></table><div class="fine" style="padding:6px 2px 0">팜 = 가장 싸게 파는 값, 삼 = 가장 비싸게 사는 값. 사고팔기는 마켓에서 직접 합니다.</div></div>`;
  }
  // 리벤 시세: Edge Function market-price?riven= (PC market.riven_prices 와 같은 결과, 옵션 한국어 이름은 data/riven_attrs.json)
  const RIVEN_SLOTS = new Set(["primary", "secondary", "melee", "companion_weapon", "archweapon"]);
  const RV_POL = { madurai: "마두라이", vazarin: "바자린", naramon: "나라몬", zenurik: "제누릭", unairu: "우나이루", penjaga: "펜자가", umbra: "움브라" };
  let RV_ATTRS = null;
  function rvAttr(a) {
    const [n, u] = RV_ATTRS?.[a.s] || [a.s, ""];
    const v = Math.abs(Number(a.v) || 0), sg = a.pos ? "+" : "-";
    const val = u === "percent" ? `${sg}${v}%` : u === "multiply" ? `×${v}` : u === "seconds" ? `${sg}${v}초` : `${sg}${v}`;
    return `<span class="ra${a.pos ? "" : " neg"}">${esc(val)} ${esc(n)}</span>`;
  }
  // 게임 채팅에 붙여 넣을 귓속말 (워프레임 마켓 [구매] 메시지 모양) — PC extra.js rvMsg 와 같게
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
  async function showRiven(btn) {
    const box = $("#rvPrices");
    if (!box) return;
    btn.disabled = true;
    btn.textContent = "불러오는 중…";
    let r = null;
    try {
      const base = String(META.supabase.url || "").replace(/\/$/, "");
      const [res] = await Promise.all([
        fetch(`${base}/functions/v1/market-price?riven=${encodeURIComponent(btn.dataset.riven)}`).then((x) => x.json()),
        RV_ATTRS ? null : fetch("data/riven_attrs.json").then((x) => x.json()).then((d) => { RV_ATTRS = d || {}; }).catch(() => { RV_ATTRS = {}; }),
      ]);
      r = res;
    } catch { r = null; }
    btn.disabled = false;
    btn.textContent = "리벤 시세 다시 보기";
    if (!r?.ok) return toast(r?.message || "리벤 시세를 불러오지 못했습니다. 잠시 뒤 다시 해 주세요.");
    const p = (v) => (v == null ? `<span class="fine">없음</span>` : `<b>${num(v)}</b>p`);
    const st = { ingame: "게임 중", online: "접속 중" };
    box.hidden = false;
    box.innerHTML = `<h3>리벤 시세 <span class="fine">싼 것 ${r.total}개 중 접속 중 ${r.online}개</span></h3>
      <div class="dbox"><div class="rp-sum"><span>접속 중 최저 ${p(r.min)}</span><span>중간값 ${p(r.median)}</span><span>0롤 최저 ${p(r.minUnrolled)}</span></div>
      ${(r.list || []).length ? r.list.map((x) => `<div class="rp-row">
        <div class="rp-top"><span>${p(x.price)}${x.bid ? ` <span class="fine">경매 시작가</span>` : ""}</span>
          <span class="rp-act">${x.seller ? `<button type="button" class="btn small" data-rv-msg="${esc(rvMsg(r, x, btn.dataset.riven))}">메세지 복사</button>` : ""}
          <a href="${esc(r.auctionUrl + x.id)}" target="_blank" rel="noopener">마켓 ↗</a></span></div>
        <div class="rp-attrs">${(x.attrs || []).map(rvAttr).join("")}</div>
        <div class="fine">${esc(x.name)} · MR ${esc(x.mr ?? "?")} · 롤 ${num(x.rerolls)}${x.polarity ? ` · ${esc(RV_POL[x.polarity] || x.polarity)}` : ""} · ${esc(x.seller)} ${st[x.status] ? `<b class="ok">${st[x.status]}</b>` : "(접속 안 함)"}</div>
      </div>`).join("") : `<div class="fine">지금 올라온 리벤이 없습니다.</div>`}
      <div class="fine" style="padding:6px 2px 0">값은 즉시 구매가(없으면 경매 시작가)입니다. 0롤 = 한 번도 옵션을 안 바꾼 리벤. 사고팔기는 마켓에서 직접 합니다.
        [메세지 복사]는 게임 채팅에 붙여 넣을 판매자 귓속말입니다.
        <a href="${esc(r.url)}" target="_blank" rel="noopener">전체 경매 ↗</a></div></div>`;
  }
  function showSheet(on) {
    $("#sheet").hidden = !on;
    $("#sheetBack").hidden = !on;
    document.body.style.overflow = on ? "hidden" : "";
    if (!on) { delete $("#sheet").dataset.tab; delete $("#sheet").dataset.post; delete $("#sheet").dataset.notify; delete $("#sheet").dataset.stats; delete $("#sheet").dataset.mxp; delete $("#sheet").dataset.codex; C.cur = null; }
  }

  // ------------------------------------------------------------------ 모드·아케인 도감 (2.32.0, data/codex.json · codex_src.json = build_mobile 이 PC 자료 복사)
  // 같은 규칙 (PC data/web/codex.js ↔ 휴대폰 docs/app.js): CX_RARITY … cxMeta 까지 글자 하나까지 같게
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
  // 여기까지 같은 규칙
  // ---- 히든 보스 시작 (2.40.0, PC data/web/codex.js ↔ 휴대폰 docs/app.js 글자 그대로 같게 — 테스트가 비교, 자료 data/bosses.json)
  // owned = {체크한 글리프 열쇠: true}, prog = 게임 기록 글리프 수 (보스 아너리아의 도전 과제 진행도, 모르면 null)
  const BS_NEED = 6;
  const BS_INTRO = "히든 보스(하드모드 보스)는 숨은 단계를 더 해야 나오는 훨씬 어려운 보스입니다. 정해진 워프레임으로 혼자 잡으면 그 워프레임의 어콜레이드 글리프를 줍니다.";
  function bsCount(b, owned, prog) {  // 모은 글리프 수: 체크한 것과 게임 기록 중 큰 것 (6까지)
    const n = b.glyphs.filter((g) => owned[g.k]).length;
    return Math.min(BS_NEED, Math.max(n, Number(prog) || 0));
  }
  function bsRowHtml(b, owned, prog, esc, on) {
    const n = bsCount(b, owned, prog);
    return `<button type="button" class="cx-row bs-row${on ? " on" : ""}" data-bs="${esc(b.id)}">
      <span class="cx-name"><b>${esc(b.name)}</b><span class="bs-n${n >= BS_NEED ? " full" : ""}">글리프 ${n}/${BS_NEED}</span></span>
      <span class="cx-eff">${esc(b.where)}</span></button>`;
  }
  function bsBodyHtml(b, owned, prog, esc) {
    const all = Number(prog) >= BS_NEED, n = bsCount(b, owned, prog);
    const li = (xs) => xs.map((x) => `<li>${esc(x)}</li>`).join("");
    const rec = prog == null ? "게임 기록이 없습니다. 게임 동기화(휴대폰은 [게임 기록 불러오기])를 하면 모은 개수를 자동으로 셉니다."
      : `게임 기록: ${Number(prog)}개${all ? " (모두 얻음)" : ". 어느 워프레임으로 얻었는지는 게임 기록에 없어서 직접 체크해 주세요."}`;
    return `<div class="bs-body"><div class="cx-meta">${esc(b.en)} · ${esc(b.where)}</div>
      <h3>여는 법</h3><ol class="bs-steps">${li(b.steps)}</ol>
      ${b.tip ? `<p class="bs-tip">${esc(b.tip)}</p>` : ""}
      ${b.rules.length ? `<h3>주의할 점</h3><ul class="bs-list">${li(b.rules)}</ul>` : ""}
      <h3>보상</h3><ul class="bs-list">${li(b.reward)}</ul>
      <h3>어콜레이드 글리프 <span class="bs-n${n >= BS_NEED ? " full" : ""}">${n}/${BS_NEED}</span></h3>
      <p class="fine">아래 워프레임으로 <b>혼자</b> 잡으면 그 글리프를 줍니다 (프라임도 됨). 누르면 얻음 체크입니다.${b.note ? ` ${esc(b.note)}` : ""}</p>
      <div class="bs-glyphs">${b.glyphs.map((g) => {
        const on = all || !!owned[g.k];
        return `<button type="button" class="bs-g${on ? " on" : ""}" data-bsg="${esc(g.k)}" aria-pressed="${on}"><span class="bs-mark">${on ? "✔" : ""}</span><span class="bs-gt"><b>${esc(g.name)}</b><small>${esc(g.wf)}</small></span></button>`;
      }).join("")}</div>
      <p class="fine">${esc(rec)}</p>
      <p class="fine"><a href="https://wiki.warframe.com/w/${encodeURI(b.wiki)}" target="_blank" rel="noopener">위키에서 자세히 보기 ↗</a> (영어)</p></div>`;
  }
  // ---- 히든 보스 끝
  const CX = { d: null, err: "", kind: "mods", g: "", r: "", q: "", limit: 100, pick: null, full: null, price: "", bs: null, bsErr: "", bsPick: "" };
  function bsMine(b) {  // 체크한 글리프(컬렉션 체크 'glyph:…') · 게임 기록(보스 아너리아 진행도) — PC /api/bosses 의 owned·prog 와 같은 모양
    const owned = {};
    for (const g of b.glyphs) if (flagsOf(g.k).owned) owned[g.k] = true;
    const h = HON.find((x) => x.k === `honoria:${b.hon}`);
    return [owned, h ? honProg(h) : null];
  }
  function renderBosses() {
    if (!CX.bs) {
      $("#cxList").innerHTML = `<div class="empty">${CX.bsErr || "불러오는 중…"}</div>`;
      if (!CX.bsErr && !CX.bsLoading) {
        CX.bsLoading = true;
        fetch("data/bosses.json").then((r) => r.json()).then((d) => { CX.bs = d.bosses; })
          .catch(() => { CX.bsErr = "히든 보스 자료를 불러오지 못했습니다."; })
          .finally(() => { CX.bsLoading = false; if (ui.view === "codex" && CX.kind === "bosses") renderCodex(); });
      }
      return;
    }
    $("#cxList").innerHTML = `<p class="fine bs-intro">${esc(BS_INTRO)}</p>`
      + CX.bs.map((b) => { const [owned, prog] = bsMine(b); return bsRowHtml(b, owned, prog, esc, false); }).join("");
  }
  function renderBossSheet() {
    if ($("#sheet").dataset.codex !== "bs") return;
    const b = (CX.bs || []).find((x) => x.id === CX.bsPick);
    if (!b) return;
    const [owned, prog] = bsMine(b);
    $("#sheetBody").innerHTML = `<div class="sh-row"><h2 id="sheetTitle">${esc(b.name)}</h2><button class="close" type="button" data-act="close" aria-label="닫기">×</button></div>
      ${bsBodyHtml(b, owned, prog, esc)}`;
  }
  function renderCodex() {
    const boss = CX.kind === "bosses";  // 히든 보스는 찾기·분류 없음
    $("#view-codex .tools").hidden = $("#cxChips").hidden = $("#cxCount").hidden = boss;
    if (boss) {
      document.querySelectorAll("#view-codex [data-cxkind]").forEach((b) => b.classList.toggle("on", b.dataset.cxkind === CX.kind));
      return renderBosses();
    }
    if (!CX.d) {
      $("#cxList").innerHTML = `<div class="empty">${CX.err || "불러오는 중…"}</div>`;
      if (!CX.err && !CX.loading) {
        CX.loading = true;
        fetch("data/codex.json").then((r) => r.json()).then((d) => { CX.d = d; })
          .catch(() => { CX.err = "도감 자료를 불러오지 못했습니다."; })
          .finally(() => { CX.loading = false; if (ui.view === "codex") renderCodex(); });
      }
      return;
    }
    $$("#view-codex [data-cxkind]").forEach((b) => b.classList.toggle("on", b.dataset.cxkind === CX.kind));
    $("#cxRar").hidden = CX.kind === "res";  // 자원은 희귀도 없음
    $("#cxQ").placeholder = CX.kind === "res" ? "이름으로 찾기 (한글·영문)" : "이름·효과로 찾기 (예: 위력, 근접 치명타)";
    $("#cxChips").innerHTML = [["", "전체"], ...cxChipList(CX.d, CX.kind)].map(([id, name]) =>
      `<button type="button" class="${CX.g === id ? "on" : ""}" data-cxg="${id}">${esc(name)}</button>`).join("");
    const q = cxNorm(CX.q), words = cxWords(CX.q);
    let list = CX.d[CX.kind].filter((x) => cxMatch(x, q, CX.g, CX.r)), loose = false;
    const eff = !q || CX.kind === "res" ? [] : CX.d[CX.kind].filter((x) => !list.includes(x) && cxEff(x, words, CX.g, CX.r));
    list = list.concat(eff);  // 이름으로 맞은 것 먼저, 그다음 효과로 찾은 것 (PC codex.js rows 와 같게)
    if (!list.length && q) {  // 정확히 맞는 것이 없으면 비슷한 이름 (PC codex.js rows 와 같게)
      const sk = cxSkel(q);
      list = CX.d[CX.kind].filter((x) => cxLoose(x, sk, CX.g, CX.r));
      loose = list.length > 0;
    }
    $("#cxCount").textContent = `${loose ? "비슷한 이름 " : ""}${list.length.toLocaleString()}개${eff.length ? ` (효과로 찾은 것 ${eff.length.toLocaleString()}개)` : ""}`;
    $("#cxList").innerHTML = list.length
      ? list.slice(0, CX.limit).map((x) => `<button type="button" class="cx-row" data-cxn="${esc(x.n)}">
          <span class="cx-name"><b>${esc(x.k)}</b><span class="cx-rar r-${x.r}">${esc(CX_RARITY[x.r] || "")}</span></span>
          <span class="cx-eff">${esc(x.s || "")}</span></button>`).join("")
        + (list.length > CX.limit ? `<button type="button" class="btn small cx-more" data-cxmore>더 보기 (${(list.length - CX.limit).toLocaleString()}개 남음)</button>` : "")
      : `<div class="empty">찾는 ${CX_KINDS[CX.kind]}${CX.kind === "mods" ? "가" : "이"} 없습니다.</div>`;
  }
  function openCodex(name) {
    CX.pick = CX.d[CX.kind].find((x) => x.n === name) || null;
    if (!CX.pick) return;
    CX.price = "";
    $("#sheet").dataset.codex = "1";
    renderCodexSheet();
    showSheet(true);
  }
  function renderCodexSheet() {
    if (!$("#sheet").dataset.codex || !CX.pick) return;
    const x = CX.pick, key = x.n.toLowerCase();
    const all = CX.full && CX.full[key];
    const src = all || x.src;
    $("#sheetBody").innerHTML = `<div class="sh-row"><h2 id="sheetTitle">${esc(x.k)}</h2><button class="close" type="button" data-act="close" aria-label="닫기">×</button></div>
      <div class="cx-en">${esc(x.n)}</div>
      <div class="cx-meta">${esc(cxMeta(x, CX.d.groups[CX.kind]))}</div>
      ${x.s ? `<p class="cx-s">${CX.kind === "res" ? "<b>획득 가능 장소</b> " : ""}${esc(x.s)}</p>` : ""}
      <h3 class="cx-h3">얻는 곳${x.ns ? ` <span class="fine">${x.ns > 5 && !all ? "확률 높은 5곳" : `${x.ns}곳`}</span>` : ""}</h3>
      ${src.length ? `<ul class="cx-srcs">${src.map((s) => cxSrcHtml(s, esc)).join("")}</ul>` : ""}
      ${x.h ? `<p class="cx-h">${esc(CX_SPECIAL[x.h] || "")}</p>` : ""}
      ${x.ns > 5 && !all ? `<button type="button" class="btn small" data-cxall>전부 보기 (${x.ns}곳)</button>` : ""}
      ${x.t ? `<div class="cx-price"><button type="button" class="btn small" data-cxprice>시세 보기</button><span>${CX.price}</span></div>` : ""}
      <p class="fine">확률은 공식 드롭표 기준입니다. 미션은 로테이션 한 번, 적은 한 마리, 현상금은 한 단계마다의 확률입니다.</p>`;
  }
  async function codexAll() {
    if (!CX.full) {
      try { CX.full = await (await fetch("data/codex_src.json")).json(); } catch { return toast("얻는 곳을 불러오지 못했습니다."); }
    }
    renderCodexSheet();
  }
  async function codexPrice() {
    const x = CX.pick;
    CX.price = "불러오는 중…";
    renderCodexSheet();
    try {
      const base = String(META.supabase.url || "").replace(/\/$/, "");
      const r = await fetch(`${base}/functions/v1/market-price?s=${encodeURIComponent(x.t)}`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const p = ((await r.json()).prices || {})[x.t];
      if (CX.pick !== x) return;  // 기다리는 사이 다른 항목을 열었으면 버림
      CX.price = p ? `판매 최저가 <b>${p.sell == null ? "없음" : `${num(p.sell)}p`}</b> <a href="${MK_SITE + x.t}" target="_blank" rel="noopener">마켓 ↗</a>` : "시세를 불러오지 못했습니다.";
    } catch {
      if (CX.pick !== x) return;
      CX.price = "시세를 불러오지 못했습니다.";
    }
    renderCodexSheet();
  }
  document.addEventListener("click", (e) => {
    const k = e.target.closest("[data-cxkind]");
    if (k && k.dataset.cxkind !== CX.kind) { CX.kind = k.dataset.cxkind; CX.g = ""; CX.r = ""; $("#cxRar").value = ""; CX.limit = 100; renderCodex(); return; }
    const g = e.target.closest("[data-cxg]");
    if (g) { CX.g = g.dataset.cxg; CX.limit = 100; renderCodex(); return; }
    if (e.target.closest("[data-cxmore]")) { CX.limit += 100; renderCodex(); return; }
    const n = e.target.closest("[data-cxn]");
    if (n) { openCodex(n.dataset.cxn); return; }
    const bs = e.target.closest("[data-bs]");
    if (bs) { CX.bsPick = bs.dataset.bs; $("#sheet").dataset.codex = "bs"; renderBossSheet(); showSheet(true); return; }
    const bg = e.target.closest("[data-bsg]");
    if (bg) {
      if (!S.data) { toast("로그인하면 체크할 수 있습니다."); return; }
      setFlag(bg.dataset.bsg, "owned", !flagsOf(bg.dataset.bsg).owned);
      renderBossSheet();
      renderBosses();
      return;
    }
    if (e.target.closest("[data-cxall]")) { codexAll(); return; }
    if (e.target.closest("[data-cxprice]")) { codexPrice(); return; }
  });
  document.addEventListener("input", (e) => {
    if (e.target.id === "cxQ") { CX.q = e.target.value; CX.limit = 100; renderCodex(); }
    if (e.target.id === "cxRar") { CX.r = e.target.value; CX.limit = 100; renderCodex(); }
  });

  // ------------------------------------------------------------------ 숙제 (PC chores.py 와 같은 규칙)
  const utcDate = (d) => d.toISOString().slice(0, 10);
  function period(cycle, now = new Date()) {
    if (cycle === "weekly") {
      const wd = (now.getUTCDay() + 6) % 7;
      return "W" + utcDate(new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() - wd)));
    }
    return "D" + utcDate(now);
  }
  function nextReset(cycle, now = new Date()) {
    const start = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
    return cycle === "daily" ? start + 86400000 : start + (7 - (now.getUTCDay() + 6) % 7) * 86400000;
  }
  const hoursOf = (it) => Math.max(1, Math.min(168, Number(it.hours) || 8));
  function countOf(d, it) {
    const p = d.progress[it.id];
    if (!p) return 0;
    if (it.cycle === "hours") return Date.now() < Number(p.at || 0) + hoursOf(it) * 3600000 ? Number(p.count || 0) : 0;
    return p.period === period(it.cycle) ? Number(p.count || 0) : 0;
  }
  function ticketLimits(it) {
    const per = Math.max(1, Math.min(20, Number(it.perWeek) || 3));
    return [per, Math.max(per, Math.min(99, Number(it.cap) || per * 2))];
  }
  function tickets(d, it) {
    const [per, cap] = ticketLimits(it);
    const p = d.progress[it.id] || {};
    const now = period("weekly");
    if (!("left" in p)) return { left: per, week: now };
    let left = Number(p.left);
    const weeks = Math.max(0, Math.floor((Date.parse(now.slice(1)) - Date.parse((p.week || now).slice(1))) / (7 * 86400000)));
    if (weeks) left = Math.min(cap, left + per * weeks);
    return { left: Math.max(0, Math.min(cap, left)), week: now };
  }
  function pulses(d) {
    let p = d.pulses || {};
    if (p.period !== period("weekly")) p = { period: period("weekly"), netracell: 0, deepArchimedea: false, temporalArchimedea: false, deepDone: false, temporalDone: false };
    const used = p.netracell + (p.deepArchimedea ? 2 : 0) + (p.temporalArchimedea ? 2 : 0);
    return { ...p, used, left: 5 - used };
  }
  function choreView(d, it) {
    if (it.cycle === "tickets") {
      const [per, cap] = ticketLimits(it);
      const t = tickets(d, it);
      const must = Math.max(0, t.left + per - cap);
      return { ...it, left: t.left, per, cap, must, count: must ? 0 : 1, max: 1 };
    }
    const v = { ...it, count: countOf(d, it) };
    if (it.cycle === "hours") {
      const p = d.progress[it.id] || {};
      v.readyAt = v.count && p.at ? Number(p.at) + hoursOf(it) * 3600000 : null;
    }
    return v;
  }
  function choreTodo() {
    const d = S.data?.chores;
    if (!d) return 0;
    return d.items.filter((it) => !it.graduated).map((it) => choreView(d, it)).filter((v) => v.count < (v.max || 1)).length;
  }
  function untilText(ms) {
    const m = Math.max(0, Math.round((ms - Date.now()) / 60000));
    const h = Math.floor(m / 60);
    return h >= 24 ? `${Math.floor(h / 24)}일 ${h % 24}시간` : h ? `${h}시간 ${m % 60}분` : `${m}분`;
  }
  function renderChores() {
    const d = S.data.chores;
    const views = d.items.filter((it) => !it.graduated).map((it) => choreView(d, it));
    const groups = [["daily", "일일", nextReset("daily")], ["weekly", "주간", nextReset("weekly")], ["hours", "시간마다", null], ["tickets", "입장권", null]];
    const p = pulses(d);
    const row = (v) => {
      const done = v.count >= (v.max || 1);
      let ctl;
      if (v.cycle === "tickets") {
        ctl = `<div class="ctr"><button type="button" data-chore="${esc(v.id)}" data-d="1" aria-label="한 장 더">+</button><span class="num">${v.left}장</span><button type="button" data-chore="${esc(v.id)}" data-d="-1" aria-label="한 장 사용">−</button></div>`;
      } else if ((v.max || 1) > 1) {
        ctl = `<div class="ctr"><button type="button" data-chore="${esc(v.id)}" data-d="-1" aria-label="하나 빼기">−</button><span class="num">${v.count}/${v.max}</span><button type="button" data-chore="${esc(v.id)}" data-d="1" aria-label="하나 더">+</button></div>`;
      } else {
        ctl = `<button type="button" class="check-btn ${done ? "on" : ""}" data-chore="${esc(v.id)}" data-d="${done ? -1 : 1}" aria-pressed="${done}" aria-label="${done ? "되돌리기" : "했습니다"}"><svg viewBox="0 0 24 24"><path d="M5 12l5 5 9-10"/></svg></button>`;
      }
      const extra = v.cycle === "tickets" ? (v.must ? `이번 주에 ${v.must}장은 써야 안 버려집니다` : `주 ${v.per}장 · 최대 ${v.cap}장`)
        : v.cycle === "hours" ? (v.readyAt ? `${untilText(v.readyAt)} 뒤 다시 가능` : `${hoursOf(v)}시간마다`) : "";
      return `<div class="chore ${done && v.cycle !== "tickets" ? "done" : ""}"><div><b>${esc(v.name)}</b>
        <div class="note">${[v.note, extra].filter(Boolean).map(esc).join(" · ")}</div></div>${ctl}</div>`;
    };
    $("#chores").innerHTML = `
      <section class="card pulses"><div style="display:flex;justify-content:space-between;align-items:center"><b>탐색 펄스</b><span class="fine">주 5개 · ${untilText(nextReset("weekly"))} 뒤 초기화</span></div>
        <div class="pulse-dots">${[0, 1, 2, 3, 4].map((i) => `<i class="${i < p.used ? "used" : ""}"></i>`).join("")}<span class="fine" style="margin-left:6px">${p.left}개 남음</span></div>
        <div class="chore" style="margin:0"><div><b>네트라셀</b><div class="note">하나에 1개</div></div><div class="ctr"><button type="button" data-pulse="netracell" data-d="-1">−</button><span class="num">${p.netracell}</span><button type="button" data-pulse="netracell" data-d="1">+</button></div></div>
        <div class="toggles">
          <button type="button" class="tog ${p.deepArchimedea ? "on" : ""}" data-pulse="deepArchimedea"><span class="box"></span>딥 아르키메디아 해금 (2개)</button>
          <button type="button" class="tog ${p.temporalArchimedea ? "on" : ""}" data-pulse="temporalArchimedea"><span class="box"></span>템포럴 아르키메디아 해금 (2개)</button>
        </div></section>
      ${groups.map(([c, label, reset]) => {
        const list = views.filter((v) => v.cycle === c);
        if (!list.length) return "";
        const done = list.filter((v) => v.count >= (v.max || 1)).length;
        return `<h3>${label} <span class="fine">${done}/${list.length}${reset ? ` · ${untilText(reset)} 뒤 초기화` : ""}</span></h3>${list.map(row).join("")}`;
      }).join("")}
      <p class="fine">항목 추가·수정·졸업은 PC 프로그램의 숙제 탭에서 합니다. 바꾸면 여기에도 맞춰집니다.</p>`;
  }
  function bumpChore(id, delta) {
    const d = S.data.chores;
    const it = d.items.find((x) => x.id === id);
    if (!it) return;
    if (it.cycle === "tickets") {
      const [, cap] = ticketLimits(it);
      const t = tickets(d, it);
      d.progress[id] = { week: t.week, left: Math.max(0, Math.min(cap, t.left + delta)), calibrated: true };
    } else {
      const before = countOf(d, it);
      const c = Math.max(0, Math.min(Number(it.max || 1), before + delta));
      if (it.cycle === "hours") {
        const old = d.progress[id] || {};
        const at = before > 0 && old.at ? old.at : Date.now();
        d.progress[id] = c ? { at, count: c } : {};
      } else {
        d.progress[id] = { period: period(it.cycle), count: c };
      }
    }
    d.t = Date.now();
    changed();
  }
  function setPulse(key, delta) {
    const d = S.data.chores;
    const p = pulses(d);
    const n = { period: p.period, netracell: p.netracell, deepArchimedea: p.deepArchimedea, temporalArchimedea: p.temporalArchimedea, deepDone: p.deepDone, temporalDone: p.temporalDone };
    if (key === "netracell") n.netracell = Math.max(0, n.netracell + delta);
    else n[key] = !n[key];
    if (n.deepDone) n.deepArchimedea = true;
    if (n.temporalDone) n.temporalArchimedea = true;
    if (n.netracell + 2 * n.deepArchimedea + 2 * n.temporalArchimedea > 5) return toast("탐색 펄스가 모자랍니다 (주 5개)", "warn");
    d.pulses = n;
    d.t = Date.now();
    changed();
  }

  // ------------------------------------------------------------------ 월드 (켜져 있는 PC가 받아 올린 것, 10분보다 오래됐으면
  //  Supabase Edge Function 'world' 가 공식 월드 상태를 새로 받아서 정리하고 서버에도 올림 → PC 없이도 됨)
  const W = { data: null, at: 0, loaded: false, error: "", kind: "normal", loading: false };
  async function loadWorld() {
    if (W.loading) return;
    W.loading = true;
    try {
      const r = await rpc("wf_get_world", {});
      W.data = r?.data || null;
      W.at = Number(r?.fetched_at || 0);
      W.error = "";
    } catch (e) {
      W.error = e.message;
    }
    if (!W.data || Date.now() - W.at > 10 * 60000 || !("descendia" in W.data)) {  // 예전 PC가 올린 것엔 순환로·낮밤·침공·나이트웨이브·아르키메디아(2.30 이하)·1999 달력(2.35 이하)·상인 보너스(2.36 이하)·아크리티스(2.37 이하)·디센디아(2.38 이하)가 없음 → 함수가 붙여 줌
      try {
        const base = String(META.supabase.url || "").replace(/\/$/, "");
        const r = await (await fetch(`${base}/functions/v1/world`)).json();
        if (r?.data && (Number(r.fetched_at) > W.at || (W.data && !("descendia" in W.data) && "descendia" in r.data))) {
          W.data = r.data; W.at = Number(r.fetched_at); W.error = "";
        }
      } catch { /* 예전 서버 것 그대로 */ }
    }
    W.loading = false;
    W.loaded = true;
    if (ui.view === "world") renderWorld();
  }
  const until = (ms) => (ms > Date.now() ? untilText(ms) : "끝남");
  const clock = (ms) => new Date(ms).toLocaleString("ko-KR", { weekday: "short", hour: "numeric", minute: "2-digit" });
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

  // 성유물 추천 (PC extra.js renderRelicPicks 와 같게 — WFInfo 를 직접 부름, 1시간 기억)
  const RPM = { d: null, at: 0, loading: false, tier: store.get("wfm.rpTier") || "all", vaulted: !!store.get("wfm.rpVault"), open: "", more: 0 };
  async function rpLoad(force = false) {
    if (RPM.loading || (!force && RPM.d?.ok && Date.now() - RPM.at < 3600000)) return;
    RPM.loading = true;
    const get = (u) => fetch(u).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); });
    try {
      const [rel, parts, prices] = await Promise.all([get("https://api.warframestat.us/wfinfo/filtered_items"), get("data/relics.json"),
        get("https://api.warframestat.us/wfinfo/prices").catch(() => null)]);
      if (!rel || typeof rel.relics !== "object" || !rel.relics) throw new Error("bad");
      RPM.d = { ok: true, relics: rel.relics, prices: Array.isArray(prices) ? prices : null, parts: parts.parts || [] };
    } catch {
      if (!RPM.d?.ok) RPM.d = { ok: false, message: "성유물 정보를 받지 못했습니다. 잠시 뒤 다시 열어 주세요." };
    }
    RPM.at = Date.now();
    RPM.loading = false;
    if (ui.view === "world") renderWorld();
  }
  function rpHtml(fis, now) {
    const d = RPM.d;
    if (!d) { rpLoad(); return `<div class="fine">불러오는 중…</div>`; }
    if (Date.now() - RPM.at >= 3600000) rpLoad();
    if (!d.ok) return `<div class="fine">${esc(d.message)}</div>`;
    const rows = rpPicks(d.relics, d.prices, d.parts, fis, now).filter((x) => (RPM.vaulted || !x.vaulted) && (RPM.tier === "all" || x.tier === RPM.tier));
    const shown = rows.slice(0, 20 + RPM.more);
    const chips = [["all", "전체"], ...RP_TIERS.map(([t, k]) => [t, k])].map(([t, k]) => `<button type="button" data-rpt="${t}" class="${RPM.tier === t ? "on" : ""}">${k}</button>`).join("");
    return `<div class="seg small">${chips}</div>
      <label class="rp-vault"><input type="checkbox" id="rpVault" ${RPM.vaulted ? "checked" : ""}> 볼트된 것도</label>
      ${d.prices ? "" : `<div class="fine">시세를 못 받았습니다. 잠시 뒤 다시 열어 주세요.</div>`}
      <div class="w-list">${shown.length ? shown.map((x) => {
        const id = `${x.tier} ${x.name}`, open = RPM.open === id;
        return `<div class="rp-row ${open ? "open" : ""}" data-rp="${esc(id)}">
          <div><span class="rp-t">${esc(x.tierKo)}</span> <b>${esc(x.name)}</b>${x.vaulted ? ` <span class="tag">볼트</span>` : ""}
            ${x.fis ? ` <span class="pill inc1">지금 균열 ${x.fis}곳</span>` : ""}</div>
          <div class="rp-best">${esc(x.best.ko)} <b>${rpPlat(x.best.p)}</b> <span class="fine">· 기대값 ${rpPlat(x.ev)}</span></div>
        </div>${open ? `<div class="rp-parts">${x.parts.map((p) => `<div class="rp-part ${p.r}"><span class="rp-r">${RP_RARITY[p.r][0]}</span><span>${esc(p.ko)}</span><span class="rp-p">${p.en === "Forma Blueprint" ? "" : rpPlat(p.p)}</span></div>`).join("")}</div>` : ""}`;
      }).join("") : `<div class="fine" style="padding:8px 2px">${RPM.vaulted ? "성유물이 없습니다." : "지금 파밍할 수 있는 성유물이 없습니다. '볼트된 것도'를 눌러 보세요."}</div>`}</div>
      ${rows.length > shown.length ? `<button type="button" class="btn small" data-rpmore>더 보기 (${rows.length - shown.length}개)</button>` : ""}
      <div class="fine">가장 비싼 부품 값 순 · 시세 = WFInfo 하루 거래 평균 · 기대값 = 정제 안 하고 한 번 열 때 · 가진 성유물은 알 수 없습니다.</div>`;
  }
  // 강철의 길 상점(테신) — PC extra.js renderTeshin 과 같게
  function tsHtml(now) {
    const t = tsWeek(now);
    return `<div class="big">이번 주 <b>${esc(t.cur.ko)}</b> <span class="tag">스틸 에센스 ${t.cur.cost}</span></div>
      <div class="fine">다음 주: ${esc(t.next.ko)} (스틸 에센스 ${t.next.cost})</div>
      <details class="ts-all"><summary>8주 순서 보기</summary><ol class="ts-list">${t.list.map((x) => `<li class="${x.i === t.cur.i ? "on" : ""}">${esc(x.ko)} <span class="fine">${x.cost}</span></li>`).join("")}</ol></details>`;
  }
  // 1999 달력 — PC extra.js calHtml 과 같은 모양 (진행도·고른 것은 공식 자료에 없음)
  const CAL_KIND = { c: ["과제", "cal-c"], r: ["보상", "cal-r"], u: ["강화", "cal-u"], p: ["생일", "cal-p"] };
  function calHtml(cal) {
    if (!cal || !Array.isArray(cal.days) || !cal.days.length) return `<div class="fine">1999 달력 정보가 없습니다.</div>`;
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
  // 코다·테넷 무기 상인 (공통 블록 vdBodyHtml) — 이름·마스터리는 컬렉션(BYKEY·part)
  function vdMark(key) {
    const it = BYKEY[key], m = it && S.data?.snapshot ? part(it, null) : null, st = m && m.status;
    return { name: it ? it.ko || it.en : key, m: st === "mastered" || st === "check40" ? "done" : st === "progress" ? "prog" : st === "none" ? "todo" : "", rank: m?.rank };
  }
  function wPanel(title, sub, body) {
    return `<section class="card wp"><div class="wp-head"><h2>${title}</h2>${sub ? `<span class="fine">${sub}</span>` : ""}</div>${body}</section>`;
  }
  // 집정관 → 사냥 보상 샤드 색 — PC extra.js ARCHON_SHARD 와 같게
  const ARCHON_SHARD = [["아마르", "적색", "#d6453d"], ["나이라", "황색", "#e3a72f"], ["보리얼", "청색", "#3d7fd6"],
    ["amar", "적색", "#d6453d"], ["nira", "황색", "#e3a72f"], ["boreal", "청색", "#3d7fd6"]];
  function renderWorld() {
    const el = $("#world");
    if (!W.loaded) { el.innerHTML = `<div class="empty">불러오는 중…</div>`; return; }
    if (!W.data) {
      el.innerHTML = `<div class="card"><b>월드 정보를 받지 못했습니다.</b><p class="fine">인터넷 연결을 확인하고 잠시 뒤 다시 열어 주세요.${W.error ? `<br>${esc(W.error)}` : ""}</p></div>`;
      return;
    }
    const d = W.data, now = Date.now();
    const age = now - W.at;
    const head = `<div class="w-age ${age > 30 * 60000 ? "old" : ""}">${ago(W.at)} 받은 정보${age > 30 * 60000
      ? " · 새로 받지 못해서 오래되었습니다 (끝난 것은 빼고 보여 줍니다)" : ""}</div>`;
    // 균열
    const fis = (d.fissures || []).filter((f) => f.expiry > now);
    const pick = { normal: (f) => !f.hard && !f.storm, hard: (f) => f.hard, storm: (f) => f.storm };
    const kinds = [["normal", "일반"], ["hard", "강철의 길"], ["storm", "보이드 폭풍"]];
    let tier = null;
    const fl = fis.filter(pick[W.kind]).map((f) => {
      const h = f.tier !== tier ? `<div class="fis-tier t${f.tierNum}">${esc(f.tier)}</div>` : "";
      tier = f.tier;
      return `${h}<div class="w-row"><div><b>${esc(f.mission)}</b> <span class="fine">${esc(f.node)}</span></div>
        <span class="tag">${esc(f.enemy)}</span><span class="w-time">${until(f.expiry)}</span></div>`;
    }).join("");
    const fisHtml = `<div class="seg small" id="fisSeg">${kinds.map(([k, l]) => `<button type="button" data-fis="${k}" class="${W.kind === k ? "on" : ""}">${l}<span class="n">${fis.filter(pick[k]).length}</span></button>`).join("")}</div>
      <div class="w-list">${fl || `<div class="fine" style="padding:10px 2px">${age > 30 * 60000 ? "정보가 오래돼서 지금 열린 균열을 알 수 없습니다." : "지금은 열린 균열이 없습니다."}</div>`}</div>`;
    // 중재: 받은 일정에서 지금 것을 고른다
    const a = d.arbitration || {};
    const arbs = [a.current, ...(a.next || [])].filter(Boolean);
    const cur = arbs.find((x) => (x.start || 0) <= now && now < x.expiry);
    const nexts = arbs.filter((x) => (x.start || 0) > now).slice(0, 4);
    // 티어 (arbi.guide 의 비투스 정수 효율 기준, PC v2.13.2 이상이 올린 월드에만 있음)
    const tb = (t) => (t ? `<span class="tier ${esc(t[0])}">${esc(t)}</span> ` : "");
    const when = (ms) => {
      const x = new Date(ms), t = x.toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" });
      const days = Math.round((new Date(x.getFullYear(), x.getMonth(), x.getDate()) - new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate())) / 86400000);
      return days <= 0 ? t : days === 1 ? `내일 ${t}` : `${x.getMonth() + 1}/${x.getDate()} ${t}`;
    };
    const best = (a.best || []).filter((x) => (x.start || 0) > now && !nexts.some((n) => n.start === x.start));
    const arbLine = (n) => `<div class="fine arb-l">${when(n.start)} · ${tb(n.tier)}${esc(n.mission)} · ${esc(n.node)}</div>`;
    const arbHtml = cur ? `<div class="big">${tb(cur.tier)}<b>${esc(cur.mission)}</b> ${esc(cur.node)} <span class="tag">${esc(cur.enemy)}</span></div>
        ${nexts.map(arbLine).join("")}
        ${best.length ? `<div class="arb-best"><div class="arb-best-h">다음 S·A 티어</div>${best.map(arbLine).join("")}</div>` : ""}
        ${cur.tier ? `<div class="arb-note">티어: arbi.guide 기준 비투스 정수 효율 (S가 가장 좋음)</div>` : ""}`
      : `<div class="fine">지금 중재 정보가 없습니다.</div>`;
    // 얼럿
    const alerts = (d.alerts || []).filter((x) => x.expiry > now);
    const alHtml = alerts.length ? alerts.map((x) => `<div class="w-row col"><div><b>${esc(x.mission)}</b> · ${esc(x.node)} <span class="tag">${esc(x.faction)}${x.levels ? ` ${esc(x.levels)}` : ""}</span></div>
        <div class="reward">${(x.rewards || []).map(esc).join(", ") || "보상 정보 없음"}</div><div class="w-time">${until(x.expiry)}</div></div>`).join("")
      : `<div class="fine">지금은 얼럿이 없습니다.</div>`;
    const s = d.sortie && d.sortie.expiry > now ? d.sortie : null;
    const soHtml = s ? `<div class="big"><b>${esc(s.boss)}</b>${s.faction ? ` <span class="tag">${esc(s.faction)}</span>` : ""}</div>
        <ol class="stages">${s.missions.map((m) => `<li><b>${esc(m.mission)}</b> · ${esc(m.node)}<div class="fine">${esc(m.modifier)}</div></li>`).join("")}</ol>`
      : `<div class="fine">출격 정보가 없습니다.</div>`;
    const ar = d.archon && d.archon.expiry > now ? d.archon : null;
    const sh = ar && ARCHON_SHARD.find(([k]) => String(ar.boss || "").toLowerCase().includes(k));
    const arHtml = ar ? `<div class="big"><b>${esc(ar.boss)}</b>${sh ? ` <span class="shard" style="--c:${sh[2]}"><i></i>${sh[1]} 집정관 샤드</span>` : ""}</div><ol class="stages">${ar.missions.map((m) => `<li><b>${esc(m.mission)}</b> · ${esc(m.node)}</li>`).join("")}</ol>`
      : `<div class="fine">집정관 사냥 정보가 없습니다.</div>`;
    const b3 = b3Week(now);  // 새 3호 주간 샤드 (공통 블록) — PC extra.js renderArchon 과 같은 내용
    const b3Html = `<div class="b3-line">새 3호 <span class="fine">(해부의 성역)</span> 이번 주 <span class="shard" style="--c:${b3.cur[1]}"><i></i>${b3.cur[0]} 집정관 샤드</span>
      <div class="fine">카비아 랭크 5 · 평판 30,000 · 다음 주 ${b3.next[0]} · 바뀌기까지 ${until(b3.expiry)}</div></div>`;
    const b = d.baro;
    let baHtml = `<div class="fine">바로 키티어 정보가 없습니다.</div>`, baSub = "";
    if (b && b.expiry > now) {
      if (b.activation > now) {
        baHtml = `<div class="big">${until(b.activation)} 뒤 도착 <span class="tag">${esc(b.location)}</span></div><div class="fine">도착: ${esc(clock(b.activation))}</div>`;
      } else {
        baSub = `떠나기까지 ${until(b.expiry)}`;
        const items = (b.items || []).map((i) => ({ ...i, ...baroMark(i.u) }));
        const todo = items.filter((i) => i.m === "todo" || i.m === "prog");
        const mark = (i) => (i.m === "todo" ? ` <span class="pill prog">마스터 안 함</span>` : i.m === "prog" ? ` <span class="pill prog">랭크 ${i.rank ?? 0}</span>`
          : i.m === "done" ? ` <span class="pill done">✔</span>` : "");
        baHtml = `<div class="big">지금 와 있습니다 · <b>${esc(b.location)}</b></div>
          ${items.some((i) => i.m) ? `<div class="baro-todo">${todo.length ? `마스터 안 한 것 <b>${todo.length}개</b>: ${todo.map((i) => esc(i.name)).join(", ")}` : "컬렉션에 있는 물건은 모두 마스터했습니다."}</div>` : ""}
          <table class="src baro"><tbody>${items.map((i) => `<tr class="${i.m === "todo" || i.m === "prog" ? "baro-want" : ""}"><td>${esc(i.name)}${mark(i)}</td><td class="p">${i.ducats ?? ""}${i.ducats ? " 두캇" : ""}${i.credits ? ` · ${num(i.credits)}` : ""}</td></tr>`).join("")}</tbody></table>`;
      }
    }
    // 낮·밤·날씨
    const cyHtml = cycles(d.cetus, now).map(([name, st, next, nst, dark]) => `<div class="cyc-row"><b>${name}</b>
      <span class="cyc ${dark ? "dark" : "light"}">${st}</span><span class="fine">${nst}까지 ${until(next)}</span></div>`).join("");
    // 두비리 순환로 (PC extra.js renderCircuit · 서버 circuit_marks 와 같은 표시)
    const c = d.circuit && d.circuit.expiry > now ? d.circuit : null;
    let ciHtml = `<div class="fine">순환로 정보가 없습니다.</div>`;
    if (c) {
      const fm = (x) => {
        const it = x.k && S.data?.snapshot ? BYKEY[x.k] : null, m = it ? part(it, "b") : null;
        const st = m && m.status;
        return st === "mastered" || st === "check40" ? "done" : st === "progress" ? "prog" : st === "none" ? "todo" : "";
      };
      const normal = (c.normal || []).map((x) => ({ ...x, m: fm(x), rank: BYKEY[x.k] ? part(BYKEY[x.k], "b")?.rank : null }));
      const mark = (x) => (x.m === "todo" ? ` <span class="pill prog">마스터 안 함</span>` : x.m === "prog" ? ` <span class="pill prog">랭크 ${x.rank ?? 0}</span>`
        : x.m === "done" ? ` <span class="pill done">✔</span>` : "");
      const good = (x) => (x.g >= 2 ? ` <span class="pill inc2">강력 추천</span>` : x.g === 1 ? ` <span class="pill inc1">추천</span>` : "");
      // 인카논 1~5순위: items.json io (PC world.rank_hard 와 같게)
      const io = (k) => (k && BYKEY[k] && BYKEY[k].io) || 0;
      const hard = (c.hard || []).filter((x) => x && typeof x === "object").sort((a, b) => (io(a.k) || 999) - (io(b.k) || 999))
        .map((x, i) => (io(x.k) ? { ...x, o: i + 1 } : x));
      ciHtml = `<div class="circ-h">일반 · 워프레임</div>
        <div class="circ-list">${normal.map((x) => `<span class="circ-it ${x.m === "todo" || x.m === "prog" ? "want" : ""}">${esc(x.name)}${mark(x)}</span>`).join("")}</div>
        <div class="circ-h">강철의 길 · 인카논 제네시스 <span class="fine">(5·10단계에서 2개 고름)</span></div>
        <div class="circ-list">${hard.map((x) => `<span class="circ-it ${x.g ? `good${x.g >= 2 ? 2 : 1}` : ""}">${x.o ? `<b class="circ-o">${x.o}순위</b> ` : ""}${esc(x.name)}${good(x)}</span>`).join("")}</div>
        <div class="fine">순위·추천은 2026 인카논 티어표 기준입니다.</div>`;
    }
    // 아르키메디아 (PC extra.js renderArchimedea 와 같게 — 휴대폰은 설명을 '설명 보기'에)
    const arch = (Array.isArray(d.archimedea) ? d.archimedea : []).filter((x) => !x.expiry || x.expiry > now);
    const cqc = (x, cls = "") => `<span class="cq ${cls}">${esc(x.name)}</span>`;
    const cqd = (x) => (x.desc ? `<div class="cq-desc"><b>${esc(x.name)}</b> ${esc(x.desc)}</div>` : "");
    const archHtml = arch.length ? arch.map((x) => {
      const all = [...(x.missions || []).flatMap((m) => [m.dev, ...(m.risks || []), ...(m.hard || [])]), ...(x.vars || [])].filter(Boolean);
      const seen = new Set();
      return `<div class="arch-block"><div class="arch-h"><b>${x.kind === "lab" ? "심층 아르키메디아" : "템포럴 아르키메디아"}</b>${x.expiry ? ` <span class="fine">바뀌기까지 ${until(x.expiry)}</span>` : ""}</div>
        <ol class="stages">${(x.missions || []).map((m) => `<li><b>${esc(m.mission)}</b> <span class="tag">${esc(m.faction)}</span>
          <div class="cq-line"><span class="cq-k">편차</span>${cqc(m.dev, "dev")}</div>
          <div class="cq-line"><span class="cq-k">위험</span>${(m.risks || []).map((r) => cqc(r)).join("")}${(m.hard || []).length ? `<span class="cq-k">엘리트 +</span>${m.hard.map((r) => cqc(r, "hard")).join("")}` : ""}</div></li>`).join("")}</ol>
        ${(x.vars || []).length ? `<div class="cq-line"><span class="cq-k">개인 변수</span>${x.vars.map((r) => cqc(r)).join("")}</div>` : ""}
        <details class="cq-more"><summary>설명 보기</summary>${all.filter((r) => !seen.has(r.name) && seen.add(r.name)).map(cqd).join("")}</details></div>`;
    }).join("") : `<div class="fine">아르키메디아 정보가 없습니다.</div>`;
    // 침공 (무기 설계도·부품은 내 마스터리 표시 — PC 서버 invasion_marks 와 같은 규칙)
    const inv = Array.isArray(d.invasions) ? d.invasions : [];
    const imark = (x) => ({ ...x, ...invMark(x) });
    const invs = inv.map((i) => ({ ...i, attR: (i.attR || []).map(imark), defR: (i.defR || []).map(imark) }));
    const iwant = invs.flatMap((i) => [...i.attR, ...i.defR]).filter((x) => x.m === "todo" || x.m === "prog");
    const ipill = (x) => (x.m === "todo" ? ` <span class="pill prog">마스터 안 함</span>` : x.m === "prog" ? ` <span class="pill prog">랭크 ${x.rank ?? 0}</span>`
      : x.m === "done" ? ` <span class="pill done">✔</span>` : "");
    const irw = (xs) => xs.map((x) => `<span class="${x.m === "todo" || x.m === "prog" ? "inv-want" : ""}">${esc(x.name)}${x.n > 1 ? ` ×${x.n}` : ""}${ipill(x)}</span>`).join(", ");
    const invHtml = invs.length ? `${iwant.length ? `<div class="baro-todo">마스터 안 한 무기 부품: ${[...new Set(iwant.map((x) => x.name))].map(esc).join(", ")}</div>` : ""}
      ${invs.map((i) => `<div class="inv-row"><b>${esc(i.node)}</b>
        <div class="inv-bar"><span style="width:${i.pct}%"></span></div>
        <div class="inv-sides"><div>${esc(i.att)} <span class="fine">${i.pct}%</span>${i.attR.length ? `<div class="reward">${irw(i.attR)}</div>` : ""}</div>
          <div class="inv-def">${esc(i.def)} <span class="fine">${100 - i.pct}%</span>${i.defR.length ? `<div class="reward">${irw(i.defR)}</div>` : ""}</div></div></div>`).join("")}`
      : `<div class="fine">지금은 침공이 없습니다.</div>`;
    // 나이트웨이브 과제 (PC extra.js renderNightwave 와 같게)
    const cal = d.calendar && (!d.calendar.expiry || d.calendar.expiry > now) ? d.calendar : null;
    const nw = d.nightwave, nwItems = (nw?.items || []).filter((x) => !x.expiry || x.expiry > now);
    const nwHtml = nwItems.length ? [["d", "일일"], ["w", "주간"], ["e", "엘리트 주간"]].map(([k, label]) => {
      const xs = nwItems.filter((x) => x.kind === k);
      if (!xs.length) return "";
      return `<div class="circ-h">${label}${k !== "d" && xs[0].expiry ? ` <span class="fine">· 바뀌기까지 ${until(xs[0].expiry)}</span>` : ""}</div>
        ${xs.map((x) => `<div class="nw-row"><div><b>${esc(x.name)}</b>${x.desc ? `<div class="fine">${esc(x.desc)}</div>` : ""}</div>
          <div class="nw-end">${x.standing ? `<span class="tag">${num(x.standing)} 평판</span>` : ""}${k === "d" ? `<div class="fine">${until(x.expiry)}</div>` : ""}</div></div>`).join("")}`;
    }).join("") + `<div class="fine">진행도는 게임에서 확인해 주세요.</div>` : `<div class="fine">나이트웨이브 정보가 없습니다.</div>`;
    const vd = vdBodyHtml(now, d.vendors), ac = acBodyHtml(now, d.acrithis), ds = dsBodyHtml(now, d.descendia);
    el.innerHTML = head
      + wPanel("균열", "", fisHtml)
      + wPanel("성유물 추천", "", rpHtml(fis, now))
      + wPanel("중재", cur ? until(cur.expiry) : "", arbHtml)
      + wPanel("낮·밤·날씨", "", cyHtml)
      + wPanel("출격", s ? until(s.expiry) : "", soHtml)
      + wPanel("집정관 사냥", ar ? until(ar.expiry) : "", arHtml + b3Html)
      + wPanel("아르키메디아", "", archHtml)
      + wPanel("얼럿", alerts.length ? `${alerts.length}개` : "", alHtml)
      + wPanel("침공", invs.length ? `${invs.length}곳` : "", invHtml)
      + wPanel("두비리 순환로", c ? `바뀌기까지 ${until(c.expiry)}` : "", ciHtml)
      + wPanel("강철의 길 상점 (테신)", `바뀌기까지 ${until(tsWeek(now).expiry)}`, tsHtml(now))
      + wPanel("코다·테넷 무기 상인", vd.sub, vd.body)
      + wPanel("아크리티스 이번 주 상품 (두비리)", ac.sub, ac.body)
      + wPanel("디센디아 이번 주 보상", ds.sub, ds.body)
      + wPanel("나이트웨이브", nw?.expiry > now ? `시즌 끝까지 ${until(nw.expiry)}` : "", nwHtml)
      + wPanel(`1999 달력${cal?.season ? ` · ${esc(cal.season)}` : ""}`, cal ? `바뀌기까지 ${until(cal.expiry)}` : "", calHtml(cal))
      + wPanel("바로 키티어", baSub, baHtml);
  }
  // 침공 보상 무기 설계도·부품 → 내 마스터리 (PC server.invasion_marks 와 같은 규칙: 마지막 낱말을 뺀 낱말 묶음 = 컬렉션 한국어 이름 낱말 묶음)
  let INV_BY = null, INV_SRC = null;
  const wordsKey = (s) => String(s || "").split(/\s+/).filter(Boolean).sort().join(" ");
  function invMark(x) {
    if (!x || !String(x.u || "").includes("/recipes/") || !S.data?.snapshot) return {};
    if (INV_SRC !== ITEMS) {
      INV_BY = {};
      INV_SRC = ITEMS;
      for (const it of ITEMS) if (it.s !== "exalted" && it.s !== "warframe" && !isFounder(it)) INV_BY[wordsKey(it.ko || it.en)] = it;
    }
    const it = INV_BY[wordsKey(String(x.name || "").split(/\s+/).filter(Boolean).slice(0, -1).join(" "))];
    const m = it ? part(it, null) : null;
    if (!m || !["mastered", "progress", "none", "check40"].includes(m.status)) return {};
    return { key: it.k, m: m.status === "mastered" || m.status === "check40" ? "done" : m.status === "progress" ? "prog" : "todo", rank: m.rank };
  }

  // ------------------------------------------------------------------ 알림 (PC notify.py 와 같은 규칙)
  // 내 글·내가 댓글 단 글의 새 댓글, 나를 태그한 글·댓글(2.23.0), 내 답 채택, (관리자) 새 버그 신고·건의. 공지는 목록에서 '안 읽은 공지'만 표시.
  // 읽음 기록 {base, read, nread, acc} 은 내 저장 공간(notify)으로 PC·다른 휴대폰과 맞춘다.
  const N_WINDOW = 30 * 86400000;
  const N = { items: [], byPost: {}, bugs: new Set(), raw: null, at: 0, loading: false, error: "", accSeen: store.get("wfm.accseen") || {} };
  const nInt = (x) => Math.max(0, Math.floor(Number(x) || 0));
  function nClean(d) {
    d = d && typeof d === "object" ? d : {};
    const out = { base: nInt(d.base), read: {}, nread: {}, acc: null };
    for (const k of ["read", "nread"]) {
      if (d[k] && typeof d[k] === "object") for (const [i, v] of Object.entries(d[k])) if (i) out[k][i] = nInt(v);
    }
    if (Array.isArray(d.acc)) out.acc = [...new Set(d.acc.map(String).filter(Boolean))].sort();
    return out;
  }
  const nFloor = (st, now = Date.now()) => Math.max(st.base, now - N_WINDOW);
  function nPrune(st) {
    const fl = nFloor(st);
    st.read = Object.fromEntries(Object.entries(st.read).filter(([, v]) => v > fl));
    const nr = Object.entries(st.nread);
    if (nr.length > 300) st.nread = Object.fromEntries(nr.sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, 300));
    if (st.acc && st.acc.length > 1000) st.acc = st.acc.slice(-1000);
    return st;
  }
  function nMerge(a, b) {
    a = nClean(a); b = nClean(b);
    const bases = [a.base, b.base].filter(Boolean);
    const out = { base: bases.length ? Math.min(...bases) : 0, read: { ...a.read }, nread: { ...a.nread }, acc: null };
    for (const k of ["read", "nread"]) for (const [i, v] of Object.entries(b[k])) out[k][i] = Math.max(out[k][i] || 0, v);
    if (a.acc || b.acc) out.acc = [...new Set([...(a.acc || []), ...(b.acc || [])])].sort();
    return nPrune(out);
  }
  const nCanon = (st) => JSON.stringify([st.base, Object.entries(st.read).sort(), Object.entries(st.nread).sort(), st.acc]);
  const nState = () => nMerge(S.data?.notify, store.get("wfm.notify"));
  function nSave(st) {
    st = nPrune(st);
    store.set("wfm.notify", st);
    if (S.data && nCanon(st) !== nCanon(nPrune(nClean(S.data.notify)))) { S.data.notify = st; changed(); }
  }
  // 사람 태그 (@이름): PC notify.py TAG_CH·tag_names·tagged 와 같게 (안드로이드 Notify.kt · push/rules.js 도)
  const TAG_CH = "0-9A-Za-z가-힣_.\\-";
  const TAG_NAME = new RegExp(`^[${TAG_CH}]{2,24}$`), TAG_CHAR = new RegExp(`[${TAG_CH}]`);
  function tagNames(mine, myc) {  // 내 글·댓글(최근 것부터)에 쓴 이름 중 태그로 찾을 것 (최근 3개)
    const out = [];
    for (const r of [...mine, ...myc]) {
      const n = String(r.author || "").trim();
      if (TAG_NAME.test(n) && !out.some((x) => x.toLowerCase() === n.toLowerCase())) out.push(n);
    }
    return out.slice(0, 3);
  }
  function tagged(text, names) {  // 본문에 '@이름' (대소문자 무시, 뒤에 이름 글자가 더 붙으면 다른 사람)
    const low = String(text || "").toLowerCase();
    for (const n of names) {
      const needle = "@" + n.toLowerCase();
      for (let i = low.indexOf(needle); i >= 0; i = low.indexOf(needle, i + 1)) {
        const j = i + needle.length;
        if (j >= low.length || !TAG_CHAR.test(low[j])) return true;
      }
    }
    return false;
  }
  async function nFetch(st, me, admin) {
    const since = new Date(nFloor(st)).toISOString();
    const [mine, myc] = await Promise.all([
      rest("posts", { select: "id,title,board,created_at,author", author_id: "eq." + me, order: "created_at.desc", limit: "100" }),
      rest("post_comments", { select: "id,post_id,accepted,author", author_id: "eq." + me, order: "created_at.desc", limit: "300" }),
    ]);
    const names = tagNames(mine, myc);
    const cond = `(${names.map((n) => `body.ilike.*@${n}*`).join(",")})`;
    const [tposts, tcomments] = names.length ? await Promise.all([  // 나를 태그한 글·댓글 (본문에 '@내이름')
      rest("posts", { select: "id,title,board,author,created_at,body", author_id: "neq." + me, created_at: "gt." + since, or: cond,
        order: "created_at.desc", limit: "50" }),
      rest("post_comments", { select: "id,post_id,author,created_at,body", author_id: "neq." + me, created_at: "gt." + since, or: cond,
        order: "created_at.desc", limit: "100" }),
    ]) : [[], []];
    const watch = [...new Set([...mine.map((p) => p.id), ...myc.map((c) => c.post_id)])].slice(0, 150);
    const [comments, bugs, edits] = await Promise.all([
      watch.length ? rest("post_comments", { select: "id,post_id,author,author_id,created_at,body", post_id: `in.(${watch.join(",")})`,
        author_id: "neq." + me, created_at: "gt." + since, order: "created_at.desc", limit: "300" }) : [],
      admin ? rest("posts", { select: "id,title,board,author,author_id,created_at", board: "in.(bug,idea)", author_id: "neq." + me,
        created_at: "gt." + since, order: "created_at.desc", limit: "50" }) : [],
      // 관리자가 내 글을 고침 (서버 설정 v10 전이면 표가 없어서 빈 목록)
      mine.length ? rest("post_edits", { select: "id,post_id,created_at,editor,changes", post_id: `in.(${mine.map((p) => p.id).join(",")})`,
        by_admin: "is.true", editor_id: "neq." + me, created_at: "gt." + since, order: "created_at.desc", limit: "100" }).catch(() => []) : [],
    ]);
    const accepted = myc.filter((c) => c.accepted);
    const posts = Object.fromEntries(mine.map((p) => [p.id, p]));
    for (const p of tposts) posts[p.id] ||= { id: p.id, title: p.title || "", board: p.board || "", created_at: p.created_at };
    const acc = new Set(st.acc || []);
    const need = [...new Set([...comments.map((c) => c.post_id), ...accepted.filter((c) => !acc.has(c.id)).map((c) => c.post_id),
      ...tcomments.map((c) => c.post_id)])].filter((i) => !posts[i]);
    if (need.length) for (const p of await rest("posts", { select: "id,title,board,created_at", id: `in.(${need.slice(0, 150).join(",")})` })) posts[p.id] = p;
    const tags = [...tposts.map((p) => ({ post_id: p.id, author: p.author, created_at: p.created_at, body: p.body })),
      ...tcomments.map((c) => ({ post_id: c.post_id, author: c.author, created_at: c.created_at, body: c.body }))];
    return { mine: mine.map((p) => p.id), posts, comments, accepted, bugs, edits, names, tags };
  }
  const snip = (t, n = 60) => { t = String(t || "").split(/\s+/).filter(Boolean).join(" "); return t.length <= n ? t : t.slice(0, n - 1) + "…"; };
  function nCompute(raw, st) {
    const now = Date.now(), fl = nFloor(st, now), read = st.read, mine = new Set(raw.mine), groups = {};
    for (const c of raw.comments) {
      const pid = c.post_id, at = Date.parse(c.created_at), p = raw.posts[pid];
      if (!p || !(at > Math.max(fl, read[pid] || 0))) continue;
      const g = groups[pid] ||= { kind: "comment", post_id: pid, title: p.title || "", board: p.board || "", mine: mine.has(pid),
        count: 0, who: [], at: 0, last: "", lastWho: "" };
      g.count++;
      if (c.author && !g.who.includes(c.author)) g.who.push(c.author);
      if (at > g.at) Object.assign(g, { at, last: snip(c.body), lastWho: c.author || "" });
    }
    const tg = {};  // 나를 태그함: 글마다 하나로, 그 글의 '새 댓글' 알림 대신
    for (const t of raw.tags || []) {
      const pid = t.post_id, at = Date.parse(t.created_at), p = raw.posts[pid];
      if (!p || !(at > Math.max(fl, read[pid] || 0)) || !tagged(t.body, raw.names || [])) continue;
      const g = tg[pid] ||= { kind: "mention", post_id: pid, title: p.title || "", board: p.board || "", count: 0, who: [], at: 0, last: "", lastWho: "" };
      g.count++;
      if (t.author && !g.who.includes(t.author)) g.who.push(t.author);
      if (at > g.at) Object.assign(g, { at, last: snip(t.body), lastWho: t.author || "" });
    }
    const items = [...Object.values(groups).filter((g) => !tg[g.post_id]), ...Object.values(tg)];
    if (st.acc) {
      const acc = new Set(st.acc);
      for (const c of raw.accepted) {
        const p = raw.posts[c.post_id];
        if (acc.has(c.id) || !p) continue;
        N.accSeen[c.id] ||= now;
        items.push({ kind: "accepted", post_id: p.id, title: p.title || "", board: p.board || "", cid: c.id, at: N.accSeen[c.id] });
      }
      store.set("wfm.accseen", N.accSeen);
    }
    for (const b of raw.bugs) {
      const at = Date.parse(b.created_at);
      if (!(at > Math.max(fl, read[b.id] || 0))) continue;
      items.push({ kind: "bug", post_id: b.id, title: b.title || "", board: b.board || "bug", who: [b.author || ""], lastWho: b.author || "", at });
    }
    const eg = {};  // 관리자가 내 글을 고침: 글마다 하나로 (바뀐 부분은 합쳐서)
    for (const e of raw.edits || []) {
      const pid = e.post_id, at = Date.parse(e.created_at), p = raw.posts[pid];
      if (!p || !(at > Math.max(fl, read[pid] || 0))) continue;
      const g = eg[pid] ||= { kind: "edited", post_id: pid, title: p.title || "", board: p.board || "", who: [], at: 0, lastWho: "", changes: [] };
      if (e.editor && !g.who.includes(e.editor)) g.who.push(e.editor);
      if (at > g.at) Object.assign(g, { at, lastWho: e.editor || "" });
      for (const c of Array.isArray(e.changes) ? e.changes : []) if (!g.changes.some((x) => x.f === c.f)) g.changes.push(c);
    }
    items.push(...Object.values(eg));
    return items.sort((x, y) => y.at - x.at || (x.post_id < y.post_id ? -1 : 1));
  }
  function nRecompute() {
    if (N.raw) {
      N.items = nCompute(N.raw, nState());
      N.byPost = {};
      N.bugs = new Set();
      for (const it of N.items) {
        if (it.kind === "comment" || it.kind === "mention") N.byPost[it.post_id] = it.count;
        else if (it.kind === "bug") N.bugs.add(it.post_id);
      }
    }
    renderBell();
    if (ui.view === "community") renderPosts();
  }
  async function nPoll(force) {
    if (!LOGIN || !META || N.loading) return;
    if (!force && Date.now() - N.at < 20000) { nRecompute(); return; }
    N.loading = true;
    N.at = Date.now();
    try {
      let st = nState();
      if (!st.base) { st.base = Date.now(); nSave(st); }  // 처음: 지금부터 알림
      const me = await myId();
      if (C.admin === null) C.admin = !!(await rpc("wf_whoami", { p_secret: LOGIN.secret }).catch(() => null))?.admin;
      N.raw = await nFetch(nState(), me, C.admin);
      st = nState();
      if (!st.acc) { st.acc = [...new Set(N.raw.accepted.map((c) => c.id))].sort(); nSave(st); }  // 처음: 지금까지 채택된 것은 알리지 않음
      N.error = "";
    } catch (e) {
      N.error = e.message;
    } finally {
      N.loading = false;
    }
    nRecompute();
  }
  function nSaw(p, comments, edits = []) {  // 글을 열어 봄 → 그 글의 댓글·신고·공지·채택·수정은 읽음
    const st = nState();
    const at = Math.max(Date.parse(p.created_at) || 0, ...comments.map((c) => Date.parse(c.created_at) || 0),
      ...edits.map((e) => Date.parse(e.created_at) || 0));
    let ch = false;
    if (at > (st.read[p.id] || 0)) { st.read[p.id] = at; ch = true; }
    if (p.pinned && !st.nread[p.id]) { st.nread[p.id] = Date.now(); ch = true; }
    if (st.acc) {
      const add = comments.filter((c) => c.mine && c.accepted && !st.acc.includes(c.id)).map((c) => c.id);
      if (add.length) { st.acc = [...new Set([...st.acc, ...add])].sort(); ch = true; }
    }
    if (ch) { nSave(st); nRecompute(); }
  }
  function nReadAll() {
    const st = nState();
    for (const it of N.items) {
      if (it.kind === "accepted") st.acc = [...new Set([...(st.acc || []), it.cid])].sort();
      else st.read[it.post_id] = Math.max(st.read[it.post_id] || 0, it.at);
    }
    nSave(st);
    if (newsNew()) store.set("wfm.newsSeen", NEWS[0].version);  // 업데이트 소식도 읽음
    newsBadge();
    nRecompute();
  }
  const NT_ICON = {
    comment: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 6h14v9H9l-4 3z"/></svg>`,
    mention: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.6"/><path d="M15.6 12v1.6a2.4 2.4 0 0 0 4.8 0V12a8.4 8.4 0 1 0-3.3 6.7"/></svg>`,
    accepted: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`,
    bug: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 8a4 4 0 0 1 4 4v3a4 4 0 0 1-8 0v-3a4 4 0 0 1 4-4zM9 6l1.5 2M15 6l-1.5 2M4 12h4M16 12h4M5 18l3-1.5M19 18l-3-1.5"/></svg>`,
    edited: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4"/></svg>`,
    news: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l2.5 5.5L20 9.5l-4 4 1 6-5-3-5 3 1-6-4-4 5.5-1z"/></svg>`,
  };
  // 안 읽은 업데이트 소식 (알림 목록 맨 위, 누르면 소식 창)
  function newsNtHtml() {
    const it = NEWS[0], v = /^\d/.test(it.version) ? `v${it.version}` : it.version;
    const notes = (it.notes || []).join(" · ");
    return `<button type="button" class="nt news" data-act="news"><span class="nt-ico">${NT_ICON.news}</span>
      <span class="nt-t"><span class="tag ok">업데이트 소식</span> ${esc(v)}</span><span class="nt-s">${esc(notes.length > 80 ? notes.slice(0, 79) + "…" : notes)}${it.date ? `<time>${esc(it.date)}</time>` : ""}</span></button>`;
  }
  function ntHtml(it) {
    const when = `<time>${ago(it.at)}</time>`;
    let label, sub;
    if (it.kind === "accepted") { label = `<span class="tag ok">채택</span>`; sub = "내 답이 채택되었습니다"; }
    else if (it.kind === "bug") {  // 새 버그 신고·건의 (관리자)
      label = it.board === "idea" ? `<span class="tag b-idea">건의</span>` : `<span class="tag b-bug">버그 신고</span>`;
      sub = `${esc(it.lastWho)} 님이 올렸습니다`;
    }
    else if (it.kind === "mention") {  // 나를 태그함 (@내이름)
      label = `<span class="tag pin">@ 태그</span>`;
      sub = `<b>${esc(it.lastWho)}</b> 님이 나를 태그했습니다${it.count > 1 ? ` (${it.count}개)` : ""}: ${esc(it.last)}`;
    }
    else if (it.kind === "edited") {
      label = `<span class="tag pin">내 글 수정됨</span>`;
      sub = `관리자 <b>${esc(it.lastWho)}</b> 님이 내 글을 수정했습니다 · ${esc(editText(it.changes))}`;
    }
    else {
      label = `<span class="tag ${it.mine ? "pin" : ""}">${it.mine ? "내 글" : "댓글 단 글"}</span>`;
      const others = it.who.length > 1 ? ` 외 ${it.who.length - 1}명` : "";
      sub = `새 ${it.board === "qna" ? "답변" : "댓글"}${it.count > 1 ? ` ${it.count}개` : ""} · <b>${esc(it.lastWho)}</b>${others}: ${esc(it.last)}`;
    }
    return `<button type="button" class="nt ${it.kind}" data-ntpost="${esc(it.post_id)}"><span class="nt-ico">${NT_ICON[it.kind]}</span>
      <span class="nt-t">${label} ${esc(it.title)}</span><span class="nt-s">${sub}${when}</span></button>`;
  }
  function renderBell() {
    const c = N.items.length, n = c + (newsNew() ? 1 : 0);  // 커뮤니티 탭 숫자(c)에는 업데이트 소식을 안 셈
    $("#bellBtn").classList.toggle("has", n > 0);
    $("#bellBtn").setAttribute("aria-label", n ? `알림 ${n}개` : "알림");
    for (const [el, k] of [[$("#bellN"), n], [$("#commN"), c]]) { el.hidden = !k; el.textContent = k > 99 ? "99+" : String(k); }
    if ($("#sheet").dataset.notify && !$("#sheet").hidden) renderNotifySheet();
  }
  function renderNotifySheet() {
    const news = newsNew(), n = N.items.length + (news ? 1 : 0);
    $("#sheetBody").innerHTML = `<div class="sh-row"><h2>알림</h2><button class="close" type="button" data-act="close" aria-label="닫기">×</button></div>
      <div class="nt-list">${n ? (news ? newsNtHtml() : "") + N.items.map(ntHtml).join("") : `<div class="empty">${N.error ? esc(N.error) : N.loading && !N.raw ? "확인하는 중…" : "새 알림이 없습니다."}</div>`}</div>
      ${n ? `<div class="links"><button class="btn small" type="button" data-act="nt-all">모두 읽음</button></div>` : ""}
      <p class="fine">알려 주는 것: 내 글·내가 댓글 단 글의 새 댓글, 나를 태그한 글·댓글(@내이름), 내 답 채택, 관리자가 내 글을 수정함${C.admin ? ", 새 버그 신고·건의(관리자)" : ""}, 안 읽은 업데이트 소식.
        이 목록은 앱을 열었을 때 확인합니다. 앱을 닫아 두어도 휴대폰 알림을 받으려면 내 정보 → 알림에서 켜 주세요. 공지는 목록에서 안 읽은 것만 표시합니다.</p>`;
  }
  function openNotifySheet() {
    const sh = $("#sheet");
    sh.dataset.notify = "1";
    delete sh.dataset.post; delete sh.dataset.key; delete sh.dataset.tab;
    renderNotifySheet();
    showSheet(true);
    nPoll(false).then(() => { if (sh.dataset.notify) renderNotifySheet(); });
  }

  // ------------------------------------------------------------------ 커뮤니티 (PC 프로그램과 같은 서버·같은 글)
  const BOARD_KO = { build: "빌드", qna: "질문·답변", tips: "공략·팁", bug: "버그 신고", give: "나눔", idea: "건의", free: "자유" };
  // 게시판 맨 위 안내 (설정 v15: idea = 건의함, free = 자유게시판)
  const BOARD_GUIDE = { idea: "필요한 기능이나 추가했으면 하는 것이 있다면 여기 적어 주세요. 버그는 '버그 신고'에 올려 주세요.",
    free: "워프레임 이야기든 잡담이든 자유롭게 적는 곳입니다.",
    exalted: "워프레임 고유 무기(섀도우 클론·익절티드 블레이드 같은 것) 빌드만 모아 봅니다. 워프레임 빌드 글 아래에도 그 익절 무기 빌드가 보입니다." };
  const POST_COLS = "id,created_at,updated_at,board,author,author_mr,author_id,is_admin,title,body,item_key,item_name,slot,"
    + "mods,arcanes,shards,forma,link,likes,comment_count,pinned,solved,image_count,file_count";
  const COMMENT_COLS = "id,post_id,created_at,author,author_mr,author_id,is_admin,body,accepted";
  const EDIT_COLS = "id,post_id,created_at,editor,editor_mr,editor_id,by_admin,changes";
  // 수정 기록 한 줄: "샤드 추가, 모드 변경"
  const EDIT_F = { title: "제목", body: "내용", mods: "모드", arcanes: "아케인", shards: "샤드", forma: "포르마", link: "링크", images: "사진" };
  const EDIT_OP = { add: "추가", mod: "변경", del: "삭제" };
  const editText = (changes) => (Array.isArray(changes) ? changes : [])
    .map((c) => `${EDIT_F[c.f] || esc(c.f)} ${EDIT_OP[c.op] || "변경"}`).join(", ");
  const POL = { mad: "V", vaz: "D", nar: "—", zen: "Z", una: "Ω", pen: "Y", umb: "U", any: "✱", uni: "✱", aur: "✱" };
  const C = { mode: "community", boards: { build: "build", community: "" }, board: "", q: "", sort: "new", posts: [], more: false, loading: false, myId: "", admin: null, cur: null, mods: null, imgs: [], srcs: [] };
  async function rest(path, params) {
    const qs = new URLSearchParams(params).toString().replace(/%2C/g, ",").replace(/%28/g, "(").replace(/%29/g, ")").replace(/%2A/g, "*");
    let r;
    try {
      r = await fetch(`${restUrl()}/${path}?${qs}`, { headers: { apikey: META.supabase.key, Accept: "application/json" } });
    } catch {
      throw new Error("서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.");
    }
    if (!r.ok) throw new Error(`글을 불러오지 못했습니다 (HTTP ${r.status})`);
    return r.json();
  }
  const isoAgo = (iso) => ago(Date.parse(iso));
  async function myId() {
    if (!C.myId && LOGIN) C.myId = (await sha256(LOGIN.secret)).slice(0, 16);
    return C.myId;
  }
  let postSeq = 0;  // 게시판을 바꾸면 늦게 온 예전 목록은 버림
  async function loadPosts(reset = true) {
    if (C.loading && !reset) return;
    const seq = ++postSeq;
    C.loading = true;
    if (reset) { C.posts = []; C.more = false; }
    const order = C.sort === "likes" ? "likes.desc,created_at.desc" : "created_at.desc";
    const params = { select: POST_COLS, limit: "31", offset: String(C.posts.length), order: "pinned.desc," + order };
    if (C.board === "fav") {  // 즐겨찾기한 글만 (최대 150개)
      const ids = favIds().slice(0, 150);
      if (!ids.length) { C.loading = false; C.posts = []; C.error = ""; if (ui.view === "community") renderPosts(); return; }
      params.id = `in.(${ids.join(",")})`;
      params.board = C.mode === "build" ? "eq.build" : "neq.build";
      params.order = order;
    } else if (C.board === "exalted") {  // 익절 무기 빌드 (글 slot 은 모드 종류라서 이름으로, PC builds.js '익절 무기' 칸과 같게)
      params.board = "eq.build";
      params.item_key = `in.(${ITEMS.filter((it) => it.s === "exalted" || it.fr?.[0]).map((it) => `"${String(it.k).replace(/["\\]/g, "")}"`).join(",")})`;
      params.order = order;
    } else if (C.board === "companion" || C.board === "companion_weapon") {  // 동반자·동반자 무기 빌드 (글 slot 그대로)
      params.board = "eq.build";
      params.slot = "eq." + C.board;
    } else if (C.board) params.board = "eq." + C.board;
    else params.board = "neq.build";  // 커뮤니티 '전체' (빌드는 '빌드' 탭에)
    const w = String(C.q || "").replace(/[,()*:."'\\%]/g, " ").trim().split(/\s+/)[0];
    if (w) params.or = `(title.ilike.*${w.slice(0, 30)}*,item_name.ilike.*${w.slice(0, 30)}*,author.ilike.*${w.slice(0, 30)}*,body.ilike.*${w.slice(0, 30)}*)`;
    try {
      await loadTags();
      const rows = await rest("posts", params);
      C.more = rows.length > 30;
      const add = rows.slice(0, 30);
      const me = await myId();
      if (add.length && me) {
        const liked = await rest("post_likes", { select: "post_id", voter_id: "eq." + me, post_id: `in.(${add.map((p) => p.id).join(",")})` });
        const set = new Set(liked.map((x) => x.post_id));
        add.forEach((p) => { p.liked = set.has(p.id); });
      }
      add.forEach((p) => { p.mine = p.author_id === me; });
      if (seq !== postSeq) return;
      C.posts = C.posts.concat(add);
      C.error = "";
    } catch (e) {
      if (seq !== postSeq) return;
      C.error = e.message;
    } finally {
      if (seq === postSeq) C.loading = false;
    }
    if (ui.view === "community") renderPosts();
  }
  function tagsOf(p, newNotice = false) {  // 안 읽은 공지는 '새 공지' 하나만
    return `${p.pinned && !newNotice ? `<span class="tag pin">공지</span>` : ""}<span class="tag b-${esc(p.board)}">${BOARD_KO[p.board] || ""}</span>`
      + (p.board === "qna" ? (p.solved ? `<span class="tag ok">해결됨</span>` : `<span class="tag open">답변 대기</span>`) : "")
      + (p.board === "give" ? (p.solved ? `<span class="tag done">나눔 완료</span>` : `<span class="tag open">나눔 중</span>`) : "")
      + (p.board === "bug" ? (p.solved ? `<span class="tag ok">해결됨</span>` : `<span class="tag open">처리 전</span>`) : "");  // 설정 v22
  }
  // 이름 옆 태그 (관리자가 붙임, 설정 v14) — author_id → {tag, color}, 5분 기억. v14 전 서버면 없음
  let TAGS = {}, tagsAt = 0;
  async function loadTags() {
    if (Date.now() - tagsAt < 300000) return;
    tagsAt = Date.now();
    try {
      const rows = await rest("wf_tags", { select: "author_id,tag,color", limit: "1000" });
      TAGS = Object.fromEntries(rows.filter((r) => r.author_id && r.tag).map((r) => [r.author_id, r]));
    } catch { /* 예전 서버 */ }
  }
  const TAG_COLORS = ["blue", "green", "purple", "orange", "red", "pink", "gray"];
  function utag(p) {
    const t = TAGS[p.author_id];
    return t ? ` <span class="utag c-${TAG_COLORS.includes(t.color) ? t.color : "blue"}">${esc(t.tag)}</span>` : "";
  }
  function authorLine(p) {
    return `<span class="au">${esc(p.author)}</span>${utag(p)}${p.author_mr != null ? ` <span class="mr">MR ${p.author_mr}</span>` : ""}${p.is_admin ? ` <span class="tag pin">관리자</span>` : ""}`;
  }
  function renderPosts() {
    $$("#boardChips button").forEach((b) => b.classList.toggle("on", b.dataset.b === C.board));
    $$("#sortSeg button").forEach((b) => b.classList.toggle("on", b.dataset.v === C.sort));
    const el = $("#posts");
    const guide = BOARD_GUIDE[C.board] ? `<div class="card board-guide">${BOARD_GUIDE[C.board]}</div>` : "";
    if (C.error && !C.posts.length) { el.innerHTML = guide + `<div class="empty">${esc(C.error)}</div>`; return; }
    if (!C.posts.length) {
      el.innerHTML = guide + `<div class="empty">${C.loading ? "불러오는 중…" : C.board === "fav" ? "즐겨찾기한 글이 없습니다. 글을 열고 [☆ 즐겨찾기]를 누르면 여기 모입니다." : "글이 없습니다."}</div>`;
      return;
    }
    const nread = nState().nread;
    el.innerHTML = guide + C.posts.map((p) => {
      const nNew = N.byPost[p.id] || 0, newBug = N.bugs.has(p.id), newNotice = p.pinned && !nread[p.id];
      const unread = (newNotice ? `<span class="tag unread notice">새 공지</span>` : "")
        + (nNew ? `<span class="tag unread">새 ${p.board === "qna" ? "답변" : "댓글"} ${nNew}</span>` : "") + (newBug ? `<span class="tag unread">${p.board === "idea" ? "새 건의" : "새 신고"}</span>` : "");
      return `<article class="post ${newNotice ? "unread-notice" : nNew || newBug ? "unread" : ""}" data-post="${esc(p.id)}">
        <div class="p-top">${favOn(p.id) ? `<span class="tag fav">★</span>` : ""}${unread}${tagsOf(p, newNotice)}${p.item_name ? `<b class="p-item">${esc(p.item_name)}</b>` : ""}${p.image_count ? `<span class="tag">사진 ${p.image_count}</span>` : ""}</div>
        <div class="p-title">${esc(p.title)}</div>
        ${p.board !== "build" && p.body ? `<div class="p-ex">${esc(p.body.slice(0, 120))}</div>` : ""}
        <div class="p-foot">${authorLine(p)}${p.mine ? ` <span class="tag">나</span>` : ""} · ${isoAgo(p.created_at)}
          <span class="sp"></span><span class="${p.liked ? "liked" : ""}">♥ ${p.likes}</span><span>💬 ${p.comment_count}</span></div>
      </article>`;
    }).join("") + (C.more ? `<div class="more"><button class="btn" type="button" data-act="more-posts">더 보기</button></div>` : "");
  }
  async function modsData() {
    if (!C.mods) C.mods = await (await fetch("data/mods.json")).json();
    return C.mods;
  }
  function buildHtml(p, md) {
    const mods = p.mods || [];
    if (!mods.length && !(p.arcanes || []).length) return "";
    const top = ["aura", "stance", "exilus"];
    const label = { aura: "오라", stance: "스탠스", exilus: "엑실러스" };
    const sorted = [...mods].sort((a, b) => {
      const ka = top.includes(a.s) ? top.indexOf(a.s) - 10 : Number(a.s ?? 99), kb = top.includes(b.s) ? top.indexOf(b.s) - 10 : Number(b.s ?? 99);
      return ka - kb;
    });
    const cell = (m) => {
      const d = md.mods[m.n] || [m.n, "", ""];
      return `<div class="mcell ${top.includes(m.s) ? "top" : ""}"><div class="mc-head"><span class="pol">${esc(POL[m.sp] || POL[d[1]] || "")}</span>${top.includes(m.s) ? `<span class="fine">${label[m.s]}</span>` : ""}</div>
        <b>${esc(d[0])}</b>${m.r != null ? `<span class="fine">랭크 ${m.r}</span>` : ""}</div>`;
    };
    const arcs = (p.arcanes || []).map((a) => `<div class="mcell arc"><span class="fine">아케인</span><b>${esc((md.arcanes[a.n] || [a.n])[0])}</b></div>`).join("");
    const colors = Object.fromEntries((md.shards?.colors || []).map((c) => [c.id, c]));
    const shards = (p.shards || []).map((s) => {
      const c = colors[s.c] || {};
      const st = (md.shards?.stats?.[s.c] || []).find((x) => x.id === s.s);
      return `<span class="shard"><i style="--c:${esc(c.hex || "#888")}"></i>${esc(st?.name || c.name || "")} ${esc(st?.v?.[s.t ? 1 : 0] || "")}${s.t ? " (타우포지드)" : ""}</span>`;
    }).join("");
    return `<h3>모드 ${mods.length}개${p.forma ? ` · 포르마 ${p.forma}` : ""}</h3><div class="mgrid">${sorted.map(cell).join("")}${arcs}</div>
      ${rvViewHtml(mods.find((m) => isRiven(m) && m.rv)?.rv, RV_ATTRS)}
      ${shards ? `<h3>집정관 샤드</h3><div class="shards">${shards}</div>` : ""}`;
  }
  async function openPost(id) {
    $("#sheetBody").innerHTML = `<div class="empty">불러오는 중…</div>`;
    $("#sheet").dataset.post = id;
    delete $("#sheet").dataset.key;
    delete $("#sheet").dataset.notify;
    showSheet(true);
    try {
      await loadTags();
      const rows = await rest("posts", { select: POST_COLS, id: "eq." + id });
      if (!rows.length) { $("#sheetBody").innerHTML = `<div class="empty">지워진 글입니다.</div>`; return; }
      const p = rows[0];
      const me = await myId();
      const [imgs, comments, liked, files, edits] = await Promise.all([
        p.image_count ? rest("post_images", { select: "idx,mime,data", post_id: "eq." + id, order: "idx.asc" }) : [],
        rest("post_comments", { select: COMMENT_COLS + ",parent_id", post_id: "eq." + id, order: "created_at.asc", limit: "500" })  // 대댓글 (설정 v18)
          .catch(() => rest("post_comments", { select: COMMENT_COLS, post_id: "eq." + id, order: "created_at.asc", limit: "500" })),
        me ? rest("post_likes", { select: "post_id", voter_id: "eq." + me, post_id: "eq." + id }) : [],
        p.file_count ? rest("post_files", { select: "idx,name", post_id: "eq." + id, order: "idx.asc" }) : [],
        rest("post_edits", { select: EDIT_COLS, post_id: "eq." + id, order: "created_at.asc", limit: "50" }).catch(() => []),  // 서버 설정 v10 전이면 없음
        C.admin === null && LOGIN ? rpc("wf_whoami", { p_secret: LOGIN.secret }).then((r) => { C.admin = !!r?.admin; }).catch(() => {}) : null,
      ]);
      p.images = imgs.map((i) => `data:${i.mime};base64,${i.data}`);
      p.liked = liked.length > 0;
      p.mine = p.author_id === me;
      comments.forEach((c) => { c.mine = c.author_id === me; });
      p.pairs = p.board === "build" ? await loadPairs(id, me) : [];
      C.cur = { post: p, comments, files, edits };
      C.pick = { open: false, q: "", rows: null, seq: 0 };
      nSaw(p, comments, edits);
      const md = p.board === "build" ? await modsData().catch(() => null) : null;
      if (p.board === "build" && (p.mods || []).some((m) => isRiven(m) && m.rv)) await rvAttrs();  // 리벤 추천 옵션 이름
      renderPost(md);
      const rel = p.board === "build" ? relatedOf(p.item_key) : null;  // 워프레임 ↔ 익절 무기 빌드
      if (rel) {
        const rows = await relPosts(rel.keys, 5).catch(() => null);
        if (C.cur?.post?.id !== id) return;
        C.cur.related = { ...rel, rows };
        const el = $("#pRelated");
        if (el) el.outerHTML = relatedPostHtml();
        if (C.pick.open && !C.pick.q) pickSearch("");
      }
    } catch (e) {
      $("#sheetBody").innerHTML = `<div class="empty">${esc(e.message)}</div>`;
    }
  }
  function renderPost(md) {
    const { post: p, comments, files, edits = [] } = C.cur;
    const canDel = p.mine || C.admin;
    const owner = ["qna", "give", "bug"].includes(p.board) && (p.mine || C.admin);
    const solveText = p.board === "give" ? (p.solved ? "다시 나눔 중으로" : "나눔 완료로") : p.solved ? (p.board === "bug" ? "처리 전으로" : "해결 안 됨으로") : "해결됨으로";
    const when = (iso) => new Date(iso).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
    const history = edits.length ? `<details class="p-edits"${edits.some((e) => e.by_admin) ? " open" : ""}><summary>수정 기록 ${edits.length}</summary>
      <ul>${edits.slice().reverse().map((e) => `<li><time>${esc(when(e.created_at))}</time>
        <b>${esc(e.editor)}</b>${e.by_admin ? ` <span class="tag pin">관리자</span>` : ""} · ${esc(editText(e.changes))}</li>`).join("")}</ul></details>` : "";
    $("#sheetBody").innerHTML = `
      <div class="sh-row"><div class="p-top">${tagsOf(p)}${p.item_name ? `<b class="p-item">${esc(p.item_name)}</b>` : ""}</div>
        <button class="close" type="button" data-act="close" aria-label="닫기">×</button></div>
      <h2 class="p-h">${esc(p.title)}</h2>
      <div class="p-foot">${authorLine(p)} · ${isoAgo(p.created_at)}</div>
      <div class="p-acts"><button type="button" class="btn small ${p.liked ? "liked" : ""}" data-act="like">♥ 추천 ${p.likes}</button>
        <button type="button" class="btn small ${favOn(p.id) ? "faved" : ""}" data-act="fav">${favOn(p.id) ? "★ 즐겨찾기 해제" : "☆ 즐겨찾기"}</button>
        ${owner ? `<button type="button" class="btn small" data-act="solve">${solveText}</button>` : ""}
        <span class="sp"></span>${p.mine || C.admin ? `<button type="button" class="btn small" data-act="edit-post">수정</button>` : ""}
        ${canDel ? `<button type="button" class="btn small danger" data-act="del-post">지우기</button>` : ""}</div>
      ${pairsPostHtml()}
      ${p.images.length ? `<div class="p-imgs">${p.images.map((src, i) => `<img src="${src}" alt="사진 ${i + 1}" data-zoom loading="lazy">`).join("")}</div>` : ""}
      ${p.board === "build" && md ? buildHtml(p, md) : ""}
      ${p.body ? `<div class="p-body">${withTags(p.body)}</div>` : ""}
      ${files.length ? `<h3>첨부 기록 ${files.length}개</h3><div class="dbox fine">${files.map((f) => esc(f.name)).join(" · ")}<br>기록 파일은 PC 프로그램에서 받을 수 있습니다.</div>` : ""}
      ${p.link ? `<div class="links"><a class="btn small" href="${esc(p.link)}" target="_blank" rel="noopener">참고 링크 ↗</a></div>` : ""}
      ${p.board === "build" ? relatedPostHtml() : ""}
      ${history}
      <h3>${p.board === "qna" ? "답변" : "댓글"} ${comments.length}</h3>
      <div class="cmts">${cmtsHtml(p, comments, owner) || `<div class="fine">아직 ${p.board === "qna" ? "답변" : "댓글"}이 없습니다.</div>`}</div>
      <form class="cmt-form" id="cmtForm"><textarea name="body" rows="2" maxlength="2000" placeholder="${p.board === "qna" ? "답변 남기기" : "댓글 남기기"} (@로 사람 태그)"></textarea>
        <button class="btn primary" type="submit">작성</button></form>`;
  }
  // 같이 쓰는 빌드 (설정 v17 post_pairs, PC builds.js pairsHtml 와 같게): 글쓴이가 직접 이어 둔 빌드. 양쪽 글 위쪽에 보임.
  //  둘 중 하나는 내 빌드여야 이을 수 있음 (관리자는 아무 글이나) → 남의 글에서는 내 빌드만 고를 수 있게
  async function loadPairs(id, me) {
    let rows;
    try {
      rows = await rest("post_pairs", { select: "a,b", or: `(a.eq.${id},b.eq.${id})`, limit: "50" });
    } catch { return null; }  // 설정 v17 전 서버
    const ids = [...new Set(rows.map((r) => (r.a === id ? r.b : r.a)))];
    if (!ids.length) return [];
    const posts = await rest("posts", { select: POST_COLS, id: `in.(${ids.join(",")})`, order: "likes.desc,created_at.desc" }).catch(() => []);
    posts.forEach((x) => { x.mine = !!me && x.author_id === me; });
    return posts;
  }
  const ownsCur = () => !!(C.cur?.post?.mine || C.admin);
  const pairCardHtml = (x, attr = "data-open-post") => `<button type="button" class="rel-post" ${attr}="${esc(x.id)}">
      <span class="rp-t">${x.item_name ? `<span class="tag">${esc(x.item_name)}</span> ` : ""}${esc(x.title)}</span>
      <span class="fine">${esc(x.author)} · ${isoAgo(x.created_at)} · ♥ ${x.likes}</span></button>`;
  function pairsPostHtml() {
    const p = C.cur?.post;
    const list = p?.pairs;
    if (p?.board !== "build" || list == null || (!list.length && !LOGIN)) return `<div id="pPairs"></div>`;
    const pk = C.pick;
    return `<div id="pPairs" class="pairs"><h3>🔗 같이 쓰는 빌드${list.length ? ` ${list.length}` : ""}</h3>
      ${list.length ? `<div class="rel-posts">${list.map((x) => `<div class="pair-card">${pairCardHtml(x)}${ownsCur() || x.mine
        ? `<button type="button" class="pair-x" data-unpair="${esc(x.id)}" aria-label="같이 쓰기에서 빼기">×</button>` : ""}</div>`).join("")}</div>`
        : `<div class="fine">워프레임 빌드에 익절 무기·주무기 빌드처럼 같이 쓰는 빌드를 이어 두면 양쪽 글에 다 보입니다.</div>`}
      ${LOGIN && list.length < 8 ? `<button type="button" class="btn small" data-act="pair-open">${pk.open ? "닫기" : "+ 같이 쓰는 빌드 잇기"}</button>` : ""}
      ${pk.open ? `<div class="pair-pick"><input type="search" id="pairQ" value="${esc(pk.q)}" placeholder="${ownsCur() ? "빌드 이름·제목·글쓴이로 찾기" : "내 빌드 중에서 찾기"}" autocomplete="off">
        <div class="fine">${ownsCur() ? "" : "남의 글에는 <b>내 빌드</b>만 이을 수 있습니다. "}누르면 바로 이어집니다.</div>
        <div class="rel-posts" id="pairRes">${pickResHtml()}</div></div>` : ""}</div>`;
  }
  function pickResHtml() {
    const pk = C.pick;
    if (pk.rows == null) return `<div class="fine">불러오는 중…</div>`;
    const skip = new Set([C.cur.post.id, ...(C.cur.post.pairs || []).map((x) => x.id)]);
    const rows = pk.rows.filter((x) => !skip.has(x.id));
    return rows.length ? rows.map((x) => pairCardHtml(x, "data-pair")).join("") : `<div class="fine">${pk.q ? "찾는 빌드가 없습니다." : "고를 빌드가 없습니다. 이름으로 찾아보세요."}</div>`;
  }
  async function pickSearch(q) {
    const pk = C.pick;
    pk.q = q;
    const seq = ++pk.seq;
    const me = await myId();
    const w = String(q || "").replace(/[,()*:."'\\%]/g, " ").trim().split(/\s+/)[0].slice(0, 30);
    const params = { select: POST_COLS, board: "eq.build", order: "likes.desc,created_at.desc", limit: "20" };
    if (!ownsCur() || !w) params.author_id = "eq." + me;
    if (w) params.or = `(title.ilike.*${w}*,item_name.ilike.*${w}*,author.ilike.*${w}*)`;
    else params.order = "created_at.desc";
    let rows = await rest("posts", params).catch(() => []);
    if (!w && ownsCur()) {  // 처음: 워프레임 ↔ 익절 무기 빌드 + 내 빌드
      const seen = new Set();
      rows = [...(C.cur?.related?.rows || []), ...rows].filter((x) => !seen.has(x.id) && seen.add(x.id));
    }
    if (seq !== pk.seq) return;
    pk.rows = rows;
    const el = $("#pairRes");
    if (el) el.innerHTML = pickResHtml();
  }
  async function setPair(other, on) {
    const p = C.cur?.post;
    if (!p || !LOGIN) return;
    try {
      await rpc("wf_pair_posts", { p_secret: LOGIN.secret, p_a: p.id, p_b: other, p_on: on });
    } catch (e) {
      return toast(esc(e.missing ? "서버 설정이 아직 안 되었습니다. 만든 사람이 새 setup.sql(v17)을 실행해야 합니다." : e.message), "warn", 5000);
    }
    const pairs = await loadPairs(p.id, await myId());
    if (C.cur?.post?.id !== p.id) return;
    p.pairs = pairs ?? p.pairs;
    if (on) { C.pick.open = false; toast("같이 쓰는 빌드로 이었습니다. 저쪽 글에도 보입니다.", "ok"); }
    renderPost(C.mods);
  }
  // 대댓글 (설정 v18, PC builds.js 와 같게): 맨 위 댓글 아래에 답글을 모아서. parent_id 가 없으면(v17 이하 서버) 예전처럼 한 줄로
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
  async function tagNameList() {  // 최근에 글·댓글을 쓴 사람들 (사람마다 가장 최근 이름, 나는 빼고) — PC share.tag_people 과 같게
    if (!tagPeople.names || Date.now() - tagPeople.at > 300000) {
      try {
        const sel = { select: "author,author_id,created_at", order: "created_at.desc" };
        const [a, b] = await Promise.all([rest("posts", { ...sel, limit: "300" }), rest("post_comments", { ...sel, limit: "500" })]);
        const me = await myId(), seen = new Set(), out = [];
        const rows = [...a, ...b].sort((x, y) => (String(y.created_at) > String(x.created_at) ? 1 : String(y.created_at) < String(x.created_at) ? -1 : 0));
        for (const r of rows) {
          const n = String(r.author || "").trim();
          if (seen.has(r.author_id) || r.author_id === me) continue;
          seen.add(r.author_id);
          if (TAG_NAME.test(n) && !out.some((x) => x.toLowerCase() === n.toLowerCase())) out.push(n);
        }
        Object.assign(tagPeople, { names: out, at: Date.now() });
      } catch { /* 못 받으면 고르기만 안 뜸 */ }
    }
    return tagPeople.names || [];
  }
  function cmtsHtml(p, comments, owner) {
    const canReply = comments.some((c) => "parent_id" in c);
    const ids = new Set(comments.map((c) => c.id));
    const isTop = (c) => !c.parent_id || !ids.has(c.parent_id);
    const one = (c, reply) => `<div class="cmt ${c.accepted ? "accepted" : ""} ${reply ? "reply" : ""}" data-cmt="${esc(c.id)}" data-who="${esc(c.author)}">
        <div class="p-foot">${reply ? `<span class="re">↳</span> ` : ""}${authorLine(c)} · ${isoAgo(c.created_at)}${c.accepted ? ` <span class="tag ok">채택</span>` : ""}<span class="sp"></span>
          ${canReply && LOGIN ? `<button type="button" class="linkish" data-act="reply">답글</button>` : ""}
          ${owner && p.board === "qna" && !c.accepted && !reply ? `<button type="button" class="linkish" data-act="accept">채택</button>` : ""}
          ${c.mine || C.admin ? `<button type="button" class="linkish" data-act="del-cmt">지우기</button>` : ""}</div>
        <div class="c-body">${withTags(c.body)}</div></div>`;
    return comments.filter(isTop).map((t) => `<div class="cmt-thread" data-top="${esc(t.id)}">${one(t, false)}${
      comments.filter((c) => !isTop(c) && c.parent_id === t.id).map((c) => one(c, true)).join("")}</div>`).join("");
  }
  function openReply(btn) {  // 답글 칸: 맨 위 댓글 묶음 끝에. 답글에 답하면 앞에 '@이름'
    const c = btn.closest(".cmt"), th = btn.closest(".cmt-thread");
    $("#replyForm")?.remove();
    const f = document.createElement("form");
    f.className = "cmt-form reply-form";
    f.id = "replyForm";
    f.dataset.parent = th.dataset.top;
    f.innerHTML = `<textarea name="body" rows="2" maxlength="2000" placeholder="${esc(c.dataset.who)} 님에게 답글"></textarea>
      <button class="btn primary" type="submit">답글</button>`;
    th.appendChild(f);
    const ta = f.querySelector("textarea");
    if (c.classList.contains("reply")) ta.value = `@${c.dataset.who} `;
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
  }
  function relatedPostHtml() {
    const r0 = C.cur?.related;
    if (!r0) return `<div id="pRelated"></div>`;
    const paired = new Set((C.cur.post.pairs || []).map((x) => x.id));  // 같이 쓰는 빌드로 이어 둔 것은 위에 이미 보임
    const others = (r0.rows || []).filter((x) => x.id !== C.cur.post.id);
    if (others.length && others.every((x) => paired.has(x.id))) return `<div id="pRelated"></div>`;  // 다 위에 있음
    const r = { ...r0, rows: r0.rows && r0.rows.filter((x) => !paired.has(x.id)) };
    const none = r.rows && !others.length && (r.write || []).length
      ? `<div class="toggles">${r.write.map((x) => `<button type="button" class="btn small" data-act="rel-write" data-key="${esc(x.key)}">+ ${esc(x.ko)} 빌드 쓰기</button>`).join("")}</div>` : "";
    return `<div id="pRelated"><h3>${esc(r.title)}</h3>${r.rows ? relListHtml(r.rows, 5, r.keys.length > 1 || r.many ? null : r.keys[0], C.cur.post.id) : `<div class="dbox fine">불러오지 못했습니다.</div>`}${none}</div>`;
  }
  function author() {
    const s = S.data?.snapshot;
    if (!s?.name) { toast("게임 기록을 한 번 불러와야 글을 쓸 수 있습니다 (내 정보 → [게임 기록 불러오기], 닉네임·MR이 필요합니다).", "warn", 5000); return null; }
    return { name: s.name, mr: Math.max(0, Math.min(99, Number(s.mr) || 0)) };
  }
  async function postAct(act, btn) {
    const cur = C.cur;
    if (!cur) return;
    const p = cur.post;
    try {
      if (act === "like") {
        if (!author()) return;
        const r = await rpc("wf_toggle_like", { p_post_id: p.id, p_secret: LOGIN.secret });
        p.liked = !!r?.liked; p.likes = r?.likes ?? p.likes;
        const lp = C.posts.find((x) => x.id === p.id);
        if (lp) { lp.liked = p.liked; lp.likes = p.likes; }
        renderPost(C.mods);
        return;
      }
      if (act === "del-post") {
        if (!btn.dataset.armed) { btn.dataset.armed = "1"; btn.textContent = "한 번 더 누르면 지웁니다"; return; }
        await rpc("wf_delete_post", { p_id: p.id, p_secret: LOGIN.secret });
        showSheet(false);
        toast("글을 지웠습니다.", "ok");
        loadPosts(true);
        return;
      }
      if (act === "solve") {
        await rpc("wf_set_solved", { p_id: p.id, p_secret: LOGIN.secret, p_on: !p.solved, p_comment_id: null });
        const lp = C.posts.find((x) => x.id === p.id);
        if (lp) { lp.solved = !p.solved; renderPosts(); }  // 뒤쪽 목록 표시도 같이
        return openPost(p.id);
      }
      const cid = btn.closest("[data-cmt]")?.dataset.cmt;
      if (act === "accept" && cid) {
        await rpc("wf_set_solved", { p_id: p.id, p_secret: LOGIN.secret, p_on: true, p_comment_id: cid });
        return openPost(p.id);
      }
      if (act === "del-cmt" && cid) {
        if (!btn.dataset.armed) { btn.dataset.armed = "1"; btn.textContent = "한 번 더"; return; }
        await rpc("wf_delete_comment", { p_id: cid, p_secret: LOGIN.secret });
        return openPost(p.id);
      }
    } catch (e) {
      toast(esc(e.message), "warn", 5000);
    }
  }
  async function addComment(e) {
    e.preventDefault();
    const f = e.target;
    const body = f.body.value.trim();
    if (!body) return;
    const a = author();
    if (!a) return;
    const b = f.querySelector("button");
    b.disabled = true;
    try {
      const args = { p_post_id: C.cur.post.id, p_secret: LOGIN.secret, p_author: a.name, p_mr: a.mr, p_body: body.slice(0, 2000) };
      if (f.dataset.parent) {  // 답글 (설정 v18)
        await rpc("wf_add_reply", { ...args, p_parent: f.dataset.parent }).catch((err) => {
          throw err.missing ? new Error("서버 설정이 아직 안 되었습니다. 만든 사람이 새 setup.sql(v18)을 실행해야 답글을 달 수 있습니다.") : err;
        });
      } else await rpc("wf_add_comment", args);
      const lp = C.posts.find((x) => x.id === C.cur.post.id);
      if (lp) lp.comment_count++;
      await openPost(C.cur.post.id);
    } catch (err) {
      toast(esc(err.message), "warn", 5000);
    } finally {
      b.disabled = false;
    }
  }
  // 글쓰기: 사진은 휴대폰에서 줄여서 (가로 1600, JPEG). 자를 때는 줄이기 전 원본(C.srcs)에서 잘라 흐려지지 않게
  const loadImg = (src) => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
  function encodeJpeg(img, sx = 0, sy = 0, sw = img.naturalWidth, sh = img.naturalHeight) {
    for (const [w, q] of [[1600, 0.82], [1600, 0.7], [1280, 0.7], [1024, 0.65]]) {
      const sc = Math.min(1, w / sw);
      const c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(sw * sc));
      c.height = Math.max(1, Math.round(sh * sc));
      c.getContext("2d").drawImage(img, sx, sy, sw, sh, 0, 0, c.width, c.height);
      const d = c.toDataURL("image/jpeg", q);
      if (d.length - d.indexOf(",") - 1 <= 680000) return d;
    }
    return null;
  }
  async function shrink(file) {
    const url = URL.createObjectURL(file);
    try {
      return encodeJpeg(await loadImg(url));
    } catch { return null; } finally { URL.revokeObjectURL(url); }
  }
  function renderWriterImgs() {
    $("#writeImgN").textContent = `${C.imgs.length}/4`;
    $("#writeImgs").innerHTML = C.imgs.map((src, i) => `<div class="w-img"><img src="${src}" alt="사진 ${i + 1}" data-crop-i="${i}">
      <button type="button" data-rmimg="${i}" aria-label="빼기">×</button><button type="button" class="w-crop" data-crop-i="${i}">자르기</button></div>`).join("");
  }

  // ------------------------------------------------------------------ 사진 자르기 (글쓰기 사진의 [자르기])
  // 자를 영역은 사진 크기에 대한 비율 {x, y, w, h} (0~1). 모서리·변을 끌면 크기, 안쪽을 끌면 위치.
  const CR = { i: -1, box: null, drag: null, url: "" };
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  async function openCrop(i) {
    if (!C.imgs[i]) return;
    const file = C.srcs[i];
    CR.url = file ? URL.createObjectURL(file) : "";
    CR.i = i;
    CR.box = { x: 0, y: 0, w: 1, h: 1 };
    try {
      await loadImg($("#cropImg").src = CR.url || C.imgs[i]);
    } catch {
      toast("사진을 읽지 못했습니다.", "warn");
      closeCrop();
      return;
    }
    $("#cropper").hidden = false;
    renderCrop();
  }
  function renderCrop() {
    const b = CR.box;
    const pos = { left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` };
    Object.assign($("#cropBox").style, pos);  // 바깥 어둡게 (사진 안에서만)
    Object.assign($("#cropFrame").style, pos);  // 테두리·손잡이 (사진 밖으로 나와도 잡히게)
    const img = $("#cropImg");
    $("#cropSize").textContent = img.naturalWidth ? `${Math.round(b.w * img.naturalWidth)} × ${Math.round(b.h * img.naturalHeight)}` : "";
  }
  function closeCrop() {
    $("#cropper").hidden = true;
    if (CR.url) URL.revokeObjectURL(CR.url);
    Object.assign(CR, { i: -1, drag: null, url: "" });
  }
  function applyCrop() {
    const img = $("#cropImg"), b = CR.box, W = img.naturalWidth, H = img.naturalHeight;
    if (CR.i < 0 || !W) return closeCrop();
    if (b.x <= 0.001 && b.y <= 0.001 && b.w >= 0.999 && b.h >= 0.999) return closeCrop();  // 안 자름
    const sx = Math.round(b.x * W), sy = Math.round(b.y * H);
    const d = encodeJpeg(img, sx, sy, Math.max(1, Math.min(W - sx, Math.round(b.w * W))), Math.max(1, Math.min(H - sy, Math.round(b.h * H))));
    if (!d) toast("사진을 자르지 못했습니다.", "warn");
    else {
      C.imgs[CR.i] = d;
      C.srcs[CR.i] = null;  // 다시 자르면 자른 사진에서
      WR.imgsChanged = true;
      renderWriterImgs();
    }
    return closeCrop();
  }
  function cropDown(e) {
    const h = e.target.closest("[data-h]")?.dataset.h || (e.target.closest("#cropFrame") ? "move" : null);
    if (!h || CR.i < 0) return;
    e.preventDefault();
    const r = $("#cropImg").getBoundingClientRect();
    CR.drag = { h, x0: e.clientX, y0: e.clientY, b0: { ...CR.box }, rw: r.width, rh: r.height };
    $("#cropStage").setPointerCapture?.(e.pointerId);
  }
  function cropMove(e) {
    const d = CR.drag;
    if (!d) return;
    e.preventDefault();
    const dx = (e.clientX - d.x0) / d.rw, dy = (e.clientY - d.y0) / d.rh, b0 = d.b0, MIN = 0.06;
    let { x, y, w, h } = b0;
    if (d.h === "move") {
      x = clamp(b0.x + dx, 0, 1 - b0.w);
      y = clamp(b0.y + dy, 0, 1 - b0.h);
    } else {
      if (d.h.includes("w")) { x = clamp(b0.x + dx, 0, b0.x + b0.w - MIN); w = b0.x + b0.w - x; }
      if (d.h.includes("e")) w = clamp(b0.w + dx, MIN, 1 - b0.x);
      if (d.h.includes("n")) { y = clamp(b0.y + dy, 0, b0.y + b0.h - MIN); h = b0.y + b0.h - y; }
      if (d.h.includes("s")) h = clamp(b0.h + dy, MIN, 1 - b0.y);
    }
    CR.box = { x, y, w, h };
    renderCrop();
  }
  // ------------------------------------------------------------------ 빌드 글쓰기 (PC builds.js 와 같은 칸 규칙, 같은 저장 모양)
  // 글의 mods = [{n: 영문 이름, s: 칸("aura"|"stance"|"exilus"|0~7, 동반자 0~9), r: 랭크, sp: 칸 극성}], arcanes = [{n}], shards = [{c, s, t}]
  const BSLOT_KO = { warframe: "워프레임", primary: "주무기", secondary: "보조무기", melee: "근접무기",
    companion: "동반자", companion_weapon: "동반자 무기", archwing: "아크윙", archweapon: "아크건", archmelee: "아크 근접" };
  const POL_KO = { "": "극성 없음", mad: "마두라이 (V)", vaz: "바자린 (D)", nar: "나라몬 (—)", zen: "제누릭 (Z)", una: "우나이루 (Ω)",
    pen: "펜자가 (Y)", umb: "움브라 (U)", any: "만능 (✱)" };
  const SLOT_POLS = ["", "mad", "vaz", "nar", "zen", "una", "pen", "umb", "any"];
  const NORMAL = ["0", "1", "2", "3", "4", "5", "6", "7"];
  const NORMAL10 = [...NORMAL, "8", "9"];
  // 동반자·아크(서버 설정 v11): 오라·엑실러스·아케인 없이 일반 칸만 (동반자 10칸, 나머지 8칸) — PC builds.js 와 같음
  const PLAIN = new Set(["companion", "companion_weapon", "archwing", "archweapon", "archmelee"]);
  const normalKeys = (sl) => (sl === "companion" ? NORMAL10 : NORMAL);
  const SLOT_NAME = { aura: "오라", stance: "스탠스", exilus: "엑실러스" };
  const WR = { id: null, board: "qna", item: null, slots: {}, pol: {}, extra: [], arcs: [], shards: [], reactor: true, active: null,
    imgsChanged: false, link: "" };
  let MS = null;  // 빌드 글쓰기용 모드 목록 {mods, arcanes, shards, byN, arcN}
  async function modSet() {
    if (!MS) {
      const r = await fetch("data/modset.json");
      if (!r.ok) throw new Error("모드 목록을 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.");
      const d = await r.json();
      // 리벤 모드: 무기마다 옵션·수용량이 달라서 하나로 (PC share.mod_data 와 같음)
      if (!d.mods.some((m) => m.n === "Riven Mod")) {
        d.mods.push({ n: "Riven Mod", k: "리벤 모드", g: "riven", r: "riven", p: "", m: 8, d: 10, s: "무기마다 옵션이 다른 리벤 모드 (수용량은 대략 18로 계산합니다)" });
      }
      MS = { ...d, byN: new Map(d.mods.map((m) => [m.n, m])), arcN: new Map(d.arcanes.map((a) => [a.n, a])) };
    }
    return MS;
  }
  const modBy = (n) => MS?.byN.get(n);
  const arcBy = (n) => MS?.arcN.get(n);
  // 칸 모양(kind): 보통은 글의 slot. 익절 근접 무기(스탠스 칸 없음)는 "melee-x" (PC builds.js 의 kindOf 와 같음)
  const topKind = (sl) => (sl === "warframe" ? "aura" : sl === "melee" ? "stance" : null);
  const kindOf = (slot, key) => (slot === "melee" && BYKEY[key]?.s === "exalted" && !BYKEY[key].st ? "melee-x" : slot);
  const arcCount = (sl) => (PLAIN.has(sl) ? 0 : sl === "warframe" ? 2 : 1);
  const slotKeys = (sl) => (PLAIN.has(sl) ? normalKeys(sl) : [...(topKind(sl) ? [topKind(sl)] : []), "exilus", ...NORMAL]);
  const slotLabel = (k) => (k.startsWith("arc") ? "아케인" : SLOT_NAME[k] || `${Number(k) + 1}번 칸`);
  function fits(k, d) {  // 이 칸에 이 모드를 넣을 수 있나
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
  async function rvAttrs() {  // 리벤 옵션 이름·종류 (리벤 시세와 같은 data/riven_attrs.json)
    if (!RV_ATTRS) RV_ATTRS = await fetch("data/riven_attrs.json").then((x) => x.json()).catch(() => ({})) || {};
    return RV_ATTRS;
  }
  function toSlots(mods, sl) {  // 글의 mods → 칸. 예전 글(칸 정보 없음)은 오라·스탠스는 맨 위, 나머지는 차례대로
    const keys = slotKeys(sl), top = topKind(sl);
    const slots = {}, pol = {}, extra = [], rest = [];
    for (const m of mods || []) {
      const k = m.s === undefined || m.s === null ? null : String(m.s);
      if (k !== null && keys.includes(k) && !slots[k]) {
        slots[k] = { n: m.n, r: m.r, ...(m.rv ? { rv: m.rv } : {}) };
        if (m.sp) pol[k] = m.sp;
      } else rest.push(m);
    }
    for (const m of rest) {
      const d = modBy(m.n);
      let k = null;
      if (top && d && fits(top, d) && !slots[top]) k = top;
      else if (!(d?.a || d?.g === "stance")) k = normalKeys(sl).find((x) => !slots[x]) || (!PLAIN.has(sl) && !slots.exilus && d?.x ? "exilus" : null);
      if (k) { slots[k] = { n: m.n, r: m.r, ...(m.rv ? { rv: m.rv } : {}) }; if (m.sp) pol[k] = m.sp; } else extra.push(m);
    }
    return { slots, pol, extra };
  }
  function fromSlots(slots, pol, sl) {
    return slotKeys(sl).filter((k) => slots[k]).map((k) => {
      const e = { n: slots[k].n, s: /^\d$/.test(k) ? Number(k) : k };
      if (slots[k].r !== undefined && slots[k].r !== null) e.r = Math.max(0, Math.min(10, Math.floor(Number(slots[k].r) || 0)));
      if (pol[k]) e.sp = pol[k];
      const rv = isRiven(slots[k]) ? rvTidy(slots[k].rv) : null;
      if (rv) e.rv = rv;  // 리벤 추천 옵션
      return e;
    });
  }
  // 모드 하나의 소모량 (+ 칸 극성). 오라·스탠스는 수용량을 늘려 줌 (gain)
  //  극성이 맞으면 소모 절반(올림)·늘려 주는 양 2배, 안 맞으면 소모 +25%·늘려 주는 양 −25% (반올림)
  function drain(entry, slotPol) {
    const d = modBy(entry.n);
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
  function capacity(slots, pol, sl, reactor, maxRank) {  // 수용량 = 최대 랭크 × (리액터·카탈리스트면 2)
    let total = (reactor ? 2 : 1) * (maxRank || 30), used = 0, known = true;
    for (const k of slotKeys(sl)) {
      if (!slots[k]) continue;
      const x = drain(slots[k], pol[k]);
      if (!x) { known = false; continue; }
      if (x.gain !== undefined) total += x.gain; else used += x.cost;
    }
    return { total, used, left: total - used, known };
  }
  const exSlot = (g) => (g === "archgun" ? "archweapon" : g);  // 익절 무기 모드 종류 → 글 slot (알퀘벡스 = 아크건 모드)
  const itemInfo = (it) => (it.s === "exalted"  // 익절 무기: 글의 slot 은 모드 종류, 수용량은 워프레임 랭크(30)
    ? { key: it.k, name: it.ko || it.en, slot: exSlot(it.g), kind: kindOf(exSlot(it.g), it.k), en: it.en, wtype: it.w || "", maxRank: 30,
      exalted: true, stance: !!it.st, frame: it.fr?.[1] || "" }
    : ((sl) => ({ key: it.k, name: it.ko || it.en, slot: sl, kind: sl, en: it.en, wtype: it.w || "",
      maxRank: (it.s === "warframe" ? it.b?.mx : it.mx) || 30 }))(it.s === "archweapon" && it.w === "아크 근접" ? "archmelee" : it.s));  // 아크 근접은 모드가 달라서 따로
  function modGroups(it) {
    if (it.exalted) return it.slot === "melee" ? (it.stance ? ["melee", "stance"] : ["melee"]) : it.slot === "archweapon" ? ["archgun"] : [it.slot];  // 리벤 없음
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
  function clearBuild() {
    Object.assign(WR, { slots: {}, pol: {}, extra: [], arcs: [], shards: [], active: null });
  }

  function renderWriter() {
    const isBuild = WR.board === "build";
    $$("#writeBoard button").forEach((b) => {
      b.classList.toggle("on", b.dataset.b === WR.board);
      b.disabled = !!WR.id && b.dataset.b !== WR.board;  // 올린 뒤에는 게시판을 못 바꿈
    });
    $("#wBuild").hidden = !isBuild;
    $("#wBodyLabel").textContent = isBuild ? "설명" : "내용";
    const f = $("#writeForm");
    f.title.placeholder = isBuild ? "예: 스포어 강철의 길 빌드" : WR.board === "qna" ? "예: 쿠바 빨리 모으는 법?"
      : WR.board === "bug" ? "예: 휴대폰에서 숙제 체크가 안 맞습니다" : WR.board === "give" ? "예: 쿠바 브라모 리벤 나눔합니다"
      : WR.board === "idea" ? "예: 숙제 목록에 서킷도 넣어 주세요" : WR.board === "free" ? "예: 오늘 리벤 대박 났습니다"
      : "예: 집정관 사냥 빠르게 도는 법";
    f.body.placeholder = isBuild ? "어떻게 쓰는지, 어디서 쓰기 좋은지, 대체 모드 등"
      : WR.board === "qna" ? "궁금한 걸 자세히 적어 주세요. 답이 달리면 '채택'할 수 있습니다."
      : WR.board === "bug" ? "무엇을 하다가 어떻게 이상했는지 적어 주세요. 화면 캡처도 넣어 주면 좋습니다."
      : WR.board === "give" ? "나눔할 것, 개수, 받는 방법(게임 닉네임 등)을 적어 주세요. 다 나눴으면 글에서 '나눔 완료'를 눌러 주세요."
      : WR.board === "idea" ? "필요한 기능, 추가했으면 하는 것, 불편한 점을 적어 주세요." : WR.board === "free" ? "자유롭게 적어 주세요."
      : "파밍 루트, 공략 순서, 알아 두면 좋은 것";
    $("#wNote").textContent = isBuild ? "게임 화면에서 모드 읽기는 PC 프로그램에서만 됩니다. 여기서 쓴 글은 PC 커뮤니티에도 그대로 보입니다."
      : "여기서 쓴 글은 PC 커뮤니티에도 그대로 보입니다.";
    if (isBuild) renderBuild();
  }
  function msCell(k) {
    const e = WR.slots[k], p = WR.pol[k] || "", d = e ? modBy(e.n) : null;
    const isTop = k === "aura" || k === "stance";
    const cls = `ms${isTop ? " top" : ""}${k === "exilus" ? " exi" : ""} ${e ? "filled" : "empty"}`;
    const pol = `<span class="ms-pol ${p ? "on" : ""}">${POL[p] || ""}</span>`;
    if (!e) return `<button type="button" class="${cls}" data-ms="${k}">${pol}<span class="ms-n">+ ${slotLabel(k)}</span></button>`;
    const x = drain(e, p);
    const num = x ? (x.gain !== undefined ? `+${x.gain}` : `${x.cost}`) : "";
    const r = e.r ?? d?.m;
    return `<button type="button" class="${cls}" data-ms="${k}">${pol}<span class="ms-c ${x?.state || ""}">${num}</span>
      <span class="ms-n">${esc(d ? d.k : e.n)}</span><span class="ms-s">${isTop || k === "exilus" ? `${slotLabel(k)} · ` : ""}랭크 ${r ?? "?"}</span></button>`;
  }
  function arcCell(i) {
    const a = WR.arcs[i], d = a ? arcBy(a.n) : null;
    return `<button type="button" class="ms arc ${a ? "filled" : "empty"}" data-ms="arc${i}">${a
      ? `<span class="ms-n">${esc(d ? d.k : a.n)}</span><span class="ms-s">아케인</span>` : `<span class="ms-n">+ 아케인</span>`}</button>`;
  }
  function renderBuild() {
    const it = WR.item;
    $("#wItem").innerHTML = it ? `<div class="w-item"><span class="tag">${it.exalted ? `익절 · ${esc(it.frame)}` : BSLOT_KO[it.slot] || ""}</span><b>${esc(it.name)}</b>
      ${WR.id ? "" : `<button type="button" class="linkish" data-w="item-clear">바꾸기</button>`}</div>` : "";
    $("#wItemFind").hidden = !!it;
    $("#wModsField").hidden = !it;
    $("#wShardField").hidden = it?.slot !== "warframe";
    if (!it) return;
    if (!MS) { $("#wSlots").innerHTML = `<div class="fine">모드 목록을 불러오는 중…</div>`; $("#wCap").innerHTML = ""; return; }
    const keys = slotKeys(it.kind);
    $("#wModN").textContent = `${keys.filter((k) => WR.slots[k]).length}/${keys.length}`;
    const top = topKind(it.kind), n = arcCount(it.kind);
    const spacer = `<div class="ms spacer" aria-hidden="true"></div>`;
    $("#wSlots").innerHTML = PLAIN.has(it.kind) ? normalKeys(it.kind).map(msCell).join("")
      : [top ? msCell(top) : spacer, msCell("exilus"), ...[0, 1].map((i) => (i < n ? arcCell(i) : spacer)), ...NORMAL.map(msCell)].join("");
    const cap = capacity(WR.slots, WR.pol, it.kind, WR.reactor, it.maxRank);
    const over = cap.left < 0;
    $("#wCap").innerHTML = `<div class="w-cap"><span>수용량 <b class="${over ? "over" : ""}">${cap.left}</b> / ${cap.total}
        ${over ? `<b class="over">${-cap.left} 넘침</b>` : "남음"}${cap.known ? "" : ` <span class="fine">(소모량 모르는 모드 있음)</span>`}</span>
      <label class="w-check"><input type="checkbox" id="wReactor" ${WR.reactor ? "checked" : ""}> 리액터·카탈리스트</label></div>
      <div class="bar ${over ? "over" : ""}"><i style="width:${Math.max(0, Math.min(100, (cap.used / Math.max(cap.total, 1)) * 100))}%"></i></div>`;
    $("#wHowto").innerHTML = WR.extra.length
      ? `<span class="warn-t">예전에 올린 모드 중 ${WR.extra.map((m) => esc(modBy(m.n)?.k || m.n)).join(", ")}: 칸이 모자라 저장할 때 빠집니다.</span>`
      : "칸을 누르면 그 칸에 맞는 모드만 보입니다. 극성(포르마)·랭크도 거기서 바꿉니다.";
    const rk = keys.find((k) => isRiven(WR.slots[k]));  // 리벤 모드를 넣으면 추천 옵션 고르기
    $("#wRiven").hidden = !rk;
    $("#wRiven").innerHTML = rk ? rvEditHtml(WR.slots[rk].rv, RV_ATTRS, rivenType(petMelee(it) ? "melee" : it.slot, it.wtype)) : "";
    if (rk && !RV_ATTRS) rvAttrs().then(() => { if (WR.item === it) renderBuild(); });
    if (it.slot === "warframe") renderShards();
  }
  function renderShards() {
    const colors = MS.shards.colors;
    $("#wShards").innerHTML = [0, 1, 2, 3, 4].map((i) => {
      const s = WR.shards[i] || {};
      const stats = MS.shards.stats[s.c] || [];
      const hex = colors.find((c) => c.id === s.c)?.hex;
      return `<div class="w-shard"><i class="sdot" style="--c:${hex ? esc(hex) : "transparent"}"></i>
        <select data-sc="${i}" aria-label="샤드 ${i + 1} 색"><option value="">비어 있음</option>${colors.map((c) => `<option value="${esc(c.id)}" ${c.id === s.c ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
        <label class="w-check"><input type="checkbox" data-st="${i}" ${s.t ? "checked" : ""} ${s.c ? "" : "disabled"}> 타우포지드</label>
        <select class="w-stat" data-ss="${i}" aria-label="샤드 ${i + 1} 효과" ${s.c ? "" : "disabled hidden"}>${stats.map((x) => `<option value="${esc(x.id)}" ${x.id === s.s ? "selected" : ""}>${esc(x.name)} ${esc(x.v[s.t ? 1 : 0])}</option>`).join("")}</select></div>`;
    }).join("");
  }
  // 빌드 대상: 워프레임·주무기·보조무기·근접무기·동반자·동반자 무기·아크윙·아크건·아크 근접 + 모드를 끼는 익절 무기. 종류·유형 드롭다운으로 추리고, 워프레임 이름으로도 찾음
  const buildable = (it) => BSLOT_KO[it.s] || (it.s === "exalted" && it.g);
  function renderItemFilters() {
    const sel = $("#wItemType"), slot = $("#wItemSlot").value;
    const types = [...new Set(ITEMS.filter((it) => buildable(it) && it.s !== "warframe" && (!slot || it.s === slot)).map((it) => it.w).filter(Boolean))]
      .sort((a, b) => a.localeCompare(b, "ko"));
    const keep = types.includes(sel.value) ? sel.value : "";
    sel.innerHTML = `<option value="">유형: 전체</option>${types.map((t) => `<option ${t === keep ? "selected" : ""}>${esc(t)}</option>`).join("")}`;
    sel.disabled = slot === "warframe" || !types.length;
  }
  function searchItems(text) {
    const q = norm(text), slot = $("#wItemSlot").value, type = $("#wItemType").value;
    const list = $("#wItemList");
    list.hidden = !q && !slot && !type;
    if (list.hidden) return;
    let rows = ITEMS.filter((it) => buildable(it) && (!slot || it.s === slot) && (!type || it.w === type) && (!q || hitName(it, q)));
    if (!q) rows = [...rows].sort((a, b) => a.ko.localeCompare(b.ko, "ko"));
    const label = (it) => (it.s === "exalted" ? `익절 · ${it.fr?.[1] || ""}` : it.s === "archweapon" && it.w === "아크 근접" ? BSLOT_KO.archmelee : BSLOT_KO[it.s]);
    list.innerHTML = rows.slice(0, 60).map((it) => `<button type="button" class="w-row" data-witem="${esc(it.k)}"><b>${esc(it.ko || it.en)}</b>
      <span>${esc(it.en)} · ${esc(label(it))}${it.w && it.s !== "warframe" ? ` · ${esc(it.w)}` : ""}</span></button>`).join("")
      + (rows.length > 60 ? `<div class="fine w-empty">${rows.length - 60}개 더 있습니다. 이름이나 유형으로 더 추려 주세요.</div>` : "")
      || `<div class="fine w-empty">찾는 것이 없습니다</div>`;
  }
  // 칸 고르기 창: 위에는 지금 칸(랭크·극성·빼기), 아래에는 이 칸에 맞는 모드 목록
  function openPick(k) {
    if (!WR.item || !MS) return;
    WR.active = k;
    $("#wPickQ").value = "";
    renderPick();
    $("#wPick").hidden = false;
    $("#wPickList").scrollTop = 0;
  }
  function closePick() {
    WR.active = null;
    $("#wPick").hidden = true;
    renderBuild();
  }
  function renderPick() {
    const k = WR.active;
    if (!k) return;
    const isArc = k.startsWith("arc");
    const e = isArc ? WR.arcs[Number(k.slice(3))] : WR.slots[k];
    $("#wPickTitle").textContent = isArc ? (e ? "아케인 바꾸기" : "아케인 고르기") : `${slotLabel(k)}${e ? " 바꾸기" : "에 넣을 모드"}`;
    let cur = "";
    if (!isArc) {
      const d = e ? modBy(e.n) : null, max = d?.m ?? 10;
      cur = `${e ? `<div class="pk-row"><b class="pk-name">${esc(d ? d.k : e.n)}</b>
          <span class="pk-rank"><button type="button" data-pick="rk-" aria-label="랭크 내리기">−</button><span>랭크 ${e.r ?? max}/${max}</span>
          <button type="button" data-pick="rk+" aria-label="랭크 올리기">+</button></span>
          <button type="button" class="btn small danger" data-pick="remove">빼기</button></div>` : ""}
        <label class="pk-row">칸 극성 (포르마)<select id="wPickPol">${SLOT_POLS.map((v) => `<option value="${v}" ${v === (WR.pol[k] || "") ? "selected" : ""}>${esc(POL_KO[v])}</option>`).join("")}</select></label>`;
    } else if (e) {
      cur = `<div class="pk-row"><b class="pk-name">${esc(arcBy(e.n)?.k || e.n)}</b><button type="button" class="btn small danger" data-pick="remove">빼기</button></div>`;
    }
    $("#wPickCur").innerHTML = cur;
    $("#wPickQ").placeholder = isArc ? "아케인 이름으로 찾기" : "모드 이름으로 찾기";
    searchPick();
  }
  function searchPick() {
    const k = WR.active;
    if (!k) return;
    const q = norm($("#wPickQ").value);
    const list = $("#wPickList");
    const none = `<div class="fine w-empty">찾는 것이 없습니다</div>`;
    if (k.startsWith("arc")) {
      const have = new Set(WR.arcs.filter(Boolean).map((a) => a.n));
      const rows = MS.arcanes.filter((a) => a.g === WR.item.slot && !have.has(a.n) && (!q || norm(a.k).includes(q) || norm(a.n).includes(q))).slice(0, 80);
      list.innerHTML = rows.map((a) => `<button type="button" class="w-row" data-parc="${esc(a.n)}"><b>${esc(a.k)}</b><span>${esc(a.s || a.n)}</span></button>`).join("") || none;
      return;
    }
    const groups = modGroups(WR.item);
    const en = norm(WR.item.en);
    const have = new Set(Object.values(WR.slots).map((m) => m.n));
    const rows = MS.mods.filter((m) => groups.includes(m.g) && fits(k, m) && !have.has(m.n) && (!q || norm(m.k).includes(q) || norm(m.n).includes(q)));
    const score = (m) => (m.c ? (en && en.includes(norm(m.c)) ? 0 : 2) : 1);  // 이 무기 전용 → 일반 → 다른 무기 전용
    rows.sort((a, b) => score(a) - score(b));
    const cost = (m) => (typeof m.d !== "number" ? "" : m.d < 0 ? `수용량 +${-m.d + m.m} · ` : `소모 ${m.d + m.m} · `);
    list.innerHTML = rows.slice(0, 80).map((m) => `<button type="button" class="w-row" data-pmod="${esc(m.n)}"><b><span class="pol">${esc(POL[m.p] || "")}</span> ${esc(m.k)}${m.x && k !== "exilus" ? ` <span class="tag">엑실러스 가능</span>` : ""}</b>
      <span>${cost(m)}${esc(m.s || m.n)}${m.c ? ` · ${esc(m.c)} 전용` : ""}</span></button>`).join("") || none;
  }
  function placeMod(n) {
    const k = WR.active, d = modBy(n);
    if (!k || !fits(k, d)) return;
    WR.slots[k] = { n, r: d?.m };
    const ks = normalKeys(WR.item.kind);
    const next = ks.includes(k) ? ks.find((x) => !WR.slots[x]) : null;
    if (next) {  // 일반 칸이면 다음 빈 칸으로 이어서 (그만 넣으려면 ×)
      renderBuild();
      WR.active = next;
      $("#wPickQ").value = "";
      renderPick();
      $("#wPickList").scrollTop = 0;
      toast(`${esc(d.k)} 넣었습니다 → ${slotLabel(next)}`, "ok", 1500);
    } else closePick();
  }
  function pickAct(act) {
    const k = WR.active;
    if (!k) return;
    if (act === "close") return closePick();
    if (act === "remove") {
      if (k.startsWith("arc")) WR.arcs[Number(k.slice(3))] = null; else delete WR.slots[k];
      return closePick();
    }
    if ((act === "rk+" || act === "rk-") && WR.slots[k]) {
      const m = WR.slots[k], max = modBy(m.n)?.m ?? 10;
      m.r = Math.max(0, Math.min(max, (m.r ?? max) + (act === "rk+" ? 1 : -1)));
      renderPick();
      renderBuild();
    }
    return undefined;
  }

  async function openWriter(post, itemKey) {  // itemKey: 그 워프레임·무기 빌드 쓰기 (빌드 글 아래 [+ ○○ 빌드 쓰기])
    if (!author()) return;
    const edit = !!post?.id;
    const f = $("#writeForm");
    f.reset();
    Object.assign(WR, { id: edit ? post.id : null, item: null, reactor: true, imgsChanged: false, link: edit ? post.link || "" : "",
      board: edit ? post.board : itemKey || C.mode === "build" ? "build" : ["tips", "bug", "give", "idea", "free"].includes(C.board) ? C.board : "qna",
      others: edit && !post.mine });  // 관리자가 남의 글을 고침
    const note = $("#wAdminNote");
    note.hidden = !WR.others;
    if (WR.others) note.textContent = `관리자로 ${post.author} 님의 글을 수정합니다. 글쓴이는 그대로이고, 수정 기록이 남고 글쓴이에게 알림이 갑니다.`;
    clearBuild();
    C.imgs = edit ? [...(post.images || [])] : [];
    C.srcs = C.imgs.map(() => null);
    if (edit) {
      f.title.value = post.title || "";
      f.body.value = post.body || "";
      f.forma.value = post.forma || 0;
      f.link.value = post.link || "";
    }
    $("#writerTitle").textContent = edit ? "글 수정" : "글쓰기";
    $("#writeGo").textContent = edit ? "저장" : "올리기";
    $("#wItemQ").value = "";
    $("#wItemSlot").value = "";
    renderItemFilters();
    $("#wItemList").hidden = true;
    $("#wPick").hidden = true;
    renderWriterImgs();
    renderWriter();
    $("#writer").hidden = false;
    $("#writer").scrollTop = 0;
    $("#sheetBack").hidden = false;
    document.body.style.overflow = "hidden";
    if (WR.board === "build") await loadModSet();
    if (!edit && itemKey && BYKEY[itemKey]) { WR.item = itemInfo(BYKEY[itemKey]); clearBuild(); renderWriter(); }
    if (edit && post.board === "build" && post.item_key) {
      const it = BYKEY[post.item_key];
      WR.item = it ? itemInfo(it) : { key: post.item_key, name: post.item_name || post.item_key, slot: post.slot, kind: post.slot, en: post.item_key, wtype: "", maxRank: 30 };
      WR.item.slot = post.slot || WR.item.slot;
      WR.item.kind = kindOf(WR.item.slot, WR.item.key);
      const b = toSlots(post.mods, WR.item.kind);
      Object.assign(WR, { slots: b.slots, pol: b.pol, extra: b.extra, arcs: (post.arcanes || []).slice(0, 2).map((a) => ({ n: a.n })),
        shards: (post.shards || []).map((s) => ({ ...s })) });
      renderWriter();
    }
  }
  async function loadModSet() {
    try {
      await modSet();
    } catch (e) {
      toast(esc(e.message), "warn", 5000);
    }
    if (WR.board === "build" && !$("#writer").hidden) renderWriter();
  }
  function closeWriter() {
    if (!$("#cropper").hidden) closeCrop();
    $("#wPick").hidden = true;
    WR.active = null;
    $("#writer").hidden = true;
    $("#sheetBack").hidden = !!$("#sheet").hidden;
    if ($("#sheet").hidden) document.body.style.overflow = "";
  }
  const imgPart = (d) => ({ mime: (/^data:([^;,]+)/.exec(d) || [])[1] || "image/jpeg", data: d.slice(d.indexOf(",") + 1) });
  async function submitPost(e) {
    e.preventDefault();
    const a = author();
    if (!a) return;
    const f = $("#writeForm");
    const title = f.title.value.split(/\s+/).filter(Boolean).join(" ").slice(0, 80), body = f.body.value.trim().slice(0, 5000);
    if (!title) { toast("제목을 넣어 주세요.", "warn"); return; }
    const isBuild = WR.board === "build";
    let b = { mods: [], arcanes: [], shards: [], forma: 0, link: WR.link };  // 다른 게시판 글을 고칠 때 링크는 그대로
    if (isBuild) {
      if (!WR.item) { toast("워프레임이나 무기를 골라 주세요.", "warn"); return; }
      if (!MS) { toast("모드 목록을 아직 못 불러왔습니다. 잠시 뒤 다시 해 주세요.", "warn"); loadModSet(); return; }
      const link = f.link.value.trim();
      if (link && !/^https:\/\//.test(link)) { toast("링크는 https:// 로 시작하는 주소만 넣을 수 있습니다.", "warn"); return; }
      const sl = WR.item.slot, kind = WR.item.kind || sl;
      b = { mods: fromSlots(WR.slots, WR.pol, kind), arcanes: WR.arcs.filter(Boolean).slice(0, arcCount(kind)).map((x) => ({ n: x.n })),
        shards: sl === "warframe" ? WR.shards.filter((s) => s && s.c && s.s).slice(0, 5).map((s) => ({ c: s.c, s: s.s, t: !!s.t })) : [],
        forma: Math.max(0, Math.min(99, Math.floor(Number(f.forma.value) || 0))), link: link.slice(0, 300) };
    }
    const btn = $("#writeGo");
    btn.disabled = true;
    const edit = !!WR.id;
    try {
      let id = WR.id;
      const common = { p_secret: LOGIN.secret, p_author: a.name, p_mr: a.mr, p_title: title, p_body: body,
        p_mods: b.mods, p_arcanes: b.arcanes, p_shards: b.shards, p_forma: b.forma, p_link: b.link };
      if (edit) {
        try {  // 서버 설정 v10: 관리자도 고칠 수 있고 기록이 남음
          await rpc("wf_edit_post", { p_id: id, ...common, p_images: WR.imgsChanged });
        } catch (err) {
          if (!err.missing || WR.others) throw err;
          await rpc("wf_update_post", { p_id: id, ...common });  // 아직 v9 서버: 예전 방식 (내 글만)
        }
      } else {
        id = await rpc("wf_create_post", { ...common, p_board: WR.board, p_item_key: isBuild ? WR.item.key : "",
          p_item_name: isBuild ? WR.item.name.slice(0, 80) : "", p_slot: isBuild ? WR.item.slot : "" });
      }
      if (edit ? WR.imgsChanged : C.imgs.length) {
        try {
          await rpc("wf_set_images", { p_id: id, p_secret: LOGIN.secret, p_images: C.imgs.map(imgPart) });
        } catch (err) { toast(`글은 ${edit ? "수정했" : "올렸"}지만 사진을 못 넣었습니다: ${esc(err.message)}`, "warn", 6000); }
      }
      if (!edit) {  // 올린 게시판 목록으로 (빌드면 '빌드' 탭)
        setMode(WR.board, false);
        if (WR.board !== "build") C.board = WR.board;
        else if (C.board === "fav") C.board = "build";
        $$("#tabbar button").forEach((b) => b.classList.toggle("on", b.dataset.view === curTab()));
      }
      closeWriter();
      toast(edit ? "글을 수정했습니다." : "글을 올렸습니다!", "ok");
      await loadPosts(true);
      openPost(id);
    } catch (err) {
      toast(esc(err.message), "warn", 6000);
    } finally {
      btn.disabled = false;
    }
  }
  function bindCommunity() {
    $("#boardChips").addEventListener("click", (e) => { const b = e.target.closest("[data-b]"); if (b) { C.board = b.dataset.b; loadPosts(true); renderPosts(); } });
    $("#sortSeg").addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (b) { C.sort = b.dataset.v; loadPosts(true); renderPosts(); } });
    let qt = 0;
    $("#postQ").addEventListener("input", (e) => { clearTimeout(qt); qt = setTimeout(() => { C.q = e.target.value; loadPosts(true); }, 350); });
    $("#posts").addEventListener("click", (e) => {
      if (e.target.closest('[data-act="more-posts"]')) return loadPosts(false);
      const card = e.target.closest("[data-post]");
      if (card) openPost(card.dataset.post);
    });
    $("#writeBtn").addEventListener("click", () => openWriter());
    $("#writeForm").addEventListener("submit", submitPost);
    $("#writeBoard").addEventListener("click", (e) => {
      const b = e.target.closest("[data-b]");
      if (!b || b.disabled || WR.id) return;
      WR.board = b.dataset.b;
      renderWriter();
      if (WR.board === "build" && !MS) loadModSet();
    });
    $("#writeFile").addEventListener("change", async (e) => {
      for (const file of [...e.target.files]) {
        if (C.imgs.length >= 4) { toast("사진은 4장까지입니다.", "warn"); break; }
        const d = await shrink(file);
        if (d) { C.imgs.push(d); C.srcs.push(file); WR.imgsChanged = true; } else toast("사진을 읽지 못했습니다.", "warn");
      }
      e.target.value = "";
      renderWriterImgs();
    });
    $("#writeImgs").addEventListener("click", (e) => {
      const b = e.target.closest("[data-rmimg]");
      if (b) { const i = Number(b.dataset.rmimg); C.imgs.splice(i, 1); C.srcs.splice(i, 1); WR.imgsChanged = true; renderWriterImgs(); return; }
      const cr = e.target.closest("[data-crop-i]");
      if (cr) openCrop(Number(cr.dataset.cropI));
    });
    $("#cropStage").addEventListener("pointerdown", cropDown);
    $("#cropStage").addEventListener("pointermove", cropMove);
    for (const ev of ["pointerup", "pointercancel"]) $("#cropStage").addEventListener(ev, () => { CR.drag = null; });
    $("#cropper").addEventListener("click", (e) => {
      const a = e.target.closest("[data-crop]")?.dataset.crop;
      if (a === "cancel") closeCrop();
      else if (a === "apply") applyCrop();
      else if (a === "reset") { CR.box = { x: 0, y: 0, w: 1, h: 1 }; renderCrop(); }
    });
    // 빌드: 워프레임·무기 고르기, 칸 누르기, 수용량·샤드
    $("#wItemQ").addEventListener("input", (e) => searchItems(e.target.value));
    $("#wItemSlot").addEventListener("change", () => { renderItemFilters(); searchItems($("#wItemQ").value); });
    $("#wItemType").addEventListener("change", () => searchItems($("#wItemQ").value));
    $("#wBuild").addEventListener("click", (e) => {
      const rvb = e.target.closest("#wRiven [data-rv]");  // 리벤 추천 옵션: 누를 때마다 + → − → 빼기
      if (rvb) {
        const rk = WR.item ? slotKeys(WR.item.kind).find((k) => isRiven(WR.slots[k])) : null;
        if (!rk) return;
        const rv = rvNext(WR.slots[rk].rv, rvb.dataset.rv, RV_ATTRS);
        if (rv) WR.slots[rk].rv = rv; else delete WR.slots[rk].rv;
        renderBuild();
        return;
      }
      const pick = e.target.closest("[data-witem]");
      if (pick) {
        const it = BYKEY[pick.dataset.witem];
        if (!it) return;
        WR.item = itemInfo(it);
        clearBuild();
        $("#wItemQ").value = "";
        $("#wItemList").hidden = true;
        renderBuild();
        if (!MS) loadModSet();
        return;
      }
      if (e.target.closest('[data-w="item-clear"]')) { WR.item = null; clearBuild(); renderBuild(); $("#wItemQ").focus(); return; }
      const cell = e.target.closest("[data-ms]");
      if (cell) openPick(cell.dataset.ms);
    });
    $("#wBuild").addEventListener("change", (e) => {
      const t = e.target;
      if (t.id === "wReactor") { WR.reactor = t.checked; renderBuild(); return; }
      if (t.dataset.sc !== undefined) {
        const i = Number(t.dataset.sc);
        WR.shards[i] = t.value ? { c: t.value, s: MS.shards.stats[t.value]?.[0]?.id || "", t: false } : null;
      } else if (t.dataset.ss !== undefined && WR.shards[Number(t.dataset.ss)]) {
        WR.shards[Number(t.dataset.ss)].s = t.value;
      } else if (t.dataset.st !== undefined && WR.shards[Number(t.dataset.st)]) {
        WR.shards[Number(t.dataset.st)].t = t.checked;
      } else return;
      renderShards();
    });
    $("#wPick").addEventListener("click", (e) => {
      const b = e.target.closest("[data-pick]");
      if (b) { pickAct(b.dataset.pick); return; }
      const m = e.target.closest("[data-pmod]");
      if (m) { placeMod(m.dataset.pmod); return; }
      const a = e.target.closest("[data-parc]");
      if (a && WR.active?.startsWith("arc")) { WR.arcs[Number(WR.active.slice(3))] = { n: a.dataset.parc }; closePick(); }
    });
    $("#wPick").addEventListener("change", (e) => {
      if (e.target.id !== "wPickPol" || !WR.active) return;
      if (e.target.value) WR.pol[WR.active] = e.target.value; else delete WR.pol[WR.active];
      renderBuild();
    });
    $("#wPickQ").addEventListener("input", searchPick);
    let pairT = 0;
    $("#sheetBody").addEventListener("input", (e) => {  // 같이 쓰는 빌드 찾기
      if (e.target.id !== "pairQ") return;
      clearTimeout(pairT);
      pairT = setTimeout(() => pickSearch(e.target.value), 300);
    });
    $("#sheetBody").addEventListener("submit", (e) => { if (e.target.id === "cmtForm" || e.target.id === "replyForm") addComment(e); });
    // 사람 태그: 댓글·답글·글 내용 칸에서 '@' → 이름 고르기
    document.addEventListener("input", (e) => { if (e.target.matches?.("#cmtForm textarea, #replyForm textarea, #writeForm textarea[name=body]")) tagInput(e.target); });
    document.addEventListener("click", (e) => {
      const b = e.target.closest?.(".at-pop [data-at]");
      if (b) { tagPick(b.dataset.at); return; }
      if (tagBox && !e.target.closest?.(".at-pop") && e.target !== tagBox.ta) tagClose();
    }, true);
    $("#settingsCard").addEventListener("change", (e) => {  // 알림 설정
      const t = e.target.closest("[data-al]");
      if (t) alSet(t.dataset.al, t.type === "checkbox" ? t.checked : t.value);
    });
    // 휴대폰 알림(웹 푸시)을 누름 → 서비스 워커가 알려 줌 (창이 이미 열려 있을 때)
    navigator.serviceWorker?.addEventListener("message", (e) => { if (e.data?.open) openTarget(e.data.open); });
    $("#lightbox").addEventListener("click", () => { $("#lightbox").hidden = true; });
    $("#sheet").addEventListener("input", (e) => { if (e.target.id === "stQ") { ST.q = e.target.value; renderStatsItem(); } });
    $("#sheet").addEventListener("change", (e) => {  // 친구 통계 시트의 파운더리 제외 → 컬렉션 위 체크와 같게
      if (!e.target.matches("[data-stfounder]")) return;
      $("#founderChk").checked = e.target.checked;
      $("#founderChk").dispatchEvent(new Event("change"));
    });
    $("#founderChk").addEventListener("change", (e) => {  // 파운더리 제외 (이 휴대폰에만 저장)
      store.set("wfm.founder", e.target.checked);
      ST.cat = null;
      renderCollection();
      renderStats();
    });
  }

  // ------------------------------------------------------------------ 월드·숙제 알림 설정 + 휴대폰 알림(웹 푸시)
  // 설정은 내 저장 공간(alerts, at 이 더 나중 것)으로 PC·안드로이드 앱·서버가 같이 쓴다 (PC alerts.py 와 같은 모양)
  // 웹 푸시: 서버(Supabase Edge Function push)가 10분마다 확인해서 보낸다. 아이폰은 '홈 화면에 추가'한 아이콘으로 열었을 때만 (iOS 16.4+)
  const AL_DEF = { arb: "S", reward: true, baro: true, chores: true, circuit: true, vendor: true };
  function alClean(p) {
    p = p && typeof p === "object" ? p : {};
    const out = { at: nInt(p.at), arb: ["S", "SA", "off"].includes(p.arb) ? p.arb : AL_DEF.arb };
    for (const k of ["reward", "baro", "chores", "circuit", "vendor"]) out[k] = typeof p[k] === "boolean" ? p[k] : AL_DEF[k];
    return out;
  }
  function alMerge(a, b) {
    const ok = (x) => x && typeof x === "object";
    if (!ok(a) && !ok(b)) return a ?? b;
    const x = alClean(a), y = alClean(b);
    return y.at > x.at ? y : x;
  }
  function alSet(k, v) {
    if (!S.data) return;
    S.data.alerts = { ...alClean(S.data.alerts), [k]: v, at: Date.now() };
    changed();
  }
  // ------------------------------------------------------------------ 즐겨찾기 (2.20.0, PC favs.py 와 같은 규칙)
  // {글 id: {on, t}} — 끈 것도 t 와 남겨서 다른 기기에 알림, 글마다 t 가 더 나중 것. 끈 기록은 90일, 모두 500개까지
  const FAV_MAX = 500, FAV_OFF_KEEP = 90 * 86400000;
  function favClean(d, now = Date.now()) {
    let out = {};
    if (d && typeof d === "object" && !Array.isArray(d)) {
      for (const [k, v] of Object.entries(d)) {
        if (!/^[0-9a-f-]{36}$/i.test(k) || !v || typeof v !== "object") continue;
        const t = nInt(v.t), on = v.on === true;
        if (!on && now - t > FAV_OFF_KEEP) continue;
        out[k.toLowerCase()] = { on, t };
      }
    }
    const e = Object.entries(out);
    if (e.length > FAV_MAX) {
      out = Object.fromEntries(e.sort((a, b) => (a[1].on === b[1].on ? 0 : a[1].on ? -1 : 1) || b[1].t - a[1].t || (a[0] < b[0] ? -1 : 1)).slice(0, FAV_MAX));
    }
    return out;
  }
  function favMerge(a, b) {
    const ok = (x) => x && typeof x === "object";
    if (!ok(a) && !ok(b)) return a ?? b;
    const out = favClean(a);
    for (const [k, y] of Object.entries(favClean(b))) {
      const x = out[k];
      if (!x || y.t > x.t || (y.t === x.t && y.on && !x.on)) out[k] = y;
    }
    return favClean(out);
  }
  const favOn = (id) => !!S.data?.favs?.[String(id).toLowerCase()]?.on;
  const favIds = () => Object.entries(favClean(S.data?.favs)).filter(([, v]) => v.on).sort((a, b) => b[1].t - a[1].t).map(([k]) => k);
  function favToggle(id) {
    if (!S.data) return;
    id = String(id).toLowerCase();
    const d = favClean(S.data.favs), on = !d[id]?.on;
    d[id] = { on, t: Math.max(Date.now(), (d[id]?.t || 0) + 1) };
    S.data.favs = favClean(d);
    changed();
    toast(on ? "즐겨찾기에 넣었습니다. 커뮤니티의 '★ 즐겨찾기'에서 모아 볼 수 있습니다." : "즐겨찾기에서 뺐습니다.", "ok", 2500);
    const b = $('#sheetBody [data-act="fav"]');
    if (b) { b.classList.toggle("faved", on); b.textContent = on ? "★ 즐겨찾기 해제" : "☆ 즐겨찾기"; }
    if (C.board === "fav") loadPosts(true);
    else if (ui.view === "community") renderPosts();
  }

  const APPUP = { msg: "" };  // 안드로이드 앱 [앱 업데이트 확인]
  const VAPID_PUBLIC = "BA72Xlo3HmQtQ0dF7LN3WuM18prSBqp8UF5InNGgQveqp3x6xtJNCgK6DGnKPjB2FAOq4VcvXUlclOAWEKSMdTc";
  const PUSH = { on: null, busy: false, msg: "" };
  const isIOS = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const isStandalone = () => !!navigator.standalone || matchMedia("(display-mode: standalone)").matches;
  function pushKind() {
    if (window.WfmAndroid) return "app";  // 안드로이드 앱은 앱이 직접 알림
    if (isIOS() && !isStandalone()) return "ios-home";
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window) || location.protocol !== "https:") return "none";
    return "ok";
  }
  function b64uBytes(s) {
    const b = atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - s.length % 4) % 4));
    return Uint8Array.from(b, (c) => c.charCodeAt(0));
  }
  async function pushSub() {
    const reg = await navigator.serviceWorker.ready;
    return { reg, sub: await reg.pushManager.getSubscription() };
  }
  async function pushCheck() {  // 지금 이 기기가 알림을 받는 중인지 (받는 중이면 서버에도 다시 알려 둠: 주소가 바뀌었을 수 있음)
    if (pushKind() !== "ok" || !LOGIN) return;
    try {
      const { sub } = await pushSub();
      PUSH.on = !!sub && Notification.permission === "granted";
      if (PUSH.on) rpc("wf_push_subscribe", { p_secret: LOGIN.secret, p_account: LOGIN.acct, p_sub: sub.toJSON() }).catch(() => {});
    } catch { PUSH.on = false; }
    if (ui.view === "settings") renderSettings();
  }
  async function pushToggle() {
    if (PUSH.busy || !LOGIN) return;
    PUSH.busy = true; PUSH.msg = "";
    renderSettings();
    try {
      if (PUSH.on) {
        const { sub } = await pushSub();
        if (sub) {
          await rpc("wf_push_unsubscribe", { p_secret: LOGIN.secret, p_endpoint: sub.endpoint }).catch(() => {});
          await sub.unsubscribe().catch(() => {});
        }
        PUSH.on = false;
        PUSH.msg = "이 휴대폰의 알림을 껐습니다.";
      } else {
        const perm = await Notification.requestPermission();
        if (perm !== "granted") throw new Error("알림이 허용되지 않았습니다. 휴대폰 설정 → 알림에서 'WF 도우미'를 허용한 뒤 다시 눌러 주세요.");
        const { reg } = await pushSub();
        let sub = await reg.pushManager.getSubscription();
        if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64uBytes(VAPID_PUBLIC) });
        await rpc("wf_push_subscribe", { p_secret: LOGIN.secret, p_account: LOGIN.acct, p_sub: sub.toJSON() }).catch((err) => {
          sub.unsubscribe().catch(() => {});
          if (err.missing) throw new Error("서버 설정이 아직 안 되었습니다. 만든 사람이 새 setup.sql(v16)을 실행해야 합니다.");
          throw err;
        });
        PUSH.on = true;
        PUSH.msg = "알림을 켰습니다. 앱을 닫아 두어도 10분 안에 알려 줍니다.";
      }
    } catch (err) {
      PUSH.msg = err.message || "알림을 켜지 못했습니다.";
    } finally {
      PUSH.busy = false;
      renderSettings();
    }
  }
  async function pushOffOnLogout(secret) {  // 연결을 끊으면 이 기기 알림도 끔
    if (pushKind() !== "ok") return;
    try {
      const { sub } = await pushSub();
      if (!sub) return;
      await rpc("wf_push_unsubscribe", { p_secret: secret, p_endpoint: sub.endpoint }).catch(() => {});
      await sub.unsubscribe();
    } catch { /* 무시 */ }
    PUSH.on = false;
  }
  function alertsHtml() {
    const p = alClean(S.data?.alerts), k = pushKind();
    const chk = (key, label) => `<label class="set-row al-row"><span>${label}</span><input type="checkbox" data-al="${key}" ${p[key] ? "checked" : ""}></label>`;
    let push;
    if (k === "app") push = `<p class="fine">이 앱은 앱을 닫아 두어도 알림을 보냅니다 (15분마다 확인).</p>`;
    else if (k === "ios-home") push = `<p class="fine">아이폰에서 앱을 닫아 두어도 알림을 받으려면: 사파리 아래 공유 버튼 → <b>홈 화면에 추가</b> →
      홈 화면의 'WF 도우미' 아이콘으로 열고 여기서 [휴대폰 알림 켜기]를 눌러 주세요 (iOS 16.4 이상).</p>`;
    else if (k === "none") push = `<p class="fine">이 브라우저는 휴대폰 알림(웹 푸시)을 지원하지 않습니다. 알림은 앱을 열었을 때 종 모양에서 볼 수 있습니다.</p>`;
    else push = `<div class="links"><button class="btn ${PUSH.on ? "" : "primary"}" type="button" data-act="push" ${PUSH.busy || PUSH.on === null ? "disabled" : ""}>
        ${PUSH.busy ? "확인하는 중…" : PUSH.on ? "휴대폰 알림 끄기" : "휴대폰 알림 켜기"}</button></div>
      <p class="fine">${PUSH.msg ? esc(PUSH.msg) + " " : ""}${PUSH.on ? "이 휴대폰으로 알림을 받는 중입니다." : "켜면 앱을 닫아 두어도 커뮤니티 알림과 아래 알림이 휴대폰에 옵니다."}</p>`;
    return `<h2 class="al-h">알림</h2>
      <label class="set-row al-row"><span>중재 (시작 1시간 전)</span><select data-al="arb">
        <option value="off" ${p.arb === "off" ? "selected" : ""}>끄기</option><option value="S" ${p.arb === "S" ? "selected" : ""}>S티어</option>
        <option value="SA" ${p.arb === "SA" ? "selected" : ""}>S·A티어</option></select></label>
      ${chk("reward", "좋은 보상 얼럿 (포르마·카탈리스트·리액터 등)")}
      ${chk("baro", "바로 키티어 도착")}
      ${chk("circuit", "두비리 순환로 (마스터 안 한 워프레임·좋은 인카논이 나온 주)")}
      ${chk("vendor", "코다·테넷 무기 보너스 50% 넘음 (위키 사용자 제보)")}
      <p class="fine">이 설정은 PC 프로그램·다른 휴대폰과 같이 씁니다.</p>
      ${push}`;
  }

  // ------------------------------------------------------------------ 내 정보
  function renderSettings() {
    const snap = S.data?.snapshot;
    $("#settingsCard").innerHTML = `<h2>내 정보</h2>
      <div class="set-row"><span>워프레임</span><span>${esc(snap?.name || "?")}${snap?.mr != null ? ` · MR ${snap.mr}` : ""}</span></div>
      <div class="set-row"><span>계정 번호</span><span>${esc(LOGIN.id.slice(0, 4))}…${esc(LOGIN.id.slice(-4))}</span></div>
      <div class="set-row"><span>게임 동기화</span><span>${snap?.at ? `${ago(snap.at)}${snap.src === "phone" ? " (휴대폰)" : " (PC)"}` : "아직 없음"}</span></div>
      <div class="set-row"><span>체크 맞추기</span><span>${S.error ? "오류" : S.dirty ? "저장 중…" : "켜짐"}</span></div>
      <div class="set-row"><span>버전</span><span>${esc(META.version)} (${esc(META.built)})</span></div>
      ${window.WfmAndroid ? `<div class="set-row"><span>앱 버전</span><span>${esc(appCall("version") || "?")}</span></div>` : ""}
      <div class="links"><button class="btn primary" type="button" data-act="game-sync" ${GAME.busy ? "disabled" : ""}>${GAME.busy ? "불러오는 중…" : "게임 기록 불러오기"}</button></div>
      ${GAME.msg ? `<p class="fine">${esc(GAME.msg)}</p>` : ""}
      <p class="fine">마스터리는 워프레임 공식 프로필에서 불러옵니다 (PC 프로그램의 [동기화]와 같은 정보, 서버 보호를 위해 30분에 한 번).
        하루 넘게 안 불러왔으면 앱을 열 때 저절로 불러옵니다. 월드는 서버가 10분마다 새로 받습니다.</p>
      <div class="links"><button class="btn ${newsNew() ? "primary" : ""}" type="button" data-act="news">업데이트 소식${newsNew() ? " (새 소식)" : ""}</button></div>
      ${window.WfmAndroid ? `<div class="links"><button class="btn" type="button" data-act="app-update">앱 업데이트 확인</button></div>
        ${APPUP.msg ? `<p class="fine">${esc(APPUP.msg)}</p>` : ""}` : ""}
      <div class="links"><button class="btn" type="button" data-act="refresh" ${REF.busy ? "disabled" : ""}>${REF.busy ? "받는 중…" : "정보 새로 고침"}</button><button class="btn" type="button" data-act="logout">이 휴대폰에서 연결 끊기</button></div>
      ${alertsHtml()}`;
  }

  // ------------------------------------------------------------------ 로그인
  // 닉네임 로그인 등록 (설정 v12): 이 계정의 '닉네임 → 계정 번호'. 한 번만 (v12 전 서버면 조용히 넘어감)
  function regLogin() {
    const nm = S.data?.snapshot?.name || "";
    if (!LOGIN || LOGIN.reg || !nm) return;
    rpc("wf_set_login", { p_secret: LOGIN.secret, p_account_id: LOGIN.id, p_name: nm }).then((ok) => {
      if (!LOGIN) return;
      LOGIN.reg = ok === false ? "taken" : 1;
      LOGIN.name ||= nm;
      store.set("wfm.login", LOGIN);
    }).catch(() => {});
  }
  function showLogin(msg) {
    $("#tabbar").hidden = true;
    $("#refreshBtn").hidden = true;
    $("#bellBtn").hidden = true;
    $$(".view").forEach((el) => (el.hidden = el.id !== "view-login"));
    const f = $("#loginForm");
    const fromLink = findId(new URLSearchParams(location.hash.slice(1)).get("a"));
    if (fromLink) f.acc.value = fromLink;
    else if (LOGIN?.id) f.acc.value = LOGIN.name || LOGIN.id;
    const m = $("#loginMsg");
    m.hidden = !msg;
    m.className = "msg";
    m.textContent = msg || "";
    signupMode(null);
    renderTop();
  }
  async function doLogin(e) {
    e.preventDefault();
    const f = $("#loginForm");
    const typed = f.acc.value.trim();
    let id = findId(typed);
    const name = id ? "" : typed;  // 24자리 번호가 아니면 게임 닉네임
    const m = $("#loginMsg");
    const say = (t, ok) => { m.hidden = false; m.className = `msg ${ok ? "ok" : ""}`; m.textContent = t; };
    if (!id && !name) return say("게임 닉네임을 넣어 주세요.");
    if (!window.crypto?.subtle) return say("이 브라우저에서는 연결할 수 없습니다. https 주소로 열었는지 확인해 주세요.");
    $("#loginBtn").disabled = true;
    say("확인하는 중…", true);
    try {
      if (!id) {
        const found = await rpc("wf_find_login", { p_name: name }).catch((err) => {
          if (err.missing) throw new Error("서버 설정이 아직이라 닉네임으로는 못 들어갑니다. 24자리 계정 번호로 연결해 주세요.");
          throw err;
        });
        id = findId(found);
        if (!id) return say("이 닉네임은 아직 등록되지 않았습니다. PC 프로그램을 최신 버전으로 업데이트해서 켜 두거나, 한 번만 24자리 계정 번호로 연결해 주세요.");
      }
      const secret = await accountSecret(id, f.pw.value);
      const acct = await accountHash(id);
      const r = await rpc("wf_check_login", { p_secret: secret, p_account: acct });
      const why = {
        wrong: "비밀번호가 다릅니다. PC에서 정한 비밀번호를 넣어 주세요.",
        none: "이 계정은 아직 비밀번호를 정하지 않았습니다. PC 프로그램의 ⋯ → 여러 PC에서 쓰기에서 먼저 정해 주세요.",
        reset: "관리자가 비밀번호를 초기화했습니다. PC에서 새 비밀번호를 정한 뒤 다시 해 주세요.",
        locked: "비밀번호를 여러 번 틀려서 잠시 막혔습니다. 10분 뒤 다시 해 주세요.",
        bad: "계정 번호나 비밀번호를 확인해 주세요.",
      }[r];
      if (r !== "ok") return say(why || "연결하지 못했습니다.");
      f.pw.value = "";
      loginDone({ id, secret, acct, ...(name ? { name, reg: 1 } : {}) });
    } catch (err) {
      say(err.message);
    } finally {
      $("#loginBtn").disabled = false;
    }
  }
  function loginDone(L) {
    LOGIN = L;
    store.set("wfm.login", LOGIN);
    appCall("setLogin", JSON.stringify(LOGIN));
    if (location.hash) history.replaceState(null, "", location.pathname + location.search);
    start();
  }

  // PC 없이 처음 시작하기 (안드로이드 앱만): 앱이 warframe.com 로그인으로 계정 번호·닉네임을 알아 오면 여기서 비밀번호를 정한다.
  //  새 계정·관리자가 초기화한 계정은 wf_link_account(PC [여러 PC에서 쓰기]와 같은 함수)로 등록, 이미 있으면 그 비밀번호로 로그인.
  //  wf_check_login 을 먼저 불러서 틀린 비밀번호는 잠금 규칙을 그대로 받음.
  let SIGNUP = null;
  const canWfLogin = () => typeof window.WfmAndroid?.wfLogin === "function";
  function signupMode(acc) {
    SIGNUP = acc;
    $("#loginForm").hidden = !!acc;
    $("#signupForm").hidden = !acc;
    $("#pcLess").hidden = !!acc || !canWfLogin();
    $("#signupMsg").hidden = true;
    if (acc) {
      $("#signupName").textContent = acc.name ? `${acc.name} 님` : "워프레임";
      $("#signupForm").pw.value = $("#signupForm").pw2.value = "";
      $("#signupForm").pw.focus();
    }
  }
  window.wfmSignup = (acc) => {
    const id = findId(acc?.id);
    if (!id || LOGIN) return;
    signupMode({ id, name: String(acc.name || "").trim().slice(0, 40) });
  };
  async function doSignup(e) {
    e.preventDefault();
    const f = $("#signupForm"), m = $("#signupMsg");
    const say = (t, ok) => { m.hidden = false; m.className = `msg ${ok ? "ok" : ""}`; m.textContent = t; };
    if (!SIGNUP) return;
    const pw = f.pw.value;
    if (pw.normalize("NFC").trim().length < 6) return say("비밀번호는 6자 이상으로 정해 주세요.");
    if (pw !== f.pw2.value) return say("두 비밀번호가 다릅니다. 같게 넣어 주세요.");
    if (!window.crypto?.subtle) return say("이 화면에서는 연결할 수 없습니다.");
    $("#signupBtn").disabled = true;
    say("확인하는 중…", true);
    try {
      const { id, name } = SIGNUP;
      const secret = await accountSecret(id, pw);
      const acct = await accountHash(id);
      const r = await rpc("wf_check_login", { p_secret: secret, p_account: acct });
      if (r === "none" || r === "reset") {
        await rpc("wf_link_account", { p_old: secret, p_new: secret, p_account: acct, p_name: name });
      } else if (r !== "ok") {
        return say({
          wrong: "이 계정은 이미 다른 비밀번호를 정해 뒀습니다. 처음 정한 비밀번호를 넣어 주세요. 잊어버렸다면 관리자에게 초기화를 부탁하세요.",
          locked: "비밀번호를 여러 번 틀려서 잠시 막혔습니다. 10분 뒤 다시 해 주세요.",
        }[r] || "연결하지 못했습니다.");
      }
      let reg = 0;
      if (name) reg = await rpc("wf_set_login", { p_secret: secret, p_account_id: id, p_name: name }).then((ok) => (ok === false ? "taken" : 1)).catch(() => 0);
      f.pw.value = f.pw2.value = "";
      SIGNUP = null;
      loginDone({ id, secret, acct, ...(name ? { name } : {}), ...(reg ? { reg } : {}) });
    } catch (err) {
      say(err.message);
    } finally {
      $("#signupBtn").disabled = false;
    }
  }

  function logout() {
    if (LOGIN) pushOffOnLogout(LOGIN.secret);
    LOGIN = null;
    store.del("wfm.login");
    appCall("clearLogin");
    store.del("wfm.cache");
    S.data = null; S.rev = 0; S.dirty = false;
    C.myId = ""; C.admin = null; C.posts = [];
    Object.assign(ST, { list: null, pick: "" });
    store.del("wfm.notify"); store.del("wfm.accseen");
    Object.assign(N, { items: [], byPost: {}, bugs: new Set(), raw: null, at: 0, error: "", accSeen: {} });
    renderBell();
    $("#bellBtn").hidden = true;
    banner("");
    showLogin("연결을 끊었습니다.");
  }

  // ------------------------------------------------------------------ 시작
  function start() {
    $("#tabbar").hidden = false;
    $("#refreshBtn").hidden = false;
    $("#bellBtn").hidden = false;
    const cache = store.get("wfm.cache");
    if (cache?.data && !S.data) { S.data = normalize(cache.data); S.rev = Number(cache.rev || 0); }
    setView(ui.view === "login" ? "collection" : curTab());
    load().then(() => nPoll(true));
    pushCheck();
  }
  function bind() {
    $("#loginForm").addEventListener("submit", doLogin);
    $("#signupForm").addEventListener("submit", doSignup);
    $("#signupBack").onclick = () => signupMode(null);
    $("#wfLoginBtn").onclick = () => appCall("wfLogin");
    $("#tabbar").addEventListener("click", (e) => { const b = e.target.closest("[data-view]"); if (b) setView(b.dataset.view); });
    $("#refreshBtn").addEventListener("click", () => refreshAll(true));
    $("#bellBtn").addEventListener("click", openNotifySheet);
    $("#q").addEventListener("input", (e) => { ui.q = e.target.value; ui.limit = 60; renderCollection(); });
    $("#filterSeg").addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (b) { ui.filter = b.dataset.v; ui.limit = 60; renderCollection(); } });
    $("#helSel").addEventListener("change", (e) => { ui.hel = e.target.value; ui.limit = 60; renderCollection(); });
    $("#slots").addEventListener("click", (e) => { const b = e.target.closest("[data-slot]"); if (b) { ui.slot = b.dataset.slot; ui.q = ""; $("#q").value = ""; ui.limit = 60; renderCollection(); } });
    document.addEventListener("click", (e) => {
      const t = e.target.closest(".tog[data-field]");
      if (t) {
        if (!S.data) return;
        setFlag(t.dataset.key, t.dataset.field, !flagsOf(t.dataset.key)[t.dataset.field]);
        if (t.dataset.field === "rank40" || t.dataset.key.startsWith("honoria:")) collKick();  // '40 찍음' = 마스터 완료, 아너리아 (친구 통계)
        render();
        if (!$("#sheet").hidden) openDetail(t.dataset.key);
        return;
      }
      const z = e.target.closest("[data-zoom]");
      if (z) { $("#lightbox img").src = z.src; $("#lightbox").hidden = false; return; }
      const nt = e.target.closest("[data-ntpost]");
      if (nt) { openPost(nt.dataset.ntpost); return; }
      if (e.target.id === "rpVault") {  // 성유물 추천 '볼트된 것도'
        RPM.vaulted = e.target.checked; RPM.more = 0;
        if (RPM.vaulted) store.set("wfm.rpVault", 1); else store.del("wfm.rpVault");
        renderWorld(); return;
      }
      const rpt = e.target.closest("[data-rpt]");
      if (rpt) { RPM.tier = rpt.dataset.rpt; RPM.more = 0; store.set("wfm.rpTier", RPM.tier); renderWorld(); return; }
      if (e.target.closest("[data-rpmore]")) { RPM.more += 20; renderWorld(); return; }
      const rpr = e.target.closest("[data-rp]");
      if (rpr) { RPM.open = RPM.open === rpr.dataset.rp ? "" : rpr.dataset.rp; renderWorld(); return; }
      const fk = e.target.closest("[data-fis]");
      if (fk) { W.kind = fk.dataset.fis; renderWorld(); return; }
      const a = e.target.closest("[data-act]");
      if (a) {
        const act = a.dataset.act;
        if (act === "edit-post") { if (C.cur?.post) openWriter(C.cur.post); return; }
        if (act === "rel-write") { openWriter(null, a.dataset.key); return; }
        if (act === "fav") { if (C.cur?.post) favToggle(C.cur.post.id); return; }
        if (act === "reply") { openReply(a); return; }
        if (act === "pair-open") {  // 같이 쓰는 빌드 고르기 열고 닫기
          if (!C.cur?.post) return;
          C.pick.open = !C.pick.open;
          renderPost(C.mods);
          if (C.pick.open) pickSearch("");
          return;
        }
        if (["like", "del-post", "solve", "accept", "del-cmt"].includes(act)) { postAct(act, a); return; }
        if (act === "nt-all") { nReadAll(); return; }
        if (act === "game-sync") { gameSync(true); return; }
        if (act === "push") { pushToggle(); return; }
        if (act === "app-update") {  // 안드로이드 앱: 새 APK 바로 확인 (앱 1.3.0~, 결과는 앱이 창으로 보여 줌)
          APPUP.msg = appCall("checkUpdate") === "ok" ? "" : "이 앱 버전에서는 여기서 확인할 수 없습니다. 아래 링크에서 새 앱을 받아 주세요: github.com/issac-98/wf-mastery-sync/releases";
          renderSettings();
          return;
        }
        if (act === "news") { openNews(); return; }
        if (act === "stats") { openStats(); return; }
        if (act === "mxp") { openMxp(); return; }
        if (act === "write-close") { closeWriter(); return; }
        if (act === "more") { ui.limit += 120; renderCollection(); }
        if (act === "close") showSheet(false);
        if (act === "refresh") refreshAll(true);
        if (act === "logout") logout();
        if (act === "relogin") { const id = LOGIN?.id; logout(); if (id) $("#loginForm").acc.value = id; }
        return;
      }
      const sp = e.target.closest("[data-stpick]");
      if (sp) { ST.pick = sp.dataset.stpick; renderStats(); return; }
      const ss = e.target.closest("[data-stslot]");
      if (ss) { ST.slot = ss.dataset.stslot; renderStats(); return; }
      const tab = e.target.closest("#sheet [data-tab]");
      if (tab) { $("#sheet").dataset.tab = tab.dataset.tab; openDetail($("#sheet").dataset.key); return; }
      const pr = e.target.closest("[data-prices]");
      if (pr) { showPrices(pr); return; }
      const rv = e.target.closest("[data-riven]");
      if (rv) { showRiven(rv); return; }
      const rm = e.target.closest("[data-rv-msg]");
      if (rm) { copyText(rm.dataset.rvMsg).then(() => toast("메세지를 복사했습니다. 게임 채팅에 붙여 넣으세요.", "ok")); return; }
      const pk = e.target.closest("[data-pair]");
      if (pk) { pk.disabled = true; setPair(pk.dataset.pair, true); return; }
      const up = e.target.closest("[data-unpair]");
      if (up) {
        if (!up.dataset.armed) { up.dataset.armed = "1"; up.textContent = "빼기"; up.classList.add("armed"); return; }
        setPair(up.dataset.unpair, false);
        return;
      }
      const op = e.target.closest("[data-open-post]");
      if (op) { openPost(op.dataset.openPost); return; }
      const go = e.target.closest("[data-goto]");
      if (go) { $("#sheet").dataset.key = go.dataset.goto; delete $("#sheet").dataset.tab; delete $("#sheet").dataset.mxp; openDetail(go.dataset.goto); return; }
      const ch = e.target.closest("[data-chore]");
      if (ch) { bumpChore(ch.dataset.chore, Number(ch.dataset.d)); renderChores(); return; }
      const pu = e.target.closest("[data-pulse]");
      if (pu) { setPulse(pu.dataset.pulse, Number(pu.dataset.d || 0)); renderChores(); return; }
      const hc = e.target.closest(".item[data-hon]");  // 아너리아 카드: 상세 없이 '얻음' 체크 (체크 칸 자체는 위 .tog 처리)
      if (hc && !e.target.closest(".tog")) { const t = $(".tog", hc); if (t && S.data) { setFlag(t.dataset.key, "owned", !flagsOf(t.dataset.key).owned); collKick(); render(); } return; }
      const card = e.target.closest(".item[data-key]");
      if (card) { $("#sheet").dataset.key = card.dataset.key; delete $("#sheet").dataset.tab; openDetail(card.dataset.key); }
    });
    $("#sheetBack").addEventListener("click", () => {
      if (!$("#wPick").hidden) closePick();
      else if (!$("#writer").hidden) closeWriter();
      else showSheet(false);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if (!$("#lightbox").hidden) $("#lightbox").hidden = true;
      else if (!$("#cropper").hidden) closeCrop();
      else if (!$("#wPick").hidden) closePick();
      else if (!$("#writer").hidden) closeWriter();
      else showSheet(false);
    });
    bindCommunity();
    setInterval(() => { if (ui.view === "world" && document.visibilityState === "visible") renderWorld(); }, 30000);  // 남은 시간
    setInterval(() => { if (ui.view === "world" && document.visibilityState === "visible") loadWorld(); }, 5 * 60000);
    // 앱으로 돌아오면 PC에서 바꾼 것 다시 받기
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && LOGIN) { load(true); nPoll(false); } });
    setInterval(() => { if (LOGIN && document.visibilityState === "visible" && !S.dirty) load(true); }, 60000);
    setInterval(() => { if (LOGIN && document.visibilityState === "visible" && Date.now() - N.at > 150000) nPoll(true); }, 30000);
    window.addEventListener("pagehide", () => { if (S.dirty) save(); });
  }
  async function boot() {
    try {
      const [meta, items] = await Promise.all([fetch("data/meta.json").then((r) => r.json()), fetch("data/items.json").then((r) => r.json())]);
      META = meta;
      ITEMS = items.items;
      BYKEY = Object.fromEntries(ITEMS.map((it) => [it.k, it]));
      // 아너리아 (없거나 못 받아도 나머지는 그대로)
      MXPD = await fetch("data/mxp.json").then((r) => r.json()).catch(() => null);  // 다음 MR까지 (없으면 안 보임)
      HON = ((await fetch("data/honoria.json").then((r) => r.json()).catch(() => null))?.items || [])
        .map((h) => ({ s: "honoria", k: `honoria:${h.id}`, ko: h.ko, en: h.en, c: h.group, how: h.how, ch: h.ch, need: h.need, mr: h.mr, fd: !!h.founder }));
    } catch {
      document.body.innerHTML = `<p style="padding:24px">데이터를 불러오지 못했습니다. 인터넷 연결을 확인하고 새로 고침해 주세요.</p>`;
      return;
    }
    bind();
    const linkId = findId(new URLSearchParams(location.hash.slice(1)).get("a"));
    if (LOGIN && (!linkId || linkId === LOGIN.id)) { appCall("setLogin", JSON.stringify(LOGIN)); start(); }
    else showLogin();
    if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
    // 디스코드 /빌드 카드의 링크 (…/#post=<글 id>): 그 글을 연다 (로그인 전이면 로그인한 뒤에)
    const linkPost = new URLSearchParams(location.hash.slice(1)).get("post");
    if (linkPost && /^[0-9a-f-]{36}$/i.test(linkPost)) {
      history.replaceState(null, "", location.pathname + location.search);
      window.wfmOpenPost(linkPost);
    }
    // 휴대폰 알림(웹 푸시)을 눌러서 열림 (…/#open=<글 id|news|world|chores>)
    const linkOpen = new URLSearchParams(location.hash.slice(1)).get("open");
    if (linkOpen) {
      history.replaceState(null, "", location.pathname + location.search);
      openTarget(linkOpen);
    }
  }
  // ------------------------------------------------------------------ 업데이트 소식 (data/changelog.json = PC 와 같은 내용)
  let NEWS = null;
  const newsNew = () => !!NEWS?.length && store.get("wfm.newsSeen") !== NEWS[0].version;
  let newsWant = false;  // 앱 알림(업데이트 소식)을 눌러서 열렸는데 아직 소식을 못 받았을 때
  function newsBadge() { $("#newsN").hidden = !newsNew(); renderBell(); }
  appCall("setNews", String(store.get("wfm.newsSeen") || ""));
  fetch("data/changelog.json").then((r) => r.json()).then((d) => {
    NEWS = d.items || [];
    newsBadge();
    if (newsWant) { newsWant = false; openNews(); }
  }).catch(() => {});
  function openNews() {
    if (!NEWS) return;
    delete $("#sheet").dataset.post; delete $("#sheet").dataset.key; delete $("#sheet").dataset.notify;
    $("#sheetBody").innerHTML = `<div class="sh-row"><h2>업데이트 소식</h2><button class="close" type="button" data-act="close" aria-label="닫기">×</button></div>
      ${NEWS.map((it, i) => `<section class="news-item ${i === 0 ? "now" : ""}"><h3>${/^\d/.test(it.version) ? `v${esc(it.version)}` : esc(it.version)}
        <span class="fine">${esc(it.date || "")}</span></h3><ul>${(it.notes || []).map((n) => `<li>${esc(n)}</li>`).join("")}</ul></section>`).join("")}`;
    showSheet(true);
    if (NEWS.length) store.set("wfm.newsSeen", NEWS[0].version);
    newsBadge();
    if (ui.view === "settings") renderSettings();
  }

  // 안드로이드 앱: 뒤로 가기 버튼 → 열린 창부터 닫기 (닫은 게 있으면 true, 없으면 앱이 끝냄)
  window.wfmBack = () => {
    if (!$("#lightbox").hidden) { $("#lightbox").hidden = true; return true; }
    if (!$("#cropper").hidden) { closeCrop(); return true; }
    if (!$("#wPick").hidden) { closePick(); return true; }
    if (!$("#writer").hidden) { closeWriter(); return true; }
    if (!$("#sheet").hidden) { showSheet(false); return true; }
    if (LOGIN && ui.view !== "collection") { setView("collection"); return true; }
    return false;
  };
  // 안드로이드 앱: 알림을 누르면 그 글을 연다
  let appPost = null;  // 화면이 다 뜨기 전에 알림을 눌렀으면 뜬 다음에 연다
  window.wfmOpenPost = (id) => {
    if (!id) return;
    if (id === "news") { if (NEWS) openNews(); else newsWant = true; return; }  // 업데이트 소식 알림
    if (!META || !LOGIN || !S.data) { appPost = String(id); return; }
    if (id === "world" || id === "chores") { showSheet(false); setView(id === "chores" ? "collection" : id); return; }  // 월드 알림 (예전 숙제 알림은 컬렉션으로)
    setView("community");
    openPost(String(id));
  };
  // 알림이 가리키는 곳: 글 id · news(업데이트 소식) · world(월드 탭) · chores(숙제 탭)
  function openTarget(t) {
    t = String(t || "");
    if (["news", "world", "chores"].includes(t) || /^[0-9a-f-]{36}$/i.test(t)) window.wfmOpenPost(t);
  }
  setInterval(() => { if (appPost && META && LOGIN && S.data) { const id = appPost; appPost = null; window.wfmOpenPost(id); } }, 500);
  boot();
})();
