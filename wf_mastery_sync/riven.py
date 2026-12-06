"""리벤 모드 계산: 옵션 등급(하옵~최상옵), 무기 스탯 기반 추천, 화면 글자(OCR)에서 옵션 읽기.

계산식 (커뮤니티에서 검증된 리벤 공식)
  최대 랭크 기준값 = 기본값 × 90 (% 옵션은 ×100 더) × 성향 × 개수 배수
  개수 배수: 좋은 옵션 2개 0.99 / 2개+마이너스 1.2375(마이너스 0.495) / 3개 0.75 / 3개+마이너스 0.9375(마이너스 0.75)
  랭크 r(0~8)에서는 × (r+1)/9, 실제 값은 그 0.9~1.1배 사이에서 무작위
  성향(disposition): 2026년 10월 22일부터 모든 무기 1.2(점 4개)로 통일
기본값 출처: WFCD/warframe-items Mods.json 의 리벤 upgradeEntries
"""
from __future__ import annotations

import json
import re

from . import paths

DISPO = 1.2
BUFF_MULT = {(2, False): 0.99, (2, True): 1.2375, (3, False): 0.75, (3, True): 0.9375}
CURSE_MULT = {2: 0.495, 3: 0.75}
# 게임 자료에는 음수인데 화면에는 +로 보이는 좋은 옵션 (자료에 reverseValueSymbol 표시가 없음 — 탄약 효율 +54.1% 가 마이너스로 잡히던 버그)
SHOW_REVERSED = {"WeaponAmmoEfficiency"}

# 한국어 이름(게임 공식 표기, 일반 모드 번역에서 확인)과 화면 인식용 다른 표기
ELEMENTS = {
    "WeaponFireDamageMod": "화염", "WeaponFreezeDamageMod": "냉기", "WeaponElectricityDamageMod": "전기",
    "WeaponToxinDamageMod": "독성", "WeaponGasDamageMod": "가스", "WeaponCorrosiveDamageMod": "부식",
    "WeaponViralDamageMod": "바이러스", "WeaponRadiationDamageMod": "방사능", "WeaponBlastDamageMod": "폭발",
    "WeaponMagneticDamageMod": "자성",
}
PHYSICAL = {"WeaponImpactDamageMod": "충격", "WeaponArmorPiercingDamageMod": "관통", "WeaponSlashDamageMod": "베기"}
FACTIONS = {"Grineer": "그리니어", "Corpus": "코퍼스", "Infested": "인페스티드", "Orokin": "오로킨",
            "Techrot": "테크롯", "Scaldra": "스칼드라"}
LABELS: dict[str, tuple[str, list[str]]] = {
    "WeaponCritChanceMod": ("치명타 확률", ["치명타확률", "치명확률"]),
    "WeaponCritDamageMod": ("치명타 피해", ["치명타피해", "치명피해"]),
    "WeaponDamageAmountMod": ("피해", []),
    "WeaponMeleeDamageMod": ("근접 피해", ["근접공격피해"]),
    "WeaponFireIterationsMod": ("멀티샷", ["멀티 샷"]),
    "WeaponStunChanceMod": ("상태 이상 확률", ["상태이상 확률"]),
    "WeaponProcTimeMod": ("상태 이상 지속 시간", ["상태이상 지속 시간", "상태 이상 지속"]),
    "WeaponStatusDamage": ("상태 이상 피해", ["상태이상 피해"]),
    "WeaponFireRateMod": ("연사력", ["발사 속도", "공격 속도", "발사속도"]),  # 게임 표기 "연사력 (활 계열 무기에 2배)"
    "WeaponReloadSpeedMod": ("재장전 속도", ["재장전"]),
    "WeaponClipMaxMod": ("탄창 용량", ["탄창"]),
    "WeaponAmmoMaxMod": ("탄약 최대량", ["최대 탄약", "탄약 최대"]),
    "WeaponAmmoEfficiency": ("탄약 효율", []),
    "WeaponProjectileSpeedMod": ("발사체 속도", ["투사체 속도", "발사체", "투사체"]),
    "WeaponPunctureDepthMod": ("두께 꿰뚫기", ["꿰뚫기", "관통력", "펀치 스루"]),
    "WeaponRecoilReductionMod": ("반동", ["무기 반동"]),
    "WeaponZoomFovMod": ("확대율", ["확대율 증가", "줌", "확대"]),
    "WeaponWeakpointDamage": ("약점 피해", []),
    "WeaponWeakpointCriticalChance": ("약점 치명타 확률", ["약점 치명타"]),
    "WeaponMagazineReloadHolstered": ("무기 수납 시 탄창 재장전", ["무기 수납 시", "수납 시", "넣어 둔 동안"]),
    "ComboDurationMod": ("연속기 지속 시간", ["연속기 지속", "콤보 지속 시간", "콤보 지속"]),
    "SlideAttackCritChanceMod": ("슬라이드 공격 시 치명타 확률", ["슬라이드 공격 치명타", "슬라이드"]),
    "WeaponMeleeRangeIncMod": ("사거리", ["공격 범위"]),
    "WeaponMeleeFinisherDamageMod": ("마무리 일격 피해", ["마무리 일격", "마무리 공격 피해", "처형"]),
    "WeaponMeleeComboEfficiencyMod": ("강 공격 효율", ["강공격 효율", "강공격효율"]),
    "WeaponMeleeComboInitialBonusMod": ("기본 연속기", ["초기 연속기", "초기 콤보"]),
    "WeaponMeleeComboPointsOnHitMod": ("연속기 카운트 획득 확률", ["연속기 카운트 획득", "콤보 카운트 획득", "콤보 획득 확률"]),
    "WeaponMeleeComboBonusOnHitMod": ("추가 연속기 카운트 확률", ["추가 연속기", "추가 콤보"]),
    "WeaponMeleeHeavyAttackDamageMod": ("강 공격 시 근접 피해", ["강공격 시 근접 피해", "강 공격 피해", "강공격 피해"]),
    "WeaponMeleeHeavyAttackChargeMod": ("강 공격 준비 속도", ["강공격 준비 속도", "강공격 충전", "강 공격 준비"]),
    "WeaponMeleeParryAngleMod": ("막기 각도", ["패리 각도"]),
    "WeaponMeleeSlamDamageMod": ("지면 강타 피해", ["지면 강타", "내려찍기 피해", "슬램"]),
}
for tag, ko in {**ELEMENTS, **PHYSICAL}.items():
    LABELS[tag] = (ko, [f"{ko} 피해"] + (["독"] if ko == "독성" else []))
