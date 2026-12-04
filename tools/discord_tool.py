"""디스코드 봇 도구 (만든 사람 PC에서 가끔 한 번씩)

사용법 (프로젝트 폴더에서):
  .venv\\Scripts\\python.exe tools\\discord_tool.py commands   봇이 들어간 서버에 /빌드 · /다운로드 명령어 등록 (바로 보임)
  .venv\\Scripts\\python.exe tools\\discord_tool.py import     예전 '~빌드' 글을 커뮤니티 빌드 글로 가져오기

- 봇 토큰은 실행할 때 직접 입력 (화면에 안 보이고, 어디에도 저장하지 않음). 개발자 페이지 → Bot → Reset Token 으로 받음.
- 가져오기는 이 PC 프로그램의 계정(커뮤니티 글쓴이)으로 올린다. 설명 끝에 '디스코드 원글: 누구, 날짜', 참고 링크는 원래 메시지.
  올린 메시지는 %APPDATA%\\wf-mastery-sync\\discord_imported.json 에 적어 두어 두 번 올리지 않음.
  서버가 하루에 글 30개까지만 받으니, 많으면 다음 날 다시 실행하면 이어서 올림.
"""
from __future__ import annotations

import base64
import getpass
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wf_mastery_sync import net, paths, share  # noqa: E402
from wf_mastery_sync.modscan import ALL_BUILD_SLOTS, find_item, norm  # noqa: E402

API = "https://discord.com/api/v10"
APP_ID = "1577176576003539066"  # 디스코드 앱 ID (공개)
UA = "DiscordBot (https://github.com/issac-98/wf-mastery-sync, 1.0)"
TEXT, ANNOUNCE, FORUM = 0, 5, 15  # 일반 채널 · 공지 채널 · 포럼
DONE_FILE = paths.user_dir() / "discord_imported.json"


class Discord:
    def __init__(self, token: str):
        self.h = {"Authorization": f"Bot {token}", "User-Agent": UA}

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        for _ in range(5):
            req = urllib.request.Request(API + path, data=data, method=method,
                                         headers={**self.h, **({"Content-Type": "application/json"} if data else {})})
            try:
                with net.urlopen(req, timeout=20) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                if e.code == 429:  # 너무 자주 → 기다렸다 다시
                    wait = float(json.loads(e.read() or b"{}").get("retry_after", 1))
                    time.sleep(wait + 0.2)
                    continue
                if e.code == 401:
                    sys.exit("봇 토큰이 맞지 않습니다. 개발자 페이지 → Bot → Reset Token 으로 새로 받아서 넣어 주세요.")
                if e.code == 403:
                    raise PermissionError(path) from e
                raise RuntimeError(f"디스코드 오류 {e.code}: {e.read()[:200]!r}") from e
        raise RuntimeError("디스코드가 계속 '잠시 뒤에'라고 합니다. 조금 있다가 다시 해 주세요.")

    def get(self, path: str):
        return self.call("GET", path)


def token() -> str:
    t = getpass.getpass("봇 토큰 (붙여 넣어도 화면에 안 보입니다. 넣고 Enter): ")
    # 어떤 터미널은 붙여 넣을 때 보이지 않는 글자(ESC[200~ … ESC[201~ 등)를 붙인다 → 토큰 글자만 남김
    t = re.sub(r"\x1b\[[0-9;]*[~A-Za-z]", "", t)
    t = re.sub(r"[^A-Za-z0-9._-]", "", t)
    if t.lower().startswith("bot"):  # 'Bot ' 까지 같이 복사한 경우
        t = t[3:]
    if len(t) < 50:
        sys.exit("토큰이 너무 짧습니다. 개발자 페이지 → Bot → Reset Token 으로 받은 긴 글자를 그대로 넣어 주세요.")
    return t


def pick(prompt: str, n: int) -> int:
    while True:
        s = input(prompt).strip()
        if s.isdigit() and 1 <= int(s) <= n:
            return int(s) - 1
        print(f"1 ~ {n} 사이 번호를 넣어 주세요.")


