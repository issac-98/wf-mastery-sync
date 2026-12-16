// 월드 상태 (PC 없이도) — 휴대폰 웹앱이 서버의 월드 정보(world_cache)가 오래됐을 때 부른다. Supabase Edge Function
//  GET → { fetched_at, data }  (= wf_get_world 와 같은 모양. data 는 PC world.get() 에서 ok·error·detail·stale 를 뺀 것)
//  - world_cache 가 10분보다 새것이면 그대로 돌려줌 (켜진 PC가 올린 것 포함). 아니면 공식 월드 상태를 받아서 정리하고 올림.
//  - 정리 규칙은 PC wf_mastery_sync/world.py 의 parse() 를 그대로 옮긴 것 — 한쪽을 바꾸면 다른 쪽도.
//  - 이름 번역·내장 중재 티어는 같은 폴더 names.json (tools/build_mobile.py 가 PC data/world.json 에서 만듦 — 바뀌면 다시 배포).
//  - 읽기·쓰기는 함수 안에서만 보이는 SUPABASE_DB_URL(DB 직접 연결, Supabase가 넣어 주는 값, 저장소에 없음)로.
//    (service_role 은 world_cache 권한이 없음 — setup.sql 이 표 권한을 막아 둬서. SQL 을 안 바꾸려고 DB 연결을 씀)
//  - 배포: supabase functions deploy world --no-verify-jwt  (로그인 없이 공개)
import NAMES_JSON from "./names.json" with { type: "json" };
import postgres from "npm:postgres@3.4.5";
const WS_URLS = ["https://api.warframe.com/cdn/worldState.php", "https://content.warframe.com/dynamic/worldState.php"];
const ARBYS_URL = "https://browse.wf/arbys.txt";
const TIERS_URL = "https://browse.wf/supplemental-data/arbyTiers.js";
const FRESH = 10 * 60_000;      // 서버 것이 이보다 새것이면 새로 안 받음
const MEM = 90_000;             // 이 함수가 받은 월드 상태 기억 (PC WORLD_TTL 과 같음)
const DAY = 12 * 3600_000;      // 중재 일정·티어
const sql = postgres(Deno.env.get("SUPABASE_DB_URL") || "", { prepare: false, max: 1, idle_timeout: 20 });
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, OPTIONS", "Access-Control-Allow-Headers": "*" };
const UA = { "User-Agent": "wf-helper (friends tool)", Accept: "application/json, text/plain, */*" };

type Names = { nodes: Record<string, { name: string; enemy: string; type: string }>; missions: Record<string, string>;
  factions: Record<string, string>; tiers: Record<string, string>; modifiers: Record<string, string>;
  modifierDesc: Record<string, string>; bosses: Record<string, { name?: string; faction?: string }>; lang: Record<string, string>;
  arbyTiers: Record<string, string>; circuit?: Record<string, [string, string, number]>;
  nightwave?: Record<string, [string, string, number]>;  // = PC data/worldtext.json (build_mobile 이 합침)
  conquest?: { lab?: Record<string, [string, string]>; hex?: Record<string, [string, string]>; risk?: Record<string, [string, string]>;
    pers?: Record<string, [string, string]>; alias?: Record<string, string> } };
const NAMES = NAMES_JSON as unknown as Names;
let ARBYS: [number, string][] = [], arbysAt = 0;
let TIERS: Record<string, string> | null = null;
let last: { at: number; data: any } | null = null;
let building: Promise<{ at: number; data: any }> | null = null;

async function get(url: string, timeout = 20000): Promise<string> {
  const r = await fetch(url, { headers: UA, signal: AbortSignal.timeout(timeout) });
  if (!r.ok) throw new Error(`HTTP ${r.status} ${new URL(url).host}`);
  return await r.text();
}

