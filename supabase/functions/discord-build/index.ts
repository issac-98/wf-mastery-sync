// 디스코드 /빌드 · /다운로드 · /월드 명령어 (Supabase Edge Function, 디스코드 Interactions 주소로 등록)
//  /다운로드 → 최신 PC 프로그램 zip · 안드로이드 APK · 휴대폰 웹 주소 (GitHub Releases, 부른 사람에게만 보임)
//  /빌드 이름:<워프레임·무기 이름>  → 커뮤니티 빌드 글 중 추천 많은 것 하나를 모드·샤드·사진과 함께 + 다른 빌드 몇 개
//  - 답은 부른 사람에게만 보이고, [채널에 올리기]를 누르면 같은 빌드를 채널에 모두에게 보이게 올린다.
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

// 카드 + 첫 사진 (사진은 첨부 파일로)
type Out = { payload: Record<string, any>; file: Blob | null };
async function render(top: Record<string, any>, md: Mods, others: Record<string, any>[]): Promise<Out> {
  const embed: Record<string, any> = card(top, md, others);
  if (top.image_count) {
    const imgs = await rest("post_images", { select: "mime,data", post_id: "eq." + top.id, order: "idx.asc", limit: "1" });
    if (imgs[0]?.data) {
      const bin = Uint8Array.from(atob(imgs[0].data), (c) => c.charCodeAt(0));
      const ext = String(imgs[0].mime).split("/")[1] || "jpg";
      embed.image = { url: `attachment://build.${ext}` };
      return { payload: { embeds: [embed], attachments: [{ id: 0, filename: `build.${ext}` }] }, file: new Blob([bin], { type: imgs[0].mime }) };
    }
  }
  return { payload: { embeds: [embed] }, file: null };
}

// '생각 중' 이었던 첫 답을 고침
async function edit(it: Record<string, any>, { payload, file }: Out) {
  const url = `https://discord.com/api/v10/webhooks/${it.application_id}/${it.token}/messages/@original`;
  const fd = new FormData();
  fd.append("payload_json", JSON.stringify(payload));
  if (file) fd.append("files[0]", file, payload.attachments[0].filename);
  await fetch(url, { method: "PATCH", body: fd });
}
const fail = (e: unknown): Out => ({ payload: { content: `빌드를 찾다가 문제가 생겼습니다: ${String((e as Error)?.message || e)}` }, file: null });

// /빌드: 부른 사람에게만 보이는 답 + [채널에 올리기] 버튼
// (디스코드는 3초 안에 첫 답을 기다림 → 먼저 '생각 중', 다 찾으면 고침)
async function answer(it: Record<string, any>) {
  const q = String(it.data?.options?.find((o: any) => o.name === "이름")?.value ?? "");
  let out: Out;
  try {
    const [rows, md] = await Promise.all([search(q), mods()]);
    if (!rows.length) {
      out = { payload: { content: `'${clean(q)}' 빌드를 아직 찾지 못했습니다. PC·휴대폰 커뮤니티에 빌드를 올려 주세요!\n${SITE}` }, file: null };
    } else {
      out = await render(rows[0], md, rows.slice(1));
      out.payload.components = [{
        type: 1,
        components: [{ type: 2, style: 1, label: "채널에 올리기", emoji: { name: "📢" }, custom_id: `share:${rows[0].id}` }],
      }];
    }
  } catch (e) {
    out = fail(e);
  }
  await edit(it, out);
}

// [채널에 올리기]: 같은 빌드를 채널에 모두에게 보이게 새로 올림 (누가 올렸는지 함께, 알림은 안 울림)
async function share(it: Record<string, any>, id: string) {
  let out: Out;
  try {
    const [rows, md] = await Promise.all([
      rest("posts", { select: POST_COLS, board: "eq.build", id: "eq." + id, limit: "1" }) as Promise<Record<string, any>[]>,
      mods(),
    ]);
    if (!rows.length) {
      out = { payload: { content: "그 빌드 글은 삭제되었습니다." }, file: null };
    } else {
      out = await render(rows[0], md, []);
      const who = it.member?.user?.id ?? it.user?.id;
      if (who) out.payload.content = `<@${who}> 님이 공유한 빌드`;
    }
  } catch (e) {
    out = fail(e);
  }
  out.payload.allowed_mentions = { parse: [] };
  await edit(it, out);
}