for fac, ko in FACTIONS.items():
    for prefix in ("WeaponFactionDamage", "WeaponMeleeFactionDamage"):
        LABELS[f"{prefix}{fac}"] = (f"{ko}에 대한 피해", [f"{ko}에게 주는 피해", f"{ko} 대상", f"{ko}에게", ko])

_data: dict | None = None


def data() -> dict:
    global _data
    if _data is None:
        _data = json.loads((paths.DATA_DIR / "riven.json").read_text(encoding="utf-8"))
    return _data


def stats_for(rtype: str) -> dict:
    return data()["stats"].get(rtype, {})


def label(tag: str, rtype: str = "") -> str:
    ko = LABELS.get(tag, (None, []))[0]
    if tag == "WeaponFireRateMod" and rtype == "melee":
        return "공격 속도"
    return ko or stats_for(rtype).get(tag, {}).get("en", tag)


def is_faction(tag: str) -> bool:
    return "FactionDamage" in tag


def base_max(rtype: str, tag: str) -> float:
    """랭크 8·성향 1·배수 1 기준값 (% 옵션은 % 단위, 세력 피해는 0.45 같은 배수 증가분)."""
    st = stats_for(rtype)[tag]
    return abs(st["value"]) * 90 * (100 if st["pct"] else 1)


# ---------------------------------------------------------------- 등급

GRADES = [(90, "최상옵"), (70, "상옵"), (40, "중옵"), (15, "중하옵"), (0, "하옵")]


def grade_label(pct: float) -> str:
    return next(name for cut, name in GRADES if pct >= cut)


def _is_curse(rtype: str, tag: str, display: float) -> bool:
    if is_faction(tag):
        return display < 1  # x0.xx
    st = stats_for(rtype)[tag]
    good_sign = 1 if st["value"] > 0 else -1
    if st.get("reverse") or tag in SHOW_REVERSED:
        good_sign = -good_sign
    return (1 if display > 0 else -1) != good_sign


def magnitude(tag: str, display: float) -> float:
    return abs(display - 1) if is_faction(tag) else abs(display)


def show_text(tag: str, value: float, lo: float, hi: float, curse: bool, unit: str) -> tuple[str, str]:
    """판정 창용 (현재 값, 이 랭크에서 나올 수 있는 범위) — PC 리벤 탭 extra.js valText·rangeText 와 같은 모양"""
    if is_faction(tag):
        a, b = (1 - hi, 1 - lo) if curse else (1 + lo, 1 + hi)
        return f"x{value:.2f}", f"x{a:.2f}~x{b:.2f}"
    s = "-" if value < 0 else ""
    r1 = lambda x: f"{round(x, 1):g}"  # noqa: E731
    return f"{'+' if value > 0 else ''}{value:g}{unit}", f"{s}{r1(lo)}~{s}{r1(hi)}{unit}"