// ---------------------------------------------------------------- 중재 일정·티어 (world.py arbys · parse_tiers)
const TIER_RE = /["']?([A-Za-z]+Node\d+)["']?\s*:\s*["']([SABCDF][+-]?)["']/g;
function parseTiers(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of (text || "").matchAll(TIER_RE)) out[m[1]] = m[2];
  return out;
}
async function arbys(): Promise<[number, string][]> {
  if (ARBYS.length && Date.now() - arbysAt < DAY) return ARBYS;
  try {
    const rows: [number, string][] = [];
    for (const line of (await get(ARBYS_URL, 30000)).split(/\r?\n/)) {
      const parts = line.trim().split(",");
      if (parts.length >= 2 && /^\d+$/.test(parts[0])) rows.push([parseInt(parts[0], 10), parts[1].trim()]);
    }
    rows.sort((a, b) => a[0] - b[0] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
    ARBYS = rows;
    arbysAt = Date.now();
    try {
      const t = parseTiers(await get(TIERS_URL, 30000));
      if (Object.keys(t).length >= 10) TIERS = t;  // 이상한 걸 받았으면 안 씀
    } catch { /* 티어는 덤 */ }
  } catch { /* 일정을 못 받으면 예전 것 */ }
  return ARBYS;
}

// ---------------------------------------------------------------- 이름 풀이
function ms(v: any): number | null {
  if (v && typeof v === "object") {
    let d = "$date" in v ? v.$date : v;
    if (d && typeof d === "object") d = d.$numberLong;
    const n = typeof d === "string" ? (/^-?\d+$/.test(d.trim()) ? Number(d) : NaN) : typeof d === "number" ? Math.trunc(d) : NaN;
    return Number.isFinite(n) ? n : null;
  }
  const n = typeof v === "string" ? (/^-?\d+$/.test(v.trim()) ? Number(v) : NaN) : typeof v === "number" ? Math.trunc(v) : NaN;
  return Number.isFinite(n) ? n : null;
}
const title = (s: string) => s.toLowerCase().replace(/(^|[^a-z])([a-z])/g, (_m, p, c) => p + c.toUpperCase());  // 파이썬 str.title()

// 1999 달력 (KnownCalendarSeasons, 매주 월요일 바뀜) — PC world.py calendar_parse·cal_date 와 같은 규칙
const CAL_SEASON: Record<string, string> = { CST_WINTER: "겨울", CST_SPRING: "봄", CST_SUMMER: "여름", CST_FALL: "가을" };
const MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];  // 1999년 (윤년 아님)
function calDate(day: any): string {
  if (typeof day !== "number" || !Number.isInteger(day) || day < 1) return "";
  for (let m = 0; m < 12; m++) {
    if (day <= MONTH_DAYS[m]) return `${m + 1}월 ${day}일`;
    day -= MONTH_DAYS[m];
  }
  return "";
}
function calParse(ws: any, table: any, nowMs: number): any {
  const words = (s: string) => s.replace(/(?<=[a-z])(?=[A-Z])/g, " ").trim();
  const tb = (k: string) => (table && typeof table === "object" && table[k] && typeof table[k] === "object" ? table[k] : {});
  const arr = (v: any): any[] => (Array.isArray(v) ? v : []);
  const txt = (v: any): string => (typeof v === "string" ? v : "");
  for (const s of arr(ws.KnownCalendarSeasons)) {
    if (!s || typeof s !== "object" || Array.isArray(s)) continue;
    const exp = ms(s.Expiry);
    if (exp && exp < nowMs) continue;
    const days: any[] = [];
    for (const dd of arr(s.Days)) {
      if (!dd || typeof dd !== "object" || Array.isArray(dd)) continue;
      const ev: any[] = [];
      for (const e of arr(dd.events)) {
        if (!e || typeof e !== "object" || Array.isArray(e)) continue;
        const t = txt(e.type);
        if (t === "CET_CHALLENGE") {
          const tail = txt(e.challenge).split("/").pop() || "";
          const hit = tb("c")[tail];
          const [name, desc] = Array.isArray(hit) && hit.length >= 2 ? [hit[0], hit[1]] : [words(tail.startsWith("Calendar") ? tail.slice(8) : tail), ""];
          ev.push({ t: "c", name, desc });
        } else if (t === "CET_REWARD") {
          const p = txt(e.reward), hit = tb("r")[p];
          ev.push({ t: "r", name: typeof hit === "string" ? hit : words(p.split("/").pop() || ""), desc: "" });
        } else if (t === "CET_UPGRADE") {
          const tail = txt(e.upgrade).split("/").pop() || "", hit = tb("u")[tail];
          ev.push({ t: "u", name: typeof hit === "string" ? hit : words(tail), desc: "" });
        } else if (t === "CET_PLOT") {
          const c = txt(e.dialogueConvo), hit = tb("p")[c];
          ev.push({ t: "p", name: typeof hit === "string" ? hit : words(c.endsWith("Convo") ? c.slice(0, -5) : c), desc: "" });
        }
      }
      const day = dd.day;
      if (ev.length && typeof day === "number" && Number.isInteger(day)) days.push({ day, date: calDate(day), ev });
    }
    days.sort((a, b) => a.day - b.day);
    const season = txt(s.Season);
    return { season: Object.hasOwn(CAL_SEASON, season) ? CAL_SEASON[season] : season, activation: ms(s.Activation), expiry: exp, days };
  }
  return null;
}

