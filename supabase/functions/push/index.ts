// 휴대폰 알림(웹 푸시) 보내기 — Supabase Edge Function push (아이폰 '홈 화면에 추가' 앱, 안드로이드 크롬 등)
//  - supabase/push_cron.sql (pg_cron)이 10분마다 부른다. 4분 안에 다시 부르면 아무것도 안 함 (누가 주소를 불러도 괜찮게).
//  - 구독(wf_push, setup.sql v16)마다: 내 저장 공간(user_data: 읽음 기록 notify · 숙제 chores · 알림 설정 alerts)
//    + 월드 정보(Edge Function world = world_cache) → rules.js 규칙으로 알릴 것 → 아직 안 보낸 것만 보냄 (sent 에 적어 둠).
//  - 규칙은 rules.js (PC alerts.py · 안드로이드 Notify.kt · 휴대폰 docs/app.js 와 같게 — 한쪽을 바꾸면 나머지도).
//  - VAPID 열쇠는 Supabase 비밀값 VAPID_KEYS (JWK JSON, 저장소에 없음). 공개 열쇠는 docs/app.js 의 VAPID_PUBLIC.
//  - DB 는 함수 안에서만 보이는 SUPABASE_DB_URL 로 직접 (wf_push·user_data 는 밖에서 못 읽음).
//  - 배포: supabase functions deploy push --no-verify-jwt
import postgres from "npm:postgres@3.4.5";
import * as webpush from "jsr:@negrel/webpush@0.5.0";
import { alClean, baroIndex, choresDue, communityItems, nClean, nFloor, tagNames, worldAlerts } from "./rules.js";

const sql = postgres(Deno.env.get("SUPABASE_DB_URL") || "", { prepare: false, max: 2, idle_timeout: 20 });
const GAP = 4 * 60_000;            // 이보다 짧은 간격으로는 다시 안 돎
const PER_DEVICE = 4;              // 한 번에 한 기기에 따로 보내는 알림 수 (넘으면 '새 알림 N개' 하나로)
const KEEP = 31 * 86400_000;       // 보낸 기록 보관
const CONTACT = "https://issac-98.github.io/wf-mastery-sync/";

type Item = { key: string; at: number; kind: string; open: string; title: string; text: string };

let server: webpush.ApplicationServer | null = null;
async function appServer(): Promise<webpush.ApplicationServer> {
  if (!server) {
    const keys = JSON.parse(Deno.env.get("VAPID_KEYS") || "null");
    if (!keys?.privateKey) throw new Error("VAPID_KEYS 비밀값이 없습니다");
    server = await webpush.ApplicationServer.new({ contactInformation: CONTACT, vapidKeys: await webpush.importVapidKeys(keys) });
  }
  return server;
}

/** 이번 차례를 잡음 (마지막으로 돈 지 4분이 안 됐으면 false) */
async function claim(now: number): Promise<boolean> {
  const r = await sql`insert into public.wf_meta (k, v) values ('push_at', ${String(now)})
    on conflict (k) do update set v = excluded.v
    where coalesce(nullif(public.wf_meta.v, ''), '0')::bigint < ${now - GAP}
    returning k`;
  return r.length > 0;
}

async function world(): Promise<any> {
  const base = (Deno.env.get("SUPABASE_URL") || "").replace(/\/$/, "");
  try {
    const r = await (await fetch(`${base}/functions/v1/world`, { signal: AbortSignal.timeout(25_000) })).json();
    if (r?.data) return r.data;
  } catch (e) { console.error("world", e); }
  const rows = await sql`select data from public.world_cache where id = 1`;
  return rows[0]?.data || null;
}

const ms = (d: unknown) => (d instanceof Date ? d.getTime() : Date.parse(String(d)) || 0);