def grade(rtype: str, lines: list[dict], rank: int | None = None) -> dict:
    """lines: [{tag, value}] value는 화면 표시 그대로(+123.4, -45.6, 세력은 1.23 같은 배수).
    결과: 줄마다 좋은/마이너스, 가능 범위, 몇 %, 등급. rank=None이면 값으로 랭크를 추정."""
    rows = []
    for ln in lines:
        tag = ln["tag"]
        if tag not in stats_for(rtype):
            rows.append({**ln, "label": label(tag, rtype), "error": "이 무기 종류에 없는 옵션"})
            continue
        rows.append({**ln, "label": label(tag, rtype), "curse": _is_curse(rtype, tag, float(ln["value"])),
                     "mag": magnitude(tag, float(ln["value"]))})
    valid = [r for r in rows if "error" not in r]
    buffs = [r for r in valid if not r["curse"]]
    curses = [r for r in valid if r["curse"]]
    nb, has_curse = len(buffs), bool(curses)
    if nb not in (1, 2, 3) or len(curses) > 1 or (nb == 1 and not has_curse):
        return {"ok": False, "rows": rows, "buffs": nb, "curse": has_curse,
                "message": f"좋은 옵션 {nb}개, 마이너스 {len(curses)}개는 리벤에서 나올 수 없는 조합입니다. 옵션을 다시 확인해 주세요."}

    # 화면 인식이 한 줄(특히 빨간 마이너스 줄)을 놓칠 수 있어서, 읽은 것보다 옵션이 더 있는 경우도 같이 따져 본다.
    # 가설 = (실제 좋은 옵션 수, 실제 마이너스 있음). 읽은 그대로가 우선.
    hyps = [(nb, has_curse)]
    for hb, hc in ((2, False), (2, True), (3, False), (3, True)):
        if hb >= nb and (hc or not has_curse) and (hb, hc) not in hyps:
            hyps.append((hb, hc))
    hyps = [h for h in hyps if h[0] in (2, 3)]

    def expected(r, hb, hc) -> float:
        mult = CURSE_MULT[hb] if r["curse"] else BUFF_MULT[(hb, hc)]
        return base_max(rtype, r["tag"]) * DISPO * mult

    def ratios(hb, hc, rk) -> list[float]:
        f = (rk + 1) / 9
        return [r["mag"] / (expected(r, hb, hc) * f) for r in valid]

    import math
    guessed = rank is None
    ranks = range(8, -1, -1) if guessed else [int(rank)]
    best = None  # (점수, 가설, 랭크)
    for hi, (hb, hc) in enumerate(hyps):
        for rk in ranks:
            q = ratios(hb, hc, rk)
            fit = sum(1 for x in q if 0.895 <= x <= 1.105)
            dev = sum(abs(math.log(max(x, 1e-6))) for x in q) / len(q)
            # 맞는 줄이 많을수록, 읽은 그대로일수록, 리벤을 돌릴 때 흔한 0·8랭크일수록, 오차가 작을수록
            score = (fit, -hi, rk in (0, 8), -dev)
            if best is None or score > best[0]:
                best = (score, (hb, hc), rk)
    (fit, _, _, _), (hb, hc), rank = best
    missing = (hb, hc) != (nb, has_curse)
    if missing and (nb, has_curse) in BUFF_MULT and fit <= sum(1 for x in ratios(nb, has_curse, rank) if 0.895 <= x <= 1.105):
        hb, hc, missing = nb, has_curse, False  # 더 잘 맞지 않으면 읽은 그대로
    for r in valid:
        r["expected"] = expected(r, hb, hc)
    f = (rank + 1) / 9
    out_of_range = False
    for r in valid:
        q = r["mag"] / (r["expected"] * f)
        r["ratio"] = round(q, 4)
        lo, hi = r["expected"] * f * 0.9, r["expected"] * f * 1.1
        r["range"] = [round(lo, 2), round(hi, 2)]
        # 게임은 소수 첫째 자리까지만 보여 줘서, 범위가 좁은 작은 값은 등급이 대략적이다
        st = stats_for(rtype)[r["tag"]]
        r["show"] = show_text(r["tag"], float(r["value"]), lo, hi, r["curse"], "%" if st["pct"] else "")
        r["approx"] = (hi - lo) < (0.02 if is_faction(r["tag"]) else 1.0) and not st["pct"] or (hi - lo) < 0.6
        pct = max(0.0, min(100.0, (q - 0.9) / 0.2 * 100))
        if not (0.895 <= q <= 1.105):
            r["warn"] = "이 숫자는 잘못 읽은 것 같습니다 (게임 화면과 비교해 주세요)" if fit >= 2 else "가능한 범위 밖입니다 (옵션이나 숫자를 다시 확인)"
            out_of_range = True
        if r["curse"]:
            pct = 100 - pct  # 마이너스는 작을수록 좋다
        r["pct"] = round(pct)
        r["grade"] = grade_label(pct) if "warn" not in r else "범위 밖"
    note = ""
    if missing:
        what = []
        if hc and not has_curse:
            what.append("마이너스 옵션")
        if hb > nb:
            what.append("좋은 옵션")
        note = f"{'·'.join(what)} 한 줄을 못 읽은 것 같습니다. 숫자로 보면 좋은 옵션 {hb}개{' + 마이너스' if hc else ''} 리벤입니다."
    return {"ok": True, "rows": rows, "buffs": hb, "curse": hc, "rank": rank, "rankGuessed": guessed,
            "outOfRange": out_of_range, "missingLine": missing, "note": note}