function parse(ws: any, rows: [number, string][], tiers: Record<string, string>, d: Names, now = Date.now()) {
  const nowMs = Math.trunc(now);
  const node = (nid: string) => d.nodes[nid] || { name: nid, enemy: "", type: "" };
  const mission = (mt: string) => d.missions[mt] || title(mt.replace("MT_", ""));
  const faction = (fc: string) => d.factions[fc] || title(fc.replace("FC_", ""));
  const itemName = (path: string) => {
    if (!path) return "";
    const low = path.toLowerCase();
    for (const key of [low, low.replaceAll("/storeitems/", "/")]) if (key in d.lang) return d.lang[key];
    const tail = path.replace(/\/+$/, "").split("/").pop() || "";
    return tail.replace(/(?<=[a-z])(?=[A-Z])/g, " ").replaceAll("Blueprint", " 설계도").trim();
  };
  const rewards = (r: any) => {
    r = r || {};
    const out: string[] = [];
    for (const c of r.countedItems || []) {
      const n = itemName(c.ItemType || ""), cnt = c.ItemCount ?? 1;
      out.push(cnt && cnt > 1 ? `${n} ×${cnt}` : n);
    }
    for (const it of r.items || []) out.push(itemName(it));
    if (r.credits) out.push(`${Number(r.credits).toLocaleString("en-US")} 크레딧`);
    return out;
  };
  const archonKo = (name: string) => {
    const low = name.toLowerCase();
    for (const [k, v] of [["amar", "집정관 아마르"], ["nira", "집정관 나이라"], ["boreal", "집정관 보리얼"]]) if (low.includes(k)) return v;
    return name.replaceAll("Archon ", "집정관 ");
  };
  const tierNum = (t: string) => (/\d$/.test(t) ? Number(t.slice(-1)) : 9);
  const live = (exp: number | null) => !(exp && exp < nowMs);

  const fissures: any[] = [];
  for (const m of ws.ActiveMissions || []) {
    const exp = ms(m.Expiry);
    if (!live(exp)) continue;
    const n = node(m.Node || ""), tier = m.Modifier || "";
    fissures.push({ tier: d.tiers[tier] ?? tier, tierNum: tierNum(tier), node: n.name, mission: mission(m.MissionType || "") || n.type,
      enemy: n.enemy, expiry: exp, hard: !!m.Hard, storm: false });
  }
  for (const m of ws.VoidStorms || []) {
    const exp = ms(m.Expiry);
    if (!live(exp)) continue;
    const n = node(m.Node || ""), tier = m.ActiveMissionTier || "";
    fissures.push({ tier: d.tiers[tier] ?? tier, tierNum: tierNum(tier), node: n.name, mission: n.type || "레일잭",
      enemy: n.enemy, expiry: exp, hard: false, storm: true });
  }
  fissures.sort((a, b) => a.tierNum - b.tierNum || (a.expiry || 0) - (b.expiry || 0));

  const alerts: any[] = [];
  for (const a of ws.Alerts || []) {
    const exp = ms(a.Expiry);
    if (!live(exp)) continue;
    const mi = a.MissionInfo || {}, n = node(mi.location || "");
    const lv = [mi.minEnemyLevel, mi.maxEnemyLevel];
    alerts.push({ node: n.name, mission: mission(mi.missionType || ""), faction: faction(mi.faction || ""),
      levels: lv[0] && lv[1] ? `${lv[0]}-${lv[1]}` : "", rewards: rewards(mi.missionReward), expiry: exp });
  }

  let sortie = null;
  for (const s of ws.Sorties || []) {
    const exp = ms(s.Expiry);
    if (!live(exp)) continue;
    const boss = d.bosses[s.Boss || ""] || {};
    sortie = { boss: boss.name ?? s.Boss ?? "", faction: boss.faction ?? "", expiry: exp,
      missions: (s.Variants || []).map((v: any) => ({ mission: mission(v.missionType || ""), node: node(v.node || "").name,
        modifier: d.modifiers[v.modifierType || ""] ?? v.modifierType ?? "", desc: d.modifierDesc[v.modifierType || ""] ?? "" })) };
    break;
  }

  let archon = null;
  for (const s of ws.LiteSorties || []) {
    const exp = ms(s.Expiry);
    if (!live(exp)) continue;
    const boss = d.bosses[s.Boss || ""] || {};
    archon = { boss: archonKo(boss.name ?? s.Boss ?? ""), expiry: exp,
      missions: (s.Missions || []).map((m: any) => ({ mission: mission(m.missionType || ""), node: node(m.node || "").name })) };
    break;
  }

  let baro = null;
  for (const t of ws.VoidTraders || []) {
    const act = ms(t.Activation), exp = ms(t.Expiry);
    if (!live(exp)) continue;
    const active = !!(act && act <= nowMs);
    baro = { active, activation: act, expiry: exp, location: node(t.Node || "").name,
      items: active ? (t.Manifest || []).map((i: any) => ({ name: itemName(i.ItemType || ""), ducats: i.PrimePrice ?? null,
        credits: i.RegularPrice ?? null, u: String(i.ItemType || "").toLowerCase().replace("/storeitems/", "/") })) : [] };
    break;
  }

  const arb: any = { current: null, next: [], best: [] };
  if (rows.length) {
    const nowS = Math.floor(now / 1000);
    const idx = rows.findIndex(([start]) => start <= nowS && nowS < start + 3600);
    if (idx >= 0) {
      const entry = (i: number) => {
        const [start, nid] = rows[i], n = node(nid);
        return { node: n.name, mission: n.type, enemy: n.enemy, start: start * 1000, expiry: (start + 3600) * 1000, tier: tiers[nid] || "F" };
      };
      arb.current = entry(idx);
      for (let i = idx + 1; i < Math.min(idx + 6, rows.length); i++) arb.next.push(entry(i));
      for (let i = idx + 6; i < Math.min(idx + 49, rows.length) && arb.best.length < 3; i++) {
        if ("SA".includes((tiers[rows[i][1]] || "F")[0])) arb.best.push(entry(i));
      }
    }
  }
  // 두비리 순환로 이번 주 보상 (PC world.py circuit_entry 와 같게)
  const cnorm = (s: any) => String(s).toLowerCase().replaceAll("&", "and").replace(/[^a-z0-9]/g, "");
  const centry = (raw: any) => {
    const hit = (d.circuit || {})[cnorm(raw)];
    if (Array.isArray(hit) && hit.length >= 3) return { name: hit[0], k: hit[1], g: hit[2] };
    return { name: String(raw).replace(/(?<=[a-z])(?=[A-Z])/g, " ").trim(), k: "", g: 0 };
  };
  let circuit = null;
  for (const c of ws.EndlessXpSchedule || []) {
    if (!c || typeof c !== "object") continue;
    const exp = ms(c.Expiry);
    if (!live(exp)) continue;
    const cats: Record<string, any[]> = {};
    for (const x of c.CategoryChoices || []) if (x && typeof x === "object" && Array.isArray(x.Choices)) cats[x.Category] = x.Choices;
    circuit = { activation: ms(c.Activation), expiry: exp, normal: (cats.EXC_NORMAL || []).map(centry), hard: (cats.EXC_HARD || []).map(centry) };
    break;
  }
  // 아이돌론의 평원 낮·밤 = 시터스 현상금이 끝나는 때 (오브 협곡·캠비온 퇴적지는 화면이 계산)
  let cetus = null;
  for (const s of ws.SyndicateMissions || []) {
    if (s && typeof s === "object" && s.Tag === "CetusSyndicate" && ms(s.Expiry)) { cetus = { expiry: ms(s.Expiry) }; break; }
  }
  const camel = (s: string) => s.replace(/(?<=[a-z])(?=[A-Z])/g, " ");
  // 침공 (PC world.py 와 같게): 끝난 것은 뺌, pct = 공격 쪽 진행 %
  const invRewards = (r: any) => {
    const out: any[] = [];
    for (const c of r && typeof r === "object" && !Array.isArray(r) ? r.countedItems || [] : []) {
      if (!c || typeof c !== "object") continue;
      const t = String(c.ItemType || "");
      out.push({ name: itemName(t), n: c.ItemCount ?? 1, u: t.toLowerCase() });
    }
    return out;
  };
  const invasions: any[] = [];
  for (const i of ws.Invasions || []) {
    if (!i || typeof i !== "object" || i.Completed) continue;
    const goal = i.Goal, cnt = i.Count;
    if (typeof goal !== "number" || typeof cnt !== "number" || goal <= 0 || Math.abs(cnt) >= goal) continue;
    const att = String(i.Faction || ""), inf = att === "FC_INFESTATION";
    const pct = (1 + cnt / goal) * (inf ? 100 : 50);
    invasions.push({ node: node(String(i.Node || "")).name, att: faction(att), def: faction(String(i.DefenderFaction || "")), inf,
      pct: Math.max(0, Math.min(100, Math.floor(pct + 0.5))), attR: invRewards(i.AttackerReward), defR: invRewards(i.DefenderReward) });
  }
  // 나이트웨이브 과제: 일일 → 주간 → 엘리트 주간
  let nightwave = null;
  const si = ws.SeasonInfo;
  if (si && typeof si === "object" && !Array.isArray(si)) {
    const table = d.nightwave || {};
    const items: any[] = [];
    for (const c of si.ActiveChallenges || []) {
      if (!c || typeof c !== "object") continue;
      const exp = ms(c.Expiry);
      if (!live(exp)) continue;
      const path = String(c.Challenge || ""), tail = path.split("/").pop() || "";
      const kind = c.Daily ? "d" : path.includes("/WeeklyHard/") ? "e" : "w";
      const hit = table[tail];
      const [name, desc, st] = Array.isArray(hit) && hit.length >= 3 ? hit
        : [camel(tail.replace(/^Season(Daily|WeeklyHard|Weekly)/, "")).trim(), "", 0];
      items.push({ kind, name, desc, standing: st, expiry: exp });
    }
    items.sort((a, b) => "dwe".indexOf(a.kind) - "dwe".indexOf(b.kind) || (a.expiry || 0) - (b.expiry || 0));
    nightwave = { season: si.Season ?? null, expiry: ms(si.Expiry), items };
  }
  // 아르키메디아: 심층(CT_LAB)·템포럴(CT_HEX)
  const cq: any = d.conquest || {};
  const cqName = (box: string, tag: any) => {
    tag = String(tag || "");
    const hit = (cq[box] || {})[(cq.alias || {})[tag] ?? tag];
    if (Array.isArray(hit) && hit.length >= 2) return { name: hit[0], desc: hit[1] };
    return { name: camel(tag).replaceAll("_", " ").trim(), desc: "" };
  };
  const archimedea: any[] = [];
  for (const c of ws.Conquests || []) {
    if (!c || typeof c !== "object") continue;
    const exp = ms(c.Expiry);
    if (!live(exp)) continue;
    const box = ({ CT_LAB: "lab", CT_HEX: "hex" } as Record<string, string>)[c.Type];
    if (!box) continue;
    const missions: any[] = [];
    for (const m of c.Missions || []) {
      if (!m || typeof m !== "object") continue;
      const diffs: Record<string, any> = {};
      for (const x of m.difficulties || []) if (x && typeof x === "object") diffs[x.type] = x;
      const nm = diffs.CD_NORMAL || {}, hd = diffs.CD_HARD || {};
      const risks = (nm.risks || []).map((r: any) => String(r));
      const extra = (hd.risks || []).map((r: any) => String(r)).filter((r: string) => !risks.includes(r));
      missions.push({ mission: mission(String(m.missionType || "")), faction: faction(String(m.faction || "")),
        dev: cqName(box, nm.deviation || hd.deviation), risks: risks.map((r: string) => cqName("risk", r)), hard: extra.map((r: string) => cqName("risk", r)) });
    }
    archimedea.push({ kind: box, expiry: exp, missions, vars: (c.Variables || []).map((v: any) => cqName("pers", v)) });
  }
  archimedea.sort((a, b) => Number(a.kind !== "lab") - Number(b.kind !== "lab"));
  return { time: (ws.Time || Math.floor(now / 1000)) * 1000, fissures, alerts, arbitration: arb, sortie, archon, baro, circuit, cetus,
    invasions, nightwave, archimedea, calendar: calParse(ws, (d as any).calendar || {}, nowMs) };
}

