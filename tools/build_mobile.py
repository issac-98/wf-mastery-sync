"""휴대폰 웹앱(docs/, GitHub Pages)에 넣을 고정 데이터 만들기.

사용법: python tools/build_mobile.py
결과:   docs/data/items.json  (목록: 이름·분류·최대 랭크·사진 …)
        docs/data/detail.json (얻는 법·제작 재료·부품 드롭)
        docs/data/meta.json   (버전, Supabase 주소·공개 키, 숙제 기본 목록)
        docs/data/mods.json   (커뮤니티 빌드 글 보기용: 모드·아케인 한국어 이름, 극성, 샤드)
        docs/data/modset.json (빌드 글쓰기용: PC 편집 화면과 같은 모드 목록 — 종류·칸·소모량·전용 무기, 리벤 포함)
        docs/data/market.json (워프레임 마켓 주소: 영문 이름 → slug, tools/build_market.py 가 만든 것 그대로)
        docs/data/mxp.json    (다음 MR까지: data/mxp.json 그대로, tools/build_mxp.py — 휴대폰 docs/app.js mxpCalc)
        docs/data/mastery.json (휴대폰이 공식 프로필로 직접 마스터리를 계산할 때: key → [게임 내부 이름들, 최대 랭크, 경험치 단위, 대상 여부],
                               워프레임은 {b: 기본, p: 프라임}. 계산 규칙은 PC library._mastery · mastery.judge 와 같게 — docs/app.js snapFromProfile)
        supabase/functions/world/names.json (월드 이름 번역 = data/world.json + 내장 중재 티어 arbyTiers.
                               Edge Function 'world' 에 같이 올라감 — 바뀌면 그 함수를 다시 배포)
휴대폰은 마스터리를 직접 받지 않고, PC가 게임 동기화한 결과(snapshot)를 서버에서 읽어 와 이 목록 위에 보여 준다.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wf_mastery_sync import __version__, chores, library, mxp, paths, share, world  # noqa: E402
from wf_mastery_sync.catalog import Catalog  # noqa: E402

OUT = ROOT / "docs" / "data"
MAX_SOURCES = 8


def _src(s: dict) -> list:
    return [s.get("where", ""), s.get("chance"), s.get("rarity") or "", s.get("kind") or "",
            1 if s.get("available") else 0, s.get("note") or ""]


def _acq(d: dict) -> dict:
    out = {"how": d.get("how") or []}
    parts = []
    for p in d.get("parts") or []:
        src = p.get("sources") or []
        live = [s for s in src if s.get("kind") != "relic" or s.get("available")]
        vault = [s for s in src if s.get("kind") == "relic" and not s.get("available")]
        keep = (live + vault)[:MAX_SOURCES]
        parts.append({"name": p.get("name"), "en": p.get("en"), "src": [_src(s) for s in keep], "more": max(0, len(src) - len(keep))})
    if parts:
        out["parts"] = parts
    if d.get("direct"):
        out["direct"] = [_src(s) for s in d["direct"][:MAX_SOURCES]]
    if d.get("recipe"):
        out["recipe"] = d["recipe"]
    if d.get("wiki"):
        out["wiki"] = d["wiki"]
    return out


# 두비리 순환로 강철의 길 인카논 제네시스 (위키 Incarnon 9주 순환표, 2026-12) · 좋은 것 = axeetech 2026 티어표 SS 2(강력 추천)·S 1(추천)
INCARNON = ["Braton", "Lato", "Skana", "Paris", "Kunai", "Boar", "Gammacor", "Angstrum", "Gorgon", "Anku", "Bo", "Latron", "Furis",
            "Furax", "Strun", "Lex", "Magistar", "Boltor", "Bronco", "Ceramic Dagger", "Torid", "Dual Toxocyst", "Dual Ichor", "Miter",
            "Atomos", "Ack & Brunt", "Soma", "Vasto", "Nami Solo", "Burston", "Zylok", "Sibear", "Dread", "Despair", "Hate", "Dera",
            "Sybaris", "Cestra", "Sicarus", "Okina", "Vectis", "Stug", "Ballistica", "Destreza", "Obex"]
# 인카논 추천 순위 (1 = 가장 좋음): axeetech 2026-09 티어표(SS·S·A·B·C·유틸) 순서, 거기 없는 18개는 shacknews 2025-01 티어로 끼움
# (그쪽 S → A 앞, A → A 뒤, B → B 뒤, C → C 뒤, 둘 다 없는 시바리스는 B 끝). 순환로 이번 주 5개를 이 순서로 1~5순위.
INCARNON_RANK = ["Dual Toxocyst", "Torid", "Latron", "Burston",
                 "Lex", "Miter", "Strun", "Boltor", "Okina",
                 "Ballistica", "Destreza", "Vectis", "Braton", "Boar", "Atomos", "Furis", "Dread", "Magistar",
                 "Gorgon", "Sicarus", "Angstrum", "Cestra", "Nami Solo", "Stug",
                 "Paris", "Vasto", "Kunai", "Dera", "Anku", "Soma", "Hate", "Despair", "Lato", "Bo", "Obex", "Sybaris",
                 "Bronco", "Skana", "Gammacor", "Sibear", "Zylok", "Ack & Brunt", "Furax",
                 "Ceramic Dagger", "Dual Ichor"]
INCARNON_GOOD = {"Torid": 2, "Dual Toxocyst": 2, "Latron": 2, "Burston": 2, "Lex": 1, "Miter": 1, "Strun": 1, "Boltor": 1, "Okina": 1}


def circuit_table(rows: list[dict]) -> dict:
    """순환로 이름 → [한국어, 컬렉션 열쇠, 좋은 인카논] (PC data/circuit.json · Edge Function world names.json 의 circuit)"""
    out = {}
    for r in rows:
        if r["slot"] == "warframe" or (r["en"] in INCARNON and r["slot"] != "exalted"):
            out[world.circuit_norm(r["en"])] = [r.get("ko") or r["en"], r["key"], INCARNON_GOOD.get(r["en"], 0)]
    missing = [n for n in INCARNON if world.circuit_norm(n) not in out]
    if missing:
        print("순환로 인카논을 컬렉션에서 못 찾음:", missing)
    return out


def incarnon_rank(rows: list[dict]) -> dict:
    """컬렉션 열쇠 → 인카논 추천 순위 (PC circuit.json rank · 휴대폰 items.json io)"""
    assert sorted(INCARNON_RANK) == sorted(INCARNON), "INCARNON_RANK 와 INCARNON 이 다름"
    return {r["key"]: INCARNON_RANK.index(r["en"]) + 1 for r in rows if r["en"] in INCARNON_RANK and r["slot"] != "exalted"}


def main() -> None:
    cat = Catalog.load()
    rows = library.build(cat, None, {})
    items, detail = [], {}
    irank = incarnon_rank(rows)
    for r in rows:
        it = {"k": r["key"], "s": r["slot"], "ko": r.get("ko") or r["en"], "en": r["en"]}
        for src, dst in (("category", "c"), ("wtype", "w"), ("mr", "mr"), ("tier", "t"), ("desc", "d")):
            if r.get(src) not in (None, "", "미평가"):
                it[dst] = r[src]
        if r.get("new"):
            it["new"] = 1
        if r.get("frame"):  # 워프레임 고유 무기: [워프레임 key, 이름, 기본/프라임/움브라]
            it["fr"] = [r["frame"].get("key") or "", r["frame"].get("ko") or "", r["frame"].get("variant") or ""]
        if r.get("exalted"):  # 워프레임 → 고유 무기들
            it["ex"] = [[x["key"], x["ko"]] for x in r["exalted"]]
        if r.get("pair"):  # 동반자 ↔ 동반자 무기
            it["pr"] = [[x["key"], x["ko"]] for x in r["pair"]]
        if r["slot"] == "exalted":  # 숙련도 없음. 모드 종류 g(melee·primary·secondary, 없으면 빌드 안 됨), 스탠스 가능 st
            it.update({"img": r.get("image"), "g": r.get("group") or "", "x": "nomastery"})
            if r.get("stance"):
                it["st"] = 1
            if r.get("note"):
                it["nt"] = r["note"]
            items.append(it)
            detail[r["key"]] = {k: _acq(v) for k, v in library.detail(cat, r).items()}
            continue
        ez = lambda en: mxp.ease(cat.how_to_get(en) or {}, r["key"])  # noqa: E731 - 쉬운 순 (PC mxp.recommend, 부품까지 봄)
        if r["slot"] == "warframe":
            it["b"] = {"mx": r["base"]["maxRank"], "ex": 1 if r["base"]["exists"] else 0, "img": r["base"].get("image")}
            if ez(r["en"]):
                it["b"]["ez"] = ez(r["en"])
            if r.get("prime"):
                it["p"] = {"mx": r["prime"]["maxRank"], "ex": 1 if r["prime"]["exists"] else 0, "img": r["prime"].get("image")}
                if ez(f"{r['en']} Prime"):
                    it["p"]["ez"] = ez(f"{r['en']} Prime")
        else:
            it["mx"] = r.get("maxRank")
            it["img"] = r.get("image")
            if ez(r["en"]):
                it["ez"] = ez(r["en"])
            if r.get("status") in ("excluded", "unknown"):
                it["x"] = r["status"]
            if r.get("vaulted"):
                it["vt"] = 1
        if r["key"] in irank:  # 인카논 추천 순위 (순환로 강철의 길 1~5순위)
            it["io"] = irank[r["key"]]
        if r.get("neededFor"):
            it["nf"] = [[n["key"], n["ko"], n["count"]] for n in r["neededFor"]]
        if r.get("needs"):
            it["nd"] = [[n["key"], n["ko"], n["count"]] for n in r["needs"]]
        items.append(it)
        dd = library.detail(cat, r)
        detail[r["key"]] = {k: _acq(v) for k, v in dd.items()}
    share_cfg = json.loads((paths.DATA_DIR / "share.json").read_text(encoding="utf-8"))
    meta = {"version": __version__, "built": date.today().isoformat(), "catalog": cat.generated if hasattr(cat, "generated") else "",
            "supabase": {"url": share_cfg["url"], "key": share_cfg["key"]},
            "chores": chores.DEFAULT_ITEMS, "slots": library.SLOTS}
    md = share.mod_data()
    mods = {"mods": {m["n"]: [m["k"], m.get("p") or "", m.get("s") or ""] for m in md["mods"]},
            "arcanes": {a["n"]: [a["k"], a.get("s") or ""] for a in md["arcanes"]},
            "shards": md["shards"]}
    modset = {"mods": md["mods"], "arcanes": md["arcanes"], "shards": md["shards"]}
    OUT.mkdir(parents=True, exist_ok=True)
    changelog = json.loads((paths.DATA_DIR / "changelog.json").read_text(encoding="utf-8"))
    market = json.loads((paths.DATA_DIR / "market.json").read_text(encoding="utf-8"))["slugs"]
    world = json.loads((paths.DATA_DIR / "world.json").read_text(encoding="utf-8"))
    world["arbyTiers"] = json.loads((paths.DATA_DIR / "arby_tiers.json").read_text(encoding="utf-8"))["tiers"]
    world["circuit"] = circuit_table(rows)
    wt = json.loads((paths.DATA_DIR / "worldtext.json").read_text(encoding="utf-8"))  # 나이트웨이브·아르키메디아 (tools/build_worldtext.py) — PC world.data() 와 같게
    world["factions"] = {**world.get("factions", {}), **wt.get("factions", {})}
    world["nightwave"], world["conquest"] = wt.get("nightwave") or {}, wt.get("conquest") or {}
    world["calendar"] = wt.get("calendar") or {}  # 1999 달력 (tools/build_calendar.py)
    (paths.DATA_DIR / "circuit.json").write_text(json.dumps({"_": "tools/build_mobile.py circuit_table 이 만듦 (두비리 순환로 이름 → [한국어, 열쇠, 좋은 인카논]"
                                                                   ", rank = 컬렉션 열쇠 → 인카논 추천 순위)",
                                                              "names": world["circuit"], "rank": irank}, ensure_ascii=False, indent=0), encoding="utf-8")
    (ROOT / "supabase" / "functions" / "world" / "names.json").write_text(json.dumps(world, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    files = (("items.json", {"items": items}), ("market.json", market), ("mastery.json", library.mastery_index(cat, rows)), ("changelog.json", {"items": changelog["items"]}), ("detail.json", detail), ("meta.json", meta), ("mods.json", mods),
             ("modset.json", modset),
             ("riven_attrs.json", json.loads((paths.DATA_DIR / "riven_attrs.json").read_text(encoding="utf-8"))["attrs"]),
             ("honoria.json", json.loads((paths.DATA_DIR / "honoria.json").read_text(encoding="utf-8"))),  # 아너리아 (tools/build_honoria.py)
             ("bosses.json", json.loads((paths.DATA_DIR / "bosses.json").read_text(encoding="utf-8"))),  # 히든 보스 (직접 씀, 2.40.0)
             ("mxp.json", json.loads((paths.DATA_DIR / "mxp.json").read_text(encoding="utf-8"))),  # 다음 MR까지 (tools/build_mxp.py)
             ("codex.json", json.loads((paths.DATA_DIR / "codex.json").read_text(encoding="utf-8"))),  # 모드·아케인 도감 (tools/build_codex.py)
             ("codex_src.json", json.loads((paths.DATA_DIR / "codex_src.json").read_text(encoding="utf-8"))),
             ("relics.json", json.loads((paths.DATA_DIR / "relics.json").read_text(encoding="utf-8"))))  # 성유물 부품 한국어 (월드 '성유물 추천')
    for name, obj in files:
        (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print({n: (OUT / n).stat().st_size // 1024 for n, _ in files}, "KB,", len(items), "items")


if __name__ == "__main__":
    main()