# ---------------------------------------------------------------- 추천

def weapons() -> list[dict]:
    return data()["weapons"]


def weapon(name: str) -> dict | None:
    low = name.strip().lower()
    return next((w for w in weapons() if w["name"].lower() == low), None)


def _phys(w: dict) -> dict:
    d = w.get("dmg") or {}
    tot = sum(d.values()) or 1
    return {k: d.get(k, 0) / tot for k in ("impact", "puncture", "slash")}


def recommend(w: dict) -> dict:
    """무기 스탯으로 좋은 옵션 / 괜찮은 마이너스 / 피할 마이너스. 각 항목: (tag, 별점 1~3, 이유)"""
    rtype = w["riven"]
    tags = set(stats_for(rtype))
    cc, cd, sc = w.get("cc") or 0, w.get("cd") or 0, w.get("sc") or 0
    fr, mag = w.get("fr") or 0, w.get("mag") or 0
    crit = cc >= 0.2 or (cc >= 0.15 and cd >= 2.0)
    status = sc >= 0.25
    ph = _phys(w)
    melee = rtype == "melee"
    slow = w.get("trigger") in ("Semi", "Charge") or (fr and fr < 2) or w.get("wtype") in ("Bow", "Sniper")
    hitscan = (w.get("shot") or "").lower().startswith("hit")
    good, ok_neg, bad_neg = [], [], []

    def add(lst, tag, stars, why):
        if tag in tags:
            lst.append({"tag": tag, "label": label(tag, rtype), "stars": stars, "why": why})

    dmg_tag = "WeaponMeleeDamageMod" if melee else "WeaponDamageAmountMod"
    if crit:
        add(good, "WeaponCritDamageMod", 3, "치명타 무기라 치명타 피해 효율이 큽니다")
        add(good, "WeaponCritChanceMod", 3 if cc < 0.5 else 1,
            "치명타 확률을 끌어올립니다" if cc < 0.5 else "이미 치명타 확률이 높아 효율이 낮습니다")
    else:
        add(good, "WeaponCritChanceMod", 1, "기본 치명타 확률이 낮아 크게 오르진 않습니다")
        add(good, "WeaponCritDamageMod", 1, "치명타가 자주 안 터져 효율이 낮습니다")
    if not melee:
        add(good, "WeaponFireIterationsMod", 3, "멀티샷은 거의 모든 총에 최상급 옵션")
    add(good, dmg_tag, 3 if melee else 2, "기본 피해 증가")
    for t in ELEMENTS:
        add(good, t, 2, "속성 피해 (빌드 속성과 맞추면 더 좋습니다)")
    add(good, "WeaponStunChanceMod", 3 if status and not crit else (2 if status else 1),
        "상태이상 무기라 효율이 좋습니다" if status else "기본 상태이상 확률이 낮습니다")
    add(good, "WeaponStatusDamage", 2 if status else 1, "상태이상 위주 빌드에 좋습니다")
    if melee:
        add(good, "WeaponFireRateMod", 2, "공격 속도 = 초당 피해")
        add(good, "WeaponMeleeRangeIncMod", 2, "사거리는 체감이 큽니다")
        add(good, "WeaponMeleeComboBonusOnHitMod", 2, "콤보가 빨리 쌓입니다")
        add(good, "WeaponMeleeComboEfficiencyMod", 1, "강공격 빌드면 좋습니다")
        add(good, "WeaponMeleeComboInitialBonusMod", 1, "시작 콤보")
    else:
        add(good, "WeaponFireRateMod", 2 if slow else 1, "느린 무기라 연사력 체감이 큽니다" if slow else "보통")
        if w.get("wtype") in ("Sniper", "Bow"):
            add(good, "WeaponWeakpointCriticalChance", 2, "약점(머리) 저격 위주 무기에 좋습니다")
            add(good, "WeaponWeakpointDamage", 1, "약점 위주 무기에 약간 좋습니다")
        if mag and mag <= 6:
            add(good, "WeaponClipMaxMod", 1, "탄창이 작습니다")
            add(good, "WeaponReloadSpeedMod", 1, "재장전이 잦습니다")
        add(good, "WeaponPunctureDepthMod", 1, "벽·적 관통")

    # 괜찮은 마이너스
    if not melee:
        add(ok_neg, "WeaponZoomFovMod", 3, "줌은 거의 영향 없음")
        add(ok_neg, "WeaponRecoilReductionMod", 3, "반동만 조금 늘어납니다")
        add(ok_neg, "WeaponProjectileSpeedMod", 3 if hitscan else 1,
            "즉발(히트스캔) 무기라 영향 없음" if hitscan else "투사체 무기라 조준이 조금 어려워집니다")
        add(ok_neg, "WeaponMagazineReloadHolstered", 3, "넣어 둔 동안 재장전만 느려집니다")
        add(ok_neg, "WeaponAmmoMaxMod", 2 if w.get("wtype") not in ("Sniper", "Launcher") else 1, "탄약이 넉넉하면 괜찮습니다")
        add(ok_neg, "WeaponPunctureDepthMod", 2, "관통력은 기본 0이면 영향 없음")
    else:
        add(ok_neg, "WeaponMeleeFinisherDamageMod", 3, "마무리 공격 피해만 줄어듭니다")
        add(ok_neg, "WeaponMeleeParryAngleMod", 3, "막기 각도만 줄어듭니다")
        add(ok_neg, "WeaponMeleeSlamDamageMod", 2, "내려찍기를 안 쓰면 괜찮습니다")
        add(ok_neg, "WeaponMeleeHeavyAttackChargeMod", 2, "강공격을 안 쓰면 괜찮습니다")
        add(ok_neg, "WeaponMeleeComboInitialBonusMod", 2, "시작 콤보만 줄어듭니다")
        add(ok_neg, "ComboDurationMod", 1, "콤보 유지가 조금 짧아집니다")
    add(ok_neg, "WeaponProcTimeMod", 2, "상태이상 지속 시간은 영향이 작습니다")
    for p, key in (("WeaponImpactDamageMod", "impact"), ("WeaponArmorPiercingDamageMod", "puncture")):
        if ph[key] < 0.3:
            add(ok_neg, p, 3, f"{label(p)} 비중이 작아 영향 거의 없음")
    if ph["slash"] < 0.2 and not status:
        add(ok_neg, "WeaponSlashDamageMod", 2, "베기 비중이 작습니다")

    # 피할 마이너스
    add(bad_neg, dmg_tag, 3, "모든 피해가 줄어듭니다")
    if not melee:
        add(bad_neg, "WeaponFireIterationsMod", 3, "멀티샷 감소는 치명적")
    if crit:
        add(bad_neg, "WeaponCritChanceMod", 3, "치명타 무기에 치명적")
        add(bad_neg, "WeaponCritDamageMod", 3, "치명타 무기에 치명적")
    if status:
        add(bad_neg, "WeaponStunChanceMod", 3, "상태이상 무기에 치명적")
    add(bad_neg, "WeaponFireRateMod", 2, "초당 피해가 줄어듭니다")
    if melee:
        add(bad_neg, "WeaponMeleeRangeIncMod", 2, "사거리 감소는 체감이 큽니다")
        add(bad_neg, "WeaponMeleeComboPointsOnHitMod", 1, "콤보가 덜 쌓입니다")
    else:
        if mag and mag <= 10:
            add(bad_neg, "WeaponClipMaxMod", 2, "탄창이 작아 더 작아지면 불편")
        add(bad_neg, "WeaponReloadSpeedMod", 1, "재장전이 느려집니다")
        add(bad_neg, "WeaponAmmoEfficiency", 2, "탄약 소모가 늘어납니다")
    if ph["slash"] >= 0.3 or status:
        add(bad_neg, "WeaponSlashDamageMod", 1, "베기 비중이 큽니다")

    good.sort(key=lambda x: -x["stars"])
    ok_neg.sort(key=lambda x: -x["stars"])
    return {"weapon": w["name"], "riven": rtype, "crit": crit, "status": status,
            "good": good, "okNeg": ok_neg, "badNeg": bad_neg}


