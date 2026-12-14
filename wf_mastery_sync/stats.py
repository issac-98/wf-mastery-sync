"""컬렉션 통계: 친구들의 마스터 완료 비교 (설정 v19 wf_collections).

올리는 것: 게임 닉네임·MR·게임 동기화 시각 + 마스터 완료한 것 목록만 (library.mastered_keys — 내 '40 찍음' 체크 포함).
모두 보인다 (2.26.1/설정 v20: 공개 끄기 없앰 — 서버가 user_data 의 게임 동기화 결과로 예전 버전 사람도 보여 줌).
같은 사람이 열쇠 두 개로 올렸으면(여러 PC에서 쓰기를 안 한 PC + 휴대폰) 닉네임이 같은 것 중 나중 것만 보여 준다.
마지막으로 올린 것: %APPDATA%\\wf-mastery-sync\\stats_upload.json (같으면 다시 안 올림)
"""
from __future__ import annotations

import hashlib
import json
import threading
import time

from . import mxp, paths, share

# 통계 칸 (컬렉션 slot 순서, 익절 무기는 숙련도가 없어서 뺌). 아너리아(2.27.0)는 'honoria:<id>' 열쇠로 같은 완료 목록에 —
#  예전 버전은 모르는 열쇠라 안 셈. 전체(all·total)는 마스터 완료만
SLOTS = [("warframe", "워프레임"), ("primary", "주무기"), ("secondary", "보조무기"), ("melee", "근접무기"),
         ("companion", "동반자"), ("companion_weapon", "동반자 무기"), ("archwing", "아크윙"), ("archweapon", "아크윙 총기"), ("archmelee", "아크윙 근접"),
         ("amp", "앰프"), ("kitgun", "키트건"), ("zaw", "조우"), ("kdrive", "K-드라이브"), ("necramech", "네크라메크"),  # 2.34.0
         ("honoria", "아너리아"), ("node", "노드 해금"), ("steel", "강철의 길")]
# 마스터 완료가 아닌 칸 (전체 %·비교 '전체'에서 뺌). 노드(2.28.1)는 'node:<태그>'·'steel:<태그>' (mxp.node_keys)
EXTRA = {"honoria", "node", "steel"}
_lock = threading.Lock()
_timer: threading.Timer | None = None
_running = False  # 프로그램이 켜졌을 때만 (테스트에서 AppState 를 만들어도 뒤에서 올리지 않게)


def start() -> None:
    global _running
    _running = True


def _file():
    return paths.user_dir() / "stats_upload.json"


def _load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    try:
        _file().write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def catalog(rows: list[dict], hon: list[dict] | None = None) -> dict[str, dict]:
    """마스터할 수 있는 것 → {열쇠: {name, slot}} (워프레임 프라임은 '<열쇠> prime') + 아너리아 (honoria.rows) + 노드 (mxp.json n)"""
    out = {}
    ok = lambda m: m and m.get("status") not in ("excluded", "unknown")  # noqa: E731
    for r in rows:
        if r.get("founder"):  # '파운더리 제외' (library.hide_founder)
            continue
        if r["slot"] == "warframe":
            name = r.get("ko") or r["en"]
            if ok(r.get("base")):
                out[r["key"]] = {"name": name, "slot": "warframe"}
            if ok(r.get("prime")):
                out[r["key"] + " prime"] = {"name": f"{name} 프라임", "slot": "warframe"}
        elif r["slot"] in dict(SLOTS) and ok(r):
            out[r["key"]] = {"name": r.get("ko") or r["en"], "slot": r["slot"]}
    for h in hon or []:
        if not h.get("founder"):
            out[h["key"]] = {"name": h["ko"], "slot": "honoria"}
    for tag, (_exp, name, planet) in mxp.data()["n"].items():
        nm = name if planet == "교차점" else f"{name} ({planet})"
        out["node:" + tag] = {"name": nm, "slot": "node"}
        out["steel:" + tag] = {"name": nm, "slot": "steel"}
    return out


def counts(done, cat: dict[str, dict]) -> dict:
    """마스터 완료 목록 → {all, total, slots: {slot: [완료, 전체]}} (목록에 없는 열쇠는 안 셈)"""
    per = {s: [0, 0] for s, _ in SLOTS}
    for k, v in cat.items():
        per[v["slot"]][1] += 1
    have = set(done) & set(cat)
    for k in have:
        per[cat[k]["slot"]][0] += 1
    mx = lambda ks: sum(1 for k in ks if cat[k]["slot"] not in EXTRA)  # noqa: E731
    return {"all": mx(have), "total": mx(cat), "slots": per}


def people(rows: list[dict], my_name: str = "", hon: list[dict] | None = None) -> list[dict] | None:
    """사람들 + 칸별 완료 수. 닉네임이 같으면 나중 것만. None = 서버가 아직 v19 전"""
    lst = share.list_collections()
    if lst is None:
        return None
    cat = catalog(rows, hon)
    me_id = share.my_id()
    best: dict[str, dict] = {}
    for p in lst:
        name = str(p.get("name") or "")
        k = name.lower()
        if not k:
            continue
        if k not in best or int(p.get("at") or 0) > int(best[k].get("at") or 0):
            best[k] = p
    out = []
    for p in best.values():
        done = [x for x in (p.get("done") or []) if isinstance(x, str)]
        out.append({"id": p.get("id"), "name": p["name"], "mr": p.get("mr"), "at": p.get("at"), "done": done,
                    "me": p.get("id") == me_id or (bool(my_name) and p["name"].lower() == my_name.lower()),
                    **counts(done, cat)})
    out.sort(key=lambda x: (not x["me"], -x["all"], x["name"].lower()))
    return out


def upload(rows: list[dict], mastered: set[str], force: bool = False, hon: list[dict] | None = None) -> str:
    """내 마스터 완료 목록(+ 아너리아 'honoria:<id>') 올리기 → ok / same(안 바뀜) / old / hidden / skip(계정·동기화 전) / nov19 / error"""
    if not share.enabled():
        return "skip"
    from . import profile as prof
    st = prof.load_state()
    last = st.get("last_sync") or {}
    me = share.author_info()
    if not me or not last.get("time"):
        return "skip"
    at = int(float(last["time"]) * 1000)
    cat = catalog(rows, hon)
    done = sorted(k for k in mastered if k in cat)
    sig = hashlib.sha256(json.dumps([me["name"], me["mr"], at, done, share.my_id()]).encode()).hexdigest()[:20]
    with _lock:
        prev = _load()
        if not force and prev.get("sig") == sig and prev.get("res") in ("ok", "old", "hidden"):
            return "same"
        try:
            res = share.put_collection(me["name"], me["mr"], at, done)
        except share.ShareError:
            return "error"
        _save({"sig": sig, "res": res, "t": time.time()})
        return res


def kick(fn, delay: float = 3.0) -> None:
    """잠시 뒤 한 번만 올리기 (체크를 여러 번 바꿔도 한 번)"""
    global _timer
    if not _running:
        return
    with _lock:
        if _timer:
            _timer.cancel()
        _timer = threading.Timer(delay, fn)
        _timer.daemon = True
        _timer.start()

