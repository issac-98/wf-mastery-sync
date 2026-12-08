"""리벤 순환 계산기 — 목표 옵션이 등급 이상으로 뜰 때까지 평균 순환 횟수·쿠바, 잠금·접합 전략.

설계: design/2026-12-08-riven-cycle-calculator.md
- 경우를 직접 세서 계산 (무작위 모의 계산 없음 → 같은 입력이면 늘 같은 결과).
- 옵션은 '하나하나 보는 옵션'(목표·접합 재료)과 '나머지'(피할 마이너스 묶음·그 밖 묶음)로 나눠 센다.
- 상태: 처음(아무것도 안 지킴) → 접합함 / 잠금 / 접합+잠금. 지킨 게 있으면 배치(좋은 옵션 수·마이너스 유무)가 고정되므로
  상태마다 배치를 따로 둔다. 잠근 옵션이 어느 목표인지는 계산에 영향이 없어서(대칭) 하나로 본다.
- 접합 목표가 있으면 늘 접합을 가장 먼저 (사용자가 정함), 리벤 스플라이서는 늘 있다고 봄.
"""
from __future__ import annotations

import math
from itertools import combinations, product

from . import riven

# ---------------------------------------------------------------- 게임 규칙 (업데이트 44·44.1)
PRICES = [900, 1000, 1200, 1400, 1700, 2000, 2350, 2750, 3150, 3500]  # n번째 순환 비용, 10번째부터 3,500
LOCK_MULT = 2  # 잠근 순환은 비용 2배

# ---------------------------------------------------------------- 공개되지 않은 것 (가정 — 더 나은 자료가 나오면 숫자만 바꿈)
LAYOUTS = [(2, False), (2, True), (3, False), (3, True)]  # (좋은 옵션 수, 마이너스 있음)
LAYOUT_P = {L: 0.25 for L in LAYOUTS}
PHYS_MIN = 0.25  # 무기 피해에서 이 비율 미만인 물리 피해(충격·관통·베기)는 리벤에 안 나옴
ASSUME = "옵션이 뜰 확률은 게임이 공개하지 않아 모든 옵션이 같은 확률이라고 보고 계산한 추정치입니다."

GRADE_CHOICES = [(40, "중옵 이상"), (70, "상옵 이상"), (90, "최상옵")]
_PHYS_KEY = {"WeaponImpactDamageMod": "impact", "WeaponArmorPiercingDamageMod": "puncture", "WeaponSlashDamageMod": "slash"}
_QMAX = 6000  # 분포를 직접 따라가는 최대 걸음 (그 뒤는 기울기로 이어 셈)


def price(c: int) -> int:
    """c번째 순환(1부터)의 쿠바"""
    return PRICES[min(max(c, 1), 10) - 1]


def splice_only() -> set[str]:
    """접합으로만 나오는 옵션 (조합표의 결과 옵션)"""
    return {t for res, _, _ in riven.SPLICE_RECIPES for t in res.split("|")}


def pool(w: dict) -> list[str]:
    """그 무기 리벤에 자연히 뜰 수 있는 옵션"""
    so = splice_only()
    ph = riven._phys(w) if w.get("dmg") else None
    out = []
    for t in riven.stats_for(w["riven"]):
        if t in so:
            continue
        if ph is not None and t in _PHYS_KEY and ph[_PHYS_KEY[t]] < PHYS_MIN:
            continue
        out.append(t)
    return out


# ---------------------------------------------------------------- 한 번 돌릴 때 나오는 경우 세기