def stat_options(rtype: str) -> list[dict]:
    return [{"tag": t, "label": label(t, rtype), "faction": is_faction(t), "pct": v["pct"]}
            for t, v in stats_for(rtype).items()]


# ---------------------------------------------------------------- 접합 (게임의 [리벤 접합], 2026)
# 정해진 두 옵션 → 접합 옵션 하나. 두 옵션 자리에 접합 옵션 + 무작위 옵션 하나가 들어가서 좋은/마이너스 개수는 그대로.
# 접합 옵션의 값은 두 옵션 중 더 잘 뜬 쪽(나올 수 있는 범위 안 위치 %)을 따른다.
# 조합표 출처: allthings.how 'Riven Splicing' 22개 조합 + 위키 Riven Mods (근접도 상태 이상 피해).
# "A|B" = 무기 종류에 있는 쪽 (근접은 피해·세력 피해 태그가 다름). 세 옵션이 다 있는 무기 종류에만 쓴다.
def _fac(name: str) -> str:
    return f"WeaponFactionDamage{name}|WeaponMeleeFactionDamage{name}"


SPLICE_RECIPES = [
    ("WeaponMeleeHeavyAttackDamageMod", "WeaponMeleeComboEfficiencyMod", "WeaponMeleeComboBonusOnHitMod"),
    ("WeaponMeleeHeavyAttackChargeMod", "WeaponMeleeComboEfficiencyMod", "ComboDurationMod"),
    ("WeaponMeleeParryAngleMod", "WeaponFireRateMod", "WeaponMeleeRangeIncMod"),
    ("WeaponMeleeSlamDamageMod", "WeaponMeleeDamageMod", "WeaponFireRateMod"),
    ("WeaponWeakpointDamage", "WeaponDamageAmountMod", "WeaponZoomFovMod"),
    ("WeaponWeakpointDamage", "WeaponDamageAmountMod", "WeaponFireIterationsMod"),
    ("WeaponWeakpointCriticalChance", "WeaponCritChanceMod", "WeaponZoomFovMod"),
    ("WeaponWeakpointCriticalChance", "WeaponCritChanceMod", "WeaponFireIterationsMod"),
    ("WeaponAmmoEfficiency", "WeaponClipMaxMod", "WeaponReloadSpeedMod"),
    ("WeaponAmmoEfficiency", "WeaponRecoilReductionMod", "WeaponAmmoMaxMod"),
    ("WeaponMagazineReloadHolstered", "WeaponAmmoMaxMod", "WeaponReloadSpeedMod"),
    ("WeaponMagazineReloadHolstered", "WeaponAmmoMaxMod", "WeaponClipMaxMod"),
    ("WeaponStatusDamage", "WeaponDamageAmountMod|WeaponMeleeDamageMod", "WeaponStunChanceMod"),
    ("WeaponGasDamageMod", "WeaponToxinDamageMod", "WeaponFireDamageMod"),
    ("WeaponCorrosiveDamageMod", "WeaponToxinDamageMod", "WeaponElectricityDamageMod"),
    ("WeaponViralDamageMod", "WeaponToxinDamageMod", "WeaponFreezeDamageMod"),
    ("WeaponRadiationDamageMod", "WeaponFireDamageMod", "WeaponElectricityDamageMod"),
    ("WeaponBlastDamageMod", "WeaponFireDamageMod", "WeaponFreezeDamageMod"),
    ("WeaponMagneticDamageMod", "WeaponElectricityDamageMod", "WeaponFreezeDamageMod"),
    ("WeaponFactionDamageOrokin", _fac("Corpus"), _fac("Grineer")),
    ("WeaponFactionDamageTechrot", _fac("Corpus"), _fac("Infested")),
    ("WeaponFactionDamageScaldra", _fac("Infested"), _fac("Grineer")),
]


