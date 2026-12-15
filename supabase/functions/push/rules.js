// 휴대폰 알림(웹 푸시) 규칙 — 빌드 도구 없이 Deno(Edge Function)와 브라우저에서 그대로 읽는 모듈.
//
// 월드·숙제 알림 = PC wf_mastery_sync/alerts.py · 안드로이드 Notify.kt (worldAlerts · choresDue) 와 같은 규칙.
// 커뮤니티 알림 = 휴대폰 docs/app.js nCompute · 안드로이드 Notify.kt community() 와 같은 규칙 (key 도 안드로이드와 같게).
// 한쪽을 바꾸면 나머지도 똑같이.

export const AL_DEF = { arb: "S", reward: true, baro: true, chores: true, circuit: true, vendor: true };
const ARB_TIERS = { S: ["S"], SA: ["S", "A"], off: [] };
const WORDS = ["카탈리스트", "리액터", "포르마", "엑실러스", "니타인", "catalyst", "reactor", "forma", "exilus", "nitain"];
const LEAD = 60 * 60000;           // 중재: 시작 1시간 전부터
const CHORE_LEAD = 12 * 3600000;   // 숙제: 주간 초기화 12시간 전부터
const STALE = 30 * 60000;          // 이보다 오래된 월드 정보로는 알리지 않음
const PULSES_PER_WEEK = 5;
const PULSE_COST = { netracell: 1, deepArchimedea: 2, temporalArchimedea: 2 };
const N_WINDOW = 30 * 86400000;

export const int = (x) => Math.max(0, Math.floor(Number(x) || 0));
const obj = (x) => (x && typeof x === "object" && !Array.isArray(x) ? x : {});

// ---------------------------------------------------------------- 설정
export function alClean(p) {
  p = obj(p);
  const out = { at: int(p.at), arb: Object.hasOwn(ARB_TIERS, p.arb) ? p.arb : AL_DEF.arb };
  for (const k of ["reward", "baro", "chores", "circuit", "vendor"]) out[k] = typeof p[k] === "boolean" ? p[k] : AL_DEF[k];
  return out;
}

// ---------------------------------------------------------------- 주 (월요일 UTC 0시 = 한국 오전 9시)
export function weekStart(now) {
  const d = new Date(now);
  return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) - ((d.getUTCDay() + 6) % 7) * 86400000;
}
export const weekKey = (now) => "W" + new Date(weekStart(now)).toISOString().slice(0, 10);

// ---------------------------------------------------------------- 월드
export function worldAlerts(w, p, now, snap = null, ux = null) {
  p = alClean(p);
  if (!w || typeof w !== "object" || now - int(w.fetchedAt) > STALE) return [];
  const out = [];
  const tiers = ARB_TIERS[p.arb];
  const a = obj(w.arbitration);
  const seen = new Set();
  for (const x of [a.current, ...(Array.isArray(a.next) ? a.next : []), ...(Array.isArray(a.best) ? a.best : [])]) {
    if (!x || typeof x !== "object") continue;
    const start = int(x.start), exp = int(x.expiry);
    if (seen.has(start) || !tiers.includes(x.tier) || !(start - now <= LEAD && now < exp)) continue;
    seen.add(start);
    const when = start > now ? `${Math.ceil((start - now) / 60000)}분 뒤 시작` : "진행 중";
    out.push({ key: `arb:${start}`, title: `${x.tier}티어 중재 · ${when}`, text: `${x.mission ?? ""} · ${x.node ?? ""} · ${x.enemy ?? ""}` });
  }
  if (p.reward) {
    for (const x of Array.isArray(w.alerts) ? w.alerts : []) {
      if (!x || typeof x !== "object" || int(x.expiry) <= now) continue;
      const rw = (Array.isArray(x.rewards) ? x.rewards : []).map(String);
      const low = rw.join(" ").toLowerCase();
      if (WORDS.some((k) => low.includes(k))) {
        out.push({ key: `alert:${x.node ?? ""}:${int(x.expiry)}`, title: "좋은 보상 얼럿",
          text: `${rw.join(", ")} · ${x.mission ?? ""} · ${x.node ?? ""}` });
      }
    }
  }
  const b = w.baro;
  if (p.baro && b && typeof b === "object" && int(b.activation) <= now && now < int(b.expiry)) {
    const n = Array.isArray(b.items) ? b.items.length : 0;
    const todo = snap && ux ? baroTodo(b.items, snap, ux) : [], k = todo.length;
    out.push({ key: `baro:${int(b.activation)}`, title: k ? `바로 키티어 도착 · 마스터 안 한 것 ${k}개` : "바로 키티어 도착",
      text: `${b.location ?? ""}${n ? ` · 물건 ${n}개` : ""}${k ? ` · ${todo.slice(0, 3).join(", ")}${k > 3 ? ` 외 ${k - 3}개` : ""}` : ""}` });
  }
  const c = w.circuit;
  if (p.circuit && c && typeof c === "object" && !Array.isArray(c) && int(c.activation) <= now && now < int(c.expiry)) {
    const [frames, goods] = circuitTodo(c, snap);
    if (frames.length || goods.length) {
      const parts = [...(frames.length ? [`마스터 안 한 워프레임 ${frames.join(", ")}`] : []), ...(goods.length ? [`좋은 인카논 ${goods.join(", ")}`] : [])];
      out.push({ key: `circuit:${int(c.activation)}`, title: "두비리 순환로 이번 주 보상", text: parts.join(" · ") });
    }
  }
  if (p.vendor && w.vendors && typeof w.vendors === "object" && !Array.isArray(w.vendors)) out.push(...vendorAlerts(w.vendors, now));
  return out;
}