def _roll(k: int, curse: bool, R: list[dict], buckets: dict[str, int], q: float, desc) -> dict:
    """좋은 옵션 k개 (+ 마이너스 1개)를 뽑는 모든 경우 → {desc(...) 결과: 확률}.
    R = 하나하나 보는 옵션 [{t: 목표, m: 재료, cv: 마이너스로 붙을 때 종류}], buckets = 나머지 {마이너스 종류: 옵션 수}.
    마이너스 종류: "bad" 피할 마이너스 · "want" 원하는 마이너스 · "n" 그 밖.
    desc(pos=[(R 번호, 등급 이상)], js={종류: 좋은 옵션으로 뽑힌 수}, cur) — cur = None | ("r", 번호[, 등급 이상]) | ("p", 종류)"""
    out: dict = {}
    cls = [c for c, x in buckets.items() if x > 0]
    N = len(R) + sum(buckets.values())
    if k > N:
        return out
    tot = math.comb(N, k)
    M = N - k
    if M <= 0:  # 옵션이 모자라면 마이너스 자리가 없음
        curse = False

    def splits(rest: int, idx: int):
        if idx == len(cls):
            if rest == 0:
                yield {}
            return
        for j in range(min(rest, buckets[cls[idx]]) + 1):
            for more in splits(rest - j, idx + 1):
                yield {cls[idx]: j, **more}

    for s in range(min(k, len(R)) + 1):
        for sub in combinations(range(len(R)), s):
            for js in splits(k - s, 0):
                w0 = 1.0
                for c, j in js.items():
                    w0 *= math.comb(buckets[c], j)
                w0 /= tot
                if curse:
                    curs = [(("r", i), 1 / M) for i in range(len(R)) if i not in sub]
                    curs += [(("p", c), (buckets[c] - js.get(c, 0)) / M) for c in cls if buckets[c] - js.get(c, 0)]
                else:
                    curs = [(None, 1.0)]
                for bits in product((True, False), repeat=s):
                    wb = w0
                    for g in bits:
                        wb *= q if g else 1 - q
                    pos = list(zip(sub, bits))
                    for cur, wc in curs:
                        if cur and cur[0] == "r" and R[cur[1]]["m"]:  # 마이너스 재료도 숫자 크기 기준 위치
                            opts = [(("r", cur[1], True), q), (("r", cur[1], False), 1 - q)]
                        else:
                            opts = [(cur, 1.0)]
                        for cc, wg in opts:
                            key = desc(pos, js, cc)
                            out[key] = out.get(key, 0.0) + wb * wc * wg
    return out


def _curse_cls(R, cur):
    """붙은 마이너스의 종류 (없으면 None)"""
    if not cur:
        return None
    return R[cur[1]]["cv"] if cur[0] == "r" else cur[1]


def _count_desc(R):
    """목표 몇 개가 등급 이상인지 + 마이너스 종류"""
    def d(pos, js, cur):
        return (sum(1 for i, g in pos if g and R[i]["t"]), _curse_cls(R, cur))
    return d


def _splice_desc(R, recipes, k, buckets):
    """접합 전: 접합할 수 있는지, 하면 무엇이 남는지"""
    N = len(R) + sum(buckets.values())
    tR = [i for i, r in enumerate(R) if r["t"]]

    def d(pos, js, cur):
        P = dict(pos)
        ci = cur[1] if cur and cur[0] == "r" else None
        cg = cur[2] if cur and cur[0] == "r" and len(cur) > 2 else False
        for x, y in recipes:
            gx = P.get(x) if x in P else (cg if x == ci else None)
            gy = P.get(y) if y in P else (cg if y == ci else None)
            if gx is None or gy is None or not (gx or gy):
                continue
            left = [i for i in P if i not in (x, y)]
            lead = sum(1 for i in left if P[i] and R[i]["t"])
            cm = ci in (x, y)
            kept = cur is not None and not cm
            on = set(left) | ({ci} if kept and ci is not None else set())
            # 새로 들어오는 옵션: 리벤에 남은 옵션·두 재료 빼고 같은 확률
            poolr = N - (len(left) + (k - len(P)) + (1 if kept else 0)) - 2
            if cm:  # 새 마이너스: 종류별로 남은 수
                free = {c: n - js.get(c, 0) for c, n in buckets.items()}
                for i, r in enumerate(R):
                    if i not in on and i not in (x, y):
                        free[r["cv"]] = free.get(r["cv"], 0) + 1
                return ("s", lead, True, 0, poolr, (free.get("bad", 0), free.get("want", 0)))
            tav = sum(1 for i in tR if i not in on and i not in (x, y))
            return ("s", lead, False, tav, poolr, _curse_cls(R, cur) if kept else None)
        return ("n",)
    return d


# ---------------------------------------------------------------- 상태 사슬 풀기

