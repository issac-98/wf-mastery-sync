// 워프레임 마켓 시세 (휴대폰 웹앱용 중계, Supabase Edge Function)
//  GET ?s=saryn_prime_set,saryn_prime_blueprint  → { prices: { slug: { sell, buy } } }
//   sell = 지금 접속 중인 사람의 가장 싼 판매가, buy = 가장 비싼 구매가 (플래티넘, 없으면 null)
//  - warframe.market 은 브라우저에서 바로 부를 수 없게(CORS) 막혀 있어서 여기서 대신 부른다. 읽기만.
//  - 마켓 서버 부담을 줄이려고: 한 번에 12개까지, 하나씩 0.35초 간격, 10분 기억.
//  GET ?riven=<무기 영문 이름> → 리벤 경매 시세 (아래)
//  - 배포: supabase functions deploy market-price --no-verify-jwt  (로그인 없이 공개)
const API = "https://api.warframe.market/v2/orders/item/";
const TTL = 10 * 60_000;
const MAX = 12;
type Price = { sell: number | null; buy: number | null };
const cache = new Map<string, { at: number; p: Price }>();
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, OPTIONS", "Access-Control-Allow-Headers": "*" };
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function one(slug: string): Promise<Price> {
  const r = await fetch(API + slug + "/top", { headers: { Accept: "application/json", "User-Agent": "wf-helper (friends tool)", Language: "en" } });
  if (r.status === 404) return { sell: null, buy: null };
  if (!r.ok) throw new Error(`market HTTP ${r.status}`);
  const d = (await r.json()).data || {};
  const plat = (list: any[], pick: (a: number, b: number) => number) =>
    (list || []).reduce((v: number | null, o: any) => (typeof o?.platinum === "number" ? (v == null ? o.platinum : pick(v, o.platinum)) : v), null);
  return { sell: plat(d.sell, Math.min), buy: plat(d.buy, Math.max) };
}

// ---------------------------------------------------------------- 리벤 시세 (2.20.0)
//  GET ?riven=<무기 영문 이름> → { ok, slug, url, total, online, min, median, minAll, minUnrolled, list:[…] }
//  PC wf_mastery_sync/market.py 의 riven_slug · parse_auctions 와 같은 규칙 (한쪽을 바꾸면 다른 쪽도).
const WEAPONS = "https://api.warframe.market/v2/riven/weapons";
const AUCTIONS = "https://api.warframe.market/v1/auctions/search?type=riven&sort_by=price_asc&weapon_url_name=";
const SITE = "https://warframe.market/ko";
const PREFIX = ["kuva ", "tenet ", "coda ", "dual coda ", "prisma ", "dex ", "mk1-", "rakta ", "sancti ", "secura ", "synoid ",
  "telos ", "vaykor ", "carmine ", "ceti ", "mara "];
const SUFFIX = [" prime", " vandal", " wraith"];
const ONLINE = ["ingame", "online"];
const H = { Accept: "application/json", "User-Agent": "wf-helper (friends tool)", Language: "en" };
let weapons: { at: number; idx: Record<string, string> } | null = null;
const rivenCache = new Map<string, { at: number; r: any }>();

async function rivenIndex(): Promise<Record<string, string>> {
  if (weapons && Date.now() - weapons.at < 24 * 3600_000) return weapons.idx;
  const r = await fetch(WEAPONS, { headers: H });
  if (!r.ok) throw new Error(`market HTTP ${r.status}`);
  const idx: Record<string, string> = {};
  for (const x of (await r.json()).data || []) {
    const n = String(x?.i18n?.en?.name || "").trim().toLowerCase();
    if (n && x.slug && !(n in idx)) idx[n] = x.slug;
  }
  weapons = { at: Date.now(), idx };
  return idx;
}

export function rivenSlug(name: string, idx: Record<string, string>): string | null {
  const n = String(name || "").trim().toLowerCase();
  if (!n) return null;
  let base = n;
  for (const s of SUFFIX) if (base.endsWith(s)) base = base.slice(0, -s.length);
  const cands = [n, base];
  for (const p of PREFIX) if (base.startsWith(p)) cands.push(base.slice(p.length));
  for (const c of cands) if (c in idx) return idx[c];
  return null;
}