// 코다·테넷 상인: 월드 vendors(위키 사용자 제보) 중 이번 순환 보너스 50% 이상 → 상인마다 순환에 한 번 (PC alerts.vendor_alerts)
export const VENDOR_HOT = 50;
export function vendorAlerts(v, now) {
  const out = [];
  const num = (x) => (typeof x === "number" && Number.isFinite(x) ? x : 0), s = (x) => (typeof x === "string" ? x : "");
  for (const [kind, label] of [["coda", "코다 무기"], ["tenet", "테넷 근접 무기"]]) {
    const x = v[kind];
    if (!x || typeof x !== "object" || Array.isArray(x) || !(int(x.start) <= now && now < int(x.expiry)) || !Array.isArray(x.items)) continue;
    const hot = x.items.filter((it) => it && typeof it === "object" && num(it.pct) >= VENDOR_HOT);
    if (hot.length) out.push({ key: `vendor:${kind}:${int(x.start)}`, title: `${label} 보너스 50% 넘음`,
      text: hot.map((it) => `${s(it.name)} ${s(it.el)} ${num(it.pct)}%`).join(" · ") });
  }
  return out;
}

// 순환로: [일반 워프레임 중 게임 기록 코드가 n·p 인 것, 강철의 길 인카논 중 좋은 것 (강력 추천은 이름 뒤에 표시)]
export function circuitTodo(c, snap) {
  const it = obj(obj(snap).items), frames = [], goods = [];
  for (const x of Array.isArray(c.normal) ? c.normal : []) {
    if (!x || typeof x !== "object") continue;
    let v = x.k && Object.hasOwn(it, String(x.k ?? "")) ? it[String(x.k ?? "")] : null;
    v = Array.isArray(v) && v.length ? v[0] : null;
    if (Array.isArray(v) && v.length && (v[0] === "n" || v[0] === "p")) frames.push(String(x.name ?? ""));
  }
  for (const x of Array.isArray(c.hard) ? c.hard : []) {
    if (x && typeof x === "object" && Number.isInteger(x.g) && x.g >= 1) goods.push(String(x.name ?? "") + (x.g >= 2 ? " (강력 추천)" : ""));
  }
  return [frames, goods];
}

// ---------------------------------------------------------------- 바로 키티어: 내가 마스터 안 한 물건
// mx = docs/data/mastery.json ({열쇠: [[u…], 랭크, 단위, 마스터] | {b: […], p: […]}}) → {u: [열쇠, "b"|"p"|""]} (먼저 나온 것)
export function baroIndex(mx) {
  const out = {};
  const add = (spec, k, part) => {
    for (const u of Array.isArray(spec) && Array.isArray(spec[0]) ? spec[0] : []) if (typeof u === "string" && !Object.hasOwn(out, u)) out[u] = [k, part];
  };
  for (const [k, v] of Object.entries(obj(mx))) {
    if (Array.isArray(v)) add(v, k, "");
    else for (const part of ["b", "p"]) add(obj(v)[part], k, part);
  }
  return out;
}
// 바로 물건(u) 중 내 게임 기록(snapshot.items 코드)이 'n'(안 함)·'p'(랭크 중)인 것의 이름 (바로가 늘어놓은 순서)
export function baroTodo(items, snap, ux) {
  const it = obj(obj(snap).items), out = [];
  for (const x of Array.isArray(items) ? items : []) {
    if (!x || typeof x !== "object") continue;
    const u = String(x.u ?? "");
    if (!Object.hasOwn(ux, u)) continue;
    const [k, part] = ux[u];
    let v = Object.hasOwn(it, k) ? it[k] : null;
    if (part) v = Array.isArray(v) ? v[part === "p" ? 1 : 0] : null;
    const code = Array.isArray(v) ? v[0] : null;
    if (code === "n" || code === "p") out.push(String(x.name ?? ""));
  }
  return out;
}