// /다운로드: GitHub Releases 에서 최신 PC zip 과 APK 찾기 (APK 는 안 붙은 릴리스도 있어서 최근 것들 중에서)
const REPO = "issac-98/wf-mastery-sync";
const RELEASES = `https://github.com/${REPO}/releases/latest`;
type Dl = { ver: string; url: string; mb: string } | null;
let dlCache: { at: number; pc: Dl; apk: Dl } | null = null;
async function latest() {
  if (dlCache && Date.now() - dlCache.at < 10 * 60_000) return dlCache;  // GitHub API 는 주소당 시간 제한이 있어서 10분 기억
  const r = await fetch(`https://api.github.com/repos/${REPO}/releases?per_page=15`, {
    headers: { Accept: "application/vnd.github+json", "User-Agent": "wf-helper-discord-bot" },
  });
  if (!r.ok) throw new Error(`GitHub HTTP ${r.status}`);
  const rels = (await r.json() as any[]).filter((x) => !x.draft && !x.prerelease);
  const find = (re: RegExp): Dl => {
    for (const rel of rels) {
      const a = (rel.assets || []).find((a: any) => re.test(a.name));
      if (a) return { ver: (a.name.match(/v?(\d+\.\d+\.\d+)/) || [])[1] || rel.tag_name, url: a.browser_download_url, mb: (a.size / 1048576).toFixed(0) };
    }
    return null;
  };
  dlCache = { at: Date.now(), pc: find(/-windows\.zip$/), apk: find(/\.apk$/) };
  return dlCache;
}
async function download(it: Record<string, any>) {
  let out: Out;
  try {
    const { pc, apk } = await latest();
    const link = (label: string, url: string, emoji: string) => ({ type: 2, style: 5, label, url, emoji: { name: emoji } });
    const buttons = [
      pc ? link(`PC 프로그램 v${pc.ver}`, pc.url, "💻") : link("PC 프로그램 (릴리스 페이지)", RELEASES, "💻"),
      ...(apk ? [link(`안드로이드 앱 v${apk.ver}`, apk.url, "📱")] : []),
      link("휴대폰 웹 (아이폰)", SITE, "🌐"),
    ];
    const lines = [
      pc ? `**💻 PC 프로그램 v${pc.ver}** (${pc.mb}MB)\nzip을 풀고 \`wf-mastery-sync.exe\`를 실행하면 됩니다. 한 번 설치하면 새 버전은 프로그램이 알려 줍니다.`
        : "**💻 PC 프로그램**\n릴리스 페이지에서 `…-windows.zip`을 받으면 됩니다.",
      apk ? `**📱 안드로이드 앱 v${apk.ver}** (${apk.mb}MB)\nAPK를 받아서 설치하면 됩니다. '출처를 알 수 없는 앱' 허용을 물어보면 허용하면 됩니다.`
        : "**📱 안드로이드 앱**\n아직 준비 중입니다. 그동안은 휴대폰 웹을 사용하면 됩니다.",
      "**🌐 휴대폰 웹 (아이폰)**\n브라우저로 열고 게임 닉네임 + 비밀번호로 로그인하면 됩니다. (사파리 공유 버튼 → '홈 화면에 추가'를 하면 앱처럼 쓸 수 있습니다)",
      "문제나 버그가 있으면 양윤석한테 카톡하셈",
    ];
    out = { payload: { embeds: [{ title: "워프레임 도우미 받기", url: RELEASES, color: 0x4f8cff, description: lines.join("\n\n") }],
      components: [{ type: 1, components: buttons }] }, file: null };
  } catch (e) {
    out = { payload: { content: `최신 버전을 확인하지 못했습니다 (${String((e as Error)?.message || e)}).\n받는 곳: ${RELEASES}\n휴대폰 웹 (아이폰): ${SITE}` }, file: null };
  }
  await edit(it, out);
}

// /월드 보기:<요약|균열>: 중재(티어)·출격·집정관·얼럿·바로 키티어·균열. 자료는 Edge Function world (휴대폰 월드 탭과 같은 것)
//  시각은 디스코드 시간 표시(<t:초:R>)라서 보는 사람 시간대로 보인다. 부른 사람에게만 + [채널에 올리기]
const FACTION: Record<string, string> = { Grineer: "그리니어", Corpus: "코퍼스", Infestation: "인페스티드", Infested: "인페스티드",
  Corrupted: "오로킨 타락자", Orokin: "오로킨 타락자", Narmer: "나르메르", Murmur: "속삭임", Scaldra: "스칼드라", Techrot: "테크롯" };