/** 커뮤니티: docs/app.js nFetch 와 같은 것을 DB 에서 바로 읽음 */
async function community(owner: string, st: ReturnType<typeof nClean>, now: number): Promise<Item[]> {
  const me = owner.slice(0, 16);  // author_id = 열쇠 앞 16글자
  const since = new Date(nFloor(st, now));
  const admin = (await sql`select 1 from public.wf_admins where author_key = ${owner}`).length > 0;
  const mine = await sql`select id::text as id, title, board, author from public.posts where author_id = ${me} order by created_at desc limit 100`;
  const myc = await sql`select id::text as id, post_id::text as post_id, accepted, author from public.post_comments
    where author_id = ${me} order by created_at desc limit 300`;
  // 나를 태그한 글·댓글 (본문에 '@내이름', docs/app.js nFetch 와 같은 조건)
  const names = tagNames(mine, myc);
  const pats = names.map((n) => `%@${n}%`);
  const tposts = names.length ? await sql`select id::text as id, title, board, author, created_at, body from public.posts
    where author_id <> ${me} and created_at > ${since} and body ilike any(${sql.array(pats)}::text[]) order by created_at desc limit 50` : [];
  const tcomments = names.length ? await sql`select post_id::text as post_id, author, created_at, body from public.post_comments
    where author_id <> ${me} and created_at > ${since} and body ilike any(${sql.array(pats)}::text[]) order by created_at desc limit 100` : [];
  const mineIds = mine.map((p) => p.id as string);
  const watch = [...new Set([...mineIds, ...myc.map((c) => c.post_id as string)])].slice(0, 150);
  const comments = watch.length ? await sql`select id::text as id, post_id::text as post_id, author, created_at, body
    from public.post_comments where post_id = any(${sql.array(watch)}::uuid[]) and author_id <> ${me} and created_at > ${since}
    order by created_at desc limit 300` : [];
  const bugs = admin ? await sql`select id::text as id, title, board, author, created_at from public.posts
    where board in ('bug', 'idea') and author_id <> ${me} and created_at > ${since} order by created_at desc limit 50` : [];
  const edits = mineIds.length ? await sql`select post_id::text as post_id, editor, created_at, changes from public.post_edits
    where post_id = any(${sql.array(mineIds)}::uuid[]) and by_admin and editor_id <> ${me} and created_at > ${since}
    order by created_at desc limit 100` : [];
  const accepted = myc.filter((c) => c.accepted);
  const posts: Record<string, { title: string; board: string }> = Object.fromEntries(mine.map((p) => [p.id, { title: p.title, board: p.board }]));
  for (const p of tposts) posts[p.id] ||= { title: p.title, board: p.board };
  const acc = new Set(st.acc || []);
  const need = [...new Set([...comments.map((c) => c.post_id as string),
    ...accepted.filter((c) => !acc.has(c.id)).map((c) => c.post_id as string),
    ...tcomments.map((c) => c.post_id as string)])].filter((i) => !posts[i]);
  if (need.length) {
    for (const p of await sql`select id::text as id, title, board from public.posts where id = any(${sql.array(need.slice(0, 150))}::uuid[])`) {
      posts[p.id] = { title: p.title, board: p.board };
    }
  }
  return communityItems({
    mine: mineIds, posts,
    comments: comments.map((c) => ({ id: c.id, post_id: c.post_id, author: c.author, body: c.body, at: ms(c.created_at) })),
    accepted: accepted.map((c) => ({ id: c.id, post_id: c.post_id })),
    bugs: bugs.map((b) => ({ id: b.id, title: b.title, board: b.board, author: b.author, at: ms(b.created_at) })),
    edits: edits.map((e) => ({ post_id: e.post_id, editor: e.editor, changes: e.changes, at: ms(e.created_at) })),
    names,
    tags: [...tposts.map((p) => ({ post_id: p.id, author: p.author, body: p.body, at: ms(p.created_at) })),
      ...tcomments.map((c) => ({ post_id: c.post_id, author: c.author, body: c.body, at: ms(c.created_at) }))],
  }, st, now);
}

// 바로 키티어 '마스터 안 한 것' — 이름 맞추기는 휴대폰과 같은 GitHub Pages 의 data/mastery.json (하루 기억)
let UX: { at: number; ux: Record<string, [string, string]> | null } = { at: 0, ux: null };
async function baroUx(now: number) {
  if (!UX.ux || now - UX.at > 86400000) {
    try {
      const mx = await (await fetch(CONTACT + "data/mastery.json", { signal: AbortSignal.timeout(20_000) })).json();
      UX = { at: now, ux: baroIndex(mx) };
    } catch (e) { console.error("mastery.json", e); }
  }
  return UX.ux;
}