// ---------------------------------------------------------------- 숙제
function weeksBetween(a, b) {
  const da = Date.parse(String(a).slice(1) + "T00:00:00Z"), db = Date.parse(String(b).slice(1) + "T00:00:00Z");
  if (Number.isNaN(da) || Number.isNaN(db)) return 0;
  return Math.max(0, Math.floor(Math.round((db - da) / 86400000) / 7));
}

export function choresLeft(d, now) {
  if (!d || typeof d !== "object" || !Array.isArray(d.items)) return [];
  const wk = weekKey(now);
  const prog = obj(d.progress);
  const left = [];
  for (const it of d.items) {
    if (!it || typeof it !== "object" || it.graduated) continue;
    const p = obj(prog[it.id]);
    if (it.cycle === "weekly") {
      const cnt = p.period === wk ? int(p.count) : 0;
      if (cnt < Math.max(1, int(it.max) || 1)) left.push(String(it.name ?? ""));
    } else if (it.cycle === "tickets") {
      const per = Math.max(1, Math.min(20, int(it.perWeek) || 3));
      const cap = Math.max(per, Math.min(99, int(it.cap) || per * 2));
      let tickets;
      if (!("left" in p)) tickets = per;
      else {
        tickets = int(p.left);
        const weeks = weeksBetween(String(p.week || wk), wk);
        if (weeks) tickets = Math.min(cap, tickets + per * weeks);
        tickets = Math.max(0, Math.min(cap, tickets));
      }
      const must = Math.max(0, tickets + per - cap);
      if (must) left.push(`${it.name ?? ""} (${must}장)`);
    }
  }
  const pu = obj(d.pulses);
  let used = 0;
  if (pu.period === wk) {
    used = int(pu.netracell) * PULSE_COST.netracell
      + (pu.deepArchimedea ? PULSE_COST.deepArchimedea : 0) + (pu.temporalArchimedea ? PULSE_COST.temporalArchimedea : 0);
  }
  if (PULSES_PER_WEEK - used > 0) left.push(`탐색 펄스 ${PULSES_PER_WEEK - used}개`);
  return left;
}

export function choresDue(d, p, now) {
  if (!alClean(p).chores) return [];
  const reset = weekStart(now) + 7 * 86400000;
  if (!(reset - CHORE_LEAD <= now && now < reset)) return [];
  const left = choresLeft(d, now);
  if (!left.length) return [];
  const hours = Math.ceil((reset - now) / 3600000);
  const more = left.length > 4 ? ` 외 ${left.length - 4}개` : "";
  return [{ key: `chores:${weekKey(now)}`, title: `주간 숙제 마감까지 ${hours}시간`, text: "남은 것: " + left.slice(0, 4).join(", ") + more }];
}

// ---------------------------------------------------------------- 커뮤니티 (읽음 기록 notify + 서버에서 읽은 것 → 알릴 것)
export function nClean(d) {
  d = obj(d);
  const out = { base: int(d.base), read: {}, acc: null };
  for (const [i, v] of Object.entries(obj(d.read))) if (i) out.read[i] = int(v);
  if (Array.isArray(d.acc)) out.acc = [...new Set(d.acc.map(String).filter(Boolean))];
  return out;
}
export const nFloor = (st, now) => Math.max(st.base, now - N_WINDOW);
const EDIT_F = { title: "제목", body: "내용", mods: "모드", arcanes: "아케인", shards: "샤드", forma: "포르마", link: "링크", images: "사진" };
const EDIT_OP = { add: "추가", mod: "변경", del: "삭제" };
const snip = (t, n = 60) => { t = String(t || "").split(/\s+/).filter(Boolean).join(" "); return t.length <= n ? t : t.slice(0, n - 1) + "…"; };