def splice_recipes(rtype: str) -> list[dict]:
    st = stats_for(rtype)
    pick = lambda alts: next((t for t in alts.split("|") if t in st), None)  # noqa: E731
    out = []
    for res, a, b in SPLICE_RECIPES:
        r, x, y = pick(res), pick(a), pick(b)
        if r and x and y:
            out.append({"tag": r, "from": [x, y]})
    return out


def splice_targets(rtype: str) -> list[dict]:
    """접합으로 얻을 수 있는 옵션과 그 재료들 (리벤 탭 '접합 목표')"""
    by: dict[str, list] = {}
    for rc in splice_recipes(rtype):
        by.setdefault(rc["tag"], []).append(rc["from"])
    return [{"tag": t, "label": label(t, rtype), "from": fr, "recipes": [[label(x, rtype), label(y, rtype)] for x, y in fr]}
            for t, fr in by.items()]


def _good_sign(rtype: str, tag: str) -> int:
    st = stats_for(rtype)[tag]
    s = 1 if st["value"] > 0 else -1
    return -s if st.get("reverse") or tag in SHOW_REVERSED else s


def shown(rtype: str, tag: str, mag: float) -> str:
    """좋은 옵션 크기 → 게임 표기 (+123.4% · -45.6% 반동 · x1.45)"""
    if is_faction(tag):
        return f"x{1 + mag:.2f}"
    return f"{'+' if _good_sign(rtype, tag) > 0 else '-'}{mag:.1f}{'%' if stats_for(rtype)[tag]['pct'] else ''}"