const ts = (ms: number, f = "R") => `<t:${Math.floor(Number(ms) / 1000)}:${f}>`;
const fit = (lines: string[], max = 1000) => {  // 디스코드 칸 하나는 1024자까지
  const out: string[] = [];
  let n = 0;
  for (const [i, l] of lines.entries()) {
    if (n + l.length + 1 > max - 20) { out.push(`… 외 ${lines.length - i}개`); break; }
    out.push(l);
    n += l.length + 1;
  }
  return out.join("\n") || "없음";
};
async function worldData() {
  const m = await meta();
  const r = await fetch(m.rest.replace(/\/rest\/v1$/, "/functions/v1/world"), { signal: AbortSignal.timeout(20000) });
  const w = await r.json();
  if (!w?.data) throw new Error(w?.error || `HTTP ${r.status}`);
  return { at: Number(w.fetched_at || w.data.fetchedAt || Date.now()), d: w.data };
}
function worldEmbed(view: string, at: number, d: Record<string, any>) {
  const now = Date.now();
  const fis = (d.fissures || []).filter((f: any) => f.expiry > now);
  const kinds: [string, (f: any) => boolean][] = [["일반", (f) => !f.hard && !f.storm], ["강철의 길", (f) => f.hard], ["보이드 폭풍", (f) => f.storm]];
  const old = now - at > 30 * 60000 ? "\n⚠️ 정보를 새로 받지 못해서 오래되었습니다 (끝난 것은 뺐습니다)." : "";
  const embed: Record<string, any> = { title: "워프레임 월드", url: SITE, color: 0x4f8cff, timestamp: new Date(at).toISOString(),
    footer: { text: "정보 받은 시각" }, fields: [] };
  if (view === "fissures") {
    embed.title = "워프레임 월드 · 균열";
    embed.description = `지금 열린 균열 ${fis.length}개${old}`;
    for (const [name, ok] of kinds) {
      const list = fis.filter(ok).map((f: any) => `**${f.tier}** ${f.mission} · ${f.node} · ${f.enemy} · ${ts(f.expiry)} 끝`);
      embed.fields.push({ name: `${name} (${list.length})`, value: fit(list) });
    }
    return embed;
  }
  embed.description = old.trim() || undefined;
  const tier = (t?: string) => (t ? `**[${t}]** ` : "");
  const a = d.arbitration || {};
  const arbs = [a.current, ...(a.next || [])].filter(Boolean);
  const cur = arbs.find((x: any) => (x.start || 0) <= now && now < x.expiry);
  const nexts = arbs.filter((x: any) => (x.start || 0) > now).slice(0, 3);
  const best = (a.best || []).filter((x: any) => (x.start || 0) > now && !nexts.some((n: any) => n.start === x.start)).slice(0, 3);
  const arbLine = (x: any) => `${ts(x.start, "t")} ${tier(x.tier)}${x.mission} · ${x.node}`;
  embed.fields.push({ name: "⚔️ 중재", value: cur ? fit([
    `${tier(cur.tier)}**${cur.mission}** · ${cur.node} · ${cur.enemy} — ${ts(cur.expiry)} 끝`,
    ...(nexts.length ? ["다음:", ...nexts.map(arbLine)] : []),
    ...(best.length ? ["다음 S·A 티어:", ...best.map(arbLine)] : []),
    ...(cur.tier ? ["-# 티어: 비투스 정수 효율 (S가 가장 좋음, arbi.guide 기준)"] : []),
  ]) : "지금 중재 정보가 없습니다." });
  const s = d.sortie && d.sortie.expiry > now ? d.sortie : null;
  embed.fields.push({ name: "🗡️ 출격", value: s ? fit([
    `**${s.boss}**${s.faction ? ` (${FACTION[s.faction] || s.faction})` : ""} — ${ts(s.expiry)} 끝`,
    ...(s.missions || []).map((m: any, i: number) => `${i + 1}. ${m.mission} · ${m.node}${m.modifier ? ` — ${m.modifier}` : ""}`),
  ]) : "출격 정보가 없습니다." });
  const ar = d.archon && d.archon.expiry > now ? d.archon : null;
  const shard = ar && ([["아마르", "🔴 적색"], ["나이라", "🟡 황색"], ["보리얼", "🔵 청색"]] as const).find(([k]) => String(ar.boss).includes(k));
  embed.fields.push({ name: "👑 집정관 사냥", value: ar ? fit([
    `**${ar.boss}**${shard ? ` · ${shard[1]} 집정관 샤드` : ""} — ${ts(ar.expiry)} 끝`, ...(ar.missions || []).map((m: any, i: number) => `${i + 1}. ${m.mission} · ${m.node}`),
  ]) : "집정관 사냥 정보가 없습니다." });
  const counts = kinds.map(([name, ok]) => `${name} ${fis.filter(ok).length}`).join(" · ");
  embed.fields.push({ name: "🌀 균열", value: `${counts}\n전체 목록은 \`/월드 보기:균열\`` });
  const alerts = (d.alerts || []).filter((x: any) => x.expiry > now);
  embed.fields.push({ name: "📢 얼럿", value: alerts.length ? fit(alerts.map((x: any) =>
    `**${x.mission}** · ${x.node} — ${(x.rewards || []).join(", ") || "보상 정보 없음"} — ${ts(x.expiry)} 끝`)) : "지금은 얼럿이 없습니다." });
  const b = d.baro;
  let baro = "바로 키티어 정보가 없습니다.";
  if (b && b.expiry > now) {
    if (b.activation > now) baro = `${ts(b.activation)} 도착 · ${b.location}`;
    else {
      const items = (b.items || []).map((i: any) => i.name).filter(Boolean);
      baro = fit([`지금 와 있습니다 · **${b.location}** — ${ts(b.expiry)} 떠남`, ...(items.length ? [`물건 ${items.length}개: ${items.slice(0, 12).join(", ")}${items.length > 12 ? " …" : ""}`] : [])]);
    }
  }
  embed.fields.push({ name: "🛒 바로 키티어", value: baro });
  return embed;
}
async function world(it: Record<string, any>, view: string, shared = false) {
  let out: Out;
  try {
    const { at, d } = await worldData();
    out = { payload: { embeds: [worldEmbed(view, at, d)] }, file: null };
    if (shared) {
      const who = it.member?.user?.id ?? it.user?.id;
      if (who) out.payload.content = `<@${who}> 님이 공유한 월드 정보`;
      out.payload.allowed_mentions = { parse: [] };
    } else {
      out.payload.components = [{ type: 1, components: [
        { type: 2, style: 1, label: "채널에 올리기", emoji: { name: "📢" }, custom_id: `wshare:${view}` },
        ...(view === "fissures" ? [] : [{ type: 2, style: 2, label: "균열 전체", emoji: { name: "🌀" }, custom_id: "wview:fissures" }]),
      ] }];
    }
  } catch (e) {
    out = { payload: { content: `월드 정보를 받지 못했습니다 (${String((e as Error)?.message || e)}). 잠시 뒤 다시 해 주세요.` }, file: null };
  }
  await edit(it, out);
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
  if (req.method !== "POST") {
    // 확인용: ?preview=world|fissures → /월드 가 만들 카드(JSON). 공개 월드 정보뿐이라 서명 없이도 괜찮음
    const pv = new URL(req.url).searchParams.get("preview");
    if (pv === "world" || pv === "fissures") {
      const { at, d } = await worldData();
      return new Response(JSON.stringify(worldEmbed(pv === "fissures" ? "fissures" : "all", at, d)), { headers: { "Content-Type": "application/json" } });
    }
    return new Response("ok");
  }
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
    return json({ type: 5, data: { flags: 64 } });  // '생각 중…' (부른 사람에게만 보임)
  }
  if (it.type === 2 && it.data?.name === "다운로드") {
    // @ts-ignore
    EdgeRuntime.waitUntil(download(it));
    return json({ type: 5, data: { flags: 64 } });
  }
  if (it.type === 2 && it.data?.name === "월드") {
    const view = String(it.data?.options?.find((o: any) => o.name === "보기")?.value ?? "all") === "fissures" ? "fissures" : "all";
    // @ts-ignore
    EdgeRuntime.waitUntil(world(it, view));
    return json({ type: 5, data: { flags: 64 } });
  }
  const cid = String(it.data?.custom_id ?? "");
  if (it.type === 3 && cid.startsWith("wshare:")) {  // 월드 정보를 채널에 (모두에게 보임, 누를 때 새로 받음)
    // @ts-ignore
    EdgeRuntime.waitUntil(world(it, cid === "wshare:fissures" ? "fissures" : "all", true));
    return json({ type: 5 });
  }
  if (it.type === 3 && cid.startsWith("wview:")) {  // [균열 전체]: 같은 메시지(부른 사람에게만)를 균열 목록으로 바꿈
    // @ts-ignore
    EdgeRuntime.waitUntil(world(it, "fissures"));
    return json({ type: 6 });
  }
  if (it.type === 3 && cid.startsWith("share:")) {
    // @ts-ignore
    EdgeRuntime.waitUntil(share(it, cid.slice(6)));
    return json({ type: 5 });  // 채널에 새 메시지 (모두에게 보임)
  }
  return json({ type: 4, data: { content: "알 수 없는 명령입니다.", flags: 64 } });
});