def _gauss(A: list[list[float]], v: list[float]) -> list[float]:
    n = len(v)
    M = [row[:] + [v[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        piv = M[c][c]
        for r in range(n):
            if r != c and M[r][c]:
                f = M[r][c] / piv
                for j in range(c, n + 1):
                    M[r][j] -= f * M[c][j]
    return [M[i][n] / M[i][i] for i in range(n)]


def _step(v, P):
    n = len(v)
    out = [0.0] * n
    for i in range(n):
        if v[i]:
            for j, p in P[i].items():
                out[j] += v[i] * p
    return out


def _quantile(start_inj: dict[int, list[float]], P: list[dict], f: list[float], cost: list[int], done0: float,
              target: float = 0.9) -> float | None:
    """걸음(cost 칸)마다 진행 → 끝난 몫이 target 을 넘는 첫 걸음. start_inj = {걸음: 그때 들어오는 분포}.
    cost 2 인 상태는 두 칸에 걸쳐 한 번 돌림."""
    n = len(f)
    # 두 칸짜리는 앞 칸(대기)을 따로 둠: 번호 n + i
    wait = {i: n + idx for idx, i in enumerate(i for i in range(n) if cost[i] == 2)}
    m = n + len(wait)
    Q: list[dict] = [dict() for _ in range(m)]
    fin = [0.0] * m
    entry = lambda j: wait.get(j, j)  # noqa: E731
    for i in range(n):
        for j, p in P[i].items():
            Q[i][entry(j)] = Q[i].get(entry(j), 0.0) + p
        fin[i] = f[i]
    for i, wi in wait.items():
        Q[wi] = {i: 1.0}
    v = [0.0] * m
    done = done0
    surv_hist = []
    last = max(start_inj) if start_inj else 0
    for u in range(_QMAX):
        if u in start_inj:
            for i, x in enumerate(start_inj[u]):
                v[entry(i)] += x
        done += sum(v[i] * fin[i] for i in range(m) if v[i])
        v = _step(v, Q)
        if done >= target - 1e-12:
            return u + 1
        if u >= last:
            surv_hist.append(sum(v))
    # 남은 몫이 일정한 비율로 줄어든다고 보고 이어 셈
    if len(surv_hist) < 400 or surv_hist[-1] <= 0:
        return None
    s1, s0 = surv_hist[-1], surv_hist[-301]
    if s0 <= 0 or s1 >= s0:
        return None
    lam = (s1 / s0) ** (1 / 300)
    return _QMAX + math.log((1 - target) / s1) / math.log(lam)


def _evaluate(chain: dict, c0: int) -> dict | None:
    """chain = {names, P[i]={j: p}, f[i], mult[i], start}. 평균 순환·쿠바, 상태마다 쓴 순환·쿠바, 10명 중 9명."""
    names, P, f, mult = chain["names"], chain["P"], chain["f"], chain["mult"]
    n = len(names)
    # 갈 수 있는 상태가 빠져나갈 수 없으면 불가능
    seen, todo = {0}, [0]
    while todo:
        i = todo.pop()
        if 1 - P[i].get(i, 0.0) < 1e-13:
            return None
        for j in P[i]:
            if j not in seen:
                seen.add(j)
                todo.append(j)
    if len(seen) < n:  # 갈 수 없는 상태는 빼고 풀어서 원래 번호로 돌려줌
        keep = sorted(seen)
        ix = {s: k for k, s in enumerate(keep)}
        sub = {"names": [names[s] for s in keep], "P": [{ix[j]: p for j, p in P[s].items()} for s in keep],
               "f": [f[s] for s in keep], "mult": [mult[s] for s in keep]}
        ev = _evaluate(sub, c0)
        full_v, full_k = [0.0] * n, [0.0] * n
        for s in keep:
            full_v[s], full_k[s] = ev["vis"][ix[s]], ev["kuva_by"][ix[s]]
        return {**ev, "vis": full_v, "kuva_by": full_k}
    vis, kuv = [0.0] * n, [0.0] * n
    v = [0.0] * n
    v[0] = 1.0
    pre: dict[tuple, float] = {(0, 0): 1.0}  # (상태, 쓴 쿠바) → 확률 (가격이 바뀌는 앞부분)
    done_pre: list[tuple[float, float]] = []
    i = 0
    while c0 + i + 1 < 10:
        i += 1
        pr = price(c0 + i)
        for s in range(n):
            vis[s] += v[s]
            kuv[s] += v[s] * pr * mult[s]
        v = _step(v, P)
        nxt: dict[tuple, float] = {}
        for (s, kv), p in pre.items():
            k2 = kv + pr * mult[s]
            if f[s]:
                done_pre.append((k2, p * f[s]))
            for j, pj in P[s].items():
                nxt[(j, k2)] = nxt.get((j, k2), 0.0) + p * pj
        pre = nxt
    # 그 뒤는 3,500 고정 → 남은 방문 횟수 = v (I-P)^-1
    A = [[(1.0 if r == c else 0.0) - P[c].get(r, 0.0) for c in range(n)] for r in range(n)]  # (I-P)^T
    rest = _gauss(A, v)
    for s in range(n):
        vis[s] += rest[s]
        kuv[s] += rest[s] * PRICES[-1] * mult[s]
    # 10명 중 9명: 순환 횟수
    cyc90 = _quantile({0: [1.0 if s == 0 else 0.0 for s in range(n)]}, P, f, [1] * n, 0.0)
    # 10명 중 9명: 쿠바 (앞부분은 정확히, 뒷부분은 3,500 칸으로)
    done_pre.sort()
    acc, k90 = 0.0, None
    for kv, p in done_pre:
        acc += p
        if acc >= 0.9 - 1e-12:
            k90 = kv
            break
    if k90 is None:
        inj: dict[int, list[float]] = {}
        for (s, kv), p in pre.items():
            u = int(round(kv / PRICES[-1]))
            inj.setdefault(u, [0.0] * n)[s] += p
        u90 = _quantile(inj, P, f, [mult[s] for s in range(n)], acc)
        k90 = None if u90 is None else u90 * PRICES[-1]
    return {"vis": vis, "kuva_by": kuv, "cycles": sum(vis), "kuva": sum(kuv), "cyc90": cyc90, "kuva90": k90}


# ---------------------------------------------------------------- 전략 후보 만들기

def _acc_options(ok: list[tuple]) -> list[tuple]:
    """잠그거나 접합할 때 받아들일 배치 후보"""
    opts = [ok, [L for L in ok if L[0] == 3], [L for L in ok if not L[1]], [L for L in ok if L[0] == 3 and not L[1]]]
    out = []
    for o in opts:
        t = tuple(o)
        if t and t not in out:
            out.append(t)
    return out


def _acc_text(acc: tuple) -> str:
    three = all(L[0] == 3 for L in acc)
    neg = "마이너스가 없는" if all(not L[1] for L in acc) else "마이너스가 붙은" if all(L[1] for L in acc) else ""
    if three and neg:
        return f"좋은 옵션이 3개이고 {neg} 리벤일 때만 "
    if three:
        return "좋은 옵션이 3개인 리벤일 때만 "
    return f"{neg} 리벤일 때만 " if neg else ""


def plan(weapon: str, targets: list[str], need: int = 0, avoid: list[str] | None = None, splice: str = "",
         grade: int = 40, cycles: int = 0, want: list[str] | None = None) -> dict:
    """want = 원하는 마이너스 (있으면 마이너스가 그중 하나로 붙어야 끝)"""
    w = riven.weapon(weapon) if weapon else None
    if not w:
        return {"ok": False, "message": "무기를 먼저 고르세요."}
    rtype = w["riven"]
    lab = lambda t: riven.label(t, rtype)  # noqa: E731
    avoid = list(avoid or [])
    grade = grade if grade in dict(GRADE_CHOICES) else 40
    gl = dict(GRADE_CHOICES)[grade]
    c0 = max(0, int(cycles or 0))
    sp = None
    if splice:
        sp = next((s for s in riven.splice_targets(rtype) if s["tag"] == splice), None)
    S = sp["tag"] if sp else ""
    T = [t for t in dict.fromkeys(targets or []) if t != S]
    G = T + ([S] if S else [])
    if not G:
        return {"ok": False, "empty": True, "message": "목표 옵션을 고르면 평균 쿠바를 계산합니다."}
    n = min(need or 3, len(G), 3)  # need 0 = 전부, 화면 '전부(3개)'와 같게: 좋은 옵션은 3개까지
    if n > 3:
        return {"ok": False, "message": f"좋은 옵션은 한 리벤에 3개까지라 목표 {n}개를 모두 띄울 수 없습니다. "
                                        "'n개 이상'에서 3개 이하를 골라 주세요."}
    nat = pool(w)
    natset = set(nat)
    so = splice_only()
    Tin = [t for t in T if t in natset]
    excluded = [{"tag": t, "label": lab(t), "why": "접합으로만 나옴" if t in so else "이 무기에는 안 나옴"}
                for t in T if t not in natset]
    if len(Tin) + (1 if S else 0) < n:
        why = ", ".join(f"{e['label']}({e['why']})" for e in excluded)
        return {"ok": False, "message": f"고른 목표 중 리벤에 그냥 뜰 수 없는 옵션이 있어 {n}개를 채울 수 없습니다: {why}",
                "excluded": excluded}
    q = 1 - grade / 100
    wants = set(want or [])
    avs = set(avoid) - wants
    wants_in = [t for t in dict.fromkeys(want or []) if t in natset]
    if wants and not wants_in:
        return {"ok": False, "message": "고른 원하는 마이너스가 이 무기 리벤에 뜨지 않습니다."}
    cvof = lambda t: "want" if t in wants else "bad" if t in avs else "n"  # noqa: E731
    curse_ok = (lambda c: c == "want") if wants_in else (lambda c: c != "bad")  # noqa: E731
    ok = [L for L in LAYOUTS if L[0] >= n and (L[1] or not wants_in)]

    def buckets_of(tags) -> dict[str, int]:
        b = {"bad": 0, "want": 0, "n": 0}
        for t in tags:
            b[cvof(t)] += 1
        return b

    # ---- 상태마다 한 번 돌릴 때의 경우 (배치마다)
    def fixed(held_s: bool, held_lock: bool) -> dict:
        """지킨 것이 있을 때 배치별 {(목표 등급 이상 수, 마이너스 종류): 확률}"""
        tin = Tin[:]
        if held_lock:  # 잠근 옵션 하나 (어느 목표든 같음 — 마이너스 종류가 '그 밖'인 것 먼저)
            rep = next((t for t in tin if cvof(t) == "n"), tin[0])
            tin.remove(rep)
            rest = [t for t in nat if t != rep]
        else:
            rest = nat
        R = [{"t": True, "m": False, "cv": cvof(t)} for t in tin]
        bk = buckets_of(t for t in rest if t not in tin)
        out = {}
        for L in ok:
            k = L[0] - held_s - held_lock
            out[L] = _roll(k, L[1], R, bk, q, _count_desc(R))
        return out

    if S:
        recipes = sp["from"]
        mats = [t for t in dict.fromkeys(x for r in recipes for x in r) if t in natset]
        rel = list(dict.fromkeys(Tin + mats))
        R0 = [{"t": t in Tin, "m": t in mats, "cv": cvof(t)} for t in rel]
        idx = {t: i for i, t in enumerate(rel)}
        rec_i = [(idx[x], idx[y]) for x, y in recipes if x in idx and y in idx]
        if not rec_i:
            return {"ok": False, "message": f"{lab(S)}의 재료 옵션이 이 무기 리벤에 뜨지 않아 접합할 수 없습니다."}
        bk0 = buckets_of(t for t in nat if t not in idx)
        rollA = {L: _roll(L[0], L[1], R0, bk0, q, _splice_desc(R0, rec_i, L[0], bk0)) for L in LAYOUTS}
        rollC, rollD = fixed(True, False), (fixed(True, True) if n >= 2 else {})
    else:
        R0 = [{"t": True, "m": False, "cv": cvof(t)} for t in Tin]
        bk0 = buckets_of(t for t in nat if t not in Tin)
        rollA = {L: _roll(L[0], L[1], R0, bk0, q, _count_desc(R0)) for L in LAYOUTS}
        rollB = fixed(False, True)

    # ---- 전략 후보 → 사슬
    def build(acc: tuple | None, lock: bool) -> dict:
        names = ["A"]
        if S:
            names += [("C", L) for L in ok] + ([("D", L) for L in ok] if lock else [])
        elif lock:
            names += [("B", L) for L in ok]
        ix = {nm: i for i, nm in enumerate(names)}
        P = [dict() for _ in names]
        f = [0.0] * len(names)
        mult = [LOCK_MULT if nm != "A" and nm[0] in "BD" else 1 for nm in names]

        def go(i, j, p):
            if p:
                P[i][j] = P[i].get(j, 0.0) + p

        for L, dist in rollA.items():
            pL = LAYOUT_P[L]
            for key, p in dist.items():
                p *= pL
                if not S:
                    cnt, cc = key
                    if cnt >= n and curse_ok(cc):
                        f[0] += p
                    elif lock and L in acc and cnt >= 1:
                        go(0, ix[("B", L)], p)
                    else:
                        go(0, 0, p)
                    continue
                if key[0] == "n" or L not in acc:
                    go(0, 0, p)
                    continue
                _, lead, cm, tav, poolr, x = key
                if cm:  # 마이너스가 재료였음 → 새 마이너스 (종류별 남은 수 x = (피할, 원하는))
                    if poolr <= 0:
                        pok = 0.0 if wants_in else 1.0
                    else:
                        pok = x[1] / poolr if wants_in else 1 - x[0] / poolr
                    branches = [(0, True, pok), (0, False, 1 - pok)]
                else:  # 새 좋은 옵션이 목표일 수 있음 (x = 남은 마이너스 종류)
                    pr = (tav / poolr) * q if poolr > 0 else 0.0
                    branches = [(1, curse_ok(x), pr), (0, curse_ok(x), 1 - pr)]
                for extra, cok, pb in branches:
                    if not pb:
                        continue
                    have = lead + extra
                    if 1 + have >= n and cok:
                        f[0] += p * pb
                    elif lock and have >= 1:
                        go(0, ix[("D", L)], p * pb)
                    else:
                        go(0, ix[("C", L)], p * pb)
        for nm in names[1:]:
            i, (kind, L) = ix[nm], nm
            held = {"B": 1, "C": 1, "D": 2}[kind]
            dist = {"B": rollB if not S else {}, "C": rollC if S else {}, "D": rollD if S else {}}[kind][L]
            for (cnt, cc), p in dist.items():
                if held + cnt >= n and curse_ok(cc):
                    f[i] += p
                elif kind == "C" and lock and cnt >= 1:
                    go(i, ix[("D", L)], p)
                else:
                    go(i, i, p)
        return {"names": names, "P": P, "f": f, "mult": mult}

    cands = []
    accs = _acc_options(ok)
    if S:
        for acc in accs:
            cands.append((acc, False))
            if n >= 2:
                cands.append((acc, True))
    else:
        cands.append((None, False))
        for acc in accs:
            cands.append((acc, True))
    results = []
    for acc, lock in cands:
        ch = build(acc, lock)
        ev = _evaluate(ch, c0)
        if ev:
            results.append((acc, lock, ch, ev))
    if not results:
        return {"ok": False, "message": "이 목표는 한 리벤에 다 나올 수 없습니다."}
    results.sort(key=lambda r: (round(r[3]["kuva"], 6), r[1], len(r[0] or ())))
    acc, lock, ch, ev = results[0]

    # ---- 단계 안내
    def stage_sum(pred):
        idxs = [i for i, nm in enumerate(ch["names"]) if pred(nm)]
        return {"cycles": round(sum(ev["vis"][i] for i in idxs), 2), "kuva": round(sum(ev["kuva_by"][i] for i in idxs))}

    names_g = ", ".join(lab(t) for t in Tin)
    names_m = "·".join(lab(t) for t in Tin)
    rest_n = n - (1 if S else 0)
    goal_parts = [f"{lab(S)}(접합)"] if S else []
    if rest_n:
        goal_parts.append(names_m if rest_n >= len(Tin) else f"{names_m} 중 {rest_n}개")
    want_m = "·".join(lab(t) for t in wants_in)
    goal_text = " + ".join(goal_parts) + f" · {gl}" + (
        f" · 마이너스: {want_m}" + (" 중 하나" if len(wants_in) > 1 else "") if wants_in
        else f" · 피할 마이너스 {len(avs)}개 없이" if avs else "")
    bad_when = "마이너스가 원하는 것이 아니면" if wants_in else "피할 마이너스가 붙으면"
    av_txt = f" ({bad_when} 계속 돌림)" if wants_in or avs else ""

    def rest_text(k: int, prefix: str) -> str:
        if k <= 0:
            return (f"{prefix}마이너스가 원하는 것({want_m})으로 바뀔 때까지 돌립니다." if wants_in
                    else f"{prefix}피할 마이너스가 사라질 때까지 돌립니다.")
        return f"{prefix}나머지 목표 {k}개가 {gl}으로 뜰 때까지 돌립니다.{av_txt}"

    def lock_text(k: int, extra: str = "") -> str:
        if k <= 0:  # 하나만 더 필요 → 잠금은 마이너스가 맞지 않을 때만 쓸모
            why = "마이너스가 원하는 것이 아니면" if wants_in else "피할 마이너스가 붙어 있으면"
            return f"{_acc_text(acc) if not S else ''}목표 옵션이 {gl}으로 떴는데 {why} 그 옵션을 잠급니다.{extra}"
        return f"{_acc_text(acc) if not S else ''}목표 옵션이 하나라도 {gl}으로 뜨면 그 옵션을 잠급니다.{extra}"

    steps = []
    if not S:
        goal = (f"목표 옵션({names_g})이 모두" if n == len(Tin) else f"목표 옵션({names_g}) 중 {n}개가")
        if not lock:
            steps.append({"text": f"{goal} {gl}으로 뜰 때까지 돌립니다.{av_txt}", "locked": False,
                          **stage_sum(lambda nm: nm == "A")})
        else:
            steps.append({"text": lock_text(n - 1), "locked": False,
                          **stage_sum(lambda nm: nm == "A")})
            steps.append({"text": rest_text(n - 1, "잠근 채로 "), "locked": True,
                          **stage_sum(lambda nm: nm != "A")})
    else:
        rc = " 또는 ".join(f"{lab(x)} + {lab(y)}" for x, y in sp["from"] if x in natset and y in natset)
        steps.append({"text": f"{_acc_text(acc)}재료({rc})가 같이 뜨고 둘 중 하나가 {gl}이면 "
                              f"접합해서 {lab(S)} 옵션을 만듭니다.", "locked": False, "splice": True,
                      **stage_sum(lambda nm: nm == "A")})
        if not lock:
            steps.append({"text": rest_text(n - 1, "접합 옵션은 그대로 두고 "), "locked": False,
                          **stage_sum(lambda nm: nm != "A")})
        else:
            steps.append({"text": lock_text(n - 2, " (접합 옵션 + 잠금 = 2개를 지킴)"), "locked": False, **stage_sum(lambda nm: nm != "A" and nm[0] == "C")})
            steps.append({"text": rest_text(n - 2, "잠근 채로 "), "locked": True,
                          **stage_sum(lambda nm: nm != "A" and nm[0] == "D")})

    # ---- 다른 전략 (잠금 씀 / 안 씀 중 가장 좋은 것)
    others = []
    alt = next((r for r in results if r[1] != lock), None)
    if alt:
        others.append({"label": "잠금 없이 끝까지 돌리면" if not alt[1] else "목표 하나를 잠그며 돌리면",
                       "cycles": round(alt[3]["cycles"], 1), "kuva": round(alt[3]["kuva"])})

    def rnd(x):
        return None if x is None else int(math.ceil(x))

    return {
        "ok": True, "weapon": w["name"], "grade": grade, "gradeLabel": gl, "need": n, "startCycles": c0,
        "lock": lock, "splice": S, "goal": goal_text, "steps": steps,
        "cycles": round(ev["cycles"], 1), "kuva": round(ev["kuva"]),
        "p90": {"cycles": rnd(ev["cyc90"]), "kuva": None if ev["kuva90"] is None else int(round(ev["kuva90"], -2))},
        "others": others, "excluded": excluded, "assume": ASSUME,
    }
