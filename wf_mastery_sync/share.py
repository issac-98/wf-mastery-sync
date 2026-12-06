"""커뮤니티: 빌드(모딩·아케인·샤드) · 질문·답변 · 공략·팁 + 댓글 + 추천 + 관리자 — Supabase(PostgREST).

- 주소와 공개 키: data/share.json ({"url": "https://xxxx.supabase.co", "key": "sb_publishable_..."})
  공개 키는 원래 앱에 넣어 배포하는 값이다. 읽기는 누구나, 쓰기는 supabase/setup.sql 의 wf_ 함수로만 된다.
- 글쓴이 이름은 계정 연결·동기화한 워프레임 닉네임과 MR (직접 못 바꿈). 동기화 전에는 읽기만 된다.
- 로그인은 없다. 비밀값을 %APPDATA%\\wf-mastery-sync\\share.json 에 두고, 서버에는 그 해시만 저장해서
  '내 글'을 고치고 지울 때 확인한다. 관리자는 그 해시를 wf_admins 에 등록한 사람.
  - 처음엔 PC마다 무작위 비밀값 (이 PC 전용, mode="pc")
  - [여러 PC에서 쓰기]: 워프레임 계정 ID + 커뮤니티 비밀번호로 비밀값을 만든다 (PBKDF2, mode="account").
    서버의 wf_link 가 그 PC에서 쓴 글·댓글·추천·관리자 권한을 새 비밀값으로 옮긴다.
    다른 PC에서 같은 계정을 연결하고 같은 비밀번호를 넣으면 같은 비밀값 → 같은 사람.
    계정 ID만 쓰지 않는 까닭: ID를 아는 사람이 남의 글을 지우거나 관리자 행세를 할 수 있어서.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import __version__, net, paths

BOARDS = ("build", "qna", "tips", "bug", "give", "idea", "free")  # give = 나눔 (설정 v11~), idea = 건의함·free = 자유 (설정 v15~)
SLOTS = ("warframe", "primary", "secondary", "melee",
         "companion", "companion_weapon", "archwing", "archweapon", "archmelee")  # 동반자·아크: 서버 설정 v11부터
SLOT_GROUPS = {"pet": ("companion", "companion_weapon"), "arch": ("archwing", "archweapon", "archmelee")}  # 목록 '동반자'·'아크' 거르기
SHARD_COLORS = ("red", "yellow", "blue", "green", "purple", "orange")
MOD_SLOTS = ("aura", "stance", "exilus")          # + 일반 칸 0~7 (동반자는 0~9)
POLARITIES = ("mad", "vaz", "nar", "zen", "una", "pen", "umb", "any")
POST_COLS = ("id,created_at,updated_at,board,author,author_mr,author_id,is_admin,title,body,item_key,item_name,slot,"
             "mods,arcanes,shards,forma,link,likes,comment_count,pinned,solved")
POST_COLS_V4 = POST_COLS + ",image_count"  # 서버 설정 v4 (이미지)
POST_COLS_V5 = POST_COLS_V4 + ",file_count"  # 서버 설정 v5 (버그 신고 파일)
MAX_FILES, MAX_FILE_CHARS, MAX_FILES_TOTAL = 6, 600_000, 1_500_000
_FILE_NAME = re.compile(r'^[^/\\:*?"<>|]{1,100}$')
MAX_IMAGES, MAX_IMAGE_CHARS = 4, 700_000
_DATA_URL = re.compile(r"^data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/=]+)$")
_v4 = {"ok": True, "v5": True}  # 서버가 아직 v4·v5 가 아니면 이미지·파일 없이 동작
COMMENT_COLS = "id,post_id,created_at,author,author_mr,author_id,is_admin,body,accepted"
COMMENT_COLS_V18 = COMMENT_COLS + ",parent_id"  # 대댓글 (설정 v18)
EDIT_COLS = "id,post_id,created_at,editor,editor_mr,editor_id,by_admin,changes"  # 서버 설정 v10 (글 수정 기록)
_lock = threading.Lock()
_admin_cache: dict = {"at": 0.0, "admin": False, "secret": ""}


class ShareError(Exception):
    pass


# ---------------------------------------------------------------- 설정·내 정보

def config() -> tuple[str, str]:
    """(REST 주소, 공개 키). 테스트는 WFMS_SHARE_REST / WFMS_SHARE_KEY 로 바꾼다."""
    rest = os.environ.get("WFMS_SHARE_REST")
    key = os.environ.get("WFMS_SHARE_KEY")
    if rest is not None:
        return rest.rstrip("/"), key or ""
    try:
        d = json.loads((paths.DATA_DIR / "share.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", ""
    url = str(d.get("url", "")).strip().rstrip("/")
    return (url + "/rest/v1" if url else ""), str(d.get("key", "")).strip()


def enabled() -> bool:
    rest, key = config()
    return bool(rest) and (bool(key) or os.environ.get("WFMS_SHARE_REST") is not None)


def _id_file():
    return paths.user_dir() / "share.json"


def _write_identity(d: dict) -> None:
    f = _id_file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def _identity() -> dict:
    with _lock:
        try:
            d = json.loads(_id_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if not isinstance(d.get("secret"), str) or len(d["secret"]) < 32:
            d = {"secret": secrets.token_hex(32), "mode": "pc"}
            _write_identity(d)
        d.setdefault("mode", "pc")
        return d


def _key() -> str:
    return hashlib.sha256(_identity()["secret"].encode("utf-8")).hexdigest()


def my_id() -> str:
    return _key()[:16]


PW_MIN, PW_MAX = 6, 64
KDF_ROUNDS = 200_000


def _clean_pw(password: str) -> str:
    return unicodedata.normalize("NFC", str(password or "")).strip()


def account_secret(account_id: str, password: str) -> str:
    """워프레임 계정 ID + 커뮤니티 비밀번호 → 비밀값 (어느 PC에서 만들어도 같다)"""
    salt = "wf-mastery-sync/community/v1/" + str(account_id or "").strip().lower()
    return hashlib.pbkdf2_hmac("sha256", _clean_pw(password).encode("utf-8"), salt.encode("utf-8"), KDF_ROUNDS).hex()


def _account_id() -> str:
    from . import profile as prof
    return str(prof.load_state().get("account_id") or "").strip().lower()


def account_hash(account_id: str) -> str:
    """서버에 보내는 계정 표시 (계정 번호 자체는 보내지 않음). 계정 하나에 비밀번호 하나를 지키는 데 쓴다."""
    return hashlib.sha256(("wf-mastery-sync/account/v1/" + str(account_id or "").strip().lower()).encode("utf-8")).hexdigest()


def _my_account() -> str:
    """비밀번호를 정할 때의 계정 (그 뒤 다른 계정을 연결해도 비밀값은 그 계정 것)"""
    acc = _identity().get("account")
    if acc:
        return acc
    cur = _account_id()
    return account_hash(cur) if cur else ""


def _rpc_v7(name: str, args: dict):
    try:
        return _rpc(name, args)
    except ShareError as e:
        if "설정" in str(e) or name in str(e):
            raise ShareError("만든 사람이 새 setup.sql(v7)을 실행해야 합니다.") from e
        raise


def link_account(password: str) -> dict:
    """[여러 PC에서 쓰기] 이 PC의 글·댓글·추천·관리자 권한을 '계정 + 비밀번호'로 옮기고, 앞으로 그걸로 쓴다."""
    pw = _clean_pw(password)
    if len(pw) < PW_MIN:
        raise ShareError(f"비밀번호는 {PW_MIN}자 이상으로 정해 주세요.")
    if len(pw) > PW_MAX:
        raise ShareError(f"비밀번호는 {PW_MAX}자까지입니다.")
    acc = _account_id()
    if not acc:
        raise ShareError("컬렉션 탭에서 워프레임 계정을 먼저 연결해 주세요. (계정 + 비밀번호로 같은 사람인지 알아봅니다)")
    old = _identity()
    new = account_secret(acc, pw)
    a = author_info() or {}
    res = _rpc_v7("wf_link_account", {"p_old": old["secret"], "p_new": new, "p_account": account_hash(acc),
                                      "p_name": a.get("name") or ""}) or {}
    with _lock:
        _write_identity({**old, "secret": new, "mode": "account", "account": account_hash(acc)})
    _admin_cache.update(at=0.0, secret="")
    before = int(res.get("before_posts") or 0) + int(res.get("before_comments") or 0) + int(res.get("before_likes") or 0)
    return {"ok": True, "state": res.get("state", ""),
            "found": bool(before or res.get("before_admin")) or old["secret"] == new or res.get("state") == "same",
            "posts": int(res.get("posts") or 0), "comments": int(res.get("comments") or 0),
            "moved": int(res.get("moved_posts") or 0) + int(res.get("moved_comments") or 0),
            "admin": bool(res.get("admin")), "me": me()}


def unlink_account() -> dict:
    """이 PC에서 계정 연결 해제 (공용 PC 등). 서버의 글은 그대로, 이 PC는 새 '이 PC 전용' 비밀값으로."""
    with _lock:
        _write_identity({"secret": secrets.token_hex(32), "mode": "pc"})
    _admin_cache.update(at=0.0, secret="")
    return {"ok": True, "me": me()}


def list_accounts() -> list[dict]:
    """(관리자) 비밀번호를 정한 계정들 — 비밀번호 초기화용"""
    return _rpc_v7("wf_list_accounts", {"p_secret": _identity()["secret"]}) or []


def reset_account(account: str) -> bool:
    """(관리자) 그 계정의 비밀번호를 초기화. 다음에 그 사람이 새 비밀번호를 정하면 예전 글·체크가 그대로 이어진다."""
    if not re.fullmatch(r"[0-9a-f]{64}", str(account or "")):
        raise ShareError("계정 정보가 올바르지 않습니다.")
    return bool(_rpc_v7("wf_reset_account", {"p_secret": _identity()["secret"], "p_account": account}))


def clean_display_name(name: str) -> str:
    """워프레임 닉네임 끝의 플랫폼 표시(사용자 정의 영역 글자)나 제어 문자를 뺀다."""
    out = "".join(ch for ch in str(name or "") if unicodedata.category(ch) not in ("Co", "Cc", "Cf", "Cs"))
    return " ".join(out.split())[:40]


def author_info() -> dict | None:
    """계정 연결·동기화한 워프레임 닉네임과 MR. 없으면 None (읽기만 가능)."""
    from . import profile as prof
    st = prof.load_state()
    last = st.get("last_sync") or {}
    name = clean_display_name(last.get("name") or st.get("nickname") or "")
    if not name or not st.get("account_id"):
        return None
    try:
        mr = max(0, min(99, int(last.get("mr") or 0)))
    except (TypeError, ValueError):
        mr = 0
    return {"name": name, "mr": mr}


def _author() -> dict:
    a = author_info()
    if not a:
        raise ShareError("컬렉션 탭에서 계정을 연결하고 [동기화]를 한 번 하면 글을 쓸 수 있습니다. (글쓴이는 워프레임 닉네임으로 표시됩니다)")
    return a


def is_admin(force: bool = False) -> bool:
    secret = _identity()["secret"]
    if not force and _admin_cache["secret"] == secret and time.time() - _admin_cache["at"] < 300:
        return _admin_cache["admin"]
    try:
        res = _rpc("wf_whoami", {"p_secret": secret}) or {}
        admin = bool(res.get("admin"))
    except ShareError:
        admin = False
    _admin_cache.update(at=time.time(), admin=admin, secret=secret)
    return admin


def me() -> dict:
    return {"id": my_id(), "author": author_info(), "mode": _identity()["mode"]}


def is_owner() -> bool:
    """최고 관리자인지 (관리자를 지정·해제할 수 있는 사람, 설정 v14)"""
    try:
        return bool((_rpc("wf_whoami", {"p_secret": _identity()["secret"]}) or {}).get("owner"))
    except ShareError:
        return False


def _rpc_v14(name: str, args: dict):
    try:
        return _rpc(name, args)
    except ShareError as e:
        if "설정" in str(e) or name in str(e):
            raise ShareError("만든 사람이 새 setup.sql(v14)을 실행해야 합니다.") from e
        raise


def list_people() -> list[dict]:
    """(관리자) 글·댓글을 쓴 사람 + 비밀번호를 정한 계정: 이름, 글·댓글 수, 관리자인지, 태그"""
    return _rpc_v14("wf_list_people", {"p_secret": _identity()["secret"]}) or []


def _person_id(pid: str) -> str:
    pid = str(pid or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{16}", pid):
        raise ShareError("사람 정보가 올바르지 않습니다.")
    return pid


def set_admin(pid: str, on: bool) -> bool:
    """(최고 관리자) 관리자 지정·해제"""
    res = _rpc_v14("wf_set_admin", {"p_secret": _identity()["secret"], "p_id": _person_id(pid), "p_on": bool(on)})
    _admin_cache.update(at=0.0)
    return bool(res)


def set_tag(pid: str, tag: str, color: str = "blue") -> bool:
    """(관리자) 이름 옆 태그. 빈 태그 = 지우기"""
    tag = " ".join(str(tag or "").split())
    if len(tag) > 10:
        raise ShareError("태그는 10글자까지입니다.")
    if color not in TAG_COLORS:
        color = "blue"
    res = _rpc_v14("wf_set_tag", {"p_secret": _identity()["secret"], "p_id": _person_id(pid), "p_tag": tag, "p_color": color})
    _tags_cache.update(at=0.0)
    return bool(res)


def admin_sql() -> str:
    """관리자로 등록하는 한 줄 (Supabase SQL Editor 에서 주인이 실행)."""
    return f"select public.wf_make_admin('{_key()}');"


# ---------------------------------------------------------------- 요청

def _req(method: str, path: str, params: dict | None = None, body=None):
    rest, key = config()
    if not rest:
        raise ShareError("커뮤니티가 설정돼 있지 않습니다.")
    url = f"{rest}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params, safe=",.()*:")
    headers = {"Accept": "application/json", "User-Agent": f"wf-mastery-sync/{__version__}"}
    if key:
        headers["apikey"] = key
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with net.urlopen(req, timeout=15) as r:  # 설정된 https 주소 (인증서 방식 바꿔 가며, GET은 한 번 더)
            raw = r.read()
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8"))
            msg = err.get("message") or err.get("hint") or str(err)
        except (ValueError, OSError):
            msg = f"HTTP {e.code}"
        if e.code == 401:
            msg = "커뮤니티 서버 키가 맞지 않습니다. 만든 사람에게 알려 주세요."
        elif e.code == 403 or "permission denied" in msg.lower():
            msg = "커뮤니티 서버 권한 설정이 아직 안 되었습니다 (만든 사람이 setup.sql을 실행해야 합니다)."
        elif e.code == 404:
            msg = "커뮤니티 서버 설정이 아직 안 되었습니다 (만든 사람이 setup.sql을 실행해야 합니다)."
        raise ShareError(msg) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ShareError(f"커뮤니티 서버에 연결하지 못했습니다. {net.describe(e)}") from e
    if not raw:
        return None
    return json.loads(raw.decode("utf-8"))


def _rpc(name: str, args: dict):
    return _req("POST", f"rpc/{name}", body=args)


_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _uuid(s: str) -> str:
    s = str(s or "").strip().lower()
    if not _UUID.match(s):
        raise ShareError("잘못된 글 번호입니다.")
    return s


# ---------------------------------------------------------------- 입력 정리

def _clean_name(s, n=60) -> str:
    return " ".join(str(s or "").split())[:n]


RV_MAX = {"p": 4, "n": 2}
_RV_SLUG = re.compile(r"[a-z_/]{1,60}")


def _clean_riven(rv) -> dict | None:
    """리벤 추천 옵션 {p: [좋은 옵션], n: [괜찮은 마이너스]} — 마켓 옵션 slug. builds.js rvTidy 와 같게"""
    if not isinstance(rv, dict):
        return None
    seen, out = set(), {"p": [], "n": []}
    for side in ("p", "n"):
        for x in rv.get(side) if isinstance(rv.get(side), list) else []:
            if isinstance(x, str) and _RV_SLUG.fullmatch(x) and x not in seen and len(out[side]) < RV_MAX[side]:
                seen.add(x)
                out[side].append(x)
    return out if out["p"] or out["n"] else None


def clean_payload(p: dict, board: str = "build") -> dict:
    mods, arcanes, shards = [], [], []
    if board == "build":
        used: set = set()
        for m in (p.get("mods") or [])[:12]:
            name = _clean_name(m.get("n") if isinstance(m, dict) else m)
            if name:
                e = {"n": name}
                if isinstance(m, dict):
                    if m.get("r") not in (None, ""):
                        e["r"] = max(0, min(10, int(m["r"])))
                    slot = m.get("s")
                    if isinstance(slot, str) and slot.isdigit():
                        slot = int(slot)
                    if (slot in MOD_SLOTS or (isinstance(slot, int) and not isinstance(slot, bool) and 0 <= slot <= 9)) \
                            and slot not in used:
                        e["s"] = slot  # 게임의 몇 번째 칸인지 (오라·스탠스·엑실러스·일반 0~7, 동반자 0~9)
                        used.add(slot)
                        if m.get("sp") in POLARITIES:
                            e["sp"] = m["sp"]  # 그 칸의 극성 (포르마)
                    rv = _clean_riven(m.get("rv")) if name == "Riven Mod" else None
                    if rv:
                        e["rv"] = rv  # 리벤 추천 옵션 (2.24.0)
                mods.append(e)
        for a in (p.get("arcanes") or [])[:2]:
            name = _clean_name(a.get("n") if isinstance(a, dict) else a)
            if name:
                arcanes.append({"n": name})
        for s in (p.get("shards") or [])[:5]:
            if isinstance(s, dict) and s.get("c") in SHARD_COLORS:
                shards.append({"c": s["c"], "s": _clean_name(s.get("s"), 30), "t": bool(s.get("t"))})
    link = str(p.get("link") or "").strip()[:300]
    if link and not link.startswith("https://"):
        raise ShareError("링크는 https:// 로 시작하는 주소만 넣을 수 있습니다.")
    body = str(p.get("body") if p.get("body") is not None else p.get("description") or "")[:5000]
    out = {"title": _clean_name(p.get("title"), 80), "body": body, "mods": mods, "arcanes": arcanes, "shards": shards,
           "forma": max(0, min(99, int(p.get("forma") or 0))) if board == "build" else 0, "link": link}
    if not out["title"]:
        raise ShareError("제목을 넣어 주세요.")
    return out


# ---------------------------------------------------------------- 이미지

def clean_images(images) -> list[dict]:
    """화면에서 줄여 보낸 이미지 (data:image/jpeg;base64,...) → [{mime, data}]"""
    out = []
    for img in (images or [])[:MAX_IMAGES + 1]:
        m = _DATA_URL.match(str(img or "").strip())
        if not m:
            raise ShareError("이미지 형식이 올바르지 않습니다. JPG·PNG·WEBP만 넣을 수 있습니다.")
        if len(m.group(2)) > MAX_IMAGE_CHARS:
            raise ShareError("이미지가 너무 큽니다. 조금 작은 이미지로 넣어 주세요.")
        out.append({"mime": m.group(1), "data": m.group(2)})
    if len(out) > MAX_IMAGES:
        raise ShareError(f"이미지는 {MAX_IMAGES}장까지입니다.")
    return out


def set_images(post_id: str, images) -> int:
    imgs = clean_images(images)
    try:
        return int(_rpc("wf_set_images", {"p_id": _uuid(post_id), "p_secret": _identity()["secret"], "p_images": imgs}) or 0)
    except ShareError as e:
        if "설정" in str(e) or "wf_set_images" in str(e):
            raise ShareError("이미지를 올리려면 만든 사람이 새 setup.sql(v4)을 실행해야 합니다. 글은 올라갔습니다.") from e
        raise


def _posts_get(params: dict) -> list[dict]:
    """posts 읽기. 서버가 아직 v5(파일)·v4(이미지)가 아니면 예전 열로 다시 읽는다."""
    for flag, cols, col in (("v5", POST_COLS_V5, "file_count"), ("ok", POST_COLS_V4, "image_count")):
        if not _v4[flag]:
            continue
        try:
            return _req("GET", "posts", {**params, "select": cols}) or []
        except ShareError as e:
            if col not in str(e) and "image_count" not in str(e) and "설정" not in str(e):
                raise
            _v4[flag] = False
    return _req("GET", "posts", {**params, "select": POST_COLS}) or []


def clean_files(files) -> list[dict]:
    """[{name, data(글자)}] → [{name, mime, data}]"""
    out, total = [], 0
    for f in (files or [])[:MAX_FILES + 1]:
        name = str((f or {}).get("name", "")).strip()
        data = str((f or {}).get("data", ""))
        if not _FILE_NAME.match(name):
            raise ShareError("파일 이름이 올바르지 않습니다.")
        if len(data) > MAX_FILE_CHARS:
            raise ShareError(f"파일이 너무 큽니다: {name}")
        total += len(data)
        out.append({"name": name, "mime": "application/json" if name.lower().endswith(".json") else "text/plain", "data": data})
    if len(out) > MAX_FILES:
        raise ShareError(f"파일은 {MAX_FILES}개까지입니다.")
    if total > MAX_FILES_TOTAL:
        raise ShareError("파일이 모두 합쳐 너무 큽니다.")
    return out


def set_files(post_id: str, files) -> int:
    fs = clean_files(files)
    try:
        return int(_rpc("wf_set_files", {"p_id": _uuid(post_id), "p_secret": _identity()["secret"], "p_files": fs}) or 0)
    except ShareError as e:
        if "설정" in str(e) or "wf_set_files" in str(e):
            raise ShareError("파일을 올리려면 만든 사람이 새 setup.sql(v5)을 실행해야 합니다.") from e
        raise


# ---------------------------------------------------------------- 내 체크 저장 (여러 PC에서 쓰기 = 계정 + 비밀번호일 때만)

def data_enabled() -> bool:
    return enabled() and _identity()["mode"] == "account" and bool(_my_account())


def load_data() -> dict:
    """{rev, data} — 아직 없으면 rev 0, data None"""
    a = author_info() or {}
    return _rpc_v7("wf_load_data", {"p_secret": _identity()["secret"], "p_account": _my_account(),
                                    "p_name": a.get("name") or ""}) or {"rev": 0, "data": None}


def save_data(rev: int, data: dict) -> dict:
    """{ok, rev} — 그 사이 다른 PC가 먼저 저장했으면 {ok: False, rev, data}"""
    return _rpc_v7("wf_save_data", {"p_secret": _identity()["secret"], "p_account": _my_account(),
                                    "p_rev": int(rev), "p_data": data}) or {}


def register_login() -> str:
    """휴대폰 '게임 닉네임 + 비밀번호' 로그인용으로 이 계정의 닉네임 → 계정 번호를 서버에 등록 (설정 v12).
    ok / taken(다른 계정이 쓰는 닉네임) / skip(비밀번호를 정한 계정과 지금 연결한 계정이 다름 등) / old(v12 전 서버)"""
    acc = _account_id()
    if not acc or not data_enabled() or account_hash(acc) != _my_account():
        return "skip"
    name = (author_info() or {}).get("name") or ""
    try:
        ok = _rpc("wf_set_login", {"p_secret": _identity()["secret"], "p_account_id": acc, "p_name": name})
    except ShareError as e:
        if "wf_set_login" in str(e) or "설정" in str(e):
            return "old"
        raise
    return "ok" if ok else "taken"


# ---------------------------------------------------------------- 월드 상태 (휴대폰용 공용 칸)

def put_world(fetched_ms: int, data: dict) -> bool:
    """켜져 있는 PC가 받은 월드 상태를 올린다 (서버 것보다 새것일 때만 바뀜)"""
    try:
        return bool(_rpc("wf_put_world", {"p_secret": _identity()["secret"], "p_account": _my_account(),
                                          "p_fetched": int(fetched_ms), "p_data": data}))
    except ShareError as e:
        if "설정" in str(e) or "wf_put_world" in str(e):
            raise ShareError("만든 사람이 새 setup.sql(v9)을 실행해야 합니다.") from e
        raise


def get_world() -> dict:
    """{fetched_at, data}"""
    return _rpc("wf_get_world", {}) or {"fetched_at": 0, "data": None}


def get_files(post_id: str) -> list[dict]:
    """글에 붙은 파일 (내용까지)"""
    return _req("GET", "post_files", {"select": "idx,name,mime,data", "post_id": "eq." + _uuid(post_id),
                                      "order": "idx.asc"}) or []


# ---------------------------------------------------------------- 읽기

_Q_BAD = re.compile(r"[,()*:.\"'\\%]")


TAG_COLORS = ("blue", "green", "purple", "orange", "red", "pink", "gray")
_tags_cache: dict = {"at": 0.0, "map": {}}


def tags(force: bool = False) -> dict[str, dict]:
    """이름 옆 태그 {author_id: {tag, color}} — 5분 기억. 서버 설정 v14 전이면 빈 것."""
    if not force and time.time() - _tags_cache["at"] < 300:
        return _tags_cache["map"]
    try:
        rows = _req("GET", "wf_tags", {"select": "author_id,tag,color", "limit": "1000"}) or []
        m = {r["author_id"]: {"tag": r["tag"], "color": r.get("color") or "blue"} for r in rows if r.get("author_id") and r.get("tag")}
    except ShareError:
        m = _tags_cache["map"]
    _tags_cache.update(at=time.time(), map=m)
    return m


def _mark(rows: list[dict]) -> None:
    mid = my_id()
    tg = tags() if rows else {}
    for r in rows:
        r["mine"] = r.get("author_id") == mid
        t = tg.get(r.get("author_id") or "")
        if t:
            r["tag"], r["tag_color"] = t["tag"], t["color"]


def list_posts(board: str | None = None, item: str | None = None, slot: str | None = None, q: str | None = None,
               sort: str = "new", mine: bool = False, limit: int = 30, offset: int = 0,
               ids: list[str] | None = None, items: list[str] | None = None) -> dict:
    """ids = 이 글들만 (즐겨찾기, 최대 150개), items = 이 워프레임·무기들 글 (워프레임 + 익절 무기 빌드 같이 보기, 목록의 '익절 무기' 칸, 60개까지)"""
    order = "likes.desc,created_at.desc" if sort == "likes" else "created_at.desc"
    params = {"select": POST_COLS, "limit": str(max(1, min(60, limit)) + 1), "offset": str(max(0, offset)),
              "order": order if item or items or mine or ids is not None else "pinned.desc," + order}
    if ids is not None:
        ids = [i for i in ids if _UUID.match(i)][:150]
        if not ids:
            return {"posts": [], "more": False}
        params["id"] = f"in.({','.join(ids)})"
    if board in BOARDS:
        params["board"] = "eq." + board
    elif board == "-build":  # 커뮤니티 탭의 '전체' (빌드는 맨 위 '빌드' 탭에 따로)
        params["board"] = "neq.build"
    if items:
        keys = [k.strip().lower() for k in items if k and k.strip() and '"' not in k and "\\" not in k][:60]
        if not keys:
            return {"posts": [], "more": False}
        params["item_key"] = "in.(" + ",".join(f'"{k}"' for k in keys) + ")"
    elif item:
        params["item_key"] = "eq." + item.strip().lower()
    if slot in SLOTS:
        params["slot"] = "eq." + slot
    elif slot in SLOT_GROUPS:
        params["slot"] = f"in.({','.join(SLOT_GROUPS[slot])})"
    if mine:
        params["author_id"] = "eq." + my_id()
    words = _Q_BAD.sub(" ", q or "").split()
    if words:
        w = words[0][:30]
        params["or"] = f"(title.ilike.*{w}*,item_name.ilike.*{w}*,item_key.ilike.*{w}*,author.ilike.*{w}*,body.ilike.*{w}*)"
    rows = _posts_get(params)
    more = len(rows) > limit
    rows = rows[:limit]
    liked = liked_ids([r["id"] for r in rows])
    _mark(rows)
    for r in rows:
        r["liked"] = r["id"] in liked
        if r["board"] != "build":
            r["body"] = r["body"][:200]  # 목록에서는 앞부분만
    return {"posts": rows, "more": more}


_TAG_NAME = re.compile(r"[0-9A-Za-z가-힣_.\-]{2,24}")  # notify.py TAG_CH 와 같은 글자
_tag_cache: dict = {"at": 0.0, "names": None}


def tag_people() -> list[str]:
    """글쓰기의 '@' 사람 고르기: 최근에 글·댓글을 쓴 사람들 (사람마다 가장 최근 이름, 나는 빼고). 5분 기억"""
    if _tag_cache["names"] is not None and time.time() - _tag_cache["at"] < 300:
        return _tag_cache["names"]
    rows = (_req("GET", "posts", {"select": "author,author_id,created_at", "order": "created_at.desc", "limit": "300"}) or [])         + (_req("GET", "post_comments", {"select": "author,author_id,created_at", "order": "created_at.desc", "limit": "500"}) or [])
    rows.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    me, seen, out = my_id(), set(), []
    for r in rows:
        aid, n = r.get("author_id") or "", str(r.get("author") or "").strip()
        if aid in seen or aid == me:
            continue
        seen.add(aid)
        if _TAG_NAME.fullmatch(n) and n.lower() not in {x.lower() for x in out}:
            out.append(n)
    _tag_cache.update(at=time.time(), names=out)
    return out


def liked_ids(ids: list[str]) -> set[str]:
    ids = [i for i in ids if _UUID.match(i)]
    if not ids:
        return set()
    rows = _req("GET", "post_likes", {"select": "post_id", "voter_id": "eq." + my_id(),
                                       "post_id": f"in.({','.join(ids)})"}) or []
    return {r["post_id"] for r in rows}


def get_post(post_id: str) -> dict:
    post_id = _uuid(post_id)
    rows = _posts_get({"id": "eq." + post_id})
    if not rows:
        raise ShareError("지워진 글입니다.")
    p = rows[0]
    p["images"], p["files"] = [], []
    if p.get("file_count"):
        try:
            p["files"] = _req("GET", "post_files", {"select": "idx,name,mime", "post_id": "eq." + post_id, "order": "idx.asc"}) or []
        except ShareError:
            pass
    if p.get("image_count"):
        try:
            imgs = _req("GET", "post_images", {"select": "idx,mime,data", "post_id": "eq." + post_id, "order": "idx.asc"}) or []
        except ShareError:  # 이미지를 못 읽어도 글은 보이게
            imgs = []
        p["images"] = [f"data:{i['mime']};base64,{i['data']}" for i in imgs if i.get("mime") and i.get("data")]
    _mark([p])
    p["liked"] = post_id in liked_ids([post_id])
    cq = {"post_id": "eq." + post_id, "order": "created_at.asc", "limit": "500"}
    try:
        comments = _req("GET", "post_comments", {**cq, "select": COMMENT_COLS_V18}) or []
    except ShareError as e:  # v18 전 서버: parent_id 열이 없음 → 답글 없이
        if "parent_id" not in str(e) and "설정" not in str(e):
            raise
        comments = _req("GET", "post_comments", {**cq, "select": COMMENT_COLS}) or []
    _mark(comments)
    p["pairs"] = pairs(post_id) if p.get("board") == "build" else []
    try:  # 수정 기록 (서버 설정 v10 전이면 없음)
        edits = _req("GET", "post_edits", {"select": EDIT_COLS, "post_id": "eq." + post_id,
                                           "order": "created_at.asc", "limit": "50"}) or []
    except ShareError:
        edits = []
    return {"post": p, "comments": comments, "edits": edits}


PAIR_MAX = 8


def pairs(post_id: str) -> list[dict] | None:
    """같이 쓰는 빌드 (설정 v17 post_pairs: 한 쌍에 한 줄, 양쪽 글에 다 보임). 추천순. v17 전 서버면 None"""
    post_id = _uuid(post_id)
    try:
        rows = _req("GET", "post_pairs", {"select": "a,b", "or": f"(a.eq.{post_id},b.eq.{post_id})", "limit": "50"}) or []
    except ShareError:
        return None
    ids = list(dict.fromkeys(r["b"] if r["a"] == post_id else r["a"] for r in rows))
    if not ids:
        return []
    posts = _posts_get({"id": f"in.({','.join(ids)})", "order": "likes.desc,created_at.desc"})
    _mark(posts)
    liked = liked_ids([x["id"] for x in posts])
    for x in posts:
        x["liked"] = x["id"] in liked
    return posts


def set_pair(a: str, b: str, on: bool) -> bool:
    """빌드 글 두 개를 같이 쓰기로 잇기·끊기 (둘 중 하나는 내 글, 관리자는 아무 글이나)"""
    try:
        return bool(_rpc("wf_pair_posts", {"p_secret": _identity()["secret"], "p_a": _uuid(a), "p_b": _uuid(b), "p_on": bool(on)}))
    except ShareError as e:
        if "설정이 아직" in str(e) or "wf_pair_posts" in str(e):
            raise ShareError("만든 사람이 새 setup.sql(v17)을 실행해야 합니다.") from e
        raise


# ---------------------------------------------------------------- 쓰기

def create(board: str, payload: dict, item_key: str = "", item_name: str = "", slot: str = "") -> str:
    if board not in BOARDS:
        raise ShareError("알 수 없는 게시판입니다.")
    if slot and slot not in SLOTS:
        raise ShareError("알 수 없는 종류입니다.")
    if board == "build" and not (item_key and slot):
        raise ShareError("빌드는 워프레임이나 무기를 골라야 합니다.")
    p = clean_payload(payload, board)
    if slot != "warframe":
        p["shards"] = []
    a = _author()
    return _rpc("wf_create_post", {
        "p_secret": _identity()["secret"], "p_author": a["name"], "p_mr": a["mr"], "p_board": board,
        "p_title": p["title"], "p_body": p["body"], "p_item_key": (item_key or "").strip().lower(),
        "p_item_name": _clean_name(item_name, 80), "p_slot": slot or "", "p_mods": p["mods"], "p_arcanes": p["arcanes"],
        "p_shards": p["shards"], "p_forma": p["forma"], "p_link": p["link"]})


def update(post_id: str, payload: dict, board: str = "build", slot: str | None = None, images: bool = False) -> None:
    """글 고치기. 서버 설정 v10의 wf_edit_post: 글쓴이 또는 관리자(남의 글이면 글쓴이 이름은 그대로, 수정 기록·알림).
    v10 전 서버면 예전 wf_update_post (내 글만). images = 이번에 사진도 바꿈 (수정 기록에 '사진')."""
    p = clean_payload(payload, board)
    if slot != "warframe":
        p["shards"] = []
    a = _author()
    args = {"p_id": _uuid(post_id), "p_secret": _identity()["secret"], "p_author": a["name"],
            "p_mr": a["mr"], "p_title": p["title"], "p_body": p["body"], "p_mods": p["mods"],
            "p_arcanes": p["arcanes"], "p_shards": p["shards"], "p_forma": p["forma"], "p_link": p["link"]}
    try:
        _rpc("wf_edit_post", {**args, "p_images": bool(images)})
    except ShareError as e:
        if "설정이 아직" not in str(e) and "wf_edit_post" not in str(e):
            raise
        _rpc("wf_update_post", args)


def delete(post_id: str) -> None:
    _rpc("wf_delete_post", {"p_id": _uuid(post_id), "p_secret": _identity()["secret"]})


def add_comment(post_id: str, body: str, parent: str | None = None) -> str:
    """댓글 쓰기. parent = 답글을 다는 댓글 (설정 v18 wf_add_reply, 답글에 달면 서버가 맨 위 댓글 아래로)"""
    body = str(body or "").strip()
    if not body:
        raise ShareError("댓글 내용을 넣어 주세요.")
    a = _author()
    args = {"p_post_id": _uuid(post_id), "p_secret": _identity()["secret"], "p_author": a["name"], "p_mr": a["mr"], "p_body": body[:2000]}
    if not parent:
        return _rpc("wf_add_comment", args)
    try:
        return _rpc("wf_add_reply", {**args, "p_parent": _uuid(parent)})
    except ShareError as e:
        if "설정이 아직" in str(e) or "wf_add_reply" in str(e):
            raise ShareError("만든 사람이 새 setup.sql(v18)을 실행해야 답글을 달 수 있습니다.") from e
        raise


def delete_comment(comment_id: str) -> None:
    _rpc("wf_delete_comment", {"p_id": _uuid(comment_id), "p_secret": _identity()["secret"]})


def toggle_like(post_id: str) -> dict:
    _author()  # 추천도 계정 연결한 사람만
    return _rpc("wf_toggle_like", {"p_post_id": _uuid(post_id), "p_secret": _identity()["secret"]})


def set_pinned(post_id: str, on: bool) -> None:
    _rpc("wf_set_pinned", {"p_id": _uuid(post_id), "p_secret": _identity()["secret"], "p_on": bool(on)})


def set_solved(post_id: str, on: bool, comment_id: str | None = None) -> None:
    _rpc("wf_set_solved", {"p_id": _uuid(post_id), "p_secret": _identity()["secret"], "p_on": bool(on),
                           "p_comment_id": _uuid(comment_id) if comment_id else None})


# ---------------------------------------------------------------- 모드 목록 (편집 화면용)

_mods: dict | None = None


def mod_data() -> dict:
    global _mods
    if _mods is None:
        _mods = json.loads((paths.DATA_DIR / "mods.json").read_text(encoding="utf-8"))
        # 리벤 모드: 무기마다 옵션·수용량이 달라서 하나로 (수용량은 대략: 기본 10 + 랭크 8)
        _mods["mods"].append({"n": "Riven Mod", "k": "리벤 모드", "g": "riven", "r": "riven", "p": "", "m": 8, "d": 10,
                              "s": "무기마다 옵션이 다른 리벤 모드 (수용량은 대략 18로 계산합니다)"})
        try:  # 리벤 추천 옵션 고르기 (2.24.0)
            _mods["rivenAttrs"] = json.loads((paths.DATA_DIR / "riven_attrs.json").read_text(encoding="utf-8"))["attrs"]
        except (OSError, ValueError, KeyError):
            _mods["rivenAttrs"] = {}
    return _mods


# ---------------------------------------------------------------- 컬렉션 통계 (설정 v19 wf_collections, stats.py)
def _v19(name: str, args: dict):
    try:
        return _rpc(name, args)
    except ShareError as e:
        if "설정이 아직" in str(e) or name in str(e):
            raise ShareError("만든 사람이 새 setup.sql(v19)을 실행해야 합니다.") from e
        raise


def put_collection(name: str, mr: int, at: int, done: list[str]) -> str:
    """마스터 완료 목록 올리기 → ok / old(서버에 더 나중 것) / hidden(공개를 끔) / nov19(v19 전 서버)"""
    try:
        return str(_v19("wf_put_collection", {"p_secret": _identity()["secret"], "p_name": name, "p_mr": int(mr or 0),
                                               "p_at": int(at), "p_done": list(done)[:3000]}))
    except ShareError as e:
        if "v19" in str(e):
            return "nov19"
        raise


def set_collection_public(on: bool) -> bool:
    return bool(_v19("wf_set_collection_public", {"p_secret": _identity()["secret"], "p_on": bool(on)}))


def collection_state() -> dict | None:
    """{public, at} — v19 전 서버면 None"""
    try:
        return _v19("wf_collection_state", {"p_secret": _identity()["secret"]})
    except ShareError as e:
        if "v19" in str(e):
            return None
        raise


def list_collections() -> list[dict] | None:
    """공개한 사람들 [{id, name, mr, at, done}] — v19 전 서버면 None"""
    try:
        return _v19("wf_list_collections", {}) or []
    except ShareError as e:
        if "v19" in str(e):
            return None
        raise
