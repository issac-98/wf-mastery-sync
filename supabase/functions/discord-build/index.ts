// 디스코드 /빌드 명령어 (Supabase Edge Function, 디스코드 Interactions 주소로 등록)
//  /빌드 이름:<워프레임·무기 이름>  → 커뮤니티 빌드 글 중 추천 많은 것 하나를 모드·샤드·사진과 함께 + 다른 빌드 몇 개
//  - PC를 켜 두지 않아도 항상 답한다. 글은 읽기만 (공개 키, setup.sql 의 읽기 권한 그대로)
//  - 디스코드가 보낸 요청인지 Ed25519 서명으로 확인 (DISCORD_PUBLIC_KEY = 개발자 페이지의 공개 키, 비밀값 아님)
//  - 배포: supabase functions deploy discord-build --no-verify-jwt  (디스코드는 Supabase 로그인 토큰을 안 보냄)
const PUBLIC_KEY = Deno.env.get("DISCORD_PUBLIC_KEY") ?? "";
const SITE = "https://issac-98.github.io/wf-mastery-sync/";
const POST_COLS = "id,title,body,author,author_mr,item_name,slot,mods,arcanes,shards,forma,likes,comment_count,image_count,created_at";

// ---------------------------------------------------------------- 서명 확인
const hex = (h: string) => new Uint8Array((h.match(/../g) ?? []).map((b) => parseInt(b, 16)));
let keyP: Promise<CryptoKey> | null = null;
async function verified(req: Request, body: string): Promise<boolean> {
  const sig = req.headers.get("X-Signature-Ed25519"), ts = req.headers.get("X-Signature-Timestamp");
  if (!sig || !ts || !PUBLIC_KEY) return false;
  keyP ??= crypto.subtle.importKey("raw", hex(PUBLIC_KEY), { name: "Ed25519" }, false, ["verify"]);
  try {
    return await crypto.subtle.verify({ name: "Ed25519" }, await keyP, hex(sig), new TextEncoder().encode(ts + body));
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------- 휴대폰 웹앱의 고정 자료 (Supabase 주소·공개 키, 모드 한국어 이름)
type Meta = { rest: string; key: string };
type Mods = { mods: Record<string, string[]>; arcanes: Record<string, string[]>; shards: { colors: { id: string; name: string }[]; stats: Record<string, { id: string; name: string; v: string[] }[]> } };
let metaP: Promise<Meta> | null = null, modsP: Promise<Mods> | null = null;
const meta = () => (metaP ??= fetch(SITE + "data/meta.json").then((r) => r.json()).then((m) => ({
  rest: m.supabase.rest || `${String(m.supabase.url).replace(/\/$/, "")}/rest/v1`, key: m.supabase.key,
})));
const mods = () => (modsP ??= fetch(SITE + "data/mods.json").then((r) => r.json()));

async function rest(path: string, params: Record<string, string>) {
  const m = await meta();
  const qs = new URLSearchParams(params).toString().replace(/%2C/g, ",").replace(/%28/g, "(").replace(/%29/g, ")").replace(/%2A/g, "*");
  const r = await fetch(`${m.rest}/${path}?${qs}`, { headers: { apikey: m.key, Accept: "application/json" } });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}
// 웹앱 loadPosts 와 같이: 검색어에서 PostgREST 에 문제 되는 글자 빼기
const clean = (q: string) => String(q || "").replace(/[,()*:."'\\%]/g, " ").trim().split(/\s+/).filter(Boolean).join(" ").slice(0, 30);
const snip = (t: string, n: number) => { t = String(t || "").trim(); return t.length <= n ? t : t.slice(0, n - 1) + "…"; };

async function search(q: string, limit = 6) {
  const w = clean(q);
  const params: Record<string, string> = { select: POST_COLS, board: "eq.build", order: "likes.desc,created_at.desc", limit: String(limit) };
  if (w) params.or = `(item_name.ilike.*${w}*,title.ilike.*${w}*,item_key.ilike.*${w}*)`;
  return await rest("posts", params) as Record<string, any>[];
}

// ---------------------------------------------------------------- 빌드 → 디스코드 카드
const TOP = ["aura", "stance", "exilus"];
const LABEL: Record<string, string> = { aura: "오라", stance: "스탠스", exilus: "엑실러스" };
function card(p: Record<string, any>, md: Mods, others: Record<string, any>[]) {
  const ms = [...(p.mods || [])].sort((a, b) => {
    const k = (m: any) => (TOP.includes(m.s) ? TOP.indexOf(m.s) - 10 : Number(m.s ?? 99));
    return k(a) - k(b);
  });
  const modLines = ms.map((m: any) => `${TOP.includes(m.s) ? `[${LABEL[m.s]}] ` : ""}${md.mods[m.n]?.[0] || m.n}${m.r != null ? ` (${m.r})` : ""}`);
  const arcs = (p.arcanes || []).map((a: any) => md.arcanes[a.n]?.[0] || a.n);
  const colors = Object.fromEntries((md.shards?.colors || []).map((c) => [c.id, c.name]));
  const shards = (p.shards || []).map((s: any) => {
    const st = (md.shards?.stats?.[s.c] || []).find((x) => x.id === s.s);
    return `${colors[s.c] || s.c} · ${st ? `${st.name} ${st.v[s.t ? 1 : 0]}` : s.s}${s.t ? " (타우)" : ""}`;
  });
  const fields: { name: string; value: string; inline?: boolean }[] = [];
  if (modLines.length) fields.push({ name: `모드 ${modLines.length}개`, value: snip(modLines.join("\n"), 1024) });
  if (arcs.length) fields.push({ name: "아케인", value: snip(arcs.join("\n"), 1024), inline: true });
  if (shards.length) fields.push({ name: "집정관 샤드", value: snip(shards.join("\n"), 1024), inline: true });
  if (p.forma) fields.push({ name: "포르마", value: `${p.forma}개`, inline: true });
  if (others.length) {
    fields.push({ name: "다른 빌드", value: snip(others.map((o) => `• [${snip(o.title, 60)}](${SITE}#post=${o.id}) — ${o.author} ♥${o.likes}`).join("\n"), 1024) });
  }
  return {
    title: snip(p.title, 256),
    url: `${SITE}#post=${p.id}`,
    description: snip([p.item_name ? `**${p.item_name}**` : "", p.body].filter(Boolean).join("\n"), 1500) || undefined,
    author: { name: `${p.author}${p.author_mr ? ` · MR ${p.author_mr}` : ""}` },
    fields,
    color: 0xe2b35a,
    footer: { text: `♥ ${p.likes} · 댓글 ${p.comment_count} · 워프레임 도우미 커뮤니티` },
    timestamp: p.created_at,
  };
}

// 늦게 답하기 (디스코드는 3초 안에 첫 답을 기다림 → 먼저 '생각 중', 다 찾으면 고침)
async function answer(it: Record<string, any>) {
  const url = `https://discord.com/api/v10/webhooks/${it.application_id}/${it.token}/messages/@original`;
  const q = String(it.data?.options?.find((o: any) => o.name === "이름")?.value ?? "");
  let payload: Record<string, unknown>;
  let file: Blob | null = null;
  try {
    const [rows, md] = await Promise.all([search(q), mods()]);
    if (!rows.length) {
      payload = { content: `'${clean(q)}' 빌드를 아직 못 찾았어요. PC·휴대폰 커뮤니티에서 빌드를 올려 주세요!\n${SITE}` };
    } else {
      const top = rows[0];
      const embed: Record<string, any> = card(top, md, rows.slice(1));
      if (top.image_count) {
        const imgs = await rest("post_images", { select: "mime,data", post_id: "eq." + top.id, order: "idx.asc", limit: "1" });
        if (imgs[0]?.data) {
          const bin = Uint8Array.from(atob(imgs[0].data), (c) => c.charCodeAt(0));
          const ext = String(imgs[0].mime).split("/")[1] || "jpg";
          file = new Blob([bin], { type: imgs[0].mime });
          embed.image = { url: `attachment://build.${ext}` };
          payload = { embeds: [embed], attachments: [{ id: 0, filename: `build.${ext}` }] };
        }
      }
      payload ??= { embeds: [embed] };
    }
  } catch (e) {
    payload = { content: `빌드를 찾다가 문제가 생겼어요: ${String((e as Error)?.message || e)}` };
  }
  const fd = new FormData();
  fd.append("payload_json", JSON.stringify(payload));
  if (file) fd.append("files[0]", file, (payload as any).attachments[0].filename);
  await fetch(url, { method: "PATCH", body: fd });
}

// 이름 자동 완성: 빌드가 있는 워프레임·무기 이름
async function complete(it: Record<string, any>) {
  const q = String(it.data?.options?.find((o: any) => o.focused)?.value ?? "");
  const w = clean(q);
  const params: Record<string, string> = { select: "item_name", board: "eq.build", order: "likes.desc", limit: "100" };
  if (w) params.item_name = `ilike.*${w}*`;
  const names = [...new Set((await rest("posts", params) as { item_name: string }[]).map((r) => r.item_name).filter(Boolean))].slice(0, 25);
  return { type: 8, data: { choices: names.map((n) => ({ name: n, value: n })) } };
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("ok");
  const body = await req.text();
  if (!(await verified(req, body))) return new Response("bad signature", { status: 401 });
  const it = JSON.parse(body);
  const json = (o: unknown) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
  if (it.type === 1) return json({ type: 1 });  // PING (주소 등록할 때 디스코드가 확인)
  if (it.type === 4) {
    try { return json(await complete(it)); } catch { return json({ type: 8, data: { choices: [] } }); }
  }
  if (it.type === 2 && it.data?.name === "빌드") {
    // @ts-ignore EdgeRuntime 은 Supabase Edge Runtime 에만 있음
    EdgeRuntime.waitUntil(answer(it));
    return json({ type: 5 });  // '생각 중…'
  }
  return json({ type: 4, data: { content: "모르는 명령이에요.", flags: 64 } });
});