# ---------------------------------------------------------------- /빌드 명령어 등록
COMMAND = {
    "name": "빌드", "type": 1,
    "description": "워프레임 도우미 커뮤니티의 빌드를 찾습니다",
    "options": [{"type": 3, "name": "이름", "description": "워프레임·무기 이름 (예: 세바고스, 쿠바 브라모)",
                 "required": True, "autocomplete": True}],
}
DOWNLOAD = {"name": "다운로드", "type": 1, "description": "워프레임 도우미 PC 프로그램·안드로이드 앱 받는 링크를 알려 줍니다"}
WORLD = {
    "name": "월드", "type": 1, "description": "지금 중재·출격·집정관 사냥·얼럿·바로 키티어·균열을 보여 줍니다",
    "options": [{"type": 3, "name": "보기", "description": "무엇을 볼지 (안 고르면 요약)", "required": False,
                 "choices": [{"name": "요약", "value": "all"}, {"name": "균열 전체", "value": "fissures"}]}],
}
COMMANDS = [COMMAND, DOWNLOAD, WORLD]


def cmd_commands(d: Discord) -> None:
    guilds = d.get("/users/@me/guilds") or []
    if not guilds:
        sys.exit("봇이 들어간 서버가 없습니다. 초대 링크로 먼저 서버에 넣어 주세요.")
    for g in guilds:  # 서버마다 등록하면 바로 보임 (전체 등록은 퍼지는 데 시간이 걸림)
        r = d.call("PUT", f"/applications/{APP_ID}/guilds/{g['id']}/commands", COMMANDS)
        print(f"등록함: {g['name']} → " + ", ".join("/" + c["name"] for c in r))
    print("\n디스코드에서 /빌드 · /다운로드 · /월드 를 쳐 보세요. (안 보이면 디스코드를 껐다 켜기)")


# ---------------------------------------------------------------- 예전 '~빌드' 글 가져오기
def channels(d: Discord) -> list[dict]:
    out = []
    for g in d.get("/users/@me/guilds") or []:
        for c in d.get(f"/guilds/{g['id']}/channels") or []:
            if c.get("type") in (TEXT, ANNOUNCE, FORUM):
                out.append({**c, "guild": g["name"], "guild_id": g["id"]})
    return out


def text_messages(d: Discord, ch: str) -> list[dict]:
    msgs, before = [], None
    while True:
        page = d.get(f"/channels/{ch}/messages?limit=100" + (f"&before={before}" if before else "")) or []
        msgs += page
        if len(page) < 100:
            return msgs
        before = page[-1]["id"]
        print(f"  … {len(msgs)}개 읽음")


def forum_posts(d: Discord, forum: dict) -> list[dict]:
    """포럼 채널: 글(스레드)마다 첫 메시지 + 스레드 제목"""
    threads = [t for t in (d.get(f"/guilds/{forum['guild_id']}/threads/active") or {}).get("threads", [])
               if t.get("parent_id") == forum["id"]]
    before = None
    while True:
        q = f"/channels/{forum['id']}/threads/archived/public?limit=100" + (f"&before={before}" if before else "")
        r = d.get(q) or {}
        threads += r.get("threads", [])
        if not r.get("has_more") or not r.get("threads"):
            break
        before = r["threads"][-1]["thread_metadata"]["archive_timestamp"]
    out = []
    for t in threads:
        try:
            m = d.get(f"/channels/{t['id']}/messages/{t['id']}")  # 스레드의 첫 메시지 id = 스레드 id
        except (RuntimeError, PermissionError):
            continue
        m["_title"] = t.get("name", "")
        out.append(m)
    return out


def find_exalted(text: str, frame: dict | None) -> dict | None:
    """익절 무기: 이름이 적혀 있거나('섀도우 클로'), '익절'과 워프레임 이름이 같이 있으면('단테 익절 무기') 그 워프레임의 것.
    모드를 끼는 것(group 있음)만. 글의 slot 은 모드 종류(PC builds.js 와 같음)."""
    from wf_mastery_sync.library import load_exalted
    n, prime = norm(text), "프라임" in text or "prime" in text.lower()
    ok = [e for e in load_exalted() if e.get("group")]
    hits = sorted((e for e in ok if norm(e["ko"]) in n), key=lambda e: -len(norm(e["ko"])))
    if frame:  # 다른 워프레임 글의 '섀도우 클로'(예: 애쉬 4번)는 익절 무기로 보지 않음
        hits = [e for e in hits if e["frame"].lower() == frame["en"].lower()]
    if not hits and frame and ("익절" in text or "무기" in text):  # "힐드린 무기 모딩"
        hits = [e for e in ok if e["frame"].lower() == frame["en"].lower() and (e["variant"] == "프라임") == prime] \
            or [e for e in ok if e["frame"].lower() == frame["en"].lower()]
    if not hits:
        return None
    e = hits[0]
    return {"en": e["en"], "ko": e["ko"], "slot": e["group"]}