// ---------------------------------------------------------------- 코다·테넷 상인 보너스 (PC vendors.py 와 같은 규칙)
// 위키 Coda Weapons·Tenet Weapons 의 '사용자 제보' 표 → 이번 순환 묶음의 원소·% (이번 순환 시작 뒤에 고친 글만)
const WIKI_URL = "https://wiki.warframe.com/api.php?action=query&prop=revisions&rvprop=content%7Ctimestamp&rvslots=main"
  + "&titles=Coda_Weapons%7CTenet_Weapons%7CAcrithis/Current_Offerings%7CThe_Descendia&format=json&formatversion=2";
const VD_DAYS = 4 * 86400_000, CODA_START = 1742256000000, TENET_START = 1744934400000;
const CODA_SETS = [
  ["coda hema", "dual coda torxica", "coda motovore", "coda sporothrix", "coda catabolyst", "coda mire", "coda pox"],
  ["coda bassocyst", "coda tysis", "coda caustacyst", "coda synapse", "coda hirudo", "coda pathocyst", "coda bubonico"],
];
const TENET_ALL = ["tenet agendus", "tenet exec", "tenet livia", "tenet grigori", "tenet ferrox"];
const VD_KO: Record<string, string> = {
  "coda hema": "코다 헤마", "dual coda torxica": "듀얼 코다 톡시카", "coda motovore": "코다 모토보어", "coda sporothrix": "코다 스포로트릭스",
  "coda catabolyst": "코다 카타볼리스트", "coda mire": "코다 마이어", "coda pox": "코다 폭스", "coda bassocyst": "코다 바소시스트",
  "coda tysis": "코다 타이시스", "coda caustacyst": "코다 커스타시스트", "coda synapse": "코다 시냅스", "coda hirudo": "코다 히루도",
  "coda pathocyst": "코다 패소시스트", "coda bubonico": "코다 뷰보니코", "tenet agendus": "테넷 아젠더스", "tenet exec": "테넷 엑제크",
  "tenet livia": "테넷 리비아", "tenet grigori": "테넷 그리고리", "tenet ferrox": "테넷 페록스",
};
const EL_KO: Record<string, string> = { impact: "충격", puncture: "관통", slash: "베기", heat: "화염", cold: "냉기", electricity: "전기", toxin: "독성",
  blast: "폭발", corrosive: "부식", gas: "가스", magnetic: "자성", radiation: "방사능", viral: "바이러스" };
