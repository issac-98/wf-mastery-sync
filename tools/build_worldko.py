"""(개발용) data/world.json 에 영어로 남은 이름을 게임 공식 한국어로 채운다 (2.40.1).

build_world_data.py 가 쓰는 WFCD worldstate-data 의 한국어가 빠져서(2.33.1) 노드·아이템 이름 일부가 영어로 남았다.
게임 자료(export-plus dict.ko)·WFCD i18n 으로 찾을 수 있는 것만 바꾸고, 소티 변형은 공식 한국어가 없어서 뜻을 옮긴다.

사용법: python tools/build_worldko.py <export-plus 폴더> <WFCD json 폴더>
그다음 python tools/build_mobile.py (names.json) → Edge Function world 다시 배포.
build_world_data.py 로 world.json 을 새로 만들면 이것도 다시 돌린다.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "world.json"
HANGUL = re.compile("[가-힣]")

# 업데이트 45 새 미션 종류 (게임 한국어 = WFCD i18n 타우 노드 이름, 호송 방어는 아직 없어서 뜻)
MISSIONS_NEW = {"MT_RACKET": "갈취", "MT_MAYHEM": "난동", "MT_CONVOY_DEFENSE": "호송 방어"}
# 소티 변형 (게임 자료에 문구가 없어서 WFCD 영어를 옮김)
MODIFIERS = {
    "SORTIE_MODIFIER_HAZARD_RADIATION": "환경 위험: 방사능 구역",
    "SORTIE_MODIFIER_HAZARD_MAGNETIC": "환경 위험: 전자기 이상 현상",
    "SORTIE_MODIFIER_HAZARD_FOG": "환경 위험: 짙은 안개",
    "SORTIE_MODIFIER_HAZARD_FIRE": "환경 위험: 화재",
    "SORTIE_MODIFIER_HAZARD_ICE": "환경 효과: 냉각수 누출",
    "SORTIE_MODIFIER_HAZARD_COLD": "환경 효과: 극한의 추위",
    "SORTIE_MODIFIER_ARMOR": "적 방어력 강화",
    "SORTIE_MODIFIER_SHIELDS": "적 실드 강화",
}
_ELEM = "적이 주는 {0} 피해가 늘고, 적도 {0} 피해에 강해집니다."
_PHYS = "적이 강화된 {0} 피해를 줍니다. 마무리 피해는 막지 못합니다."
_ONLY = "이 미션에서는 {0}만 쓸 수 있습니다. 다른 무기는 장착해도 자동으로 빠집니다."
MODIFIER_DESC = {
    "SORTIE_MODIFIER_LOW_ENERGY": "워프레임 최대 에너지가 1/4로 줄고, 에너지 사이펀 효과도 약해집니다.",
    "SORTIE_MODIFIER_IMPACT": _PHYS.format("충격"), "SORTIE_MODIFIER_SLASH": _PHYS.format("베기"),
    "SORTIE_MODIFIER_PUNCTURE": _PHYS.format("관통"),
    "SORTIE_MODIFIER_EXIMUS": "엑시무스가 훨씬 많이 나오고, 일부 오라는 겹칩니다.",
    "SORTIE_MODIFIER_MAGNETIC": _ELEM.format("자성"), "SORTIE_MODIFIER_CORROSIVE": _ELEM.format("부식"),
    "SORTIE_MODIFIER_VIRAL": _ELEM.format("바이러스"), "SORTIE_MODIFIER_ELECTRICITY": _ELEM.format("전기"),
    "SORTIE_MODIFIER_RADIATION": _ELEM.format("방사능"), "SORTIE_MODIFIER_GAS": _ELEM.format("가스"),
    "SORTIE_MODIFIER_FIRE": _ELEM.format("화염"), "SORTIE_MODIFIER_EXPLOSION": _ELEM.format("폭발"),
    "SORTIE_MODIFIER_FREEZE": _ELEM.format("냉기"), "SORTIE_MODIFIER_TOXIN": _ELEM.format("독성"),
    "SORTIE_MODIFIER_POISON": _ELEM.format("독성"),
    "SORTIE_MODIFIER_HAZARD_RADIATION": "받는 피해마다 방사능 상태 이상이 걸리고, 맵 곳곳의 초록 구름도 같습니다.",
    "SORTIE_MODIFIER_HAZARD_MAGNETIC": "중력이 약해지고, 맵 곳곳의 파란 덩어리가 자성 상태 이상을 겁니다.",
    "SORTIE_MODIFIER_HAZARD_FOG": "짙은 안개로 시야가 좁아집니다. 지구 같은 행성은 늘 밤입니다.",
    "SORTIE_MODIFIER_HAZARD_FIRE": "맵에 불이 납니다. 워프레임 체력이 절반이 됩니다.",
    "SORTIE_MODIFIER_HAZARD_ICE": "최대 실드가 절반이 되고, 얼음 바닥이 냉기 상태 이상을 겁니다.",
    "SORTIE_MODIFIER_HAZARD_COLD": "움직임이 크게 느려지고 달리기를 못 합니다.",
    "SORTIE_MODIFIER_ARMOR": "적의 방어력이 오르거나 새로 생깁니다. 부식 프로젝션 효과는 절반입니다.",
    "SORTIE_MODIFIER_SHIELDS": "적 실드가 크게 늘어납니다. 자성 상태 이상이 좋습니다.",
    "SORTIE_MODIFIER_SECONDARY_ONLY": _ONLY.format("보조 무기"), "SORTIE_MODIFIER_SHOTGUN_ONLY": _ONLY.format("산탄총"),
    "SORTIE_MODIFIER_SNIPER_ONLY": _ONLY.format("저격총"),
    "SORTIE_MODIFIER_RIFLE_ONLY": "이 미션에서는 돌격 소총만 쓸 수 있습니다 (발사기도 됨). 다른 무기는 장착해도 자동으로 빠집니다.",
    "SORTIE_MODIFIER_MELEE_ONLY": _ONLY.format("근접 무기"),
    "SORTIE_MODIFIER_BOW_ONLY": "이 미션에서는 활만 쓸 수 있습니다 (석궁도 됨). 다른 무기는 장착해도 자동으로 빠집니다.",
}
QUALITY = {"VPQ_BRONZE": "", "VPQ_SILVER": "Silver", "VPQ_GOLD": "Gold", "VPQ_PLATINUM": "Platinum"}


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def main(ep: Path, wfcd: Path) -> None:
    ko, en = load(ep / "dict.ko.json"), load(ep / "dict.en.json")
    tr = lambda key: ko.get(key) if key and HANGUL.search(ko.get(key) or "") else None  # noqa: E731
    en2ko = {}
    for k, v in en.items():
        if isinstance(v, str) and tr(k) and "|" not in ko[k] and len(v) <= 60:
            en2ko.setdefault(v.strip().lower(), ko[k].strip())
    w = load(OUT)
    changed = {}

    def put(sec, key, val):
        if val and w[sec].get(key) != val:
            changed[sec] = changed.get(sec, 0) + 1
            w[sec][key] = val

    # 노드: 게임 자료 이름 (행성) — 영어가 남은 것만
    regions = load(ep / "ExportRegions.json")
    for k, r in regions.items():
        cur = w["nodes"].get(k)
        name, system = tr(r.get("name")) or ko.get(r.get("name"), ""), tr(r.get("systemName"))
        if not name or not system or not cur:
            continue
        if not HANGUL.search(cur["name"]) or re.search(r"\([A-Za-z ]+\)$", cur["name"]):
            put("nodes", k, {**cur, "name": f"{name} ({system})"})
    # 업데이트 45 타우 노드 (WFCD Node.json + i18n)
    i18n = load(wfcd / "i18n" / "ko.json")
    mt_by_index = {v["index"]: k for k, v in load(ep / "ExportMissionTypes.json").items()}
    mt_by_index.update({47: "MT_RACKET", 48: "MT_CONVOY_DEFENSE", 49: "MT_MAYHEM"})
    for n in load(wfcd / "Node.json"):
        k = n["uniqueName"]
        if k in w["nodes"] and HANGUL.search(w["nodes"][k]["name"]):
            continue
        t = i18n.get(k) or {}
        name, system = t.get("name") or n["name"], t.get("systemName") or n.get("systemName") or ""
        mt = mt_by_index.get(n.get("missionIndex"))
        mtype = w["missions"].get(mt) or MISSIONS_NEW.get(mt) or ""
        put("nodes", k, {"name": f"{name} ({system})" if system else name, "enemy": "", "type": mtype})
    # 노드의 적 세력이 영어로 남은 것
    fac_en = {en.get(v.get("name"), "").strip().lower(): tr(v.get("name")) for v in load(ep / "ExportFactions.json").values()}
    fac_en.update({"the murmur": "속삭임", "crossfire": "크로스파이어", "anarch": "반란군"})
    for k, nd in list(w["nodes"].items()):
        e = nd.get("enemy") or ""
        if e and not HANGUL.search(e) and fac_en.get(e.lower()):
            put("nodes", k, {**nd, "enemy": fac_en[e.lower()]})
    # 미션 종류
    for k, v in load(ep / "ExportMissionTypes.json").items():
        if not HANGUL.search(w["missions"].get(k, "")):
            put("missions", k, tr(v.get("name")))
    for k, v in MISSIONS_NEW.items():
        if not HANGUL.search(w["missions"].get(k, "")):
            put("missions", k, v)
    # 세력
    for k, v in load(ep / "ExportFactions.json").items():
        if not HANGUL.search(w["factions"].get(k, "")):
            put("factions", k, tr(v.get("name")))
    # 소티 보스 (영어로 남은 것: 집정관·사가스 럭)
    for k, b in w["bosses"].items():
        if not HANGUL.search(b["name"]) and en2ko.get(b["name"].lower()):
            put("bosses", k, {**b, "name": en2ko[b["name"].lower()]})
    for k, b in w["bosses"].items():
        if b.get("faction") in ("Narmer", "Infestation"):
            put("bosses", k, {**b, "faction": {"Narmer": "나르메르", "Infestation": "인페스티드"}[b["faction"]]})
    # 소티 변형
    for k, v in MODIFIERS.items():
        if not HANGUL.search(w["modifiers"].get(k, "")):
            put("modifiers", k, v)
    for k, v in MODIFIER_DESC.items():
        put("modifierDesc", k, v)
    # 물건 이름 (lang): 게임 자료 경로 → 이름, 성유물은 시대 + 이름 + 품질
    idx = {}
    for f in sorted(ep.glob("Export*.json")):
        d = load(f)
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, dict) and tr(v.get("name")):
                    idx.setdefault(k.lower(), tr(v["name"]))
    relics = {k.lower(): v for k, v in load(ep / "ExportRelics.json").items()}
    era = {e: tr(f"/Lotus/Language/Relics/Era_{e.upper()}") for e in ("Lith", "Meso", "Neo", "Axi", "Requiem", "Vanguard", "Omni")}
    qual = {q: tr(f"/Lotus/Language/Relics/VoidProjectionQuality_{s}") for q, s in
            (("VPQ_SILVER", "Silver"), ("VPQ_GOLD", "Gold"), ("VPQ_PLATINUM", "Platinum"))}
    for k, v in list(w["lang"].items()):
        if HANGUL.search(v):
            continue
        path = k.replace("/lotus/storeitems/", "/lotus/")
        r = relics.get(path)
        if r and era.get(r.get("era")):
            name = f"{era[r['era']]} {r['category']} 성유물"
            q = qual.get(r.get("quality"))
            put("lang", k, f"{q} {name}" if q else name)  # 게임 표기처럼 '빛나는 네오 V4 성유물'
            continue
        t = idx.get(path) or idx.get(k) or en2ko.get(v.strip().lower()) or (i18n.get(k) or {}).get("name")
        if not t:
            # WFCD i18n 은 경로 대소문자가 그대로라 소문자로 다시 찾음
            t = (_i18n_lower(i18n).get(k) or _i18n_lower(i18n).get(path) or {}).get("name")
        num = re.match(r"^(\d[\d,]*)\s", v)  # '6,000 Endo' → 6,000 엔도 (이름만 찾으면 개수가 빠짐)
        if t and num and not re.search(r"\d", t):
            t = f"{num.group(1)} {t}"
        if t and HANGUL.search(t):
            put("lang", k, t)
    # 설계도·부품 (얼럿·침공 보상에 경로 그대로 나옴 — 예: SentientBlueprint = 칼리반 설계도, SentientChassisComponent = 칼리반 섀시)
    for k, v in load(ep / "ExportRecipes.json").items():
        name = idx.get((v.get("resultType") or "").lower())
        if name and k.lower() not in w["lang"]:
            put("lang", k.lower(), f"{name} 설계도")
    for k, v in load(ep / "ExportResources.json").items():
        if "/recipes/" in k.lower() and idx.get(k.lower()) and k.lower() not in w["lang"]:
            put("lang", k.lower(), idx[k.lower()])
    OUT.write_text(json.dumps(w, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    left = sum(1 for v in w["lang"].values() if not HANGUL.search(v))
    print("바꾼 수", changed, "· 영어로 남은 물건 이름", left)


_low = None


def _i18n_lower(i18n):
    global _low
    if _low is None:
        _low = {k.lower(): v for k, v in i18n.items()}
    return _low


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