def find_build_item(text: str) -> dict | None:
    """워프레임·무기·동반자·아크 + 익절 무기. 글의 slot: 아크 근접은 archmelee (모드가 달라서)"""
    it = find_item(text, ALL_BUILD_SLOTS)
    fr = it if it and it["slot"] == "warframe" else None
    ex = find_exalted(text, fr)
    if ex:
        return ex
    if it and it["slot"] == "archweapon" and it.get("wtype") == "아크 근접":
        it = {**it, "slot": "archmelee"}
    return it


def candidate(m: dict, guild_id: str, channel_id: str) -> dict | None:
    content = str(m.get("content") or "").strip()
    title = (m.get("_title") or content.splitlines()[0] if content or m.get("_title") else "").strip()
    imgs = [a["url"] for a in m.get("attachments") or [] if str(a.get("content_type", "")).startswith("image/")]
    imgs += [e["image"]["url"] for e in m.get("embeds") or [] if (e.get("image") or {}).get("url")]
    it = find_build_item(title) or find_build_item(content[:200])
    # '빌드'라는 말이 있거나, 사진 + 워프레임·무기 이름만 있는 글 (공지방처럼 '세바고스' + 사진)
    if "빌드" not in title and "빌드" not in content[:80] and not (imgs and it):
        return None
    body = content if m.get("_title") else "\n".join(content.splitlines()[1:]).strip()
    if it and not m.get("_title") and norm(title) == norm(it.get("ko") or it["en"]):  # 이름만 적힌 글 → 제목 'xx 빌드'
        title = f"{it.get('ko') or it['en']} 빌드"
    when = str(m.get("timestamp", ""))[:10]
    who = (m.get("author") or {}).get("global_name") or (m.get("author") or {}).get("username") or "?"
    return {"id": m["id"], "title": re.sub(r"\s+", " ", title)[:80] or "디스코드 빌드", "body": body, "who": who, "when": when,
            "imgs": imgs[:4], "item": it, "link": f"https://discord.com/channels/{guild_id}/{channel_id}/{m['id']}"}


def image_data_url(url: str) -> str | None:
    from PIL import Image
    from wf_mastery_sync.modscan import jpeg_data_url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with net.urlopen(req, timeout=30) as r:
            return jpeg_data_url(Image.open(io.BytesIO(r.read())))
    except Exception:  # noqa: BLE001 - 사진 하나 못 받아도 글은 올림
        return None


def parse_range(s: str, n: int) -> list[int]:
    if s.strip().lower() in ("all", "전부", "모두"):
        return list(range(n))
    out = []
    for part in s.replace(" ", "").split(","):
        if re.fullmatch(r"\d+-\d+", part):
            a, b = map(int, part.split("-"))
            out += range(a - 1, min(b, n))
        elif part.isdigit() and 1 <= int(part) <= n:
            out.append(int(part) - 1)
    return sorted(set(out))