def splices(rtype: str, g: dict) -> list[dict]:
    """판정한 리벤에서 접합할 수 있는 조합과 예상 값 (같은 결과는 더 좋은 쪽 하나)."""
    if not g.get("ok"):
        return []
    rows = {r["tag"]: r for r in g["rows"] if "error" not in r and "pct" in r}
    f = (g["rank"] + 1) / 9
    best: dict[str, dict] = {}
    for rc in splice_recipes(rtype):
        x, y = rc["from"]
        if x not in rows or y not in rows or rc["tag"] in rows:
            continue
        # 범위 안 위치: 좋은 옵션은 클수록, 마이너스는 pct 를 거꾸로 매겨 둬서 다시 뒤집음 (숫자 크기 기준)
        p = max((100 - rows[t]["pct"]) if rows[t]["curse"] else rows[t]["pct"] for t in (x, y))
        mag = base_max(rtype, rc["tag"]) * DISPO * BUFF_MULT[(g["buffs"], g["curse"])] * f * (0.9 + 0.2 * p / 100)
        s = {"tag": rc["tag"], "label": label(rc["tag"], rtype), "from": [x, y],
             "fromLabels": [rows[x]["label"], rows[y]["label"]], "pct": round(p), "grade": grade_label(p),
             "mag": round(mag, 4), "text": shown(rtype, rc["tag"], mag)}
        if rc["tag"] not in best or s["pct"] > best[rc["tag"]]["pct"]:
            best[rc["tag"]] = s
    return sorted(best.values(), key=lambda s: -s["pct"])


# ---------------------------------------------------------------- 화면 글자에서 옵션 읽기

_VALUE = re.compile(r"^\s*(?P<x>[x×X]\s*)?(?P<sign>[+\-−–]?)\s*(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>%|초|s|m|미터)?\s*(?P<rest>.*)$")
# 이름이 앞에 오는 표기 ("치명타 피해 +123.4%")
_VALUE_AFTER = re.compile(r"^\s*(?P<rest>.*?[^\d\s+\-−–.,x×X])\s*(?P<x>[x×X]\s*)?(?P<sign>[+\-−–]?)\s*(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>%|초|s|m|미터)?\s*$")


def _norm(s: str) -> str:
    return re.sub(r"[\s·:()\[\]<>.,%+\-−–]", "", s).lower()


def match_label(rtype: str, text: str) -> str | None:
    n = _norm(text)
    if not n:
        return None
    best, best_len = None, 0
    for tag in stats_for(rtype):
        names = [label(tag, rtype)] + LABELS.get(tag, ("", []))[1]
        if tag == "WeaponFireRateMod":
            names = ["연사력", "공격 속도", "발사 속도", "발사속도", "공격속도"]
        for nm in names:
            k = _norm(nm)
            if not k:
                continue
            if k in n:
                score = len(k)
            elif len(k) >= 4 and _near(k, n):  # 글자 하나를 잘못 읽음 (발사세 속도, 인페스티드어 대한 피해)
                score = len(k) - 0.5
            else:
                continue
            if score > best_len:
                best, best_len = tag, score
    return best


def _near(k: str, n: str) -> bool:
    """n 안에 k와 한 글자만 다른 부분이 있나 (같은 길이)."""
    return any(sum(a != b for a, b in zip(k, n[i:i + len(k)])) <= 1 for i in range(len(n) - len(k) + 1))


# 숫자 옆의 l·I·| 는 1, O 는 0 으로 (xl.51 → x1.51)
_DIGITISH = re.compile(r"(?<=[\d.,+\-−–x×X])[lI|]|[lI|](?=[.,]?\d)|(?<=\d)[oO]|[oO](?=[.,]\d)")