export function parseAuctions(data: any, n = 5) {
  const rows: any[] = [];
  for (const a of data?.payload?.auctions || []) {
    if (!a || typeof a !== "object" || a.closed || a.private || a.visible === false) continue;
    const price = typeof a.buyout_price === "number" ? a.buyout_price : a.starting_price;
    if (typeof price !== "number") continue;
    const it = a.item || {}, ow = a.owner || {};
    rows.push({
      price: Math.trunc(price), bid: a.buyout_price == null, rerolls: Math.trunc(Number(it.re_rolls) || 0),
      mr: it.mastery_level ?? null, rank: it.mod_rank ?? null, polarity: it.polarity || "", name: it.name || "",
      attrs: (it.attributes || []).filter((x: any) => x && typeof x === "object").map((x: any) => ({ s: x.url_name || "", v: x.value ?? null, pos: !!x.positive })),
      seller: ow.ingame_name || "", status: ow.status || "offline", id: a.id || "",
    });
  }
  rows.sort((x, y) => x.price - y.price || (x.id < y.id ? -1 : x.id > y.id ? 1 : 0));
  const on = rows.filter((r) => ONLINE.includes(r.status));
  const ps = on.map((r) => r.price);
  const unrolled = rows.filter((r) => r.rerolls === 0).map((r) => r.price);
  return { total: rows.length, online: on.length, min: ps.length ? ps[0] : null, median: ps.length ? ps[Math.floor((ps.length - 1) / 2)] : null,
    minAll: rows.length ? rows[0].price : null, minUnrolled: unrolled.length ? unrolled[0] : null,
    list: [...on, ...rows.filter((r) => !ONLINE.includes(r.status))].slice(0, n) };
}

async function rivenPrices(name: string) {
  const slug = rivenSlug(name, await rivenIndex());
  if (!slug) return { ok: false, message: "이 무기는 마켓에 리벤 경매가 없습니다." };
  let hit = rivenCache.get(slug);
  if (!hit || Date.now() - hit.at > TTL) {
    const r = await fetch(AUCTIONS + encodeURIComponent(slug), { headers: H });
    if (!r.ok) throw new Error(`market HTTP ${r.status}`);
    hit = { at: Date.now(), r: parseAuctions(await r.json()) };
    rivenCache.set(slug, hit);
  }
  const q = new URLSearchParams({ type: "riven", weapon_url_name: slug, sort_by: "price_asc" });
  return { ok: true, slug, url: `${SITE}/auctions/search?${q}`, auctionUrl: `${SITE}/auction/`, ...hit.r };
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
  const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { ...CORS, "Content-Type": "application/json", "Cache-Control": "public, max-age=300" } });
  const riven = new URL(req.url).searchParams.get("riven");
  if (riven != null) {
    try {
      return json(await rivenPrices(riven.slice(0, 80)));
    } catch (e) {
      return json({ ok: false, message: "리벤 시세를 불러오지 못했습니다. 잠시 뒤 다시 해 주세요.", error: String((e as Error)?.message || e) });
    }
  }
  const slugs = [...new Set((new URL(req.url).searchParams.get("s") || "").split(","))]
    .map((s) => s.trim()).filter((s) => /^[a-z0-9_]{2,80}$/.test(s)).slice(0, MAX);
  if (!slugs.length) return json({ prices: {} });
  const prices: Record<string, Price> = {};
  let called = 0, error = "";
  for (const s of slugs) {
    const hit = cache.get(s);
    if (hit && Date.now() - hit.at < TTL) { prices[s] = hit.p; continue; }
    if (called++) await sleep(350);
    try {
      const p = await one(s);
      cache.set(s, { at: Date.now(), p });
      prices[s] = p;
    } catch (e) {
      error = String((e as Error)?.message || e);
    }
  }
  return json({ prices, ...(error ? { error } : {}) });
});