const VD_ROW = /<tr>[ \t\r\n]*<td>([^<]*)<\/td>[ \t\r\n]*<td>([^<]*)<\/td>[ \t\r\n]*<td>([^<]*)<\/td>[ \t\r\n]*<\/tr>/g;
function vdIso(s: unknown): number {
  const m = typeof s === "string" ? /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z$/.exec(s) : null;
  if (!m) return 0;
  const [y, mo, d, h, mi, se] = m.slice(1).map(Number);
  if (!(mo >= 1 && mo <= 12 && d >= 1 && d <= 31 && h < 24 && mi < 60 && se < 60)) return 0;
  return Date.UTC(y, mo - 1, d, h, mi, se);
}
function vdName(cell: string): string {
  const m = /^[ \t\r\n]*\{\{[ \t]*Weapon[ \t]*\|([^|}]*)/.exec(cell);
  return (m ? m[1] : cell).replace(/[ \t\r\n]+/g, " ").replace(/^ +| +$/g, "").replace(/[A-Z]/g, (c) => c.toLowerCase());
}
function vdEl(cell: string): string {
  const m = /\{\{[ \t]*D[ \t]*\|[ \t]*([A-Za-z]+)/.exec(cell);
  return m && Object.hasOwn(EL_KO, m[1].toLowerCase()) ? EL_KO[m[1].toLowerCase()] : "";
}
function vdPct(cell: string): number {
  const m = /\|[ \t]*([0-9]{1,3}(?:\.[0-9]{1,2})?)[ \t]*\}\}/.exec(cell);
  const p = m ? Number(m[1]) : 0;
  return p > 0 && p <= 100 ? p : 0;
}
const isObj = (x: unknown): x is Record<string, any> => !!x && typeof x === "object" && !Array.isArray(x);
function vdPage(api: any, title: string): [number, string | null] {  // PC vendors._page
  const q = isObj(api) && isObj(api.query) ? api.query.pages : null;
  const pages = Array.isArray(q) ? q.filter(isObj) : [];
  const page = pages.find((p) => p.title === title);
  const revs = page ? page.revisions : null;
  const rev = Array.isArray(revs) && revs.length && isObj(revs[0]) ? revs[0] : {};
  const main = isObj(rev.slots) ? rev.slots.main : null;
  const text = isObj(main) ? main.content : null;
  return [vdIso(rev.timestamp), typeof text === "string" ? text : null];
}
function vdParse(api: any, now: number): any {
  const out: any = {};
  for (const [kind, title, start] of [["coda", "Coda Weapons", CODA_START], ["tenet", "Tenet Weapons", TENET_START]] as const) {
    const i = Math.floor((now - start) / VD_DAYS), s = start + i * VD_DAYS, e = start + (i + 1) * VD_DAYS;
    const cur = kind === "coda" ? CODA_SETS[((i % 2) + 2) % 2] : TENET_ALL;
    const [ts, text] = vdPage(api, title);
    let items: any[] = [];
    if (ts >= s && text !== null) {
      const found: Record<string, any> = {};
      for (const m of text.matchAll(VD_ROW)) {
        const k = vdName(m[1]);
        if (!cur.includes(k) || Object.hasOwn(found, k)) continue;
        const el = vdEl(m[2]), pct = vdPct(m[3]);
        if (el && pct) found[k] = { k, name: VD_KO[k] || k, el, pct };
      }
      items = cur.filter((k) => Object.hasOwn(found, k)).map((k) => found[k]);
    }
    out[kind] = { start: s, expiry: e, rev: ts, items };
  }
  return out;
}
// 두비리 아크리티스 이번 주 상품 (PC vendors.acrithis_parse 와 같은 규칙, 관찰 날짜가 이번 주일 때만)
const WEEK = 7 * 86400_000, AC_START = 1450656000000, AC_TITLE = "Acrithis/Current Offerings";
const AC_ITEMS: Record<string, [string, number, boolean]> = {
  "Orokin Reactor": ["오로킨 리액터 설계도", 20, true], "Orokin Catalyst": ["오로킨 카탈리스트 설계도", 20, true],
  "Exilus Warframe Adapter": ["엑실러스 워프레임 어댑터", 20, false], "Exilus Weapon Adapter": ["엑실러스 웨폰 어댑터", 20, false],
  "Primary Arcane Adapter": ["주무기 아케인 어댑터", 25, false], "Secondary Arcane Adapter": ["보조 무기 아케인 어댑터", 25, false],
  "Forma": ["포르마 설계도", 10, false], "Melee Riven Mod": ["근접 무기 리벤 모드", 15, false], "Pistol Riven Mod": ["보조 무기 리벤 모드", 15, false],
  "Rifle Riven Mod": ["소총 리벤 모드", 15, false], "Kitgun Riven Mod": ["키트건 리벤 모드", 15, false], "Zaw Riven Mod": ["조우 리벤 모드", 15, false],
  "Shotgun Riven Mod": ["산탄총 리벤 모드", 15, false], "Companion Weapon Riven Mod": ["동반자 무기 리벤 모드", 20, false],
  "10,000 Kuva": ["쿠바 10,000", 10, false],
};
const AC_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
function acParse(api: any, now: number): any {
  const i = Math.floor((now - AC_START) / WEEK), s = AC_START + i * WEEK, e = AC_START + (i + 1) * WEEK;
  const [, text] = vdPage(api, AC_TITLE);
  let obs = 0;
  const items: any[] = [];
  if (text !== null) {
    const m = /\{\{#vardefine:AcrithisObserved\|([A-Za-z]+) ([0-9]{1,2}), ([0-9]{4})\}\}/.exec(text);
    if (m && AC_MONTHS.includes(m[1]) && Number(m[2]) >= 1 && Number(m[2]) <= 31) obs = Date.UTC(Number(m[3]), AC_MONTHS.indexOf(m[1]), Number(m[2]));
    if (s <= obs && obs < e) {
      const slots: Record<string, string> = {};
      for (const x of text.matchAll(/\{\{#vardefine:AcrithisItem([1-5])\|([^{}|]*)\}\}/g)) if (!Object.hasOwn(slots, x[1])) slots[x[1]] = x[2].replace(/^ +| +$/g, "");
      for (const n of ["1", "2", "3", "4", "5"]) {
        const k = slots[n];
        if (k !== undefined && Object.hasOwn(AC_ITEMS, k) && !items.some((x) => x.k === k)) {
          const [name, cost, good] = AC_ITEMS[k];
          items.push({ k, name, cost, good });
        }
      }
    }
  }
  return { start: s, expiry: e, obs, items };
}
// 디센디아 이번 주 층별 보상 (PC vendors.descendia_parse 와 같은 규칙, 위키 '이번 주 미션' 표 날짜가 이번 주일 때만)
const DS_TITLE = "The Descendia", DS_FLOORS = [2, 4, 6, 9, 11, 13, 16, 18, 20, 21];
const DS_KO: Record<string, string> = {
  "Vosfor": "보스퍼",
  "Ignia": "이그니아",
  "Maphica": "마피카",
  "Endo": "엔도",
  "Steel Essence": "스틸 에센스",
  "10,000 Credits Cache": "10,000 크레딧 캐시",
  "Forma Blueprint": "포르마 설계도",
  "Omni Forma Blueprint": "옴니 포르마 설계도",
  "Orokin Catalyst Blueprint": "오로킨 카탈리스트 설계도",
  "Orokin Reactor Blueprint": "오로킨 리액터 설계도",
  "Crimson Archon Shard": "적색 집정관 샤드",
  "Azure Archon Shard": "청색 집정관 샤드",
  "Amber Archon Shard": "황색 집정관 샤드",
  "Primary Arcane Adapter": "주무기 아케인 어댑터",
  "Secondary Arcane Adapter": "보조 무기 아케인 어댑터",
  "Melee Arcane Adapter": "근접 아케인 어댑터",
  "Amp Arcane Adapter": "앰프 아케인 어댑터",
  "Melee Riven Mod": "근접 무기 리벤 모드",
  "Pistol Riven Mod": "보조 무기 리벤 모드",
  "Rifle Riven Mod": "소총 리벤 모드",
  "Shotgun Riven Mod": "산탄총 리벤 모드",
  "Zaw Riven Mod": "조우 리벤 모드",
  "Kitgun Riven Mod": "키트건 리벤 모드",
  "3 Day Affinity Booster": "3일 숙련도 부스터",
  "3 Day Resource Drop Chance Booster": "3일 자원 드롭 확률 부스터",
  "3 Day Mod Drop Chance Booster": "3일 모드 드롭 확률 부스터",
  "Eidolon Madurai Lens Blueprint": "아이돌론 마두라이 렌즈 설계도",
  "Eidolon Vazarin Lens Blueprint": "아이돌론 바자린 렌즈 설계도",
  "Eidolon Zenurik Lens Blueprint": "아이돌론 제누릭 렌즈 설계도",
  "Eidolon Naramon Lens Blueprint": "아이돌론 나라몬 렌즈 설계도",
  "Eidolon Unairu Lens Blueprint": "아이돌론 유나이루 렌즈 설계도",
  "Eidolon Lens Blueprint": "아이돌론 렌즈 설계도",
  "Arcane Acceleration": "아케인 액셀러레이션",
  "Arcane Aegis": "아케인 이지스",
  "Arcane Agility": "아케인 어질리티",
  "Arcane Arachne": "아케인 아라크네",
  "Arcane Avenger": "아케인 어벤저",
  "Arcane Awakening": "아케인 어웨이크닝",
  "Arcane Consequence": "아케인 콘시퀀스",
  "Arcane Deflection": "아케인 디플렉션",
  "Arcane Eruption": "아케인 이럽션",
  "Arcane Fury": "아케인 퓨리",
  "Arcane Healing": "아케인 힐링",
  "Arcane Ice": "아케인 아이스",
  "Arcane Momentum": "아케인 모멘텀",
  "Arcane Nullifier": "아케인 널리파이어",
  "Arcane Phantasm": "아케인 판타즘",
  "Arcane Precision": "아케인 프리시젼",
  "Arcane Pulse": "아케인 펄스",
  "Arcane Rage": "아케인 레이지",
  "Arcane Resistance": "아케인 레지스턴스",
  "Arcane Strike": "아케인 스트라이크",
  "Arcane Tempo": "아케인 템포",
  "Arcane Trickery": "아케인 트리커리",
  "Arcane Ultimatum": "아케인 얼티메이텀",
  "Arcane Velocity": "아케인 벨로시티",
  "Arcane Victory": "아케인 빅토리",
  "Arcane Warmth": "아케인 웜스",
  "Arcane Guardian": "아케인 가디언",
  "Primary Bulwark": "프라이머리 불워크",
  "Primary Debilitate": "프라이머리 디빌리테이트",
  "Primary Overcharge": "프라이머리 오버차지",
  "Arcane Concentration": "아케인 컨센트레이션",
  "Arcane Expertise": "아케인 엑스퍼티즈",
  "Arcane Persistence": "아케인 퍼시스턴스",
  "Arcane Circumvent": "아케인 서컴벤트",
  "Secondary Irradiate": "세컨더리 이레디에이트",
  "Melee Careen": "밀리 커린",
};
const DS_GOOD = ["Orokin Catalyst Blueprint", "Orokin Reactor Blueprint", "Omni Forma Blueprint", "Crimson Archon Shard", "Azure Archon Shard", "Amber Archon Shard"];
function dsReward(cell: string): any {
  let s = cell.replace(/\{\{([^{}]*)\}\}/g, (_m, g: string) => { const p = g.split("|"); return p.length > 1 ? p[1] : p[0]; });
  s = s.replace(/''+/g, "").replace(/[ \t\r\n]+/g, " ").replace(/^ +| +$/g, "");
  s = Array.from(s).slice(0, 80).join("");  // 파이썬 [:80] 처럼 글자(코드 포인트) 수로
  if (s === "" || s === "-") return null;
  let k = s, n = 1;
  if (!Object.hasOwn(DS_KO, k)) {
    const m = /^([0-9][0-9,]{0,9})x? (.+)$/.exec(s);
    if (m && Object.hasOwn(DS_KO, m[2])) { k = m[2]; n = Number(m[1].replace(/,/g, "")); }
  }
  return { name: Object.hasOwn(DS_KO, k) ? DS_KO[k] : k, n, good: DS_GOOD.includes(k) };
}
function dsParse(api: any, now: number): any {
  const i = Math.floor((now - AC_START) / WEEK), s = AC_START + i * WEEK, e = AC_START + (i + 1) * WEEK;
  const [, text] = vdPage(api, DS_TITLE);
  let obs = 0;
  const floors: any[] = [];
  const m = text !== null ? /===[ \t]*This Week's Missions[ \t]*\(([0-9]{1,2})\/([0-9]{1,2})\/([0-9]{4})\)[ \t]*===/.exec(text) : null;
  if (m && Number(m[1]) >= 1 && Number(m[1]) <= 12 && Number(m[2]) >= 1 && Number(m[2]) <= 31) obs = Date.UTC(Number(m[3]), Number(m[1]) - 1, Number(m[2]));
  if (m && s <= obs && obs < e) {
    const rows: string[][] = [];
    let cur: string[] | null = null;
    for (const line of (text as string).slice(m.index + m[0].length).split("\n")) {
      if (line.startsWith("|}")) break;
      if (line.startsWith("|-")) { cur = []; rows.push(cur); }
      else if (line.startsWith("|") && cur !== null) cur.push(line.slice(1));
    }
    const seen = new Set<number>();
    for (const r of rows) {
      const f = r.length ? r[0].replace(/[' ]/g, "") : "";
      if (r.length < 6 || !/^[0-9]{1,2}$/.test(f) || !DS_FLOORS.includes(Number(f)) || seen.has(Number(f))) continue;
      seen.add(Number(f));
      floors.push({ f: Number(f), n: dsReward(r[4]), s: dsReward(r[5]) });
    }
    floors.sort((a, b) => a.f - b.f);
  }
  return { start: s, expiry: e, obs, floors };
}
let WIKI: { at: number; api: any } = { at: 0, api: null };
async function wikiNow(now: number): Promise<{ vendors: any; acrithis: any; descendia: any } | null> {  // 30분(제보 전이면 10분)에 한 번, 못 받으면 마지막 것
  const read = (api: any) => (api ? { vendors: vdParse(api, now), acrithis: acParse(api, now), descendia: dsParse(api, now) } : null);
  let r = read(WIKI.api);
  const waiting = !r || Object.values(r.vendors).some((x: any) => x.rev < x.start) || !(r.acrithis.start <= r.acrithis.obs && r.acrithis.obs < r.acrithis.expiry)
    || !r.descendia.floors.length;
  if (Date.now() - WIKI.at >= (waiting ? 10 : 30) * 60_000) {
    WIKI.at = Date.now();
    try {
      const api = JSON.parse(await get(WIKI_URL, 15000));
      WIKI.api = api;
      r = read(api);
    } catch (e) { console.error("wiki", e); }
  }
  return r;
}

// ---------------------------------------------------------------- 받기 → 정리 → 올리기
async function worldstate(): Promise<any> {
  let err: unknown = null;
  for (const u of WS_URLS) {
    try {
      const ws = JSON.parse((await get(u, 15000)).replace(/^﻿/, ""));
      if (ws && typeof ws === "object" && ("Time" in ws || "Sorties" in ws || "ActiveMissions" in ws)) return ws;
      err = new Error("월드 상태 형식이 아님");
    } catch (e) { err = e; }
  }
  throw err;
}

async function build(): Promise<{ at: number; data: any }> {
  if (last && Date.now() - last.at < MEM) return last;
  const d = NAMES;
  const [ws, rows, wiki] = await Promise.all([worldstate(), arbys(), wikiNow(Date.now()).catch(() => null)]);
  const at = Date.now();
  const tiers = TIERS || d.arbyTiers || {};
  last = { at, data: { ...parse(ws, rows, tiers, d, at), ...(wiki ? wiki : {}), fetchedAt: at, arbysOk: rows.length > 0 } };
  return last;
}

async function readCache(): Promise<{ fetched_at: number; data: any } | null> {
  const rows = await sql`select fetched_at, data from public.world_cache where id = 1`;
  return rows[0] ? { fetched_at: Number(rows[0].fetched_at) || 0, data: rows[0].data } : null;
}

async function save(at: number, data: any): Promise<void> {
  // 그사이 PC가 더 새것을 올렸으면 안 덮어씀 (wf_put_world 와 같은 규칙)
  await sql`insert into public.world_cache (id, fetched_at, data) values (1, ${at}, ${sql.json(data)})
    on conflict (id) do update set fetched_at = excluded.fetched_at, data = excluded.data, updated_at = now()
    where public.world_cache.fetched_at < excluded.fetched_at`;
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
  const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { ...CORS, "Content-Type": "application/json", "Cache-Control": "no-store" } });
  let cur: { fetched_at: number; data: any } | null = null;
  try { cur = await readCache(); } catch (e) { console.error("read", e); /* 서버 표를 못 읽어도 새로 만들어서 돌려줌 */ }
  if (cur?.data && Date.now() - cur.fetched_at < FRESH) {
    const NEW_KEYS = ["circuit", "cetus", "invasions", "nightwave", "archimedea", "calendar", "vendors", "acrithis", "descendia"];
    if (cur.data && typeof cur.data === "object" && NEW_KEYS.some((k) => !(k in cur!.data))) {
      // 예전 PC가 올린 것엔 두비리 순환로·낮밤(2.28 이하)·침공·나이트웨이브·아르키메디아(2.30 이하)·1999 달력(2.35 이하)·상인 보너스(2.36 이하)·아크리티스(2.37 이하)·디센디아(2.38 이하)가 없음
      // → 빠진 것만 직접 만들어 붙임 (서버 표는 그대로)
      try {
        building ||= build().finally(() => { building = null; });
        const w = await building;
        const add: Record<string, unknown> = {};
        for (const k of NEW_KEYS) if (!(k in cur.data) && k in w.data) add[k] = w.data[k];
        return json({ ...cur, data: { ...cur.data, ...add }, source: "cache+" });
      } catch (e) { console.error("cache+", e); }
    }
    return json({ ...cur, source: "cache" });
  }
  try {
    building ||= build().finally(() => { building = null; });
    const w = await building;
    if (!cur || w.at > cur.fetched_at) {
      try { await save(w.at, w.data); } catch (e) { console.error("save", e); /* 올리기는 덤 */ }
      return json({ fetched_at: w.at, data: w.data, source: "fresh" });
    }
    return json({ ...cur, source: "cache" });
  } catch (e) {
    return json({ ...(cur || { fetched_at: 0, data: null }), source: "cache", error: String((e as Error)?.message || e) });
  }
});
