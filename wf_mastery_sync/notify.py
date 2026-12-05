"""커뮤니티 알림.

알리는 것: 내 글에 달린 새 댓글, 내가 댓글 단 글의 새 댓글, 내 답이 채택됨, (관리자만) 새 버그 신고·건의(2.19.0~),
나를 태그한 글·댓글(2.23.0~, 본문의 "@내이름" — 이름은 내 글·댓글에 쓴 이름 중 최근 3개, 같은 글의 새 댓글 알림 대신).
월드·숙제 알림은 alerts.py (같은 2분 확인에서 함께).
공지는 알리지 않고, 목록에서 '아직 안 읽은 공지'만 눈에 띄게 한다.
PC: 켜져 있는 동안 2분마다 서버에 물어보고, 새 알림이 오면 윈도우 알림을 띄운다 (설정에서 끌 수 있음).
휴대폰(docs/app.js)도 같은 규칙으로 계산한다.

읽음 기록 (%APPDATA%\\wf-mastery-sync\\notify.json 의 "state", 여러 PC에서 쓰기를 켜면 휴대폰·다른 PC와 맞춤):
  base  : 처음 알림을 켠 시각 (ms). 그 전 것은 알리지 않는다. 맞출 때는 가장 이른 것
  read  : {글 id: 그 글을 열었을 때 본 가장 늦은 글·댓글 시각 (서버 시각, ms)} — 큰 쪽
  nread : {공지 글 id: 열어 본 시각} — 큰 쪽
  acc   : [이미 알린 '채택된 내 댓글' id] — 합치기 (처음 한 번은 알리지 않고 지금 것을 넣어 둔다)
늘기만 하는 규칙이라, 어느 기기에서 먼저 맞추든 결과가 같다.
"pop"(윈도우 알림을 띄운 가장 늦은 시각)·"accpop"(띄운 채택)·"accseen"(채택을 처음 본 시각)은 이 PC에만 둔다.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone

from . import alerts, chores, paths, settings, share, world

PERIOD = 120            # 초: 켜져 있는 동안 서버에 묻는 간격
MIN_GAP = 15            # 초: 화면에서 '지금 확인'을 눌러도 이보다 자주는 안 물음
WINDOW_MS = 30 * 86400_000  # 30일보다 오래된 댓글·신고는 알리지 않음
MAX_NREAD, MAX_ACC = 300, 1000
_lock = threading.Lock()
on_change: list = []    # 읽음 기록이 바뀌면 부를 함수들 (클라우드 맞추기)


def now_ms() -> int:
    return int(time.time() * 1000)


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def to_ms(iso) -> int:
    """서버 시각(ISO) → ms. 휴대폰(JS Date.parse)과 똑같이 1ms 아래는 버린다 (소수 계산 오차 없이)"""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (dt - _EPOCH) // timedelta(milliseconds=1)


def to_iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _int(x) -> int:
    try:
        return max(0, int(x))
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- 읽음 기록

def clean(d) -> dict:
    d = d if isinstance(d, dict) else {}
    out = {"base": _int(d.get("base")), "read": {}, "nread": {}, "acc": None}
    for k in ("read", "nread"):
        if isinstance(d.get(k), dict):
            out[k] = {str(i): _int(v) for i, v in d[k].items() if i}
    if isinstance(d.get("acc"), list):
        out["acc"] = sorted({str(x) for x in d["acc"] if x})
    return out


def floor_of(st: dict, now: int | None = None) -> int:
    """이 시각보다 늦은 것만 알린다"""
    return max(st["base"], (now or now_ms()) - WINDOW_MS)


def _prune(st: dict) -> dict:
    fl = floor_of(st)
    st["read"] = {k: v for k, v in st["read"].items() if v > fl}  # 바닥보다 이른 기록은 없어도 결과가 같다
    if len(st["nread"]) > MAX_NREAD:
        st["nread"] = dict(sorted(st["nread"].items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_NREAD])
    if st["acc"] is not None and len(st["acc"]) > MAX_ACC:
        st["acc"] = st["acc"][-MAX_ACC:]
    return st


def merge(a, b) -> dict:
    a, b = clean(a), clean(b)
    bases = [x for x in (a["base"], b["base"]) if x]
    out = {"base": min(bases) if bases else 0, "read": dict(a["read"]), "nread": dict(a["nread"]), "acc": None}
    for k in ("read", "nread"):
        for i, v in b[k].items():
            out[k][i] = max(out[k].get(i, 0), v)
    if a["acc"] is not None or b["acc"] is not None:
        out["acc"] = sorted(set(a["acc"] or []) | set(b["acc"] or []))
    return _prune(out)


def _file():
    return paths.user_dir() / "notify.json"


def _load_all() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def load() -> dict:
    return clean(_load_all().get("state"))


def pop_at() -> int:
    return _int(_load_all().get("pop"))


def _save(st: dict | None = None, notify: bool = True, **local) -> None:
    """st: 맞추는 읽음 기록, local: 이 PC에만 두는 것 (pop, accseen)"""
    d = _load_all()
    if st is not None:
        d["state"] = clean(st)
    d.update({k: v for k, v in local.items() if v is not None})
    d["v"] = 1
    f = _file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    if notify and st is not None:
        for fn in list(on_change):
            try:
                fn()
            except Exception:  # noqa: BLE001 - 맞추기 알림 실패가 저장을 막으면 안 됨
                pass


def export() -> dict:
    """다른 기기와 맞출 읽음 기록"""
    return _prune(load())


def merge_remote(remote) -> tuple[dict, bool]:
    """(동기화) 다른 기기의 읽음 기록과 합쳐 저장. (합친 것, 이 PC 것이 바뀌었는지)"""
    with _lock:
        local = load()
        merged = merge(local, remote) if isinstance(remote, dict) else _prune(dict(local))
        changed = merged != local
        if changed:
            _save(merged, notify=False)
    if changed:
        get().recompute()
    return merged, changed


# ---------------------------------------------------------------- 서버에 묻기 → 알림 목록

def _snip(text: str, n: int = 60) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


# 사람 태그 (@이름): 이름에 쓸 수 있는 글자 — 휴대폰 docs/app.js · 안드로이드 Notify.kt · push/rules.js 와 같게
TAG_CH = "0-9A-Za-z가-힣_.\\-"
_TAG_NAME = re.compile(f"[{TAG_CH}]{{2,24}}")
_TAG_CHAR = re.compile(f"[{TAG_CH}]")


def tag_names(mine: list[dict], myc: list[dict]) -> list[str]:
    """내 글·댓글(최근 것부터)에 쓴 이름 중 태그로 찾을 것 (최근 3개)"""
    out: list[str] = []
    for r in list(mine) + list(myc):
        n = str(r.get("author") or "").strip()
        if _TAG_NAME.fullmatch(n) and n.lower() not in [x.lower() for x in out]:
            out.append(n)
    return out[:3]


def tagged(text, names: list[str]) -> bool:
    """본문에 '@이름'이 있는지 (대소문자 무시, 뒤에 이름 글자가 더 붙으면 다른 사람)"""
    low = str(text or "").lower()
    for n in names:
        needle = "@" + n.lower()
        i = low.find(needle)
        while i >= 0:
            j = i + len(needle)
            if j >= len(low) or not _TAG_CHAR.match(low[j]):
                return True
            i = low.find(needle, i + 1)
    return False


def fetch(st: dict, me: str, admin: bool) -> dict:
    """알림 계산에 필요한 것을 서버에서 받는다 (GET 3~5번)"""
    since = to_iso(floor_of(st))
    req = share._req
    mine = req("GET", "posts", {"select": "id,title,board,created_at,author", "author_id": "eq." + me,
                                "order": "created_at.desc", "limit": "100"}) or []
    myc = req("GET", "post_comments", {"select": "id,post_id,accepted,author", "author_id": "eq." + me,
                                        "order": "created_at.desc", "limit": "300"}) or []
    watch = list(dict.fromkeys([p["id"] for p in mine] + [c["post_id"] for c in myc]))[:150]
    comments = []
    if watch:
        comments = req("GET", "post_comments", {"select": "id,post_id,author,author_id,created_at,body",
                                                "post_id": f"in.({','.join(watch)})", "author_id": "neq." + me,
                                                "created_at": "gt." + since, "order": "created_at.desc", "limit": "300"}) or []
    bugs = []
    if admin:
        bugs = req("GET", "posts", {"select": "id,title,board,author,author_id,created_at", "board": "in.(bug,idea)",
                                    "author_id": "neq." + me, "created_at": "gt." + since,
                                    "order": "created_at.desc", "limit": "50"}) or []
    edits = []  # 관리자가 내 글을 고침 (서버 설정 v10 전이면 표가 없어서 빈 목록)
    if mine:
        try:
            edits = req("GET", "post_edits", {"select": "id,post_id,created_at,editor,changes",
                                              "post_id": f"in.({','.join(p['id'] for p in mine)})", "by_admin": "is.true",
                                              "editor_id": "neq." + me, "created_at": "gt." + since,
                                              "order": "created_at.desc", "limit": "100"}) or []
        except share.ShareError:
            edits = []
    names = tag_names(mine, myc)
    tposts, tcomments = [], []  # 나를 태그한 글·댓글 (본문에 '@내이름')
    if names:
        cond = "(" + ",".join(f"body.ilike.*@{n}*" for n in names) + ")"
        tposts = req("GET", "posts", {"select": "id,title,board,author,created_at,body", "author_id": "neq." + me,
                                      "created_at": "gt." + since, "or": cond, "order": "created_at.desc", "limit": "50"}) or []
        tcomments = req("GET", "post_comments", {"select": "id,post_id,author,created_at,body", "author_id": "neq." + me,
                                                 "created_at": "gt." + since, "or": cond, "order": "created_at.desc", "limit": "100"}) or []
    accepted = [c for c in myc if c.get("accepted")]
    posts = {p["id"]: p for p in mine}
    for p in tposts:
        posts.setdefault(p["id"], {"id": p["id"], "title": p.get("title", ""), "board": p.get("board", ""), "created_at": p.get("created_at")})
    acc = set(st["acc"] or [])
    need = ({c["post_id"] for c in comments} | {c["post_id"] for c in accepted if c["id"] not in acc}
            | {c["post_id"] for c in tcomments})
    miss = [i for i in need if i not in posts]
    if miss:
        for p in req("GET", "posts", {"select": "id,title,board,created_at", "id": f"in.({','.join(miss[:150])})"}) or []:
            posts[p["id"]] = p
    return {"mine": [p["id"] for p in mine], "posts": posts, "comments": comments, "accepted": accepted, "bugs": bugs,
            "edits": edits, "names": names,
            "tags": [{"post_id": p["id"], "author": p.get("author"), "created_at": p.get("created_at"), "body": p.get("body")}
                     for p in tposts] + [{"post_id": c["post_id"], "author": c.get("author"), "created_at": c.get("created_at"),
                                          "body": c.get("body")} for c in tcomments]}


def compute(raw: dict, st: dict, acc_seen: dict, now: int | None = None) -> list[dict]:
    """서버 자료 + 읽음 기록 → 읽지 않은 알림 (새것부터)"""
    now = now or now_ms()
    fl = floor_of(st, now)
    read = st["read"]
    posts, mine = raw["posts"], set(raw["mine"])
    groups: dict[str, dict] = {}
    for c in raw["comments"]:
        pid, at = c["post_id"], to_ms(c.get("created_at"))
        p = posts.get(pid)
        if not p or at <= max(fl, read.get(pid, 0)):
            continue
        g = groups.setdefault(pid, {"kind": "comment", "post_id": pid, "title": p.get("title", ""), "board": p.get("board", ""),
                                    "mine": pid in mine, "count": 0, "who": [], "at": 0, "last": "", "lastWho": ""})
        g["count"] += 1
        if c.get("author") and c["author"] not in g["who"]:
            g["who"].append(c["author"])
        if at > g["at"]:
            g.update(at=at, last=_snip(c.get("body")), lastWho=c.get("author") or "")
    tg: dict[str, dict] = {}  # 나를 태그함: 글마다 하나로, 그 글의 '새 댓글' 알림 대신
    for t in raw.get("tags") or []:
        pid, at = t["post_id"], to_ms(t.get("created_at"))
        p = posts.get(pid)
        if not p or at <= max(fl, read.get(pid, 0)) or not tagged(t.get("body"), raw.get("names") or []):
            continue
        g = tg.setdefault(pid, {"kind": "mention", "post_id": pid, "title": p.get("title", ""), "board": p.get("board", ""),
                                "count": 0, "who": [], "at": 0, "last": "", "lastWho": ""})
        g["count"] += 1
        if t.get("author") and t["author"] not in g["who"]:
            g["who"].append(t["author"])
        if at > g["at"]:
            g.update(at=at, last=_snip(t.get("body")), lastWho=t.get("author") or "")
    items = [g for pid, g in groups.items() if pid not in tg] + list(tg.values())
    acc = set(st["acc"] or []) if st["acc"] is not None else None
    if acc is not None:
        for c in raw["accepted"]:
            p = posts.get(c["post_id"])
            if c["id"] in acc or not p:
                continue
            items.append({"kind": "accepted", "post_id": p["id"], "title": p.get("title", ""), "board": p.get("board", ""),
                          "cid": c["id"], "at": acc_seen.setdefault(c["id"], now)})
    for b in raw["bugs"]:
        at = to_ms(b.get("created_at"))
        if at <= max(fl, read.get(b["id"], 0)):
            continue
        items.append({"kind": "bug", "post_id": b["id"], "title": b.get("title", ""), "board": b.get("board") or "bug",
                      "who": [b.get("author") or ""], "lastWho": b.get("author") or "", "at": at})
    eg: dict[str, dict] = {}  # 관리자가 내 글을 고침: 글마다 하나로 (바뀐 부분은 합쳐서)
    for e in raw.get("edits") or []:
        pid, at = e["post_id"], to_ms(e.get("created_at"))
        p = posts.get(pid)
        if not p or at <= max(fl, read.get(pid, 0)):
            continue
        g = eg.setdefault(pid, {"kind": "edited", "post_id": pid, "title": p.get("title", ""), "board": p.get("board", ""),
                                "who": [], "at": 0, "lastWho": "", "changes": []})
        if e.get("editor") and e["editor"] not in g["who"]:
            g["who"].append(e["editor"])
        if at > g["at"]:
            g.update(at=at, lastWho=e.get("editor") or "")
        for c in e.get("changes") or []:
            if isinstance(c, dict) and not any(x.get("f") == c.get("f") for x in g["changes"]):
                g["changes"].append(c)
    items.extend(eg.values())
    items.sort(key=lambda x: (-x["at"], x["post_id"]))
    return items


EDIT_F = {"title": "제목", "body": "내용", "mods": "모드", "arcanes": "아케인", "shards": "샤드", "forma": "포르마",
          "link": "링크", "images": "사진"}
EDIT_OP = {"add": "추가", "mod": "변경", "del": "삭제"}


def edit_text(changes) -> str:
    """수정 기록 한 줄: '샤드 추가, 모드 변경'"""
    return ", ".join(f"{EDIT_F.get(c.get('f'), c.get('f'))} {EDIT_OP.get(c.get('op'), '변경')}"
                     for c in (changes or []) if isinstance(c, dict))


def line(it: dict) -> str:
    """알림 한 줄 (윈도우 알림·목록 공통)"""
    if it["kind"] == "edited":
        return f"관리자가 내 글을 수정했습니다 · {it['title']}"
    if it["kind"] == "mention":
        n = f" ({it['count']}개)" if it["count"] > 1 else ""
        return f"{it['lastWho']} 님이 나를 태그했습니다{n} · {it['title']}"
    if it["kind"] == "accepted":
        return f"내 답이 채택되었습니다 · {it['title']}"
    if it["kind"] == "bug":
        return f"{'새 건의' if it.get('board') == 'idea' else '새 버그 신고'} · {it['lastWho']}: {it['title']}"
    where = "내 글" if it.get("mine") else "댓글 단 글"
    n = f" {it['count']}개" if it["count"] > 1 else ""
    return f"{where}에 새 댓글{n} · {it['title']}"


def popup_text(new: list[dict]) -> tuple[str, str]:
    """윈도우 알림 (제목 63자, 내용 255자까지)"""
    if len(new) == 1:
        it = new[0]
        if it["kind"] == "comment":
            n = f" {it['count']}개" if it["count"] > 1 else ""
            title = f"{'내 글' if it.get('mine') else '댓글 단 글'}에 새 댓글{n}"
            text = f"{it['title']}\n{it['lastWho']}: {it['last']}"
        elif it["kind"] == "mention":
            title = f"{it['lastWho']} 님이 나를 태그했습니다"
            text = f"{it['title']}\n{it['last']}"
        elif it["kind"] == "accepted":
            title, text = "내 답이 채택되었습니다", it["title"]
        elif it["kind"] == "edited":
            title = "관리자가 내 글을 수정했습니다"
            text = f"{it['title']}\n{it['lastWho']}: {edit_text(it.get('changes'))}"
        else:
            title, text = "새 건의" if it.get("board") == "idea" else "새 버그 신고", f"{it['lastWho']}: {it['title']}"
    else:
        title = f"커뮤니티 새 알림 {len(new)}개"
        text = "\n".join(_snip(line(it), 80) for it in new[:3]) + ("\n…" if len(new) > 3 else "")
    return title[:63], text[:255]


class Notifier:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.items: list[dict] = []
        self.seq = 0            # 알림 목록이 바뀔 때마다 +1 (화면 새로)
        self.error = ""
        self.checked = 0.0      # 마지막으로 서버에 물은 때
        self.admin = False
        self.popup = None       # (제목, 내용) -> None  윈도우 알림
        self._raw: dict | None = None
        acc_seen = _load_all().get("accseen")
        self._acc_seen: dict[str, int] = {str(k): _int(v) for k, v in acc_seen.items()} if isinstance(acc_seen, dict) else {}
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()

    # ------------------------------------------------------------------ 바깥에서
    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="notify", daemon=True)
            self._thread.start()

    def state(self) -> dict:
        st = load()
        by_post: dict[str, int] = {}
        bugs = []
        for it in self.items:
            if it["kind"] in ("comment", "mention"):  # 목록의 '새 댓글' 표시
                by_post[it["post_id"]] = it["count"]
            elif it["kind"] == "bug":
                bugs.append(it["post_id"])
        return {"ok": True, "enabled": share.enabled(), "items": self.items, "count": len(self.items), "byPost": by_post,
                "bugs": bugs, "noticeRead": sorted(st["nread"]), "error": self.error, "seq": self.seq,
                "checked": int(self.checked * 1000) or None, "popup": settings.load().get("popup", True), "admin": self.admin}

    def poll(self, force: bool = False) -> dict:
        """서버에 물어서 알림을 새로 계산하고, 새로 온 것은 윈도우 알림으로"""
        if not share.enabled():
            return self.state()
        if not force and time.time() - self.checked < MIN_GAP:
            self.recompute()
            return self.state()
        with self.lock:
            self.checked = time.time()
            try:
                with _lock:
                    st = load()
                    first = not st["base"]
                    if first:
                        st["base"] = now_ms()
                        _save(st, pop=st["base"])
                self.admin = share.is_admin()
                raw = fetch(st, share.my_id(), self.admin)
                with _lock:
                    st = load()
                    if st["acc"] is None:  # 처음: 지금까지 채택된 것은 알리지 않음
                        st["acc"] = sorted({c["id"] for c in raw["accepted"]})
                        _save(st)
                self._raw = raw
                self.error = ""
            except share.ShareError as e:
                self.error = str(e)
            except Exception as e:  # noqa: BLE001 - 알림이 프로그램을 멈추면 안 됨
                self.error = f"{type(e).__name__}: {e}"
        self.recompute()
        self._maybe_popup()
        return self.state()

    def recompute(self) -> None:
        if self._raw is None:
            return
        items = compute(self._raw, load(), self._acc_seen)
        if items != self.items:
            self.items = items
            self.seq += 1

    def saw_post(self, post: dict, comments: list[dict], edits: list[dict] | None = None) -> None:
        """글을 열어 봤다 → 그 글의 댓글·신고·공지·채택·수정을 읽음으로"""
        pid = str(post.get("id") or "")
        if not pid:
            return
        at = max([to_ms(post.get("created_at"))] + [to_ms(c.get("created_at")) for c in comments]
                 + [to_ms(e.get("created_at")) for e in (edits or [])])
        with _lock:
            st = load()
            changed = False
            if at > st["read"].get(pid, 0):
                st["read"][pid] = at
                changed = True
            if post.get("pinned") and pid not in st["nread"]:
                st["nread"][pid] = now_ms()
                changed = True
            if st["acc"] is not None:
                new = {c["id"] for c in comments if c.get("mine") and c.get("accepted")} - set(st["acc"])
                if new:
                    st["acc"] = sorted(set(st["acc"]) | new)
                    changed = True
            if changed:
                _save(_prune(st))
        if changed:
            self.recompute()

    def read_all(self) -> dict:
        """알림을 모두 읽음으로 (공지 강조는 그대로)"""
        with _lock:
            st = load()
            for it in self.items:
                if it["kind"] == "accepted":
                    st["acc"] = sorted(set(st["acc"] or []) | {it["cid"]})
                else:
                    st["read"][it["post_id"]] = max(st["read"].get(it["post_id"], 0), it["at"])
            _save(_prune(st))
        self.recompute()
        return self.state()

    def kick(self) -> None:
        self._wake.set()

    # ------------------------------------------------------------------ 윈도우 알림
    def _maybe_popup(self) -> None:
        """댓글·신고는 서버 시각으로(이미 띄운 것보다 늦은 것), 채택은 댓글 id로(아직 안 띄운 것) 새것을 가린다"""
        d = _load_all()
        last = _int(d.get("pop"))
        done = {str(x) for x in d.get("accpop") or []}
        new = [it for it in self.items if (it["cid"] not in done if it["kind"] == "accepted" else it["at"] > last)]
        if not new:
            return
        keep = {it["cid"] for it in self.items if it["kind"] == "accepted"}
        self._acc_seen = {k: v for k, v in self._acc_seen.items() if k in keep}
        _save(notify=False, pop=max([last] + [it["at"] for it in new if it["kind"] != "accepted"]),
              accpop=sorted(keep), accseen=self._acc_seen)
        if self.popup and settings.load().get("popup", True):
            try:
                self.popup(*popup_text(new))
            except Exception:  # noqa: BLE001 - 알림 창은 덤
                pass

    def _loop(self) -> None:
        self._wake.wait(8)  # 켜고 조금 뒤
        while True:
            self._wake.clear()
            try:
                self.poll(force=True)
            except Exception:  # noqa: BLE001
                pass
            try:
                self.check_alerts()
            except Exception:  # noqa: BLE001 - 월드·숙제 알림은 덤
                pass
            self._wake.wait(PERIOD)

    def check_alerts(self) -> None:
        """월드·숙제 알림 (alerts.py). 커뮤니티 설정과 상관없이, 윈도우 알림을 켜 둔 경우만"""
        if not self.popup or not settings.load().get("popup", True):
            return
        try:
            w = world.get()
        except Exception:  # noqa: BLE001
            w = None
        new = alerts.check(w if isinstance(w, dict) and w.get("ok") else None, chores.raw())
        if not new:
            return
        if len(new) == 1:
            title, text = new[0]["title"], new[0]["text"]
        else:
            title = f"새 알림 {len(new)}개"
            text = "\n".join(_snip(f"{it['title']} · {it['text']}", 80) for it in new[:3]) + ("\n…" if len(new) > 3 else "")
        try:
            self.popup(title[:63], text[:255])
        except Exception:  # noqa: BLE001 - 알림 창은 덤
            pass


_one: Notifier | None = None


def get() -> Notifier:
    global _one
    if _one is None:
        _one = Notifier()
    return _one
