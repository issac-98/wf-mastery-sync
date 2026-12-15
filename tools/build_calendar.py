"""(개발용) 1999 달력(헥스 달력) 과제·보상·강화의 한국어 → data/worldtext.json 의 "calendar"

- c : {과제 경로 끝: [이름, 설명(|COUNT| 채움)]}      출처: export-plus ExportChallenges.json + dict.ko.json
- r : {보상 경로(월드 상태 그대로): 이름}              출처: ExportRecipes·ExportResources·ExportBoosterPacks·ExportFusionBundles + dict.ko
- u : {강화 경로 끝: 효과}                             게임 자료에 한국어가 없어서 위키 '1999 Calendar' Hex Overrides 를 옮김 (UPGRADES)
- p : {대화 이름(dialogueConvo): "레티 생일"}          생일 (fixedEvents)
나올 수 있는 것 목록 = calamity-inc/warframe-packages-bin-data Lotus/Types/Game/CalendarManifest.json (GitHub 에서 받음)

world.py data() 와 tools/build_mobile.py(→ Edge Function world names.json)가 world.json 위에 덮어 씀.
build_worldtext.py 가 worldtext.json 을 새로 써도 "calendar" 는 남긴다.

사용법: python tools/build_calendar.py <export-plus 폴더> [CalendarManifest.json]
  — 새 시즌 강화·과제·보상이 나오면 (없는 것은 실행할 때 찍힘, 강화는 UPGRADES 에 직접), 그다음 build_mobile
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "worldtext.json"
MANIFEST = "https://raw.githubusercontent.com/calamity-inc/warframe-packages-bin-data/HEAD/Lotus/Types/Game/CalendarManifest.json"

# 강화(Hex Override) 효과 — 숫자는 게임 자료(packages-bin-data Lotus/Upgrades/Calendar/*.json)가 있으면 그쪽, 없으면 위키
UPGRADES = {
    "AbilityStrength": "어빌리티 위력 +25%",
    "Armor": "방어력 +250",
    "AttackAndMovementSpeedOnCritMelee": "근접 치명타 시 10초 동안 공격 속도·이동 속도 +5% (최대 10중첩)",
    "BlastEveryXShots": "10번째 발사마다 맞은 적에게 폭발 상태 이상 10중첩",
    "CloneActiveCompanionForEnergySpent": "에너지 125를 쓸 때마다 지금 있는 스펙터·동반자 하나의 분신 생성",
    "CompanionDamage": "스펙터·동반자 피해 +250%",
    "CompanionsBuffNearbyPlayer": "20m 안 텐노가 아닌 아군 하나마다 근접 공격 속도 +5%·연사력 +20%",
    "CompanionsRadiationChance": "스펙터·동반자 공격이 25% 확률로 방사능 상태 이상",
    "ElectricDamagePerDistance": "1m 움직일 때마다 전기 피해 1이 쌓이고, 공격하면 쌓인 것의 10%를 씀",
    "ElectricStatusDamageAndChance": "모든 무기에 전기 피해 +30%·상태 이상 확률 +30%",
    "ElectricalDamageOnBulletJump": "불릿 점프 착지 후 5초 동안 전기 피해 +50%",
    "EnergyOrbToAbilityRange": "에너지 오브를 주우면 10초 동안 어빌리티 범위 +10%",
    "EnergyOrbsGrantShield": "에너지 오브가 실드 +100 (오버실드까지)",
    "EnergyRestoration": "에너지 회복 초당 +2",
    "EnergyWavesOnCombo": "콤보 배수 7배부터 모든 근접 공격이 에너지 파동을 날림",
    "ExplodingHealthOrbs": "체력 오브를 주우면 10m 폭발, 맞은 적 하나마다 30초 동안 방어력 +50",
    "FinisherChancePerComboMultiplier": "근접 공격 시 콤보 배수 1마다 적이 마무리 공격에 걸릴 확률 +5%",
    "GasChanceToPrimaryAndSecondary": "주무기·보조무기에 가스 피해 +30%·상태 이상 확률 +30%",
    "GenerateOmniOrbsOnWeakKill": "약점 처치 시 25% 확률로 만능 오브",
    "GuidingMissilesChance": "명중할 때마다 유도탄이 나갈 확률 +10% (쏠 때마다 -5%)",
    "HealingEffects": "오브로 회복하는 양 +25%",
    "MagazineCapacity": "탄창 용량 +25%",
    "MagnetStatusPull": "자성 상태 이상이 1중첩마다 1m 안의 적을 끌어당김",
    "MagnitizeWithinRangeEveryXCasts": "어빌리티 5번째 시전마다 앞쪽 50m 안의 적에게 자성 상태 이상",
    "MeleeAttackSpeed": "근접 공격 속도 +25%",
    "MeleeCritChance": "근접 치명타 확률 +20% (강공격은 2배)",
    "MeleeSlideFowardMomentumOnEnemyHit": "근접 슬라이드 공격마다 10초 동안 슬라이드 공격 치명타 확률 +5%·슬라이드 속도 +20% (최대 10중첩)",
    "OrbsDuplicateOnPickup": "오브를 쏘아서 주울 수 있고, 주울 때 25% 확률로 두 개",
    "OvershieldCap": "처치할 때마다 실드 +50 (오버실드 한도 +50%는 위키상 버그로 안 됨)",
    "PowerStrengthAndEfficiencyPerEnergySpent": "어빌리티에 쓴 에너지 1마다 5초 동안 어빌리티 위력 +2%·효율 -1% (최대 +150%·-75%)",
    "PunchToPrimary": "주무기 펀치 스루 +1.5m",
    "RadialJavelinOnHeavy": "강공격 시 3m·피해 1,000의 래디얼 재블린 (콤보 배수에 비례)",
    "RadiationProcOnTakeDamage": "피해를 받을 때 10% 확률로 5m·피해 250의 방사능 폭발",
    "RefundBulletOnStatusProc": "상태 이상을 걸면 10% 확률로 그 탄이 탄창에 돌아옴",
    "ReviveEnemyAsSpectreOnKill": "처치한 적이 상태 이상 1중첩마다 1% 확률로 30초 동안 아군 스펙터로 되살아남",
    "SharedFreeAbilityEveryXCasts": "어빌리티 10번째 시전마다 다음 어빌리티는 나와 아군 모두 에너지 없이",
    "SpeedBuffsWhenAirborne": "공중에 있는 동안 재장전 속도·연사력·시전 속도·근접 공격 속도 +100%",
    "StatusChancePerAmmoSpent": "재장전할 때까지 한 발마다 상태 이상 확률 +1%",
}
# 게임 자료로 이름을 못 찾는 보상
REWARDS = {
    "/Lotus/StoreItems/Types/BoosterPacks/CalendarRivenPack": "무작위 리벤 모드",
    "/Lotus/Types/StoreItems/Boosters/AffinityBooster3DayStoreItem": "숙련도 부스터 (3일)",
    "/Lotus/Types/StoreItems/Boosters/ModDropChanceBooster3DayStoreItem": "모드 드롭 확률 부스터 (3일)",
    "/Lotus/Types/StoreItems/Boosters/ResourceDropChance3DayStoreItem": "자원 드롭 확률 부스터 (3일)",
}
# 생일 (dialogueConvo → 인물, 이름은 dict.ko 1999/Messenger*Name·픽셀 글리프)
PEOPLE = {"Kaya": "카야", "Lettie": "레티", "Minerva": "미네르바", "Amir": "아미르", "Flare": "플레어", "Aoi": "아오이",
          "Eleanor": "엘레노어", "Arthur": "아서", "Quincy": "퀸시", "Velimir": "벨리미르"}


def clean(s: str) -> str:
    s = re.sub(r"<[^>]*>", "", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()


def events(man: dict) -> dict[str, set]:
    out: dict[str, set] = {"c": set(), "r": set(), "u": set(), "p": set()}

    def add(lst):
        for e in lst or []:
            x = e.get("event") or {}
            t = x.get("type")
            if t == "CET_CHALLENGE":
                out["c"].add(x["challenge"])
            elif t == "CET_REWARD":
                out["r"].add(x["reward"])
            elif t == "CET_UPGRADE":
                out["u"].add(x["upgrade"])
            elif t == "CET_PLOT":
                out["p"].add(x.get("dialogueConvo") or "")
    add(man.get("challengeEvents"))
    add(man.get("rewardEvents"))
    add(man.get("upgradeEvents"))
    for s in man.get("seasons") or []:
        add(s.get("challengeEvents"))
        add(s.get("rewardEvents"))
        add(s.get("upgradeEvents"))
    add(man.get("fixedEvents"))
    return out


def reward_name(path: str, ep: dict, ko: dict) -> str | None:
    if path in REWARDS:
        return REWARDS[path]
    p = path.replace("/StoreItems", "", 1) if path.startswith("/Lotus/StoreItems/") else path
    T = lambda k: clean(ko.get(k, "")) if k else ""  # noqa: E731
    if p in ep["fusion"]:
        f = ep["fusion"][p]
        return f"{T(f.get('name'))} {int(f.get('fusionPoints') or 0):,}".strip()
    if p in ep["recipes"]:
        res = ep["resources"].get(ep["recipes"][p].get("resultType") or "")
        return f"{T(res.get('name'))} 설계도" if res and T(res.get("name")) else None
    for box in ("resources", "packs"):
        if p in ep[box] and T(ep[box][p].get("name")):
            return T(ep[box][p]["name"])
    tail = p.rsplit("/", 1)[-1]  # 달력 쿠바·보스퍼 묶음 (/Lotus/Types/StoreItems/Packages/Calendar/…)
    return T(f"/Lotus/Language/1999/{tail}Name") or None


def build(ep_dir: Path, man: dict) -> dict:
    ko = json.loads((ep_dir / "dict.ko.json").read_text(encoding="utf-8"))
    load = lambda n: json.loads((ep_dir / n).read_text(encoding="utf-8"))  # noqa: E731
    ep = {"fusion": load("ExportFusionBundles.json"), "recipes": load("ExportRecipes.json"),
          "resources": load("ExportResources.json"), "packs": load("ExportBoosterPacks.json")}
    ch = load("ExportChallenges.json")
    ev = events(man)
    cal: dict = {"c": {}, "r": {}, "u": {}, "p": {}}
    for path in sorted(ev["c"]):
        c = ch.get(path) or {}
        name, desc = clean(ko.get(c.get("name", ""), "")), clean(ko.get(c.get("description", ""), ""))
        if not name:
            print("  과제 이름 없음:", path)
            continue
        n = c.get("requiredCount")
        cal["c"][path.rsplit("/", 1)[-1]] = [name, desc.replace("|COUNT|", f"{n:,}" if isinstance(n, int) else str(n or ""))]
    for path in sorted(ev["r"]):
        name = reward_name(path, ep, ko)
        if not name:
            print("  보상 이름 없음:", path)
            continue
        cal["r"][path] = name
    for path in sorted(ev["u"]):
        tail = path.rsplit("/", 1)[-1]
        if tail not in UPGRADES:
            print("  강화 설명 없음 (UPGRADES 에 넣기):", tail)
            continue
        cal["u"][tail] = UPGRADES[tail]
    for convo in sorted(ev["p"]):
        who = convo.removesuffix("BirthdayConvo")
        if who in PEOPLE:
            cal["p"][convo] = f"{PEOPLE[who]} 생일"
        elif convo:
            print("  이벤트 이름 없음:", convo)
    return cal


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 1
    if len(argv) > 2:
        man = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
    else:
        with urllib.request.urlopen(urllib.request.Request(MANIFEST, headers={"User-Agent": "wf-mastery-sync-build"}), timeout=60) as r:
            man = json.loads(r.read().decode("utf-8"))
    cal = build(Path(argv[1]), man.get("data", man))
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    out["calendar"] = cal
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{OUT.name} calendar: 과제 {len(cal['c'])} · 보상 {len(cal['r'])} · 강화 {len(cal['u'])} · 생일 {len(cal['p'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
