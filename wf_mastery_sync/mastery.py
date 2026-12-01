"""경험치 → 랭크 계산과 마스터리 완료 판정."""
from __future__ import annotations

import math
from dataclasses import dataclass

# 랭크 n까지 누적 경험치: 무기 500 × n² (랭크 30 = 450,000), 워프레임 1000 × n² (랭크 30 = 900,000)
WEAPON_XP_CONSTANT = 500

MASTERED = "mastered"            # 마스터리 완료
NOT_MASTERED = "not_mastered"    # 확실히 미완료
CHECK_RANK40 = "check_rank40"    # 랭크 40 무기: 경험치만으로 확정 불가 → 직접 확인
EXCLUDED = "excluded"            # 마스터리 대상이 아님 (예: 가루다 탈론)
UNMATCHED = "unmatched"          # 카탈로그에서 못 찾음

RANK40_MODE_CHECK = "check"      # 기본: 확인 필요로 남김
RANK40_MODE_XP = "xp"            # 경험치 80만 이상이면 완료로 체크


@dataclass
class Verdict:
    status: str
    xp: int = 0
    rank: int = 0
    max_rank: int = 30
    note: str = ""
    forma: int | None = None  # 랭크 40 무기: 포르마 횟수 추정


def xp_to_rank(xp: int, max_rank: int, unit: int = WEAPON_XP_CONSTANT) -> int:
    if xp <= 0:
        return 0
    return min(int(math.sqrt(xp / unit)), max_rank)


def xp_for_rank(rank: int, unit: int = WEAPON_XP_CONSTANT) -> int:
    return unit * rank * rank


# 랭크 40 무기(쿠바·테넷·코다·파라세시스)
# 프로필의 경험치는 최대 랭크에 도달한 뒤에도 계속 쌓인다 (실제 계정에서 많이 쓴 무기는 수천만~1억 이상).
# 그래서 30랭크(45만)까지는 정확히 알 수 있지만, 31~40랭크(포르마로 올리는 구간)는 경험치로 알 수 없다.
def judge(entry, xp: int, rank40_mode: str = RANK40_MODE_CHECK) -> Verdict:
    if entry is None:
        return Verdict(UNMATCHED, note="카탈로그에서 영문명을 찾지 못함")
    if not entry.masterable:
        return Verdict(EXCLUDED, xp=xp, max_rank=entry.max_rank, note="마스터리 대상이 아님")

    unit = getattr(entry, "xp_unit", WEAPON_XP_CONSTANT) or WEAPON_XP_CONSTANT
    rank = xp_to_rank(xp, entry.max_rank, unit)
    if entry.max_rank <= 30:
        if xp >= xp_for_rank(entry.max_rank, unit):
            return Verdict(MASTERED, xp, entry.max_rank, entry.max_rank)
        return Verdict(NOT_MASTERED, xp, rank, entry.max_rank)

    if xp >= xp_for_rank(30, unit):
        return Verdict(CHECK_RANK40, xp, 30, 40, note="30랭크 이상. 31~40랭크는 경험치로 알 수 없어 직접 확인")
    return Verdict(NOT_MASTERED, xp, rank, 40)
