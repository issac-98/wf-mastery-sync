// 공식 프로필 중계 (휴대폰 웹앱이 PC 없이 마스터리를 불러올 때). Supabase Edge Function
//  GET ?id=<24자리 계정 번호> → { at, name, mr, xp: { "<게임 내부 이름 소문자>": 경험치 }, ch: { "<도전 과제 이름>": 진행도 } }
//  - 공식 주소(getProfileViewingData)는 브라우저에서 바로 부를 수 없어서(CORS) 여기서 대신 부른다. 읽기만.
//  - 비공식 주소라 서버 보호: 계정마다 30분에 한 번만 실제로 부르고 그 사이엔 기억해 둔 것 (PC profile.py 쿨다운과 같음).
//    휴대폰도 마지막 동기화(snapshot.at, PC 것 포함)가 30분 안이면 부르지 않는다.
//  - 돌려주는 것은 닉네임·마스터리 랭크·무기별 경험치·도전 과제 진행도(아너리아 자동 체크)뿐 (나머지 프로필 내용은 버림).
//  - 해석 규칙은 PC wf_mastery_sync/profile.py 의 parse() 와 같게.
//  - 배포: supabase functions deploy profile --no-verify-jwt  (로그인 없이 공개)
const PROFILE = "https://api.warframe.com/cdn/getProfileViewingData.php?playerId=";
const COOLDOWN = 30 * 60_000;
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, OPTIONS", "Access-Control-Allow-Headers": "*" };
type Prof = { at: number; name: string; mr: number; xp: Record<string, number>; ch: Record<string, number> };
const cache = new Map<string, Prof>();

function parse(text: string): Prof {
  text = text.trim().replace(/^﻿/, "");
  if (!text) throw new Error("서버 응답이 비어 있습니다");
  const data = JSON.parse(text);
  let body = data;
  if (data && Array.isArray(data.Results)) {
    if (!data.Results.length) throw new Error("이 계정으로는 프로필을 찾지 못했습니다");
    body = data.Results[0];
  }
  if (!body || typeof body !== "object") throw new Error("프로필 형식을 알 수 없습니다");
  const info = body.LoadOutInventory?.XPInfo || [];
  if (!info.length) throw new Error("프로필에 무기 경험치 정보가 없습니다");
  const xp: Record<string, number> = {};
  for (const e of info) {
    const item = e.ItemType || e.itemType;
    const v = e.XP || e.xp || 0;
    if (item) { const k = String(item).toLowerCase(); xp[k] = (xp[k] || 0) + Math.trunc(Number(v) || 0); }
  }
  const ch: Record<string, number> = {};
  for (const c of body.ChallengeProgress || []) {
    if (c && typeof c.Name === "string" && typeof c.Progress === "number") ch[c.Name] = Math.trunc(c.Progress);
  }
  const name = [...String(body.DisplayName ?? "")].filter((ch) => { const c = ch.codePointAt(0)!; return c < 0xE000 || c > 0xF8FF; }).join("").trim();
  return { at: Date.now(), name, mr: Math.trunc(Number(body.PlayerLevel) || 0), xp, ch };
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
  const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { ...CORS, "Content-Type": "application/json", "Cache-Control": "no-store" } });
  const id = (new URL(req.url).searchParams.get("id") || "").trim().toLowerCase();
  if (!/^[0-9a-f]{24}$/.test(id)) return json({ error: "계정 번호가 올바르지 않습니다" }, 400);
  const hit = cache.get(id);
  if (hit && Date.now() - hit.at < COOLDOWN) return json({ ...hit, cached: true });
  try {
    const r = await fetch(PROFILE + id, { headers: { "User-Agent": "wf-helper (friends tool)", Accept: "application/json" }, signal: AbortSignal.timeout(30000) });
    if (r.status === 404 || r.status === 409) return json({ error: "이 계정으로는 프로필을 찾지 못했습니다" }, 404);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const p = parse(await r.text());
    cache.set(id, p);
    if (cache.size > 500) cache.delete(cache.keys().next().value!);
    return json(p);
  } catch (e) {
    if (hit) return json({ ...hit, cached: true });
    return json({ error: String((e as Error)?.message || e) }, 502);
  }
});