async function itemsFor(owner: string, data: any, w: any, now: number, ux: any): Promise<Item[]> {
  const d = data && typeof data === "object" ? data : {};
  const p = alClean(d.alerts);
  const out: Item[] = [
    ...worldAlerts(w, p, now, d.snapshot && typeof d.snapshot === "object" ? d.snapshot : null, ux).map((x: any) => ({ ...x, at: 1, kind: "world", open: "world" })),
    ...choresDue(d.chores, p, now).map((x: any) => ({ ...x, at: 1, kind: "chores", open: "chores" })),
  ];
  const st = nClean(d.notify);
  if (st.base) {  // 웹 화면에서 알림을 한 번도 안 봤으면 기준 시각이 없음 (안드로이드와 같음)
    try { out.push(...await community(owner, st, now)); } catch (e) { console.error("community", e); }
  }
  return out;
}

const isNew = (it: Item, sent: Record<string, number>) => (it.at === 1 ? !(it.key in sent) : it.at > (sent[it.key] || 0));

async function run(now: number) {
  const subs = await sql`select endpoint, owner_key, sub, sent, fails from public.wf_push`;
  if (!subs.length) return { subs: 0, sent: 0 };
  const owners = [...new Set(subs.map((s) => s.owner_key as string))];
  const rows = await sql`select owner_key, data from public.user_data where owner_key = any(${sql.array(owners)})`;
  const dataOf = Object.fromEntries(rows.map((r) => [r.owner_key, r.data]));
  const w = await world();
  const ux = w?.baro?.items?.length ? await baroUx(now) : null;
  const byOwner: Record<string, Item[]> = {};
  for (const o of owners) byOwner[o] = await itemsFor(o, dataOf[o], w, now, ux);
  const as = await appServer();
  let sentN = 0, gone = 0;
  for (const s of subs) {
    const sent: Record<string, number> = s.sent && typeof s.sent === "object" ? { ...s.sent } : {};
    const fresh = byOwner[s.owner_key].filter((it) => isNew(it, sent));
    if (!fresh.length) continue;
    const msgs = fresh.length > PER_DEVICE
      ? [...fresh.slice(0, PER_DEVICE - 1), { key: "many", open: "", title: `새 알림 ${fresh.length - PER_DEVICE + 1}개 더`, text: "앱을 열어서 확인해 주세요" }]
      : fresh;
    let ok = true;
    try {
      const sub = as.subscribe(s.sub);
      for (const m of msgs) {
        await sub.pushTextMessage(JSON.stringify({ title: m.title, body: m.text, tag: m.key, open: m.open }), { ttl: 6 * 3600 });
        sentN++;
      }
    } catch (e) {
      ok = false;
      const st = e instanceof webpush.PushMessageError ? e.response.status : 0;
      if (st === 404 || st === 410 || (s.fails || 0) >= 20) {  // 구독이 없어짐 (앱을 지웠거나 알림을 끔)
        await sql`delete from public.wf_push where endpoint = ${s.endpoint}`;
        gone++;
        continue;
      }
      console.error("send", st || e);
      await sql`update public.wf_push set fails = fails + 1 where endpoint = ${s.endpoint}`;
      continue;
    }
    for (const it of fresh) sent[it.key] = it.at === 1 ? now : it.at;
    const kept = Object.fromEntries(Object.entries(sent).filter(([, v]) => now - Number(v) < KEEP));
    if (ok) await sql`update public.wf_push set sent = ${sql.json(kept)}, fails = 0, last_ok = now() where endpoint = ${s.endpoint}`;
  }
  return { subs: subs.length, sent: sentN, gone };
}

Deno.serve(async () => {
  const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  const now = Date.now();
  try {
    if (!(await claim(now))) return json({ skip: true });
    return json(await run(now));
  } catch (e) {
    console.error(e);
    return json({ error: String((e as Error)?.message || e) }, 500);
  }
});