def cmd_import(d: Discord) -> None:
    if not share.author_info():
        sys.exit("이 PC 프로그램에서 계정 연결·동기화를 한 번 해야 글을 올릴 수 있습니다 (글쓴이 이름이 필요합니다).")
    chs = channels(d)
    if not chs:
        sys.exit("봇이 볼 수 있는 채널이 없습니다. 서버 설정에서 봇에게 그 채널 '채널 보기'·'메시지 기록 보기'를 허용해 주세요.")
    for i, c in enumerate(chs, 1):
        print(f"{i:3}. [{c['guild']}] #{c['name']}{' (포럼)' if c['type'] == FORUM else ' (공지)' if c['type'] == ANNOUNCE else ''}")
    ch = chs[pick("빌드가 올라와 있는 채널 번호: ", len(chs))]
    print("읽는 중…")
    try:
        msgs = forum_posts(d, ch) if ch["type"] == FORUM else text_messages(d, ch["id"])
    except PermissionError:
        sys.exit("그 채널을 읽을 권한이 없습니다. 채널 설정 → 권한에서 봇에게 '채널 보기'·'메시지 기록 보기'를 허용해 주세요.")
    done = set(json.loads(DONE_FILE.read_text(encoding="utf-8"))) if DONE_FILE.exists() else set()
    cands = [c for m in msgs if (c := candidate(m, ch["guild_id"], ch["id"])) and c["id"] not in done]
    cands.sort(key=lambda c: c["id"])  # 오래된 것부터
    if not cands:
        print(f"메시지 {len(msgs)}개 중 새로 가져올 '빌드' 글이 없습니다. (이미 가져온 것 {len(done)}개)")
        return
    print(f"\n메시지 {len(msgs)}개 중 빌드 글 {len(cands)}개 (이미 가져온 것 {len(done)}개는 뺌)\n")
    for i, c in enumerate(cands, 1):
        it = c["item"]
        print(f"{i:3}. {c['when']} {c['who']:<14} {('→ ' + it['ko']) if it else '→ (이름 못 찾음)':<18} 사진 {len(c['imgs'])}  {c['title'][:40]}")
    print("\n'이름 못 찾음'은 워프레임·무기를 정해야 올릴 수 있습니다. 예: 3=세바고스")
    while True:
        s = input("올릴 번호 (예: all · 1-10 · 2,5,7 · 3=세바고스 · 그만은 Enter): ").strip()
        if not s:
            return
        m = re.fullmatch(r"(\d+)\s*=\s*(.+)", s)
        if m and 1 <= int(m.group(1)) <= len(cands):
            it = find_build_item(m.group(2))
            cands[int(m.group(1)) - 1]["item"] = it
            print(f"  {m.group(1)}번 → {it['ko'] if it else '못 찾음 (다른 이름으로 해 보세요)'}")
            continue
        sel = [cands[i] for i in parse_range(s, len(cands))]
        miss = [c for c in sel if not c["item"]]
        if miss:
            print(f"  이름을 못 찾은 글이 있습니다: {', '.join(str(cands.index(c) + 1) for c in miss)}번 — 먼저 '번호=이름'으로 정하거나 빼 주세요.")
            continue
        if sel and input(f"{len(sel)}개를 커뮤니티 빌드 글로 올리시겠습니까? (y/n): ").strip().lower() == "y":
            break
    up = 0
    for c in sel:
        it = c["item"]
        body = (c["body"] + "\n\n" if c["body"] else "") + f"디스코드 원글: {c['who']} ({c['when']})"
        try:
            pid = share.create("build", {"title": c["title"], "body": body[:5000], "link": c["link"]},
                               it["en"].strip().lower(), it.get("ko") or it["en"], it["slot"])
        except share.ShareError as e:
            print(f"  멈춤: {e}")
            if "30개" in str(e):
                print("  서버가 하루에 30개까지만 받습니다. 내일 다시 실행하면 이어서 올립니다.")
            break
        imgs = [u for u in (image_data_url(x) for x in c["imgs"]) if u]
        if imgs:
            try:
                share.set_images(pid, imgs)
            except share.ShareError as e:
                print(f"  사진은 못 올림 ({c['title']}): {e}")
        done.add(c["id"])
        DONE_FILE.write_text(json.dumps(sorted(done)), encoding="utf-8")
        up += 1
        print(f"  올림 {up}/{len(sel)}: {c['title']} (사진 {len(imgs)})")
        time.sleep(0.5)
    print(f"\n끝! {up}개 올렸습니다. PC·휴대폰 커뮤니티에서 확인해 보세요.")


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("commands", "import"):
        sys.exit(__doc__)
    d = Discord(token())
    me = d.get("/users/@me")
    print(f"봇: {me.get('username')}\n")
    {"commands": cmd_commands, "import": cmd_import}[sys.argv[1]](d)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n그만뒀습니다.")
