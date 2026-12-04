// 워프레임 마켓 시세 (휴대폰 웹앱용 중계, Supabase Edge Function)
//  GET ?s=saryn_prime_set,saryn_prime_blueprint  → { prices: { slug: { sell, buy } } }
//   sell = 지금 접속 중인 사람의 가장 싼 판매가, buy = 가장 비싼 구매가 (플래티넘, 없으면 null)
//  - warframe.market 은 브라우저에서 바로 부를 수 없게(CORS) 막혀 있어서 여기서 대신 부른다. 읽기만.
//  - 마켓 서버 부담을 줄이려고: 한 번에 12개까지, 하나씩 0.35초 간격, 10분 기억.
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

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
  const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { ...CORS, "Content-Type": "application/json", "Cache-Control": "public, max-age=300" } });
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