// 사람 태그 (@이름): PC notify.py TAG_CH·tag_names·tagged 와 같게
const TAG_CH = "0-9A-Za-z가-힣_.\\-";
const TAG_NAME = new RegExp(`^[${TAG_CH}]{2,24}$`), TAG_CHAR = new RegExp(`[${TAG_CH}]`);
export function tagNames(mine, myc) {  // 내 글·댓글(최근 것부터)에 쓴 이름 중 태그로 찾을 것 (최근 3개)
  const out = [];
  for (const r of [...mine, ...myc]) {
    const n = String(r.author || "").trim();
    if (TAG_NAME.test(n) && !out.some((x) => x.toLowerCase() === n.toLowerCase())) out.push(n);
  }
  return out.slice(0, 3);
}
export function tagged(text, names) {  // 본문에 '@이름' (대소문자 무시, 뒤에 이름 글자가 더 붙으면 다른 사람)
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

// raw: {mine:[id], posts:{id:{title,board}}, comments:[{id,post_id,author,at,body}], accepted:[{id,post_id}],
//       bugs:[{id,title,board,author,at}], edits:[{post_id,editor,at,changes}],
//       names:[내 이름], tags:[{post_id,author,at,body}] (본문에 '@내이름'이 있을 수 있는 남의 글·댓글)}  (at = ms)
// → [{key, at, kind, open, title, text}]  (at 이 기록보다 크면 새 알림 — 안드로이드 alerted 와 같음)
export function communityItems(raw, st, now) {
  const fl = nFloor(st, now), read = st.read, mine = new Set(raw.mine), out = [];
  const after = (pid) => Math.max(fl, read[pid] || 0);
  const tg = {};  // 나를 태그함: 글마다 하나로, 그 글의 '새 댓글' 알림 대신
  for (const t of raw.tags || []) {
    const p = raw.posts[t.post_id];
    if (!p || !(t.at > after(t.post_id)) || !tagged(t.body, raw.names || [])) continue;
    (tg[t.post_id] ||= []).push(t);
  }
  for (const [pid, ts] of Object.entries(tg)) {
    const last = ts.reduce((x, y) => (y.at > x.at ? y : x));
    out.push({ key: `mention:${pid}`, at: last.at, kind: "mention", open: pid, title: `태그 · ${raw.posts[pid].title || ""}`,
      text: `${last.author || ""} 님이 나를 태그했습니다${ts.length > 1 ? ` (${ts.length}개)` : ""}: ${snip(last.body)}` });
  }
  const groups = {};
  for (const c of raw.comments) (groups[c.post_id] ||= []).push(c);
  for (const [pid, cs] of Object.entries(groups)) {
    const p = raw.posts[pid];
    if (!p || tg[pid]) continue;
    const fresh = cs.filter((c) => c.at > after(pid));
    if (!fresh.length) continue;
    const last = fresh.reduce((x, y) => (y.at > x.at ? y : x));
    const word = p.board === "qna" ? "답변" : "댓글";
    out.push({ key: `comment:${pid}`, at: last.at, kind: "comment", open: pid, title: p.title || "",
      text: `${mine.has(pid) ? "내 글" : "댓글 단 글"}에 새 ${word}${fresh.length > 1 ? ` ${fresh.length}개` : ""} · ${last.author || ""}: ${snip(last.body)}` });
  }
  if (st.acc) {
    const acc = new Set(st.acc);
    for (const c of raw.accepted) {
      const p = raw.posts[c.post_id];
      if (!p || acc.has(c.id)) continue;
      out.push({ key: `acc:${c.id}`, at: 1, kind: "accepted", open: c.post_id, title: `답 채택 · ${p.title || ""}`, text: "내 답이 채택되었습니다" });
    }
  }
  for (const b of raw.bugs) {
    if (!(b.at > after(b.id))) continue;
    const idea = b.board === "idea";
    out.push({ key: `bug:${b.id}`, at: b.at, kind: "bug", open: b.id, title: `${idea ? "건의" : "버그 신고"} · ${b.title || ""}`,
      text: `${idea ? "새 건의" : "새 버그 신고"} · ${b.author || ""} 님` });
  }
  const eg = {};
  for (const e of raw.edits) (eg[e.post_id] ||= []).push(e);
  for (const [pid, es] of Object.entries(eg)) {
    const p = raw.posts[pid];
    if (!p) continue;
    const fresh = es.filter((e) => e.at > after(pid));
    if (!fresh.length) continue;
    const last = fresh.reduce((x, y) => (y.at > x.at ? y : x));
    const seen = new Set(), parts = [];
    for (const e of fresh) for (const c of Array.isArray(e.changes) ? e.changes : []) {
      if (seen.has(c.f)) continue;
      seen.add(c.f);
      parts.push(`${EDIT_F[c.f] || c.f} ${EDIT_OP[c.op] || "변경"}`);
    }
    out.push({ key: `edit:${pid}`, at: last.at, kind: "edited", open: pid, title: `내 글 수정됨 · ${p.title || ""}`,
      text: `관리자 ${last.editor || ""} 님이 내 글을 수정했습니다${parts.length ? " · " + parts.join(", ") : ""}` });
  }
  return out.sort((x, y) => y.at - x.at);
}