def _fix_digits(text: str) -> str:
    return _DIGITISH.sub(lambda m: "0" if m.group() in "oO" else "1", text)


# 부호(+/-)나 x 가 붙은 숫자 — 리벤 수치는 항상 이렇게 표시된다 (앞의 자물쇠·원소 아이콘이 '6', 'e' 로 읽혀도 건너뛰게)
_SIGNED = re.compile(r"(?P<x>[x×X]\s*)?(?P<sign>[+\-−–])\s*(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>%|초|s|m|미터)?"
                     r"|(?P<x2>[x×X])\s*(?P<num2>\d+(?:[.,]\d+)?)")


def parse_line(rtype: str, text: str) -> dict | None:
    text = _fix_digits(text.strip())
    m = _SIGNED.search(text)
    if m:
        rest = (text[:m.start()] + " " + text[m.end():]).strip()
        tag = match_label(rtype, rest)
        if tag:
            if m.group("num2") is not None:  # x1.23
                return {"tag": tag, "value": float(m.group("num2").replace(",", ".")), "text": text}
            num = float(m.group("num").replace(",", "."))
            if m.group("x") or is_faction(tag):
                value = num
            else:
                value = -num if m.group("sign") in ("-", "−", "–") else num
            return {"tag": tag, "value": value, "text": text}
    # 부호 없는 표기 (예전 방식)
    tag = None
    m = _VALUE.match(text)
    if m and m.group("rest"):
        tag = match_label(rtype, m.group("rest"))
    if not tag:
        m = _VALUE_AFTER.match(text)
        if m:
            tag = match_label(rtype, m.group("rest"))
    if not tag:
        return None
    num = float(m.group("num").replace(",", "."))
    if m.group("x") or is_faction(tag):
        value = num  # x1.23 → 1.23
    else:
        value = -num if m.group("sign") in ("-", "−", "–") else num
    return {"tag": tag, "value": value, "text": text}


def parse_screen(rtype: str, lines: list[dict], width: int | None = None) -> list[dict]:
    """OCR 줄 [{text, x, y, w, h}] → 리벤 카드별 옵션 묶음 [{x, lines:[{tag,value,text}]}] (왼쪽부터)."""
    found, miss = [], []
    for ln in lines:
        p = parse_line(rtype, ln.get("text", ""))
        if p:
            p.update(x=ln.get("x", 0) + ln.get("w", 0) / 2, y=ln.get("y", 0))
            found.append(p)
        elif ln.get("text", "").strip():
            miss.append(ln)
    # 두 줄로 나뉜 옵션 ("인페스티드에 대한 피해" / "x1.51"): 혼자서는 못 읽은 줄을 바로 아랫줄과 이어 봄
    used = set()
    for i, a in enumerate(miss):
        if i in used:
            continue
        ax, ay, ah = a.get("x", 0) + a.get("w", 0) / 2, a.get("y", 0), a.get("h", 0) or 20
        for j, b in enumerate(miss):
            if j == i or j in used:
                continue
            bx, by = b.get("x", 0) + b.get("w", 0) / 2, b.get("y", 0)
            if 0 < by - ay <= ah * 1.8 and abs(bx - ax) <= max(a.get("w", 0), b.get("w", 0)) / 2 + ah:
                p = parse_line(rtype, a["text"] + " " + b["text"])
                if p:
                    p.update(x=ax, y=ay)
                    found.append(p)
                    used.update((i, j))
                    break
    if not found:
        return []
    found.sort(key=lambda p: p["x"])
    gap = (width or max(p["x"] for p in found) or 1) * 0.12
    groups: list[list[dict]] = [[found[0]]]
    for p in found[1:]:
        if p["x"] - groups[-1][-1]["x"] > gap:
            groups.append([p])
        else:
            groups[-1].append(p)
    out = []
    for g in groups:
        g.sort(key=lambda p: p["y"])
        out.append({"x": sum(p["x"] for p in g) / len(g),
                    "lines": [{"tag": p["tag"], "value": p["value"], "text": p["text"]} for p in g][:4]})
    return out


def find_weapon_in_text(text: str) -> dict | None:
    """화면 글자에서 무기 이름(한글/영문) 찾기 — 가장 긴 이름 우선."""
    from .library import load_curated
    n = _norm(text)
    names = {}
    for it in load_curated()["items"]:
        if it["slot"] in ("primary", "secondary", "melee"):
            names[_norm(it.get("ko", ""))] = it["en"]
            names[_norm(it["en"])] = it["en"]
    best = max((k for k in names if k and len(k) >= 2 and k in n), key=len, default=None)
    return weapon(names[best]) if best else None
