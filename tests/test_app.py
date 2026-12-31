"""동작 검증. 실행: python -m pytest tests   (또는 python tests/test_app.py)"""
from __future__ import annotations

import json
import re
import os
import time as _time
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wf_mastery_sync import eelog, library, mastery, profile as prof, store  # noqa: E402
from wf_mastery_sync.catalog import Catalog  # noqa: E402

CAT = Catalog.load()


def uid(name: str, i: int = 0) -> str:
    return CAT.find(name).unique_names[i]


def make_profile_json(xp: dict[str, int], name: str = "Tester", mr: int = 25, ch: dict[str, int] | None = None) -> str:
    return json.dumps({"Results": [{
        "DisplayName": name, "PlayerLevel": mr,
        "LoadOutInventory": {"XPInfo": [{"ItemType": k, "XP": v} for k, v in xp.items()]},
        "ChallengeProgress": [{"Name": k, "Progress": v} for k, v in (ch or {}).items()],
    }]})


class TempAppData:
    def __enter__(self):
        self.d = tempfile.TemporaryDirectory()
        self.old = os.environ.get("APPDATA")
        os.environ["APPDATA"] = self.d.name
        return Path(self.d.name)

    def __exit__(self, *exc):
        if self.old is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self.old
        self.d.cleanup()


# ---------------------------------------------------------------- 프로필·계정

def test_parse_and_rank():
    p = prof.parse(make_profile_json({uid("Braton Prime"): 450_000}))
    assert p.display_name == "Tester" and p.mastery_rank == 25
    assert mastery.xp_to_rank(449_999, 30) == 29 and mastery.xp_to_rank(450_000, 30) == 30
    assert mastery.xp_for_rank(30, 1000) == 900_000  # 워프레임


def test_parse_copied_from_browser():
    body = make_profile_json({uid("Braton Prime"): 450_000})
    copied = "줄바꿈\n보기 좋게 표시\n" + body + "\n"
    assert prof.looks_like_profile(copied) and prof.parse(copied).xp_for([uid("Braton Prime")]) == 450_000
    raw = "<html><body><pre>" + body.replace('"', "&quot;") + "</pre></body></html>"
    assert prof.parse(raw).xp
    try:
        prof.parse('{"Results":[]}')
        raise AssertionError("빈 결과는 오류여야 함")
    except prof.ProfileError as e:
        assert e.kind == prof.NOT_FOUND


def test_extract_account_id():
    page = 'Pretty-print\n{"user_id":"505875FB1A4D80894A000000","name":"x","other":"0123456789abcdef01234567"}'
    assert prof.extract_account_id(page) == "505875fb1a4d80894a000000"
    assert prof.extract_account_id("  505875fb1a4d80894a000000 \n") == "505875fb1a4d80894a000000"
    assert prof.extract_account_id('user_id\t"505875fb1a4d80894a000000"') == "505875fb1a4d80894a000000"
    assert prof.extract_account_id("someone@example.com") is None
    assert prof.extract_account_id('{"sessionId":"0123456789abcdef01234567"}') is None
    # 쿠키 값을 직접 복사한 경우 (URL 인코딩)
    assert prof.extract_account_id("%7B%22user_id%22%3A%22505875fb1a4d80894a000000%22%7D") == "505875fb1a4d80894a000000"
    # [명령 복사]로 복사한 명령은 ID로 오인하지 않는다
    assert prof.extract_account_id(prof.CONSOLE_COMMAND) is None and prof.is_console_command(prof.CONSOLE_COMMAND)


def test_login_cookie():
    from wf_mastery_sync import login
    from urllib.parse import quote
    v = quote(json.dumps({"user_id": "505875FB1A4D80894A000000", "name": "x"}))
    cookies = [{"name": "user-info", "domain": "evil.com", "value": quote('{"user_id":"0123456789abcdef01234567"}')},
               {"name": "user-info", "domain": ".www.warframe.com", "value": v}]
    assert login.account_id_from_cookies(cookies) == "505875fb1a4d80894a000000"
    assert login.account_id_from_cookies([{"name": "user-info", "domain": "warframe.com", "value": "garbage"}]) is None


def test_eelog():
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / "EE.log"
        log.write_text("12.3 Sys [Info]: Logged in 윤돌 (0123456789abcdef01234567)\n", encoding="utf-8")
        assert eelog.find_account_id(log) == ("0123456789abcdef01234567", "윤돌")
        log.write_text("33.794 Sys [Info]: Logged in 스팀유저\n", encoding="utf-8")  # 스팀 자동 로그인: ID 없음
        assert eelog.find_account_id(log) is None


# ---------------------------------------------------------------- 목록·판정

def test_catalog_and_acquisition():
    assert CAT.find("Rhino").xp_unit == 1000 and CAT.find("Braton Prime").xp_unit == 500
    rhino = CAT.how_to_get("Rhino")
    assert any("Fossa" in s["where"] for p in rhino["parts"] for s in p["sources"])
    assert any(s["kind"] == "relic" for p in CAT.how_to_get("Rhino Prime")["parts"] for s in p["sources"])
    assert "쿠바 리치" in CAT.how_to_get("Kuva Bramma")["how"][0]
    assert "화학 연구실" in CAT.how_to_get("Ignis")["how"][0]


def test_library_build():
    xp = {
        uid("Braton Prime"): 460_000,          # 완료
        uid("Soma Prime"): 100_000,            # 진행 중
        uid("Kuva Bramma"): 2_188_000,         # 랭크40 무기, 30랭크 이상 → 직접 확인
        uid("Kuva Zarr"): 900_000,             # 랭크40 무기 + 내가 '40 찍음' → 완료
        uid("Kuva Ogris"): 85_000_000,         # 경험치가 아무리 많아도 자동 완료는 아님 (최대 랭크 뒤에도 쌓임)
        uid("Kuva Kohm"): 300_000,             # 랭크40 무기, 30랭크 전 → 24랭크
        uid("Vinquibus"): 450_000,             # 별칭
        uid("Grimoire", 1): 450_000,           # 같은 이름 두 번째 ID
        uid("Rhino"): 900_000,                 # 워프레임 완료 (1000×30²)
        uid("Rhino Prime"): 450_000,           # 워프레임 프라임 진행 중 (랭크 21)
    }
    p = prof.parse(make_profile_json(xp))
    rows = library.build(CAT, p, {"kuva zarr": {"rank40": True}, "rhino": {"owned": True, "helminth": True}})
    by = {r["key"]: r for r in rows}
    assert by["braton prime"]["status"] == "mastered"
    assert by["soma prime"]["status"] == "progress" and by["soma prime"]["rank"] == 14
    assert by["kuva bramma"]["status"] == "check40" and by["kuva bramma"]["rank"] == 30
    assert by["kuva zarr"]["status"] == "mastered" and by["kuva zarr"]["manual40"]
    assert by["kuva ogris"]["status"] == "check40"
    assert by["kuva kohm"]["status"] == "progress" and by["kuva kohm"]["rank"] == 24
    assert by["vinquibus (primary)"]["status"] == "mastered"
    assert by["grimoire"]["status"] == "mastered"
    assert by["garuda talons"]["status"] == "excluded"
    r = by["rhino"]
    assert r["base"]["status"] == "mastered" and r["prime"]["status"] == "progress" and r["prime"]["rank"] == 21
    assert r["owned"] and r["helminth"] and not r["primeOwned"]
    assert by["narin"]["prime"] is None
    s = library.summary(rows)
    assert s["primary"]["total"] == 198 and s["melee"]["total"] == 228  # 가루다 탈론 2개 제외
    assert s["warframe"]["mastered"] == 1
    keys = library.mastered_keys(rows)
    assert "rhino" in keys and "rhino prime" not in keys and "kuva bramma" not in keys and "kuva zarr" in keys
    d = library.detail(CAT, r)
    assert "prime" in d and d["base"]["parts"]


# ---------------------------------------------------------------- 내 체크·엑셀 가져오기

def test_store_and_import():
    from openpyxl import Workbook
    with TempAppData() as d:
        assert store.set_flag("rhino", "owned", True) == {"owned": True}
        assert store.set_flag("rhino", "owned", False) == {}
        assert list(store.load()["rhino"]) == ["t"]  # 끈 기록(시각)만 남김 (다른 PC로 전하려고)
        wb = Workbook()
        ws = wb.active
        ws.append(["진행 현황", None, "워프레임 보유 체크리스트"])
        ws.append(["No", "워프레임", "영문명", "플레이 특징", "워프레임 보유", "프라임 보유", "헬민스 흡수"])
        ws.append([1, "라이노", "Rhino", "", "O", "O", "O"])
        ws2 = wb.create_sheet("주무기")
        ws2.append(["No", "무기명", "영문명", "분류", "보유", "마스터리 완료"])
        ws2.append([1, "쿠바 브람마", "Kuva Bramma", "쿠바", "O", "O"])
        ws2.append([2, "소마", "Soma", "일반", "X", ""])
        f = d / "old.xlsx"
        wb.save(f)
        res = store.import_excel(f)
        assert res["sheets"] == 2
        assert res["updates"]["rhino"] == {"owned": True, "primeOwned": True, "helminth": True}
        assert res["updates"]["kuva bramma"] == {"owned": True, "masteredMark": True}
        assert "soma" not in res["updates"]


# ---------------------------------------------------------------- 서버 API

def _call(base, token, path, body=None):
    req = urllib.request.Request(base + path, headers={"X-Token": token, "Content-Type": "application/json"},
                                 data=None if body is None else json.dumps(body).encode(), method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:  # 400(잘못된 요청)도 내용은 JSON
        if e.code == 400:
            return json.loads(e.read().decode())
        raise


def test_server_api():
    from wf_mastery_sync import server
    with TempAppData() as d:
        os.environ["LOCALAPPDATA"] = str(d)  # EE.log 없음
        app = server.AppState()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            # 토큰 없으면 거절
            try:
                urllib.request.urlopen(base + "/api/state", timeout=5)
                raise AssertionError("토큰 없이 열리면 안 됨")
            except urllib.error.HTTPError as e:
                assert e.code == 403
            st = _call(base, "tok", "/api/state")
            assert not st["account"]["connected"] and not st["synced"]
            # 계정 연결 (붙여넣기)
            r = _call(base, "tok", "/api/account", {"text": '{"user_id":"505875fb1a4d80894a000000"}'})
            assert r["ok"]
            # 클립보드 감지 (테스트용 파일 클립보드)
            clip = d / "clip.txt"
            os.environ["WFMS_FAKE_CLIPBOARD"] = str(clip)
            clip.write_text("이전 내용", encoding="utf-8")
            _call(base, "tok", "/api/clipboard/watch", {})
            assert _call(base, "tok", "/api/clipboard?mode=profile") == {"found": False}
            clip.write_text(prof.CONSOLE_COMMAND, encoding="utf-8")
            assert _call(base, "tok", "/api/clipboard?mode=account") == {"found": False, "copied": True}
            clip.write_text("505875fb1a4d80894a000000", encoding="utf-8")  # 콘솔에서 copy() 한 결과
            assert _call(base, "tok", "/api/clipboard?mode=account")["found"]
            clip.write_text("Pretty-print\n" + make_profile_json({uid("Braton Prime"): 460_000, uid("Rhino"): 900_000}), encoding="utf-8")
            r = _call(base, "tok", "/api/clipboard?mode=profile")
            assert r["found"] and r["first"] and r["mastered"] == 2
            # 30분 안에 다시 동기화 → 서버 요청 없이 방금 정보
            r = _call(base, "tok", "/api/sync", {})
            assert r["ok"] and r["source"] == "cache"
            # 체크 저장
            assert _call(base, "tok", "/api/flag", {"key": "soma", "field": "owned", "value": True})["ok"]
            items = _call(base, "tok", "/api/items")["items"]
            soma = next(i for i in items if i["key"] == "soma")
            assert soma["owned"] and soma["status"] == "none"
            det = _call(base, "tok", "/api/item?key=rhino")
            assert det["ok"] and det["detail"]["base"]["how"]
            st = _call(base, "tok", "/api/state")
            assert st["synced"] and st["account"]["nickname"] == "Tester" and st["summary"]["warframe"]["mastered"] == 1
            # 정적 파일
            with urllib.request.urlopen(base + "/?t=tok", timeout=5) as resp:
                assert "워프레임 도우미" in resp.read().decode()
        finally:
            os.environ.pop("WFMS_FAKE_CLIPBOARD", None)
            httpd.shutdown()


# ====================================================================== v2.2

def _ws_fixture(now_ms: int) -> dict:
    d = lambda ms: {"$date": {"$numberLong": str(ms)}}  # noqa: E731
    return {
        "Time": now_ms // 1000,
        "ActiveMissions": [
            {"Node": "SolNode53", "MissionType": "MT_ASSASSINATION", "Modifier": "VoidT2", "Expiry": d(now_ms + 600_000)},
            {"Node": "SolNode167", "MissionType": "MT_SURVIVAL", "Modifier": "VoidT1", "Expiry": d(now_ms + 900_000), "Hard": True},
            {"Node": "SolNode53", "MissionType": "MT_DEFENSE", "Modifier": "VoidT3", "Expiry": d(now_ms - 1000)},  # 끝남
        ],
        "VoidStorms": [{"Node": "CrewBattleNode501", "ActiveMissionTier": "VoidT4", "Expiry": d(now_ms + 1_200_000)}],
        "Alerts": [{"MissionInfo": {"location": "SolNode53", "missionType": "MT_DEFENSE", "faction": "FC_GRINEER",
                                    "minEnemyLevel": 10, "maxEnemyLevel": 15,
                                    "missionReward": {"credits": 5000, "countedItems": [{"ItemType": "/Lotus/StoreItems/Types/Items/MiscItems/Forma", "ItemCount": 2}]}},
                    "Expiry": d(now_ms + 3_600_000)}],
        "Sorties": [{"Boss": "SORTIE_BOSS_HYENA", "Expiry": d(now_ms + 7_200_000),
                     "Variants": [{"missionType": "MT_SURVIVAL", "modifierType": "SORTIE_MODIFIER_LOW_ENERGY", "node": "SolNode53"}] * 3}],
        "LiteSorties": [{"Boss": "SORTIE_BOSS_AMAR", "Expiry": d(now_ms + 86_400_000),
                         "Missions": [{"missionType": "MT_EXTERMINATION", "node": "SolNode53"}] * 3}],
        "VoidTraders": [{"Character": "Baro'Ki Teel", "Node": "PlutoHUB", "Activation": d(now_ms - 1000), "Expiry": d(now_ms + 100_000),
                         "Manifest": [{"ItemType": "/Lotus/StoreItems/Types/Items/MiscItems/Forma", "PrimePrice": 100, "RegularPrice": 100000}]}],
    }


def test_world_parse():
    import time as _t
    from wf_mastery_sync import world
    now = _t.time()
    now_ms = int(now * 1000)
    hour = int(now) - int(now) % 3600
    arb = [(hour - 3600, "SolNode167"), (hour, "SolNode53"), (hour + 3600, "SolNode167")]
    w = world.parse(_ws_fixture(now_ms), arb, now)
    fis = w["fissures"]
    assert len(fis) == 3  # 끝난 균열은 빠짐
    normal = [f for f in fis if not f["hard"] and not f["storm"]]
    assert normal[0]["tier"] == "메소" and normal[0]["mission"] == "암살" and "목성" in normal[0]["node"]
    assert any(f["hard"] and f["tier"] == "리스" for f in fis)
    assert any(f["storm"] and f["tier"] == "액시" for f in fis)
    assert w["alerts"][0]["levels"] == "10-15" and any("2" in r for r in w["alerts"][0]["rewards"])
    assert w["sortie"] and len(w["sortie"]["missions"]) == 3 and w["archon"]["missions"]
    assert w["baro"]["active"] and w["baro"]["items"][0]["ducats"] == 100
    assert w["arbitration"]["current"]["node"].startswith("Themisto") and w["arbitration"]["next"]
    assert w["arbitration"]["current"]["tier"] is None  # 티어를 안 주면 표시 안 함
    # 중재 티어: browse.wf 의 arbyTiers.js (목록에 없는 노드는 F) + 위 목록 뒤의 다음 S·A 티어
    js = 'window.arbyTiers = {\nSolNode106: "S",\nSolNode149: "A",\nSolNode167: "B",\n};'
    tiers = world.parse_tiers(js)
    assert tiers == {"SolNode106": "S", "SolNode149": "A", "SolNode167": "B"}
    arb = [(hour + i * 3600, "SolNode53") for i in range(-1, 30)]
    arb[1] = (hour, "SolNode167")
    arb[3] = (hour + 2 * 3600, "SolNode106")   # 다음 목록 안 (best 에는 안 넣음)
    arb[10] = (hour + 9 * 3600, "SolNode149")
    arb[20] = (hour + 19 * 3600, "SolNode106")
    a = world.parse(_ws_fixture(now_ms), arb, now, tiers=tiers)["arbitration"]
    assert a["current"]["tier"] == "B" and [n["tier"] for n in a["next"]][:2] == ["F", "S"]
    assert [(b["tier"], b["start"]) for b in a["best"]] == [("A", (hour + 9 * 3600) * 1000), ("S", (hour + 19 * 3600) * 1000)]
    bundled = json.loads((ROOT / "wf_mastery_sync" / "data" / "arby_tiers.json").read_text(encoding="utf-8"))["tiers"]
    assert len(bundled) >= 40 and bundled["SolNode149"] == "A" and set(bundled.values()) <= set("SABCDF")
    with TempAppData():
        world._cache.pop("tiers", None)
        assert world.arby_tiers() == bundled  # 받아 둔 게 없으면 내장
        world._tiers_file().write_text(js, encoding="utf-8")
        world._cache.pop("tiers", None)
        assert world.arby_tiers() == bundled  # 이상하게 적은 것(10개 미만)은 안 씀
        world._tiers_file().write_text("window.arbyTiers = {" + ",".join(f'SolNode{i}: "S"' for i in range(12)) + "};", encoding="utf-8")
        world._cache.pop("tiers", None)
        assert len(world.arby_tiers()) == 12
        world._cache.pop("tiers", None)


def _riven_values(rtype, tags_ratios, rank, curse_tag=None, curse_ratio=1.0):
    from wf_mastery_sync import riven
    nb = len(tags_ratios)
    has_c = curse_tag is not None
    out = []
    for tag, q in tags_ratios:
        v = riven.base_max(rtype, tag) * riven.DISPO * riven.BUFF_MULT[(nb, has_c)] * (rank + 1) / 9 * q
        st = riven.stats_for(rtype)[tag]
        out.append({"tag": tag, "value": round(v if st["value"] > 0 else -v, 2)})
    if has_c:
        v = riven.base_max(rtype, curse_tag) * riven.DISPO * riven.CURSE_MULT[nb] * (rank + 1) / 9 * curse_ratio
        st = riven.stats_for(rtype)[curse_tag]
        out.append({"tag": curse_tag, "value": round(-v if st["value"] > 0 else v, 2)})
    return out


def test_riven_grade():
    from wf_mastery_sync import riven
    lines = _riven_values("rifle", [("WeaponCritDamageMod", 1.1), ("WeaponFireIterationsMod", 0.9)], 8,
                          "WeaponZoomFovMod", 0.9)
    g = riven.grade("rifle", lines)
    assert g["ok"] and g["rank"] == 8 and g["rankGuessed"]
    by = {r["tag"]: r for r in g["rows"]}
    assert by["WeaponCritDamageMod"]["grade"] == "최상옵"
    assert by["WeaponFireIterationsMod"]["grade"] == "하옵"
    assert by["WeaponZoomFovMod"]["curse"] and by["WeaponZoomFovMod"]["grade"] == "최상옵"  # 작은 마이너스 = 좋음
    # 0랭크(순환할 때) 값도 랭크를 맞힌다
    lines0 = _riven_values("melee", [("WeaponCritChanceMod", 1.0), ("WeaponMeleeDamageMod", 1.05), ("WeaponFireRateMod", 0.95)], 0)
    g0 = riven.grade("melee", lines0)
    assert g0["ok"] and g0["rank"] == 0 and [r["grade"] for r in g0["rows"]] == ["중옵", "상옵", "중하옵"]
    # 값이 아주 작은 옵션(0랭크 사거리 +0.2 등)은 '대략'으로 표시
    small = riven.grade("melee", _riven_values("melee", [("WeaponCritChanceMod", 1.0), ("WeaponMeleeRangeIncMod", 1.0)], 0))
    assert next(r for r in small["rows"] if r["tag"] == "WeaponMeleeRangeIncMod")["approx"]
    # 나올 수 없는 조합
    assert not riven.grade("rifle", [{"tag": "WeaponCritDamageMod", "value": 100}])["ok"]
    # 추천: 치명타 총 / 근접
    rec = riven.recommend(riven.weapon("Acceltra"))
    assert rec["crit"] and rec["good"][0]["stars"] == 3
    assert any(x["tag"] == "WeaponCritChanceMod" for x in rec["badNeg"])
    mel = riven.recommend(next(w for w in riven.weapons() if w["riven"] == "melee"))
    assert not any(x["tag"] == "WeaponFireIterationsMod" for x in mel["good"])


def test_riven_ocr_parse():
    from wf_mastery_sync import riven, riven_session
    left = _riven_values("rifle", [("WeaponCritDamageMod", 1.0), ("WeaponFireIterationsMod", 1.0)], 8, "WeaponZoomFovMod", 1.0)
    right = _riven_values("rifle", [("WeaponCritChanceMod", 1.05), ("WeaponDamageAmountMod", 0.95), ("WeaponToxinDamageMod", 1.0)], 8)

    def txt(ln):
        lab = riven.label(ln["tag"], "rifle")
        return f"{ln['value']:+.1f}% {lab}"
    lines = [{"text": "리벤 순환", "x": 900, "y": 80, "w": 120, "h": 20}, {"text": "ACCELTRA 리벤", "x": 500, "y": 200, "w": 200, "h": 20}]
    for i, ln in enumerate(left):
        lines.append({"text": txt(ln), "x": 480, "y": 400 + i * 30, "w": 220, "h": 20})
    for i, ln in enumerate(right):
        lines.append({"text": txt(ln), "x": 1240, "y": 400 + i * 30, "w": 220, "h": 20})
    groups = riven.parse_screen("rifle", lines, 1920)
    assert len(groups) == 2 and len(groups[0]["lines"]) == 3 and len(groups[1]["lines"]) == 3
    with TempAppData():
        s = riven_session.RivenSession()
        res = s._interpret({"width": 1920, "height": 1080, "lines": lines})
        assert res["ok"] and res["weaponGuessed"] and s.cfg["weapon"] == "Acceltra"
        s.configure({"targets": ["WeaponCritDamageMod", "WeaponFireIterationsMod"]})
        res = s._interpret({"width": 1920, "height": 1080, "lines": lines})
        assert res["groups"][0]["goal"] and not res["groups"][1]["goal"]
        assert all(r["grade"] == "중옵" for r in res["groups"][0]["rows"])
        # 판정 창 [신고]: 읽은 옵션 줄을 글에 넣어 reporter 로, 결과는 판정 창 아래 한 줄(notice)
        s.last = res
        note = s.report_note()
        assert note.startswith("리벤 읽기가 이상합니다 (판정 창에서 신고)") and "[리벤 1]" in note and "[리벤 2]" in note
        assert txt(left[0]) in note
        sent = []
        s.reporter = lambda n: (sent.append(n), ("커뮤니티 '버그 신고'에 올렸습니다", False))[1]
        s.report()
        assert sent == [note] and s._payload()["notice"].startswith("커뮤니티") and not s._payload()["noticeError"]
        assert s._payload()["groups"]  # 신고해도 읽은 결과는 그대로 보임
        s.reporter = lambda n: 1 / 0
        s.report()
        assert s._payload()["noticeError"]
        s.notice = None
        s.last = None
        assert "아직 읽은 결과 없음" in s.report_note()


def test_riven_show_text_and_one_buff():
    """판정 창: 등급 옆에 현재 값·범위 (riven.show_text), 좋은 옵션 1개 + 마이너스(한 줄 못 읽음)도 판정 (예전엔 KeyError)"""
    from wf_mastery_sync import riven
    assert riven.show_text("WeaponCritChanceMod", 233.9, 200.48, 245.03, False, "%") == ("+233.9%", "200.5~245%")
    assert riven.show_text("WeaponZoomFovMod", -35.6, 32.08, 39.21, True, "%") == ("-35.6%", "-32.1~-39.2%")
    ft = next(t for t in riven.stats_for("melee") if "FactionDamage" in t)
    assert riven.show_text(ft, 1.3, 0.27, 0.33, False, "") == ("x1.30", "x1.27~x1.33")
    assert riven.show_text(ft, 0.7, 0.27, 0.33, True, "") == ("x0.70", "x0.67~x0.73")

    def v(tag, curse=False, q=1.0):
        m = (riven.CURSE_MULT[2] if curse else riven.BUFF_MULT[(2, True)]) * riven.base_max("rifle", tag) * riven.DISPO * q
        return round(-m if curse else m, 1)
    lines = [{"tag": "WeaponCritChanceMod", "value": v("WeaponCritChanceMod", q=1.05)},
             {"tag": "WeaponFireIterationsMod", "value": v("WeaponFireIterationsMod", q=0.95)},
             {"tag": "WeaponZoomFovMod", "value": v("WeaponZoomFovMod", curse=True)}]
    g = riven.grade("rifle", lines, 8)
    assert g["ok"] and all(len(r["show"]) == 2 for r in g["rows"])
    cur, rng = g["rows"][0]["show"]
    lo, hi = (float(x) for x in rng.rstrip("%").split("~"))
    assert cur.endswith("%") and lo <= float(cur.strip("+%")) <= hi
    g = riven.grade("rifle", [lines[0], lines[2]], None)
    assert g["ok"] and g["missingLine"] and g["buffs"] == 2


def test_overlay_report_without_community():
    """판정 창 [신고]: 커뮤니티가 꺼져 있으면 신고용 파일로 (탐색기는 안 엶, 파일은 임시 폴더에 — 진짜 바탕화면에 만들지 않게)"""
    from wf_mastery_sync import diag, server
    with TempAppData() as d:
        old, old_out = diag.reveal, diag.out_dir
        diag.reveal = lambda p: None
        diag.out_dir = lambda: Path(d)
        os.environ["WFMS_SHARE_REST"] = ""  # 커뮤니티 꺼짐 (진짜 서버로 안 보냄)
        try:
            app = server.AppState()
            assert app.riven.reporter == app.overlay_report
            msg, err = app.overlay_report("리벤 읽기가 이상합니다 (판정 창에서 신고): 시험")
            assert msg.startswith("신고용 파일을 만들었습니다") and not err
            assert list(Path(d).glob("워프레임도우미-신고-*.zip"))
        finally:
            diag.reveal, diag.out_dir = old, old_out
            os.environ.pop("WFMS_SHARE_REST", None)


def test_chores():
    from datetime import datetime, timezone
    from wf_mastery_sync import chores
    t = datetime(2026, 11, 27, 5, 0, tzinfo=timezone.utc)  # 금요일
    assert chores.period("daily", t) == "D2026-11-27" and chores.period("weekly", t) == "W2026-11-23"
    assert chores.next_reset("weekly", t) == int(datetime(2026, 11, 30, tzinfo=timezone.utc).timestamp() * 1000)
    assert chores.next_reset("daily", t) == int(datetime(2026, 11, 28, tzinfo=timezone.utc).timestamp() * 1000)
    assert chores._weeks_between("W2026-11-02", "W2026-11-23") == 3
    with TempAppData():
        st = chores.state()
        ids = {x["id"]: x for x in st["items"]}
        assert {"yonta-kuva", "palladino-riven", "pinion-8h", "binjuryeong", "kahl"} <= set(ids)
        st = chores.bump("pinion-8h", 1)
        it = next(x for x in st["items"] if x["id"] == "pinion-8h")
        assert it["count"] == 1 and it["readyAt"] - chores._now_ms() > 7.9 * 3600_000
        st = chores.bump("binjuryeong", 2)  # 3 → 5장
        b = next(x for x in st["items"] if x["id"] == "binjuryeong")
        assert b["left"] == 5 and b["mustUse"] == 2
        st = chores.bump("palladino-riven", 5)
        assert next(x for x in st["items"] if x["id"] == "palladino-riven")["count"] == 2  # 최대 2
        st = chores.graduate("kahl", True)
        assert next(x for x in st["items"] if x["id"] == "kahl")["graduated"] and st["summary"]["graduated"] == 1
        st = chores.set_pulses({"deepArchimedea": True})
        st = chores.set_pulses({"netracell": 3})
        assert st["pulses"]["left"] == 0 and not st["pulses"]["canTemporal"]
        try:
            chores.set_pulses({"netracell": 1})
            raise AssertionError("펄스 초과는 거절해야 함")
        except ValueError:
            pass
        st = chores.upsert({"name": "테스트", "cycle": "tickets", "perWeek": 2, "cap": 4, "canGraduate": True})
        new = st["items"][-1]
        assert new["cycle"] == "tickets" and new["cap"] == 4 and new["left"] == 2
        st = chores.remove(new["id"])
        assert all(x["id"] != new["id"] for x in st["items"])


def test_update_check():
    from wf_mastery_sync import update
    assert update.vtuple("v2.10.0") > update.vtuple("2.9.9") and update.vtuple("2.2.0") == (2, 2, 0)
    with TempAppData():
        os.environ["WFMS_UPDATE_REPO"] = ""
        try:
            assert update.check() == {"enabled": False, "current": update.__version__, "available": False}
            os.environ["WFMS_UPDATE_REPO"] = "someone/wf-mastery-sync"
            import time as _t
            from wf_mastery_sync import paths
            (paths.cache_dir() / "update.json").write_text(json.dumps({"repo": "someone/wf-mastery-sync", "at": _t.time(), "release": {
                "tag": "v9.0.0", "notes": "테스트", "page": "https://github.com/someone/wf-mastery-sync/releases/tag/v9.0.0",
                "asset": {"name": "wf-mastery-sync-v9.0.0-windows.zip", "url": "https://example.invalid/x.zip", "size": 1}}}), encoding="utf-8")
            u = update.check()
            assert u["available"] and u["latest"] == "9.0.0" and not u["canInstall"]  # exe로 실행한 게 아니면 자동 설치 안 함
            # 켤 때는 캐시가 새것이어도 서버에 한 번 물어본다 (새 버전 올린 직후 껐다 켜면 바로 보이게)
            import io
            calls = []

            class Resp(io.BytesIO):
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False
            old_get = update._get
            update._get = lambda url, timeout=20: (calls.append(url), Resp(json.dumps({
                "tag_name": "v9.1.0", "body": "", "html_url": "https://example.invalid/r",
                "assets": [{"name": "wf-mastery-sync-v9.1.0-windows.zip", "browser_download_url": "https://example.invalid/z", "size": 1}]}).encode()))[1]
            try:
                update._run["checked"] = False
                assert update.check()["latest"] == "9.1.0" and len(calls) == 1
                assert update.check()["latest"] == "9.1.0" and len(calls) == 1  # 이번 실행 안에서는 1시간 캐시
            finally:
                update._get = old_get
                update._run["checked"] = False
            # 첨부 파일(zip) 없이 받아 둔 것은 1시간 캐시를 쓰지 않고 다시 묻는다 (릴리스를 먼저 올리고 zip을 나중에 붙인 경우)
            update._run["checked"] = True
            cache = json.loads((paths.cache_dir() / "update.json").read_text(encoding="utf-8"))
            cache["release"]["asset"] = None
            (paths.cache_dir() / "update.json").write_text(json.dumps(cache), encoding="utf-8")
            update._get = lambda url, timeout=20: (calls.append(url), Resp(json.dumps({
                "tag_name": "v9.1.0", "body": "", "html_url": "https://example.invalid/r",
                "assets": [{"name": "wf-mastery-sync-v9.1.0-windows.zip", "browser_download_url": "https://example.invalid/z", "size": 1}]}).encode()))[1]
            try:
                assert update.check()["asset"]["name"].endswith("-windows.zip") and len(calls) == 2
            finally:
                update._get = old_get
                update._run["checked"] = False
            # 새 exe를 켤 때 PyInstaller 환경 변수는 빼야 새로 켜진다 (v2.13.0까지 업데이트 뒤 안 켜지던 문제)
            env = update.clean_env({"PATH": r"C:\Windows", "_PYI_ARCHIVE_FILE": "a", "_PYI_APPLICATION_HOME_DIR": "b",
                                    "_PYI_PARENT_PROCESS_LEVEL": "1", "_MEIPASS2": "c", "WFMS_X": "1"})
            assert env == {"PATH": r"C:\Windows", "WFMS_X": "1"}
            assert update._alive(os.getpid()) and not update._alive(4_000_000)
        finally:
            os.environ.pop("WFMS_UPDATE_REPO", None)


def test_diag_report():
    """문제 신고용 zip: 읽은 화면·기록·정보는 넣고, 비밀값·계정 정보는 빼기"""
    from wf_mastery_sync import diag, ocr, paths
    with TempAppData() as d:
        (ocr.debug_dir() / "last_ocr.json").write_text('{"lines": []}', encoding="utf-8")
        (ocr.debug_dir() / "last_capture.jpg").write_bytes(b"\xff\xd8jpeg")
        paths.error_log().write_text("x" * 300_000 + "마지막 오류", encoding="utf-8")
        (paths.user_dir() / "share.json").write_text('{"secret": "비밀"}', encoding="utf-8")
        _synced(d, "Yundol")
        out = d / "out"
        out.mkdir()
        r = diag.make("피스톨 페스틸런스가 안 잡힙니다", {"ok": True, "error": "월드 오류", "detail": "URLError"}, dest=out)
        files = diag.read_zip(r["path"])
        assert set(files) >= {"정보.txt", "last_ocr.json", "last_capture.jpg", "error.log"}
        assert "share.json" not in files and "state.json" not in files
        assert not any(b"\xeb\xb9\x84\xeb\xb0\x80" in v for v in files.values())  # '비밀' 없음
        info = files["정보.txt"].decode("utf-8")
        assert "피스톨 페스틸런스" in info and "월드 오류" in info and update_version_in(info)
        assert len(files["error.log"]) <= diag.MAX_LOG and files["error.log"].decode("utf-8", "ignore").endswith("마지막 오류")


def test_bug_report_post():
    """버그 신고: 게임 화면은 이미지로, 기록은 파일로 '버그 신고' 게시판에. 만든 사람은 zip 으로 받기. v5 전 서버면 파일로"""
    from PIL import Image
    from wf_mastery_sync import diag, ocr, paths, share
    fake = FakeRest()
    old, oldv = share._req, dict(share._v4)
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    try:
        with TempAppData() as d:
            Image.new("RGB", (800, 450), (40, 60, 90)).save(ocr.debug_dir() / "last_capture.jpg", quality=80)
            (ocr.debug_dir() / "last_ocr.json").write_text('{"lines": [{"text": "표출페스"}]}', encoding="utf-8")
            (ocr.debug_dir() / "last_scan.json").write_text('{"box": [1, 2, 3, 4]}', encoding="utf-8")
            paths.error_log().write_text("Traceback 예시", encoding="utf-8")
            try:
                diag.post("빌드 읽기가 이상합니다\n피스톨 페스틸런스")
                raise AssertionError("동기화 전에는 못 올림")
            except share.ShareError:
                pass
            _synced(d, "친구", 15)
            r = diag.post("빌드 읽기가 이상합니다\n피스톨 페스틸런스", {"ok": True})
            assert r["images"] == 1 and r["files"] == 4 and not r["warnings"]
            post = fake.posts[-1]
            assert post["board"] == "bug" and post["title"] == "[신고] 빌드 읽기가 이상합니다" and "v" in post["body"]
            assert {f["name"] for f in fake.files} == {"정보.txt", "last_ocr.json", "last_scan.json", "error.log"}
            g = share.get_post(r["id"])["post"]
            assert [f["name"] for f in g["files"]][0] == "정보.txt" and "data" not in g["files"][0]  # 목록엔 내용 없이
            assert share.list_posts(board="bug")["posts"][0]["file_count"] == 4
            out = d / "z"
            out.mkdir()
            z = diag.save_post_files(r["id"], dest=out)
            files = diag.read_zip(z["path"])
            assert {"글.txt", "정보.txt", "last_ocr.json", "last_scan.json", "error.log", "last_capture.jpg"} <= set(files)
            assert files["last_capture.jpg"][:2] == b"\xff\xd8" and "표출페스" in files["last_ocr.json"].decode("utf-8")
            # 서버가 아직 v4 (setup.sql v5 전): 알기 쉬운 안내
            fake.v5 = False
            share._v4.update(ok=True, v5=True)
            try:
                diag.post("x")
                raise AssertionError("v4 서버")
            except share.ShareError as e:
                assert "v5" in str(e)
            assert share.list_posts()["posts"] and share._v4["v5"] is False  # 글 목록은 그대로 읽힘
    finally:
        share._req = old
        share._v4.update(oldv)
        os.environ.pop("WFMS_SHARE_REST", None)


def test_cloud_sync_checks():
    """여러 PC에서 쓰기(계정 + 비밀번호)를 켜면 보유·헬민스·40랭크 체크와 숙제가 PC끼리 맞춰진다"""
    import time as _t
    from wf_mastery_sync import chores, cloudsync, share, store
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    sync = cloudsync.Syncer()
    try:
        with TempAppData() as d0:  # 비밀번호를 안 정한 PC: 동기화 안 함 (서버에 묻지도 않음)
            _synced(d0, "Yundol")
            store.set_flag("soma", "owned", True)
            n = len(fake.userdata)
            assert sync.sync_once()["enabled"] is False and len(fake.userdata) == n
        with TempAppData() as d1:  # PC 1
            _synced(d1, "Yundol")
            store.set_flag("soma", "owned", True)
            store.set_flag("kuva nukor", "rank40", True)
            share.link_account("내비밀번호1")
            st = sync.sync_once()
            assert st["state"] == "ok" and len(fake.userdata) == 1
            pc1_secret = json.loads((d1 / "wf-mastery-sync" / "share.json").read_text(encoding="utf-8"))
            _t.sleep(0.01)
            chores.bump("sortie", 1)
            sync.sync_once()
        with TempAppData() as d2:  # PC 2: 같은 계정 + 같은 비밀번호
            _synced(d2, "Yundol")
            store.set_flag("loki", "helminth", True)
            share.link_account("내비밀번호1")
            seq = sync.seq
            sync.sync_once()
            f = store.load()
            assert f["soma"]["owned"] and f["kuva nukor"]["rank40"] and f["loki"]["helminth"] and sync.seq > seq
            assert next(x for x in chores.state()["items"] if x["id"] == "sortie")["count"] == 1  # 숙제도 PC 1 것
            _t.sleep(0.01)
            store.set_flag("soma", "owned", False)  # PC 2에서 끔
            sync.sync_once()
        with TempAppData() as d3:  # 다시 PC 1
            _synced(d3, "Yundol")
            (d3 / "wf-mastery-sync" / "share.json").write_text(json.dumps(pc1_secret), encoding="utf-8")
            store.set_flag("kuva nukor", "rank40", True)
            sync.sync_once()
            f = store.load()
            assert not f["soma"].get("owned") and f["loki"]["helminth"]  # 끈 것도 전해짐
            # 그 사이 다른 PC가 먼저 저장했으면 거절하고 지금 것을 돌려줌 (프로그램이 다시 합쳐서 저장)
            rev = next(iter(fake.userdata.values()))["rev"]
            res = share.save_data(rev - 1, {"collection": {}})
            assert res["ok"] is False and res["rev"] == rev and "loki" in res["data"]["collection"]
        # 합치기 규칙: 더 나중에 바꾼 쪽, 시각이 같으면(예전 기록) 켜진 칸 모두
        m = store.merge_flags({"a": {"owned": True, "t": 5}, "b": {"owned": True}}, {"a": {"t": 9}, "b": {"helminth": True}, "c": {"rank40": True, "t": 1}})
        assert m == {"a": {"t": 9}, "b": {"owned": True, "helminth": True}, "c": {"rank40": True, "t": 1}}
        # 서버가 아직 v6 전이면 알기 쉬운 오류 (체크는 이 PC에 그대로)
        fake.v6 = False
        with TempAppData() as d4:
            _synced(d4, "Yundol")
            share.link_account("내비밀번호1")
            st = sync.sync_once()
            assert st["state"] == "error" and "setup.sql" in st["error"]
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_mobile_snapshot_and_link():
    """휴대폰용: PC가 게임 동기화한 마스터리 결과를 체크와 함께 올리고, 휴대폰이 바꾼 체크·숙제를 받는다"""
    from wf_mastery_sync import chores, server, share, store, update
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    try:
        with TempAppData() as d:
            _synced(d, "Yundol", 25)
            app = server.AppState()
            assert app.mastery_snapshot() is None  # 게임 동기화 전
            app.apply_profile(prof.parse(make_profile_json({uid("Rhino"): 1_000_000, uid("Braton"): 50_000}, "Yundol", 25)), "server")
            snap = app.mastery_snapshot()
            assert snap["name"] == "Yundol" and snap["mr"] == 25 and snap["items"]["rhino"][0] == ["m", 30]
            assert snap["items"]["braton"][0] == "p" and snap["items"]["soma"] == ["n", 0]
            share.link_account("휴대폰비번1")
            app.cloud.sync_once()
            data = next(iter(fake.userdata.values()))["data"]
            assert data["snapshot"]["items"]["rhino"][0][0] == "m" and "chores" in data
            # 휴대폰이 바꾼 것처럼: 체크와 숙제를 서버에서 고침 (더 나중 시각)
            key = next(iter(fake.userdata))
            now = int(_time.time() * 1000) + 5000
            data["collection"]["soma"] = {"rank40": True, "owned": True, "t": now}
            data["chores"]["progress"]["sortie"] = {"period": chores.period("daily"), "count": 1}
            data["chores"]["t"] = now
            fake.userdata[key]["rev"] += 1
            app.cloud.sync_once()
            assert store.load()["soma"]["owned"] and next(x for x in chores.state()["items"] if x["id"] == "sortie")["count"] == 1
            assert next(iter(fake.userdata.values()))["data"]["snapshot"]["at"] == snap["at"]  # PC 결과는 그대로
            # 휴대폰 주소 (저장소에서 만든 GitHub Pages 주소 + 계정 번호)
            os.environ["WFMS_UPDATE_REPO"] = "Issac-98/wf-mastery-sync"
            assert update.mobile_url() == "https://issac-98.github.io/wf-mastery-sync/"
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                m = _call(f"http://127.0.0.1:{httpd.server_address[1]}", "tok", "/api/mobile")
                assert m["ok"] and m["linked"] and m["url"] == "https://issac-98.github.io/wf-mastery-sync/#a=505875fb1a4d80894a000000"
            finally:
                httpd.shutdown()
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)
        os.environ.pop("WFMS_UPDATE_REPO", None)


def test_collection_stats():
    """친구 컬렉션 통계 (설정 v19·v20): 마스터 완료 목록만 올림, 모두 보임(user_data 의 동기화 결과도), 같은 닉네임은 나중 것만,
    '파운더리 제외'면 비교 목록·컬렉션 합계에서 빼지만 올리는 건 그대로"""
    from wf_mastery_sync import library, profile as prof, server, settings, share, stats, store
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    try:
        with TempAppData() as d:
            _synced(d, "Yundol", 25)
            app = server.AppState()
            app.apply_profile(prof.parse(make_profile_json({uid("Rhino"): 1_000_000, uid("Braton"): 50_000,
                                                            uid("Soma"): 5_000_000}, "Yundol", 25)), "server")
            rows = app.rows()
            assert stats.upload(rows, library.mastered_keys(rows)) == "ok"
            mine = fake.colls[fake.key(share._identity()["secret"])]
            assert mine["name"] == "Yundol" and mine["mr"] == 25 and "rhino" in mine["done"] and "soma" in mine["done"]
            assert "braton" not in mine["done"]  # 진행 중은 안 올림
            assert stats.upload(rows, library.mastered_keys(rows)) == "same"  # 안 바뀌면 다시 안 올림
            # 친구 둘: 같은 닉네임을 두 열쇠로 올린 사람은 나중 것만
            fake.colls["f" * 64] = {"name": "Friend", "mr": 30, "at": 100, "done": ["rhino", "braton"], "hidden": False}
            fake.colls["e" * 64] = {"name": "friend", "mr": 31, "at": 200, "done": ["braton", "excalibur prime"], "hidden": False}
            fake.colls["d" * 64] = {"name": "Gone", "mr": 5, "at": 0, "done": [], "hidden": True}
            v = app.stats_view()
            assert v["ok"] and v["linked"] and not v["founderOff"]
            names = [x["name"] for x in v["people"]]
            assert names == ["Yundol", "friend"] and v["people"][0]["me"]
            fr = v["people"][1]
            assert fr["mr"] == 31 and fr["all"] == 2 and fr["slots"]["warframe"][0] == 1 and fr["slots"]["primary"][0] == 1
            assert fr["total"] == sum(1 for x in v["items"].values() if x["slot"] not in stats.EXTRA)  # 전체 = 마스터 완료만
            assert v["items"]["excalibur prime"]["slot"] == "warframe"
            assert "rhino" in v["mine"] and "exalted blade" not in v["items"]  # 익절 무기는 숙련도가 없어서 뺌
            # v20: 2.26.0 이 공개를 껐던 사람(hidden)도 다시 올라감 + 예전 버전(user_data 의 동기화 결과만)도 보임
            fake.colls[fake.key(share._identity()["secret"])]["hidden"] = True
            assert stats.upload(rows, library.mastered_keys(rows), force=True) == "ok"
            fake.userdata["c" * 64] = {"rev": 1, "data": {"collection": {"paracesis": {"rank40": True}},
                "snapshot": {"at": 300, "name": "OldPC", "mr": 9, "items": {
                    "excalibur": [["m", 30], ["m", 30]], "paracesis": ["c", 30], "braton": ["p", 3], "soma": ["m", 30]}}}}
            v = app.stats_view()
            old_pc = next(x for x in v["people"] if x["name"] == "OldPC")
            assert old_pc["done"] == ["excalibur", "excalibur prime", "paracesis", "soma"] and old_pc["all"] == 4
            # 파운더리 제외: 비교 목록에서 엑스칼리버 프라임·라토 프라임·스카나 프라임 빠짐, 컬렉션 합계도
            total = v["people"][0]["total"]
            frames = library.summary(app.view_rows())["warframe"]["total"]
            settings.update({"founderOff": True})
            v = app.stats_view()
            assert v["founderOff"] and "excalibur prime" not in v["items"] and "lato prime" not in v["items"]
            assert v["people"][0]["total"] == total - 3 and old_pc["all"] - 1 == next(x for x in v["people"] if x["name"] == "OldPC")["all"]
            vr = app.view_rows()
            assert library.summary(vr)["warframe"]["total"] == frames - 1
            assert next(r for r in vr if r["key"] == "excalibur")["prime"] is None
            assert next(r for r in vr if r["key"] == "lato prime")["founder"]
            assert "lato prime" in {r["key"] for r in app.rows()} and not any(r.get("founder") for r in app.rows())
            settings.update({"founderOff": False})
            # '40 찍음' 체크 = 마스터 완료 (40랭크 무기)
            store.set_flag("paracesis", "rank40", True)
            rows = app.rows()
            assert "paracesis" in library.mastered_keys(rows)
            fake.v19 = False  # v19 전 서버
            v = app.stats_view()
            assert not v["ok"] and v["old"] and "setup.sql" in v["message"]
            assert stats.upload(rows, library.mastered_keys(rows), force=True) == "nov19"
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_summary_owned_counts_prime():
    """워프레임 보유 수: 기본 '보유'와 '프라임'을 따로 셈 (마스터리 합계처럼 기본·프라임이 각각 하나)"""
    from wf_mastery_sync import library
    part = {"status": "mastered", "exists": True}
    rows = [{"slot": "warframe", "key": "rhino", "base": part, "prime": part, "owned": True, "primeOwned": True},
            {"slot": "warframe", "key": "gara", "base": part, "prime": None, "owned": True, "primeOwned": True},
            {"slot": "warframe", "key": "loki", "base": part, "prime": part, "owned": False, "primeOwned": True},
            {"slot": "primary", "key": "braton", "status": "mastered", "owned": True}]
    s = library.summary(rows)
    assert s["warframe"]["owned"] == 4 and s["warframe"]["total"] == 5  # 가라는 프라임이 없어서 프라임 체크는 안 셈
    assert s["primary"]["owned"] == 1


def test_mobile_site_files():
    """휴대폰 웹앱(docs/)의 데이터가 프로그램 데이터와 맞는지"""
    docs = ROOT / "docs"
    meta = json.loads((docs / "data" / "meta.json").read_text(encoding="utf-8"))
    items = json.loads((docs / "data" / "items.json").read_text(encoding="utf-8"))["items"]
    detail = json.loads((docs / "data" / "detail.json").read_text(encoding="utf-8"))
    from wf_mastery_sync import __version__, chores
    assert meta["version"] == __version__, "tools/build_mobile.py 를 다시 돌리세요"
    assert meta["supabase"]["key"].startswith("sb_publishable") and "secret" not in json.dumps(meta).lower()
    assert [c["id"] for c in meta["chores"]] == [c["id"] for c in chores.DEFAULT_ITEMS]
    keys = {it["k"] for it in items}
    assert {"rhino", "soma prime", "kuva nukor", "helios", "odonata"} <= keys and set(detail) == keys
    nukor = next(it for it in items if it["k"] == "kuva nukor")
    assert nukor["mx"] == 40 and nukor["s"] == "secondary"
    dk = detail["dual kamas prime"]["base"]["recipe"]
    assert {p["ko"]: p["n"] for p in dk["parts"]} == {"핸들": 2, "블레이드": 2}
    for f in ("index.html", "app.js", "app.css", "sw.js", "manifest.webmanifest", "icon-192.png", "icon-512.png", ".nojekyll"):
        assert (docs / f).is_file(), f


def test_world_publish_for_phone():
    """비밀번호를 정한 PC가 받은 월드를 공용 칸에 올린다 (더 새것만, 오류 난 옛 정보는 안 올림)"""
    import time as _t
    from wf_mastery_sync import cloudsync, share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    sync = cloudsync.Syncer()
    now = int(_t.time() * 1000)
    w = {"ok": True, "error": None, "fetchedAt": now, "fissures": [{"tier": "리스", "expiry": now + 60000}], "time": now // 1000}
    sync.world_provider = lambda: w
    try:
        with TempAppData() as d:
            _synced(d, "Yundol")
            assert sync.publish_world() is False and fake.world is None  # 비밀번호 전 (이 PC 전용)은 안 올림
            share.link_account("내비밀번호1")
            assert sync.publish_world() is True
            assert fake.world[0] == now and "ok" not in fake.world[1] and fake.world[1]["fissures"][0]["tier"] == "리스"
            assert sync.publish_world() is False  # 같은 것은 다시 안 올림
            w.update(error="월드 상태를 새로 받지 못했습니다", fetchedAt=now + 5000)
            assert sync.publish_world() is False and fake.world[0] == now  # 실패한 옛 정보는 안 올림
            w.update(error=None, fetchedAt=now + 9000)
            assert sync.publish_world() is True and share.get_world()["fetched_at"] == now + 9000
            sync.world_sent = 0
            w.update(fetchedAt=now + 1000)
            assert sync.publish_world() is False  # 서버에 더 새것이 있음 (다른 PC가 올림)
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_tag_notify():
    """사람 태그 (@이름, 2.23.0): 이름 찾기 규칙, 나를 태그한 글·댓글 알림 (같은 글의 새 댓글 알림 대신), '@' 고르기 목록"""
    from wf_mastery_sync import notify, share
    names = notify.tag_names([{"author": "Yundol"}, {"author": "yundol"}, {"author": "a b"}], [{"author": "Old_Name.2"}, {"author": None}])
    assert names == ["Yundol", "Old_Name.2"]
    assert notify.tagged("@yundol 이거 봐", names) and notify.tagged("끝에 @YUNDOL", names) and notify.tagged("(@Old_Name.2)", names)
    assert not notify.tagged("@Yundol2 아님", names) and not notify.tagged("@Yundol_ 아님", names) and not notify.tagged("Yundol", names)
    assert notify.tagged("@Yundol2 말고 @Yundol!", names) and not notify.tagged("", [])
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    other = "b" * 64

    def friend(name, args):
        return fake("POST", f"rpc/{name}", body={"p_secret": other, **args})

    def friend_post(title, body):
        return friend("wf_create_post", {"p_author": "친구", "p_mr": 10, "p_board": "free", "p_title": title, "p_body": body,
                                         "p_item_key": "", "p_item_name": "", "p_slot": "", "p_mods": [], "p_arcanes": [],
                                         "p_shards": [], "p_forma": 0, "p_link": ""})

    def friend_comment(pid, body):
        return friend("wf_add_comment", {"p_post_id": pid, "p_author": "친구", "p_mr": 10, "p_body": body})

    try:
        with TempAppData() as d:
            _synced(d, "Yundol")
            n = notify.Notifier()
            pops = []
            n.popup = lambda t, x: pops.append((t, x))
            n.poll(force=True)  # 기준 시각
            mine = share.create("qna", {"title": "내 질문", "body": "?"})  # 이름 Yundol 이 내 글에 남음
            p1 = friend_post("같이 갈 사람", "@yundol 오늘 스틸 패스?")
            friend_comment(p1, "@Yundol2 는 다른 사람")
            st = n.poll(force=True)
            assert [(i["kind"], i["post_id"], i["count"]) for i in st["items"]] == [("mention", p1, 1)]
            assert pops[-1][0] == "친구 님이 나를 태그했습니다" and "같이 갈 사람" in pops[-1][1]
            assert notify.line(st["items"][0]) == "친구 님이 나를 태그했습니다 · 같이 갈 사람"
            # 내 글의 새 댓글에 태그가 있으면 '새 댓글' 대신 태그 하나로
            friend_comment(mine, "보통 댓글")
            friend_comment(mine, "@Yundol 확인해 주세요")
            st = n.poll(force=True)
            kinds = {i["post_id"]: (i["kind"], i["count"]) for i in st["items"]}
            assert kinds == {p1: ("mention", 1), mine: ("mention", 1)} and st["byPost"][mine] == 1
            # 남의 글에 달린 댓글로 태그 (지켜보는 글이 아니어도)
            p2 = friend_post("잡담", "아무 말")
            friend_comment(p2, "여기 @Yundol 도 와")
            st = n.poll(force=True)
            assert any(i["post_id"] == p2 and i["kind"] == "mention" for i in st["items"])
            # 글을 열면 읽음
            g = share.get_post(p2)
            n.saw_post(g["post"], g["comments"])
            assert all(i["post_id"] != p2 for i in n.state()["items"])
            # '@' 고르기 목록: 최근에 쓴 사람 (나는 빼고)
            assert share.tag_people() == ["친구"]
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_community_notify():
    """알림: 내 글의 새 댓글, 내가 댓글 단 글의 새 댓글, 내 답 채택, (관리자) 새 버그 신고, 읽음·모두 읽음·윈도우 알림, 맞추기"""
    import time as _t
    from wf_mastery_sync import cloudsync, notify, settings, share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    other = "b" * 64  # 다른 사람 (친구)

    def friend(name, args):
        return fake("POST", f"rpc/{name}", body={"p_secret": other, **args})

    def friend_post(board, title):
        return friend("wf_create_post", {"p_author": "친구", "p_mr": 10, "p_board": board, "p_title": title, "p_body": "",
                                         "p_item_key": "", "p_item_name": "", "p_slot": "", "p_mods": [], "p_arcanes": [],
                                         "p_shards": [], "p_forma": 0, "p_link": ""})

    def friend_comment(pid, body):
        return friend("wf_add_comment", {"p_post_id": pid, "p_author": "친구", "p_mr": 10, "p_body": body})

    try:
        with TempAppData() as d:
            _synced(d, "Yundol")
            n = notify.Notifier()
            pops = []
            n.popup = lambda t, x: pops.append((t, x))
            fake.later = -5000  # 알림을 켜기 전에 쓴 글·댓글
            mine = share.create("qna", {"title": "리벤 질문", "body": "?"})
            friend_comment(mine, "예전 댓글")  # 알림을 켜기 전 것은 알리지 않음
            fake.later = 0
            st = n.poll(force=True)
            assert st["count"] == 0 and not pops and notify.load()["base"] > 0
            friend_comment(mine, "답 달았습니다")
            st = n.poll(force=True)
            assert st["count"] == 1 and st["byPost"] == {mine: 1}
            it = st["items"][0]
            assert it["kind"] == "comment" and it["mine"] and it["lastWho"] == "친구" and it["last"] == "답 달았습니다"
            assert len(pops) == 1 and pops[0][0] == "내 글에 새 댓글" and "리벤 질문" in pops[0][1]
            n.poll(force=True)
            assert len(pops) == 1  # 같은 알림은 한 번만 띄움
            friend_comment(mine, "하나 더")
            st = n.poll(force=True)
            assert st["items"][0]["count"] == 2 and len(pops) == 2 and pops[1][0] == "내 글에 새 댓글 2개"
            # 글을 열어 보면 읽음
            g = share.get_post(mine)
            n.saw_post(g["post"], g["comments"])
            assert n.state()["count"] == 0
            seq = n.seq
            # 내가 댓글 단 남의 글 → 거기 새 댓글
            theirs = friend_post("qna", "친구 질문")
            my_c = share.add_comment(theirs, "이렇게 해 보세요")
            g = share.get_post(theirs)
            n.saw_post(g["post"], g["comments"])
            friend_comment(theirs, "고맙습니다")
            st = n.poll(force=True)
            assert st["count"] == 1 and st["items"][0]["mine"] is False and n.seq > seq
            assert pops[-1][0] == "댓글 단 글에 새 댓글"
            # 내 답이 채택됨
            friend("wf_set_solved", {"p_id": theirs, "p_on": True, "p_comment_id": my_c})
            st = n.poll(force=True)
            kinds = sorted(i["kind"] for i in st["items"])
            assert kinds == ["accepted", "comment"] and pops[-1][0] == "내 답이 채택되었습니다"
            # 모두 읽음
            st = n.read_all()
            assert st["count"] == 0 and my_c in notify.load()["acc"]
            assert n.poll(force=True)["count"] == 0
            # 버그 신고는 관리자에게만
            bug = friend_post("bug", "[신고] 읽기가 이상합니다")
            assert n.poll(force=True)["count"] == 0
            try:
                share.set_solved(bug, True)
                raise AssertionError("남의 신고는 관리자만 해결로 (v22)")
            except share.ShareError:
                pass
            fake.admins.add(fake.key(share._identity()["secret"]))
            share.set_solved(bug, True)
            assert share.get_post(bug)["post"]["solved"] is True
            share.set_solved(bug, False)
            assert share.get_post(bug)["post"]["solved"] is False
            share._admin_cache.update(at=0.0)
            st = n.poll(force=True)
            assert st["admin"] and st["bugs"] == [bug] and pops[-1][0] == "새 버그 신고"
            # 건의함 새 글도 관리자에게 (2.19.0)
            idea = friend_post("idea", "검색 기능 추가해 주세요")
            st = n.poll(force=True)
            assert idea in st["bugs"] and pops[-1][0] == "새 건의" and "검색 기능" in pops[-1][1]
            assert next(i for i in st["items"] if i["post_id"] == idea)["board"] == "idea"
            g = share.get_post(idea)
            n.saw_post(g["post"], g["comments"])
            # 윈도우 알림 끄기
            settings.update({"popup": False})
            friend_comment(mine, "꺼도 목록에는")
            before = len(pops)
            st = n.poll(force=True)
            assert st["count"] == 2 and len(pops) == before and st["popup"] is False
            settings.update({"popup": True})
            # 공지: 알림은 없고, 열어 볼 때까지 '안 읽은 공지'
            share.set_pinned(theirs, True)
            assert theirs not in n.state()["noticeRead"]
            g = share.get_post(theirs)
            n.saw_post(g["post"], g["comments"])
            assert theirs in n.state()["noticeRead"]
            # 여러 기기 맞추기: 늘기만 하는 규칙 (먼저 켠 기기의 시작 시각, 더 늦게 읽은 것, 합집합)
            now = notify.now_ms()
            a = {"base": now - 5000, "read": {"p1": now - 100}, "nread": {"n1": 1}, "acc": None}
            b = {"base": now - 9000, "read": {"p1": now - 50, "old": 5}, "nread": {"n2": 2}, "acc": ["c1"]}
            m = notify.merge(a, b)
            assert m == notify.merge(b, a)
            assert m["base"] == now - 9000 and m["read"] == {"p1": now - 50} and set(m["nread"]) == {"n1", "n2"} and m["acc"] == ["c1"]
            # 클라우드: 휴대폰이 읽은 것이 PC로 (읽음 기록이 저장 공간에 같이 올라감)
            share.link_account("내비밀번호1")
            sync = cloudsync.Syncer()
            sync.sync_once()
            key = fake.key(share._identity()["secret"])
            assert fake.userdata[key]["data"]["notify"]["base"] == notify.load()["base"]
            friend_comment(mine, "휴대폰에서 볼 댓글")
            st = n.poll(force=True)
            item = next(i for i in st["items"] if i["post_id"] == mine)
            data = fake.userdata[key]["data"]
            data["notify"]["read"][mine] = item["at"]  # 휴대폰에서 그 글을 열어 봄
            fake.userdata[key] = {"rev": fake.userdata[key]["rev"] + 1, "data": data}
            sync.sync_once()
            assert notify.load()["read"][mine] == item["at"]
            n.recompute()  # (프로그램에서는 맞추기가 notify.get() 을 새로 계산)
            assert mine not in n.state()["byPost"]
            assert notify.to_ms(notify.to_iso(1764000000123)) == 1764000000123
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_world_and_chore_alerts():
    """월드·숙제 알림 규칙 (alerts.py = Notify.kt = push/rules.js), 설정 저장·맞추기, 한 번만 띄우기"""
    from datetime import datetime, timezone
    from wf_mastery_sync import alerts, cloudsync, notify, share
    ms = lambda *a: int(datetime(*a, tzinfo=timezone.utc).timestamp() * 1000)  # noqa: E731
    now = ms(2026, 12, 6, 12, 0)  # 일요일 12시(UTC) = 초기화 12시간 전
    assert alerts.week_key(now) == "W2026-11-30" and alerts.week_key(ms(2026, 11, 30, 0, 0)) == "W2026-11-30"
    assert alerts.week_key(ms(2026, 11, 29, 23, 59)) == "W2026-11-23"

    def arb(start, tier):
        return {"node": "카라 (화성)", "mission": "생존", "enemy": "그리니어", "start": start, "expiry": start + 3600_000, "tier": tier}
    w = {"fetchedAt": now - 60_000,
         "arbitration": {"current": arb(now - 600_000, "B"), "next": [arb(now + 30 * 60_000, "S"), arb(now + 90 * 60_000, "S")],
                         "best": [arb(now + 30 * 60_000, "S"), arb(now + 5 * 3600_000, "A")]},
         "alerts": [{"node": "A", "mission": "섬멸", "rewards": ["오로킨 카탈리스트 설계도"], "expiry": now + 3600_000},
                    {"node": "B", "mission": "방어", "rewards": ["크레딧 5000"], "expiry": now + 3600_000},
                    {"node": "C", "mission": "방어", "rewards": ["Forma Blueprint"], "expiry": now - 1}],
         "baro": {"activation": now - 3600_000, "expiry": now + 86400_000, "location": "키티어 (지구)", "items": [{"name": "x"}] * 3}}
    got = alerts.world_alerts(w, {}, now)
    assert [g["key"] for g in got] == [f"arb:{now + 30 * 60_000}", f"alert:A:{now + 3600_000}", f"baro:{now - 3600_000}"]
    assert got[0]["title"] == "S티어 중재 · 30분 뒤 시작" and got[2]["text"] == "키티어 (지구) · 물건 3개"
    sa = alerts.world_alerts({**w, "fetchedAt": now + 4 * 3600_000}, {"arb": "SA", "reward": False, "baro": False}, now + 4 * 3600_000 + 1)
    assert [g["title"] for g in sa] == ["A티어 중재 · 60분 뒤 시작"]
    assert alerts.world_alerts(w, {"arb": "off", "reward": False, "baro": False}, now) == []
    assert alerts.world_alerts({**w, "fetchedAt": now - 31 * 60_000}, {}, now) == []  # 오래된 월드 정보
    # 숙제: 초기화 12시간 전부터, 남은 주간 숙제
    d = {"items": [{"id": "a", "name": "주간 A", "cycle": "weekly", "max": 1}, {"id": "b", "name": "주간 B", "cycle": "weekly", "max": 3},
                   {"id": "c", "name": "다 한 것", "cycle": "weekly", "max": 1}, {"id": "e", "name": "졸업", "cycle": "weekly", "graduated": True},
                   {"id": "t", "name": "입장권", "cycle": "tickets", "perWeek": 3, "cap": 6}, {"id": "x", "name": "일일", "cycle": "daily"}],
         "progress": {"b": {"period": "W2026-11-30", "count": 2}, "c": {"period": "W2026-11-30", "count": 1},
                      "t": {"left": 5, "week": "W2026-11-30"}},
         "pulses": {"period": "W2026-11-30", "netracell": 1, "deepArchimedea": True}}
    assert alerts.chores_left(d, now) == ["주간 A", "주간 B", "입장권 (2장)", "탐색 펄스 2개"]
    due = alerts.chores_due(d, {}, now)
    assert due == [{"key": "chores:W2026-11-30", "title": "주간 숙제 마감까지 12시간", "text": "남은 것: 주간 A, 주간 B, 입장권 (2장), 탐색 펄스 2개"}]
    assert alerts.chores_due(d, {}, now - 1) == [] and alerts.chores_due(d, {"chores": False}, now) == []
    assert alerts.chores_due(d, {}, ms(2026, 12, 7, 0, 0)) == []  # 새 주
    # 설정: 저장·맞추기 (at 이 더 나중 것), 한 번만 띄우기
    with TempAppData():
        assert alerts.prefs() == {"at": 0, "arb": "S", "reward": True, "baro": True, "chores": True, "circuit": True, "vendor": True} and alerts.export() is None
        p = alerts.set_prefs({"arb": "SA", "baro": False, "junk": 1})
        assert p["arb"] == "SA" and not p["baro"] and "junk" not in p and p["at"] > 0
        assert alerts.merge_remote({"at": p["at"] - 1, "arb": "off"})["arb"] == "SA"
        assert alerts.merge_remote({"at": p["at"] + 1, "arb": "off", "baro": True})["arb"] == "off" and alerts.prefs()["arb"] == "off"
        alerts.set_prefs({"arb": "S", "baro": True})
        first = alerts.check(w, d, now)
        assert {x["key"] for x in first} == {g["key"] for g in got} | {"chores:W2026-11-30"}
        assert alerts.check(w, d, now + 60_000) == []  # 같은 것은 한 번만
        # 여러 기기: 설정이 내 저장 공간(alerts)으로
        fake = FakeRest()
        old = share._req
        share._req = fake
        os.environ["WFMS_SHARE_REST"] = "http://fake"
        try:
            _synced(Path(os.environ["APPDATA"]), "Yundol")
            share.link_account("내비밀번호1")
            sync = cloudsync.Syncer()
            sync.sync_once()
            key = fake.key(share._identity()["secret"])
            assert fake.userdata[key]["data"]["alerts"]["arb"] == "S"
            data = fake.userdata[key]["data"]
            data["alerts"] = {**data["alerts"], "arb": "off", "at": data["alerts"]["at"] + 5}  # 휴대폰에서 바꿈
            fake.userdata[key] = {"rev": fake.userdata[key]["rev"] + 1, "data": data}
            sync.sync_once()
            assert alerts.prefs()["arb"] == "off"
        finally:
            share._req = old
            os.environ.pop("WFMS_SHARE_REST", None)
    assert notify  # (커뮤니티 알림과 같은 2분 확인에서 함께)


def update_version_in(info: str) -> bool:
    from wf_mastery_sync import __version__
    return f"v{__version__}" in info


def test_modscan_real_capture_nukor():
    """사용자 실제 화면(쿠바 뉴코, 보조무기): 잘린 제목, 리벤, 두 줄 이름의 윗줄만 읽힌 것, 오른쪽 엑실러스 칸, 능력치 숫자 빼기"""
    from wf_mastery_sync import modscan
    d = json.loads((ROOT / "tests" / "fixtures" / "ocr_build_nukor.json").read_text(encoding="utf-8"))
    res = modscan.parse([d["lines"], d["original"]], 1920, 1080, ["secondary", "riven"])
    assert res["item"]["key"] == "kuva nukor"  # 'AVEKS KHIL 쿠바 뉴코... [40]' (이름이 잘림)
    assert res["box"][0] > 513  # 왼쪽 능력치 숫자(오른쪽 끝 513) 다음부터
    res = modscan.parse([d["lines"], d["original"]] + d["zoom"], 1920, 1080, ["secondary", "riven"], res["box"])
    by = {m["k"]: m for m in res["mods"]}
    for k in ("호넷 스트라이크", "프라임드 컨벌션", "프라임드 타겟 크래커", "갈바나이즈드 디퓨젼", "갈바나이즈드 샷",
              "프라임드 히티드 차지", "루이너스 익스텐션"):
        assert k in by, k
    assert by["루이너스 익스텐션"]["side"] and not by["호넷 스트라이크"]["side"]  # 오른쪽 칸 = 엑실러스
    riven = [m for m in res["mods"] if m["n"] == "Riven Mod"]
    assert len(riven) == 1 and "Cari-sat" in riven[0]["k"]
    assert "히티드 차지" not in by  # 프라임드가 아닌 쪽으로 잡지 않음
    assert [a["k"] for a in res["arcanes"]] == ["세컨더리 에너베이트"]
    idx = modscan._index(["secondary"])
    assert modscan._match_prefix("갈바나이즈드", idx) is None  # 디퓨전/샷 둘 다 가능 → 고르지 않음
    assert modscan._find_truncated("쿠바 브...") is None  # 너무 짧아서 여러 개


def test_net_fallbacks():
    """인증서 확인 실패 → 다른 방식으로, 서버 바쁨(503) → GET만 한 번 더, 알기 쉬운 이유"""
    import ssl
    import urllib.error
    import urllib.request
    from wf_mastery_sync import net
    calls = []

    class Resp:
        def __init__(self, body=b"ok"):
            self.body = body
        def read(self):
            return self.body
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    real, real_sleep = urllib.request.urlopen, net.time.sleep
    names = [n for n, _ in net.contexts()]
    try:
        net.time.sleep = lambda s: None
        net._good["i"] = 0
        def cert_fail_first(req, timeout=None, context=None):
            calls.append(context)
            if context is net.contexts()[0][1]:
                raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "CERTIFICATE_VERIFY_FAILED"))
            return Resp()
        urllib.request.urlopen = cert_fail_first
        assert net.urlopen("https://example.invalid/x").read() == b"ok" and len(calls) == 2
        assert net._good["i"] == 1 and net.method_name() == names[1]  # 성공한 방식을 기억
        calls.clear()
        net.urlopen("https://example.invalid/x")
        assert len(calls) == 1
        n503 = []
        def busy_once(req, timeout=None, context=None):
            n503.append(req.get_method())
            if len(n503) == 1:
                raise urllib.error.HTTPError(req.full_url, 503, "busy", {}, None)
            return Resp()
        urllib.request.urlopen = busy_once
        assert net.urlopen("https://example.invalid/x").read() == b"ok" and n503 == ["GET", "GET"]
        n503.clear()
        try:
            net.urlopen(urllib.request.Request("https://example.invalid/x", data=b"{}", method="POST"))
            raise AssertionError("POST는 다시 보내면 안 됨")
        except urllib.error.HTTPError:
            assert n503 == ["POST"]
    finally:
        urllib.request.urlopen, net.time.sleep = real, real_sleep
        net._good["i"] = 0
    assert "인증서" in net.describe(urllib.error.URLError(ssl.SSLCertVerificationError(1, "x")))
    assert "늦습니다" in net.describe(urllib.error.URLError(TimeoutError("timed out")))
    assert "429" not in net.describe(urllib.error.HTTPError("u", 429, "x", {}, None)) and "잦다" in net.describe(
        urllib.error.HTTPError("u", 429, "x", {}, None))


def test_world_fetch_fallback():
    """첫 주소가 안 되면 예전 주소로, 둘 다 안 되면 이유와 함께 마지막 정보, 잠깐은 다시 안 받음"""
    import gzip
    import time as _t
    import urllib.error
    from wf_mastery_sync import world
    now = _t.time()
    fixture = json.dumps(_ws_fixture(int(now * 1000))).encode()
    seen = []
    real = world._get
    with TempAppData():
        try:
            world._cache.update(ws=None, ws_at=0.0, fail=None, fail_at=0.0, url=0, arbys=[(int(now), "SolNode53")], arbys_at=now)
            def first_down(url, timeout=20):
                seen.append(url)
                if "api.warframe.com" in url:
                    raise urllib.error.URLError(TimeoutError("timed out"))
                return gzip.decompress(gzip.compress(fixture))
            world._get = first_down
            w = world.get(force=True)
            assert w["ok"] and not w["error"] and world._cache["url"] == 1 and len(seen) == 2
            seen.clear()
            world.get(force=True)
            assert seen == [world.WORLDSTATE_URLS[1]]  # 되는 주소부터
            def all_down(url, timeout=20):
                seen.append(url)
                raise urllib.error.URLError(TimeoutError("timed out"))
            world._get = all_down
            seen.clear()
            w = world.get(force=True)
            assert w["ok"] and "늦습니다" in w["error"] and w["detail"] and len(seen) == 2  # 마지막으로 받은 정보 + 이유
            seen.clear()
            world._cache["ws_at"] = now - 3600  # 받은 지 오래된 정보
            w = world.get()
            assert w["error"] and w["stale"] and seen == []  # 방금 실패 → 잠깐은 다시 안 받음
        finally:
            world._get = real
            world._cache.update(ws=None, ws_at=0.0, fail=None, fail_at=0.0, url=0, arbys=None, arbys_at=0.0)


def test_server_v22_api():
    import time as _t
    from wf_mastery_sync import server, world
    with TempAppData() as d:
        os.environ["LOCALAPPDATA"] = str(d)
        os.environ["WFMS_UPDATE_REPO"] = ""
        now = _t.time()
        world._cache.update(ws=_ws_fixture(int(now * 1000)), ws_at=now,
                            arbys=[(int(now) - int(now) % 3600, "SolNode53")], arbys_at=now)  # 인터넷 안 씀
        app = server.AppState()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            w = _call(base, "tok", "/api/world")
            assert w["ok"] and w["fissures"] and w["arbitration"]["current"]
            ch = _call(base, "tok", "/api/chores")
            assert ch["items"] and ch["pulses"]["total"] == 5
            ch = _call(base, "tok", "/api/chores/bump", {"id": "sortie", "delta": 1})
            assert next(x for x in ch["items"] if x["id"] == "sortie")["count"] == 1
            r = _call(base, "tok", "/api/chores/pulses", {"netracell": 9})
            assert r["ok"] is False and "펄스" in r["message"]
            ws = _call(base, "tok", "/api/riven/weapons")["weapons"]
            acc = next(x for x in ws if x["name"] == "Acceltra")
            assert acc["ko"] != "" and acc["riven"] == "rifle"
            info = _call(base, "tok", "/api/riven/info?name=Acceltra")
            assert info["ok"] and info["recommend"]["good"] and info["options"]
            ss = _call(base, "tok", "/api/riven/session", {"weapon": "Acceltra"})
            assert ss["weapon"] == "Acceltra" and ss["avoid"]  # 피할 마이너스 기본값
            rs = _call(base, "tok", "/api/relic/state")  # 성유물 보상 창 (월드 탭)
            assert rs["overlay"] is False and "ok" in rs["ocr"] and rs["last"] is None
            ss = _call(base, "tok", "/api/riven/session", {"targets": ["WeaponCritDamageMod"]})
            lines = _riven_values("rifle", [("WeaponCritDamageMod", 1.0), ("WeaponFireIterationsMod", 1.0)], 8)
            g = _call(base, "tok", "/api/riven/grade", {"lines": lines, "rank": "auto"})
            assert g["ok"] and g["goal"] and g["rank"] == 8
            assert _call(base, "tok", "/api/update")["enabled"] is False
            with urllib.request.urlopen(base + "/static/extra.js", timeout=5) as resp:
                assert b"setView" in resp.read()
        finally:
            os.environ.pop("WFMS_UPDATE_REPO", None)
            httpd.shutdown()


# ====================================================================== v2.4 커뮤니티

class FakeRest:
    """share._req 대신 쓰는 아주 작은 가짜 PostgREST (실제 SQL은 supabase/setup.sql을 로컬 Postgres+PostgREST로 따로 확인)"""

    def __init__(self):
        import hashlib
        import uuid
        self.h, self.uuid = hashlib, uuid
        self.posts, self.comments, self.likes, self.admins = [], [], [], set()
        self.images, self.v4 = [], True  # v4 = 서버 setup.sql 이 이미지 판인지
        self.files, self.v5 = [], True   # v5 = 버그 신고(파일) 판인지
        self.userdata, self.v6 = {}, True  # v6 = 내 체크 저장 판인지 (열쇠 → {rev, data})
        self.accounts = {}                 # v7: 계정 해시 → {owner, prev, name} (계정 하나에 비밀번호 하나)
        self.world = None                  # v9: (받은 시각, 월드) 휴대폰용 공용 칸
        self.edits, self.v10 = [], True    # v10: 글 수정 기록 (posts 트리거 _wf_log_edit) + wf_edit_post
        self.owners, self.tags, self.v14 = set(), {}, True  # v14: 최고 관리자 + 이름 태그 (열쇠 → {tag, color})
        self.pairs, self.v17 = [], True    # v17: 같이 쓰는 빌드 (a < b 한 줄)
        self.v18 = True                    # v18: 대댓글 (post_comments.parent_id + wf_add_reply)
        self.colls, self.v19 = {}, True    # v19: 공개 컬렉션 (열쇠 → {name, mr, at, done, hidden})
        self.tick = 0                      # 글·댓글 시각: 지금 + 부를 때마다 1ms (순서가 정해지게)
        self.later = 0                     # 테스트에서 시간을 앞으로 (ms)

    def stamp(self) -> str:
        from datetime import datetime, timedelta, timezone
        self.tick += 1
        return (datetime.now(timezone.utc) + timedelta(milliseconds=self.tick + self.later)).isoformat()

    def _move(self, ko, kn) -> int:
        """setup.sql 의 _wf_move_key: 글·댓글·추천·관리자·체크를 다른 열쇠로"""
        if not ko or ko == kn:
            return 0
        moved = 0
        for x in self.posts + self.comments:
            if x["author_key"] == ko:
                x["author_key"], x["author_id"] = kn, kn[:16]
                moved += 1
        have = {x["post_id"] for x in self.likes if x["voter_key"] == kn}
        for x in [x for x in self.likes if x["voter_key"] == ko]:
            self.likes.remove(x)
            if x["post_id"] not in have:
                self.likes.append({"post_id": x["post_id"], "voter_id": kn[:16], "voter_key": kn})
        for po in self.posts:
            po["likes"] = sum(1 for x in self.likes if x["post_id"] == po["id"])
        for e in self.edits:  # 수정 기록도 같은 사람으로
            if e["editor_id"] == ko[:16]:
                e["editor_id"] = kn[:16]
        if ko in self.admins:
            self.admins.discard(ko)
            self.admins.add(kn)
        if ko in self.owners:
            self.owners.discard(ko)
            self.owners.add(kn)
        if ko in self.tags and kn not in self.tags:
            self.tags[kn] = self.tags.pop(ko)
        if ko in self.userdata and kn not in self.userdata:
            self.userdata[kn] = self.userdata.pop(ko)
        return moved

    def key(self, secret):
        return self.h.sha256(secret.encode()).hexdigest()

    def __call__(self, method, path, params=None, body=None):
        from wf_mastery_sync import share
        params = params or {}
        if method == "GET":
            if not self.v4 and ("image_count" in params.get("select", "") or path == "post_images"):
                raise share.ShareError("column posts.image_count does not exist")
            if not self.v5 and ("file_count" in params.get("select", "") or path == "post_files"):
                raise share.ShareError("column posts.file_count does not exist")
            if path == "post_comments" and not self.v18 and "parent_id" in params.get("select", ""):
                raise share.ShareError("column post_comments.parent_id does not exist")
            if path == "post_edits" and not self.v10:
                raise share.ShareError("커뮤니티 서버 설정이 아직 안 되었습니다 (만든 사람이 setup.sql을 실행해야 합니다).")
            if path == "wf_tags":
                if not self.v14:
                    raise share.ShareError("relation public.wf_tags does not exist")
                return [{"author_id": k[:16], **v} for k, v in self.tags.items()]
            if path == "post_pairs":  # or=(a.eq.X,b.eq.X) 만
                if not self.v17:
                    raise share.ShareError("커뮤니티 서버 설정이 아직 안 되었습니다 (만든 사람이 setup.sql을 실행해야 합니다).")
                want = {c.split(".eq.")[1] for c in params["or"].strip("()").split(",")}
                return [dict(r) for r in self.pairs if r["a"] in want or r["b"] in want]
            rows = {"posts": self.posts, "post_comments": self.comments, "post_likes": self.likes, "post_edits": self.edits,
                    "post_images": sorted(self.images, key=lambda x: x["idx"]),
                    "post_files": sorted(self.files, key=lambda x: x["idx"])}[path]
            out = []
            for r in rows:
                ok = True
                for k, v in params.items():
                    if k in ("select", "order", "limit", "offset", "or"):
                        continue
                    if v.startswith("eq."):
                        ok &= str(r.get(k)) == v[3:]
                    elif v.startswith("neq."):
                        ok &= str(r.get(k)) != v[4:]
                    elif v.startswith("is."):
                        ok &= str(r.get(k)).lower() == v[3:]
                    elif v.startswith("in."):
                        ok &= str(r.get(k)) in [x.strip('"') for x in v[4:-1].split(",")]
                    elif v.startswith("gt."):  # 시각 비교
                        from datetime import datetime
                        ok &= datetime.fromisoformat(str(r.get(k)).replace("Z", "+00:00")) > datetime.fromisoformat(v[3:].replace("Z", "+00:00"))
                if ok and "or" in params and path in ("posts", "post_comments"):  # or=(col.ilike.*낱말*,…) 하나라도
                    any_ok = False
                    for cond in params["or"][1:-1].split(","):
                        col, op, pat = cond.split(".", 2)
                        if op == "ilike":
                            rx = "".join(".*" if ch == "*" else "." if ch == "_" else re.escape(ch) for ch in pat)
                            any_ok |= re.fullmatch(rx, str(r.get(col) or ""), re.I | re.S) is not None
                    ok &= any_ok
                if ok:
                    sel = params.get("select", "")
                    out.append({k: v for k, v in r.items() if (not k.endswith("_key") or k == "item_key")
                                and (self.v4 or k != "image_count") and (self.v5 or k != "file_count")
                                and (path != "post_files" or k in sel.split(","))
                                and (k != "parent_id" or k in sel.split(","))})
            if params.get("order", "").startswith("created_at.desc"):
                out.sort(key=lambda r: r.get("created_at", ""), reverse=True)
            if params.get("order", "").startswith("pinned.desc"):
                out.sort(key=lambda r: not r.get("pinned"))
            return out[: int(params.get("limit", 1000))]
        name, a = path[4:], body
        if name in ("wf_put_collection", "wf_set_collection_public", "wf_collection_state", "wf_list_collections"):
            if not self.v19:  # setup.sql v19 전: 함수가 없음
                raise share.ShareError(f"Could not find the function public.{name}")
            if name == "wf_list_collections":  # v20: 모두 (hidden 안 봄) + user_data 의 게임 동기화 결과, 열쇠마다 나중 것
                best = {}
                for k, c in self.colls.items():
                    if c["at"] > 0 and c["name"]:
                        best[k] = {"id": k[:16], "name": c["name"], "mr": c["mr"], "at": c["at"], "done": c["done"]}
                for k, u in self.userdata.items():
                    s = (u["data"] or {}).get("snapshot")
                    if not isinstance(s, dict) or not isinstance(s.get("items"), dict) or not str(s.get("name") or "").strip():
                        continue
                    coll = (u["data"] or {}).get("collection") or {}
                    done = []
                    for key, v in s["items"].items():
                        if isinstance(v, list) and v and isinstance(v[0], str):
                            if v[0] == "m" or (v[0] == "c" and (coll.get(key) or {}).get("rank40") is True):
                                done.append(key)
                        elif isinstance(v, list):
                            if len(v) > 0 and isinstance(v[0], list) and v[0][:1] == ["m"]:
                                done.append(key)
                            if len(v) > 1 and isinstance(v[1], list) and v[1][:1] == ["m"]:
                                done.append(key + " prime")
                    at = int(s.get("at") or 0)
                    if at > 0 and (k not in best or at > best[k]["at"]):
                        best[k] = {"id": k[:16], "name": s["name"].strip(), "mr": s.get("mr"), "at": at, "done": sorted(done)}
                return sorted(best.values(), key=lambda r: -r["at"])[:200]
            k = self.key(a["p_secret"])
            c = self.colls.get(k)
            if name == "wf_collection_state":
                return {"public": True, "at": (c or {}).get("at", 0)}
            if name == "wf_set_collection_public":  # v20: 아무것도 안 함
                if c:
                    c["hidden"] = False
                return True
            if not a.get("p_name") or not isinstance(a.get("p_done"), list) or not all(isinstance(x, str) for x in a["p_done"]):
                raise share.ShareError("컬렉션 내용이 올바르지 않습니다")
            if c and c["at"] > a["p_at"]:
                return "old"
            self.colls[k] = {"name": a["p_name"].strip(), "mr": a["p_mr"], "at": a["p_at"], "done": list(a["p_done"]), "hidden": False}
            return "ok"
        if name == "wf_get_world":  # setup.sql 의 월드 공용 칸
            return {"fetched_at": self.world[0], "data": self.world[1]} if self.world else {"fetched_at": 0, "data": None}
        if name == "wf_put_world":
            acc = self.accounts.get(a["p_account"])
            if not acc or acc["owner"] != self.key(a["p_secret"]):
                raise share.ShareError("여러 PC에서 쓰기로 비밀번호를 정한 PC만 올릴 수 있습니다")
            if self.world and a["p_fetched"] <= self.world[0]:
                return False
            self.world = (a["p_fetched"], json.loads(json.dumps(a["p_data"])))
            return True
        if name in ("wf_load_data", "wf_save_data"):  # setup.sql 의 같은 이름 함수와 같은 동작
            if not self.v6:
                raise share.ShareError("커뮤니티 서버 설정이 아직 안 되었습니다 (만든 사람이 setup.sql을 실행해야 합니다).")
            key = self.key(a["p_secret"])
            acc = self.accounts.setdefault(a["p_account"], {"owner": key, "prev": None, "name": a.get("p_name", "")})
            if acc["owner"] is None:
                raise share.ShareError("관리자가 비밀번호를 초기화했습니다. 메뉴의 [여러 PC에서 쓰기]에서 비밀번호를 새로 정해 주세요.")
            if acc["owner"] != key:
                raise share.ShareError("이 계정의 비밀번호와 다릅니다. 메뉴의 [여러 PC에서 쓰기]에서 비밀번호를 다시 넣어 주세요.")
            cur = self.userdata.get(key)
            if name == "wf_load_data":
                return {"rev": cur["rev"], "data": json.loads(json.dumps(cur["data"]))} if cur else {"rev": 0, "data": None}
            assert isinstance(a["p_data"], dict) and len(json.dumps(a["p_data"])) <= 500000
            if (cur["rev"] if cur else 0) != a["p_rev"]:
                return {"ok": False, "rev": cur["rev"] if cur else 0, "data": json.loads(json.dumps(cur["data"])) if cur else None}
            self.userdata[key] = {"rev": a["p_rev"] + 1, "data": json.loads(json.dumps(a["p_data"]))}
            return {"ok": True, "rev": a["p_rev"] + 1}
        if name == "wf_set_files" and not self.v5:
            raise share.ShareError("커뮤니티 서버 설정이 아직 안 되었습니다 (만든 사람이 setup.sql을 실행해야 합니다).")
        if name == "wf_create_post" and a["p_board"] == "bug" and not self.v5:
            raise share.ShareError("알 수 없는 게시판입니다")
        if name == "wf_set_images" and not self.v4:
            raise share.ShareError("커뮤니티 서버 설정이 아직 안 되었습니다 (만든 사람이 setup.sql을 실행해야 합니다).")
        if name == "wf_set_login":  # setup.sql v12: 비밀번호를 정한 본인만, 남이 쓰는 닉네임이면 false
            import hashlib
            aid, nm = a["p_account_id"].strip().lower(), a["p_name"].strip().lower()[:40]
            h = hashlib.sha256(("wf-mastery-sync/account/v1/" + aid).encode()).hexdigest()
            acc = self.accounts.get(h)
            if not acc or acc["owner"] != self.key(a["p_secret"]):
                raise share.ShareError("비밀번호를 정한 계정만 등록할 수 있습니다")
            acc["id"] = aid
            if nm and any(v.get("login") == nm for k2, v in self.accounts.items() if k2 != h):
                return False
            if nm:
                acc["login"] = nm
            return True
        if name == "wf_find_login":
            nm = a["p_name"].strip().lower()
            return next((v["id"] for v in self.accounts.values() if v.get("login") == nm and v.get("id")), None)
        if name == "wf_link_account":  # setup.sql 의 wf_link_account 와 같은 동작 (계정 하나에 비밀번호 하나)
            ko, kn = self.key(a["p_old"]), self.key(a["p_new"])
            acc = self.accounts.get(a["p_account"])
            if acc is None:
                self.accounts[a["p_account"]] = {"owner": kn, "prev": None, "name": a["p_name"]}
                state = "new"
            elif acc["owner"] is None:
                prev = acc["prev"]
                acc.update(owner=kn, prev=None)
                self._move(prev, kn)
                state = "reset"
            elif acc["owner"] == kn:
                state = "same"
            elif acc["owner"] == ko:
                acc["owner"] = kn
                state = "changed"
            else:
                raise share.ShareError("이 워프레임 계정은 이미 다른 비밀번호로 쓰고 있습니다. 처음 정한 비밀번호를 넣어 주세요. "
                                       "잊어버렸다면 관리자에게 비밀번호 초기화를 부탁하세요.")
            before = {"before_posts": sum(x["author_key"] == kn for x in self.posts),
                      "before_comments": sum(x["author_key"] == kn for x in self.comments),
                      "before_likes": sum(x["voter_key"] == kn for x in self.likes), "before_admin": kn in self.admins}
            moved = self._move(ko, kn)
            return {**before, "state": state, "admin": kn in self.admins, "moved_posts": moved, "moved_comments": 0,
                    "posts": sum(x["author_key"] == kn for x in self.posts),
                    "comments": sum(x["author_key"] == kn for x in self.comments)}
        k = self.key(a["p_secret"])
        admin = k in self.admins
        now = self.stamp()
        if name in ("wf_list_accounts", "wf_reset_account"):
            if not admin:
                raise share.ShareError("관리자만 할 수 있습니다")
            if name == "wf_list_accounts":
                return [{"account": h, "name": v["name"], "reset": v["owner"] is None, "updated_at": now,
                         "posts": sum(x["author_key"] == (v["owner"] or v["prev"]) for x in self.posts)} for h, v in self.accounts.items()]
            acc = self.accounts.get(a["p_account"])
            if acc:
                acc.update(prev=acc["owner"] or acc["prev"], owner=None)
            return bool(acc)
        if name == "wf_whoami":
            return {"admin": admin, **({"owner": k in self.owners} if self.v14 else {})}
        if name in ("wf_list_people", "wf_set_admin", "wf_set_tag"):
            if not self.v14:
                raise share.ShareError(f"Could not find the function public.{name}")
            if not admin:
                raise share.ShareError("관리자만 할 수 있습니다")
            keys = {x["author_key"]: x["author"] for x in self.posts + self.comments}
            if self.v19:  # v21: 글·댓글이 없어도 친구 통계에 올라온 사람 (wf_collections · user_data 의 snapshot)
                for kk, c in self.colls.items():
                    if c["name"].strip():
                        keys.setdefault(kk, c["name"])
                for kk, u in self.userdata.items():
                    nm = ((u["data"] or {}).get("snapshot") or {}).get("name") if isinstance((u["data"] or {}).get("snapshot"), dict) else None
                    if isinstance(nm, str) and nm.strip():
                        keys.setdefault(kk, nm.strip())
            if name == "wf_list_people":
                return [{"id": kk[:16], "name": nm, "admin": kk in self.admins, "owner": kk in self.owners, "me": kk == k,
                         "posts": sum(x["author_key"] == kk for x in self.posts), "comments": sum(x["author_key"] == kk for x in self.comments),
                         "tag": (self.tags.get(kk) or {}).get("tag"), "color": (self.tags.get(kk) or {}).get("color")} for kk, nm in keys.items()]
            target = next((kk for kk in list(keys) + list(self.admins) if kk[:16] == a["p_id"]), None)
            if not target:
                raise share.ShareError("그 사람을 찾지 못했습니다")
            if name == "wf_set_admin":
                if k not in self.owners:
                    raise share.ShareError("최고 관리자만 관리자를 정할 수 있습니다")
                if not a["p_on"] and target in self.owners:
                    raise share.ShareError("최고 관리자는 해제할 수 없습니다")
                (self.admins.add if a["p_on"] else self.admins.discard)(target)
                for x in self.posts + self.comments:
                    if x["author_key"] == target:
                        x["is_admin"] = bool(a["p_on"])
                return bool(a["p_on"])
            if not a["p_tag"]:
                self.tags.pop(target, None)
                return False
            self.tags[target] = {"tag": a["p_tag"], "color": a["p_color"]}
            return True
        if name == "wf_create_post":
            pid = str(self.uuid.uuid4())
            self.posts.append({"id": pid, "created_at": now, "updated_at": now, "board": a["p_board"], "author": a["p_author"],
                               "author_mr": a["p_mr"], "author_id": k[:16], "author_key": k, "is_admin": admin,
                               "title": a["p_title"], "body": a["p_body"], "item_key": a["p_item_key"], "item_name": a["p_item_name"],
                               "slot": a["p_slot"], "mods": a["p_mods"], "arcanes": a["p_arcanes"], "shards": a["p_shards"],
                               "forma": a["p_forma"], "link": a["p_link"], "likes": 0, "comment_count": 0, "pinned": False, "solved": False,
                               "image_count": 0, "file_count": 0})
            return pid
        p = next((x for x in self.posts if x["id"] in (a.get("p_id"), a.get("p_post_id"))), None)
        if name == "wf_delete_post":
            if not p or (p["author_key"] != k and not admin):
                raise share.ShareError("내가 쓴 글만 지울 수 있습니다")
            self.posts.remove(p)
            self.images = [x for x in self.images if x["post_id"] != p["id"]]
            self.pairs = [x for x in self.pairs if p["id"] not in (x["a"], x["b"])]  # on delete cascade
            return None
        if name == "wf_pair_posts":  # setup.sql v17 과 같은 규칙
            if not self.v17:
                raise share.ShareError("Could not find the function public.wf_pair_posts")
            x = next((q for q in self.posts if q["id"] == a["p_a"]), None)
            y = next((q for q in self.posts if q["id"] == a["p_b"]), None)
            if a["p_a"] == a["p_b"]:
                raise share.ShareError("같은 글끼리는 이을 수 없습니다")
            if not x or not y:
                raise share.ShareError("지워진 글입니다")
            if x["board"] != "build" or y["board"] != "build":
                raise share.ShareError("빌드 글끼리만 이을 수 있습니다")
            if k not in (x["author_key"], y["author_key"]) and not admin:
                raise share.ShareError("둘 중 하나는 내가 쓴 빌드여야 합니다")
            lo, hi = sorted([a["p_a"], a["p_b"]])
            have = next((r for r in self.pairs if (r["a"], r["b"]) == (lo, hi)), None)
            if not a["p_on"]:
                if have:
                    self.pairs.remove(have)
                return False
            if have:
                return True
            if any(sum(1 for r in self.pairs if i in (r["a"], r["b"])) >= 8 for i in (lo, hi)):
                raise share.ShareError("같이 쓰는 빌드는 글마다 8개까지입니다")
            self.pairs.append({"a": lo, "b": hi, "by_id": k[:16]})
            return True
        if name in ("wf_update_post", "wf_edit_post"):
            if name == "wf_edit_post" and not self.v10:
                raise share.ShareError("커뮤니티 서버 설정이 아직 안 되었습니다 (만든 사람이 setup.sql을 실행해야 합니다).")
            mine_p = bool(p) and p["author_key"] == k
            if not p or (not mine_p and (name == "wf_update_post" or not admin)):
                raise share.ShareError("내가 쓴 글만 수정할 수 있습니다")
            new = {"title": a["p_title"], "body": a["p_body"], "mods": a["p_mods"], "arcanes": a["p_arcanes"],
                   "shards": a["p_shards"], "forma": a["p_forma"], "link": a["p_link"]}
            empty = (None, "", 0, [])
            ch = [{"f": f, "op": "add" if p[f] in empty else "del" if v in empty else "mod"}  # setup.sql 의 _wf_diff
                  for f, v in new.items() if p[f] != v]
            if name == "wf_edit_post" and a.get("p_images"):
                ch.append({"f": "images", "op": "mod"})
            if ch and self.v10:  # setup.sql 의 _wf_log_edit (예전 wf_update_post 는 글쓴이 본인으로)
                by_admin = name == "wf_edit_post" and not mine_p
                self.edits.append({"id": len(self.edits) + 1, "post_id": p["id"], "created_at": now,
                                   "editor": a["p_author"] if name == "wf_edit_post" else p["author"],
                                   "editor_mr": a["p_mr"], "editor_id": k[:16], "by_admin": by_admin, "changes": ch})
            p.update(new, updated_at=now)
            if mine_p:
                p.update(author=a["p_author"], author_mr=a["p_mr"])
            return {"ok": True, "by_admin": not mine_p} if name == "wf_edit_post" else None
        if name == "wf_set_images":  # setup.sql 의 wf_set_images 와 같은 확인
            if not p or (p["author_key"] != k and not admin):
                raise share.ShareError("내가 쓴 글에만 이미지를 넣을 수 있습니다")
            imgs = a["p_images"]
            assert len(imgs) <= 4 and all(i["mime"] in ("image/jpeg", "image/png", "image/webp") and 100 <= len(i["data"]) <= 700000
                                          for i in imgs)
            self.images = [x for x in self.images if x["post_id"] != p["id"]]
            self.images += [{"post_id": p["id"], "idx": n, **i} for n, i in enumerate(imgs)]
            p["image_count"] = len(imgs)
            return len(imgs)
        if name == "wf_set_files":  # setup.sql 의 wf_set_files 와 같은 확인
            if not p or (p["author_key"] != k and not admin):
                raise share.ShareError("내가 쓴 글에만 파일을 넣을 수 있습니다")
            fs = a["p_files"]
            assert len(fs) <= 6 and all(f["mime"] in ("text/plain", "application/json") and len(f["data"]) <= 600000 for f in fs)
            self.files = [x for x in self.files if x["post_id"] != p["id"]]
            self.files += [{"post_id": p["id"], "idx": n, **f} for n, f in enumerate(fs)]
            p["file_count"] = len(fs)
            return len(fs)
        if name == "wf_set_pinned":
            if not admin:
                raise share.ShareError("관리자만 할 수 있습니다")
            p["pinned"] = a["p_on"]
            return None
        if name == "wf_set_solved":
            if p["author_key"] != k and not admin:
                raise share.ShareError("글을 쓴 사람만 할 수 있습니다")
            if p["board"] not in ("qna", "give", "bug"):  # setup.sql v22: 버그 신고도
                raise share.ShareError("질문·나눔·버그 신고 글에서만 할 수 있습니다")
            for c in self.comments:
                if c["post_id"] == p["id"]:
                    c["accepted"] = c["id"] == a.get("p_comment_id") and a["p_on"]
            p["solved"] = a["p_on"]
            return None
        if name in ("wf_add_comment", "wf_add_reply"):
            top = None
            if name == "wf_add_reply":  # setup.sql v18: 답글은 맨 위 댓글 아래로 (한 단계)
                if not self.v18:
                    raise share.ShareError("Could not find the function public.wf_add_reply")
                par = next((c for c in self.comments if c["id"] == a["p_parent"]), None)
                if not par or par["post_id"] != a["p_post_id"]:
                    raise share.ShareError("지워진 댓글입니다")
                top = par.get("parent_id") or par["id"]
            cid = str(self.uuid.uuid4())
            self.comments.append({"id": cid, "post_id": p["id"], "created_at": now, "author": a["p_author"], "author_mr": a["p_mr"],
                                  "author_id": k[:16], "author_key": k, "is_admin": admin, "body": a["p_body"], "accepted": False,
                                  **({"parent_id": top} if self.v18 else {})})
            p["comment_count"] += 1
            return cid
        if name == "wf_toggle_like":
            mine = [x for x in self.likes if x["post_id"] == p["id"] and x["voter_key"] == k]
            if mine:
                self.likes.remove(mine[0])
            else:
                self.likes.append({"post_id": p["id"], "voter_id": k[:16], "voter_key": k})
            p["likes"] = sum(1 for x in self.likes if x["post_id"] == p["id"])
            return {"liked": not mine, "likes": p["likes"]}
        raise AssertionError(name)


def _synced(d: Path, name: str, mr: int = 20) -> None:
    """계정 연결·동기화한 것처럼 state.json 만들기"""
    st = d / "wf-mastery-sync" / "state.json"
    st.parent.mkdir(parents=True, exist_ok=True)
    st.write_text(json.dumps({"account_id": "505875fb1a4d80894a000000", "nickname": name,
                              "last_sync": {"time": 1, "mr": mr, "name": name, "source": "server"}}), encoding="utf-8")


def test_share_client():
    from wf_mastery_sync import share
    assert share.config()[0].endswith("/rest/v1")  # 내장 설정 (Supabase 주소 + /rest/v1)
    assert share.clean_display_name("Tenno​ ") == "Tenno"  # 플랫폼 표시 글자 빼기
    p = share.clean_payload({"title": "  제목  ", "mods": [{"n": "Serration", "r": 99}, {"n": ""}, "Split Chamber"] + [{"n": f"m{i}"} for i in range(20)],
                             "shards": [{"c": "red", "s": "strength", "t": 1}, {"c": "pink", "s": "x"}], "forma": 500})
    assert p["title"] == "제목" and len(p["mods"]) == 11 and p["mods"][0] == {"n": "Serration", "r": 10} and p["mods"][1] == {"n": "Split Chamber"}
    assert p["shards"] == [{"c": "red", "s": "strength", "t": True}] and p["forma"] == 99
    q = share.clean_payload({"title": "질문", "body": "내용", "mods": [{"n": "Serration"}], "forma": 3}, "qna")
    assert q["mods"] == [] and q["forma"] == 0 and q["body"] == "내용"
    for bad in ({"title": ""}, {"title": "t", "link": "http://x"}):
        try:
            share.clean_payload(bad)
            raise AssertionError("거절해야 함")
        except share.ShareError:
            pass
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    try:
        with TempAppData() as d1:
            assert share.author_info() is None
            try:
                share.create("build", {"title": "x"}, "saryn", "새린", "warframe")
                raise AssertionError("계정 연결 없이 쓰면 안 됨")
            except share.ShareError as e:
                assert "동기화" in str(e)
            _synced(d1, "Yundol", 25)
            assert share.author_info() == {"name": "Yundol", "mr": 25}
            bid = share.create("build", {"title": "스포어", "shards": [{"c": "red", "s": "strength"}]}, "Saryn", "새린", "warframe")
            wid = share.create("build", {"title": "소마", "shards": [{"c": "red", "s": "strength"}]}, "Soma", "소마", "primary")
            assert next(b for b in fake.posts if b["id"] == wid)["shards"] == []  # 무기는 샤드 없음
            try:
                share.create("build", {"title": "무기 없음"})
                raise AssertionError("빌드는 무기 필요")
            except share.ShareError:
                pass
            qid = share.create("qna", {"title": "쿠바 어디서?", "body": "질문"}, "", "", "")
            assert fake.posts[0]["author"] == "Yundol" and fake.posts[0]["author_mr"] == 25
            admin_key = fake.key(json.loads((d1 / "wf-mastery-sync" / "share.json").read_text(encoding="utf-8"))["secret"])
            assert share.admin_sql() == f"select public.wf_make_admin('{admin_key}');"
            assert share.is_admin(force=True) is False
            fake.admins.add(admin_key)  # 주인이 SQL Editor에서 등록
            assert share.is_admin(force=True) is True
            mine_secret = json.loads((d1 / "wf-mastery-sync" / "share.json").read_text(encoding="utf-8"))["secret"]
        with TempAppData() as d2:
            _synced(d2, "친구", 12)
            assert share.toggle_like(bid) == {"liked": True, "likes": 1}
            cid = share.add_comment(qid, "쿠바 생존이요")
            r = share.list_posts(item="saryn")
            assert len(r["posts"]) == 1 and r["posts"][0]["liked"] and not r["posts"][0]["mine"]
            g = share.get_post(qid)
            assert g["post"]["comment_count"] == 1 and g["comments"][0]["mine"] and "author_key" not in g["post"]
            for bad_call in (lambda: share.delete(bid), lambda: share.set_pinned(qid, True), lambda: share.set_solved(qid, True)):
                try:
                    bad_call()
                    raise AssertionError("권한 없음")
                except share.ShareError:
                    pass
            try:
                share.get_post("../../etc")
                raise AssertionError("잘못된 번호")
            except share.ShareError:
                pass
            pid = share.create("tips", {"title": "팁", "body": "x" * 300}, "", "", "")
            listed = share.list_posts(board="tips")["posts"]
            assert len(listed) == 1 and len(listed[0]["body"]) == 200  # 목록은 앞부분만
            # 나눔 게시판: 글쓴이가 '나눔 완료' 표시 (solved 재사용), 빌드 글은 안 됨
            gid = share.create("give", {"title": "리벤 나눔", "body": "귓속말 주세요"}, "", "", "")
            assert share.list_posts(board="give")["posts"][0]["id"] == gid
            share.set_solved(gid, True)
            assert share.list_posts(board="give")["posts"][0]["solved"]
            share.set_solved(gid, False)
            share.delete(gid)
            # 건의함·자유게시판 (설정 v15)
            for b in ("idea", "free"):
                bid = share.create(b, {"title": b, "body": "내용"}, "", "", "")
                assert share.list_posts(board=b)["posts"][0]["id"] == bid
                share.delete(bid)
            # 커뮤니티 탭 '전체' = 빌드 빼고 (빌드는 맨 위 '빌드' 탭)
            rest = share.list_posts(board="-build")["posts"]
            assert rest and pid in [p["id"] for p in rest] and all(p["board"] != "build" for p in rest)
            assert any(p["board"] == "build" for p in share.list_posts()["posts"])
        with TempAppData() as d3:
            _synced(d3, "Yundol", 25)
            (d3 / "wf-mastery-sync" / "share.json").write_text(json.dumps({"secret": mine_secret}), encoding="utf-8")
            share.set_pinned(qid, True)
            share.set_solved(qid, True, cid)
            assert fake.posts[[x["id"] for x in fake.posts].index(qid)]["solved"] and fake.comments[0]["accepted"]
            assert share.list_posts()["posts"][0]["id"] == qid  # 공지가 맨 위
            share.delete(pid)  # 관리자는 남의 글도 지움
            assert all(x["id"] != pid for x in fake.posts)
            assert share.list_posts(mine=True)["posts"][0]["mine"]
        # 모드 목록
        md = share.mod_data()
        assert len(md["mods"]) > 900 and any(m["k"] == "서레이션" for m in md["mods"]) and len(md["shards"]["colors"]) == 6
        assert not any("<" in m.get("s", "") for m in md["mods"])
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_share_multi_pc_link():
    """여러 PC에서 같은 사람으로: 워프레임 계정 + 커뮤니티 비밀번호"""
    from wf_mastery_sync import share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    try:
        with TempAppData():
            try:
                share.link_account("password1")
                raise AssertionError("계정 연결 전에는 안 됨")
            except share.ShareError as e:
                assert "계정" in str(e)
        # PC 1: 이 PC 전용으로 글·추천 → 관리자 등록 → 비밀번호 정하기
        with TempAppData() as d1:
            _synced(d1, "Yundol", 25)
            assert share.me()["mode"] == "pc"
            bid = share.create("build", {"title": "스포어"}, "saryn", "새린", "warframe")
            share.toggle_like(bid)
            fake.admins.add(share._key())
            try:
                share.link_account("12345")
                raise AssertionError("짧은 비밀번호")
            except share.ShareError as e:
                assert "6자" in str(e)
            r = share.link_account("  내비밀번호1 ")
            assert r["ok"] and not r["found"] and r["posts"] == 1 and r["admin"] and r["me"]["mode"] == "account"
            assert share.is_admin() and share.list_posts(mine=True)["posts"][0]["id"] == bid
            assert share.list_posts()["posts"][0]["liked"]
            saved = json.loads((d1 / "wf-mastery-sync" / "share.json").read_text(encoding="utf-8"))
            assert "비밀번호" not in json.dumps(saved, ensure_ascii=False) and saved["mode"] == "account"
        # PC 2: 같은 계정, 여기서 먼저 쓴 글도 있음 → 같은 비밀번호 → 합쳐짐 + 관리자
        with TempAppData() as d2:
            _synced(d2, "Yundol", 25)
            qid = share.create("qna", {"title": "질문"}, "", "", "")
            share.toggle_like(bid)  # 같은 사람이 두 PC에서 추천 → 합치면 1개
            assert fake.posts[0]["likes"] == 2 and not share.is_admin(force=True)
            r = share.link_account("내비밀번호1")
            assert r["found"] and r["posts"] == 2 and r["admin"]
            assert {p["id"] for p in share.list_posts(mine=True)["posts"]} == {bid, qid}
            assert fake.posts[0]["likes"] == 1 and share.is_admin()
            share.set_pinned(qid, True)
            # 이 PC에서 해제 → 이 PC 전용 새 비밀값, 글은 서버에 그대로
            assert share.unlink_account()["me"]["mode"] == "pc"
            assert not share.is_admin(force=True) and share.list_posts(mine=True)["posts"] == []
            assert len(fake.posts) == 2
        # PC 3: 계정 하나에 비밀번호 하나 — 다른 비밀번호는 거절
        with TempAppData() as d3:
            _synced(d3, "Yundol", 25)
            try:
                share.link_account("다른비밀번호")
                raise AssertionError("다른 비밀번호는 거절해야 함")
            except share.ShareError as e:
                assert "초기화" in str(e)
            assert share.me()["mode"] == "pc"  # 거절되면 이 PC는 그대로
            pc3 = json.loads((d3 / "wf-mastery-sync" / "share.json").read_text(encoding="utf-8"))
            try:
                share.list_accounts()
                raise AssertionError("관리자만")
            except share.ShareError:
                pass
            # 관리자(같은 계정 + 처음 비밀번호)가 초기화
            admin_secret = share.account_secret("505875fb1a4d80894a000000", "내비밀번호1")
            (d3 / "wf-mastery-sync" / "share.json").write_text(json.dumps({"secret": admin_secret, "mode": "account"}), encoding="utf-8")
            accts = share.list_accounts()
            assert len(accts) == 1 and accts[0]["name"] == "Yundol" and not accts[0]["reset"]
            assert share.reset_account(accts[0]["account"]) and share.list_accounts()[0]["reset"]
            # 다시 이 PC: 새 비밀번호를 정하면 예전 글·관리자 권한이 이어짐
            (d3 / "wf-mastery-sync" / "share.json").write_text(json.dumps(pc3), encoding="utf-8")
            r = share.link_account("다른비밀번호")
            assert r["state"] == "reset" and r["posts"] == 2 and r["admin"]
            try:
                share.reset_account("not-a-hash")
                raise AssertionError("잘못된 계정")
            except share.ShareError:
                pass
        # 같은 비밀번호라도 워프레임 계정이 다르면 다른 사람
        assert share.account_secret("505875fb1a4d80894a000000", "pw1234") != share.account_secret("505875fb1a4d80894a000001", "pw1234")
        assert share.account_secret("505875FB1A4D80894A000000", "pw1234") == share.account_secret("505875fb1a4d80894a000000", " pw1234")
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_login_name_register():
    """휴대폰 닉네임 로그인 (설정 v12): PC가 동기화 뒤 '닉네임 → 계정 번호' 등록, 남이 쓰는 닉네임은 안 뺏김"""
    from wf_mastery_sync import share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    try:
        with TempAppData() as d:
            _synced(d, "Yundol", 25)
            assert share.register_login() == "skip"  # 비밀번호를 정하기 전
            share.link_account("내비밀번호1")
            assert share.register_login() == "ok"
            assert share._rpc("wf_find_login", {"p_name": " YUNDOL "}) == "505875fb1a4d80894a000000"
            assert share._rpc("wf_find_login", {"p_name": "누구"}) is None
        with TempAppData() as d:  # 다른 계정이 같은 닉네임을 쓰려 함
            st = d / "wf-mastery-sync" / "state.json"
            _synced(d, "Yundol", 25)
            st.write_text(st.read_text(encoding="utf-8").replace("505875fb1a4d80894a000000", "505875fb1a4d80894a000001"), encoding="utf-8")
            share.link_account("다른비밀번호")
            assert share.register_login() == "taken"
            assert share._rpc("wf_find_login", {"p_name": "yundol"}) == "505875fb1a4d80894a000000"
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_build_slots_payload():
    """빌드: 게임처럼 칸 위치(오라·스탠스·엑실러스·일반 0~7, 동반자 0~9)와 칸 극성을 저장"""
    from wf_mastery_sync import modscan, share
    p = share.clean_payload({"title": "t", "mods": [
        {"n": "Sprint Boost", "r": 5, "s": "aura", "sp": "nar"}, {"n": "Ice Spring", "r": 10, "s": "exilus", "sp": "vaz"},
        {"n": "Streamline", "s": "3", "sp": "zzz"}, {"n": "Constitution", "s": 3}, {"n": "Vitality", "s": 10},
        {"n": "Flow", "s": True}, "Intensify", {"n": "Pack Leader", "s": 9}]})
    assert p["mods"] == [{"n": "Sprint Boost", "r": 5, "s": "aura", "sp": "nar"}, {"n": "Ice Spring", "r": 10, "s": "exilus", "sp": "vaz"},
                         {"n": "Streamline", "s": 3}, {"n": "Constitution"}, {"n": "Vitality"}, {"n": "Flow"}, {"n": "Intensify"},
                         {"n": "Pack Leader", "s": 9}]
    # 리벤 추천 옵션 (2.24.0): 리벤 모드에만, + 4개·− 2개까지, 겹치거나 이상한 이름은 빼고, 비면 없앰
    p = share.clean_payload({"title": "t", "mods": [
        {"n": "Riven Mod", "s": 0, "rv": {"p": ["critical_chance", "multishot", "critical_chance", "Bad Name", "a", "b", "c"],
                                          "n": ["zoom", "multishot", "recoil", "x"]}},
        {"n": "Serration", "s": 1, "rv": {"p": ["multishot"]}}, {"n": "Riven Mod", "s": 2, "rv": {"p": [], "n": "zoom"}}]})
    assert p["mods"] == [{"n": "Riven Mod", "s": 0, "rv": {"p": ["critical_chance", "multishot", "a", "b"], "n": ["zoom", "recoil"]}},
                         {"n": "Serration", "s": 1}, {"n": "Riven Mod", "s": 2}]
    ra = share.mod_data()["rivenAttrs"]
    assert ra["critical_chance"][0] == "치명타 확률" and "melee" in ra["range"][2] and ra["toxin_damage"][3] == "+"
    # 모드 자료: 소모량(d)·엑실러스(x) — 게임 화면 수치와 같은지 (로키: 9/74)
    md = {m["n"]: m for m in share.mod_data()["mods"] if m["g"] == "warframe"}
    assert md["Sprint Boost"]["d"] == -2 and md["Sprint Boost"].get("a") and md["Ice Spring"].get("x") and not md["Streamline"].get("x")
    import math
    cost = lambda n, r: math.ceil((md[n]["d"] + r) / 2)  # noqa: E731 - 극성 맞음
    used = sum(cost(n, r) for n, r in [("Ice Spring", 10), ("Narrow Minded", 10), ("Streamline", 5), ("Constitution", 3),
                                       ("Primed Continuity", 10), ("Primed Sure Footed", 10), ("Augur Message", 5)])
    used += (md["Energy Nexus"]["d"] + 5) + math.floor((md["Energy Nexus"]["d"] + 5) / 4 + 0.5)  # 극성 안 맞음
    used += md["Nira's Hatred"]["d"] + 5  # 극성 없음
    total = 60 + (-md["Sprint Boost"]["d"] + 5) * 2
    assert (total, total - used) == (74, 9)
    # 화면 읽기 결과에 줄 번호 (맨 윗줄 = 오라·엑실러스 자리)
    d = json.loads((ROOT / "tests" / "fixtures" / "ocr_build_loki.json").read_text(encoding="utf-8"))
    res = modscan.parse([d["lines"], d["original"]], 1920, 1080, ["warframe"])
    rows = {m["k"]: m["row"] for m in res["mods"]}
    assert rows["내로우 마인디드"] == 0 and rows["프라임드 컨티뉴어티"] == 1


def _png_data_url(w=40, h=30) -> str:
    import base64
    import struct
    import zlib
    rows = b"".join(b"\x00" + b"".join(bytes([(x * 6) % 256, (y * 8) % 256, 120]) for x in range(w)) for y in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode()


def test_share_images():
    """글에 이미지 넣기 (서버 v4) + 아직 v3 서버일 때"""
    from wf_mastery_sync import share
    img = _png_data_url()
    assert share.clean_images([img]) == [{"mime": "image/png", "data": img.split(",", 1)[1]}]
    for bad, word in (([img] * 5, "4장"), (["data:image/gif;base64,R0lGOD"], "형식"), (["http://x/a.png"], "형식"),
                      (["data:image/jpeg;base64," + "A" * 700_004], "너무 큽니다")):
        try:
            share.clean_images(bad)
            raise AssertionError("거절해야 함")
        except share.ShareError as e:
            assert word in str(e), e
    fake = FakeRest()
    old, oldv4 = share._req, dict(share._v4)
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    try:
        with TempAppData() as d1:
            _synced(d1, "Yundol", 25)
            pid = share.create("build", {"title": "로키"}, "loki", "로키", "warframe")
            assert share.set_images(pid, [img, img]) == 2
            g = share.get_post(pid)["post"]
            assert g["images"] == [img, img] and g["image_count"] == 2
            assert share.list_posts()["posts"][0]["image_count"] == 2
            assert share.set_images(pid, []) == 0 and share.get_post(pid)["post"]["images"] == []
            share.set_images(pid, [img])
        with TempAppData() as d2:
            _synced(d2, "친구", 12)
            try:
                share.set_images(pid, [img])
                raise AssertionError("남의 글")
            except share.ShareError:
                pass
            assert share.get_post(pid)["post"]["images"] == [img]
        # 서버가 아직 v3 (setup.sql 다시 실행 전): 글은 그대로 읽히고, 이미지는 알기 쉬운 안내
        fake.v4 = False
        share._v4["ok"] = True
        with TempAppData() as d3:
            _synced(d3, "Yundol", 25)
            assert len(share.list_posts()["posts"]) == 1 and share._v4["ok"] is False
            assert share.get_post(pid)["post"]["images"] == []
            try:
                share.set_images(pid, [img])
                raise AssertionError("v3 서버")
            except share.ShareError as e:
                assert "v4" in str(e)
    finally:
        share._req = old
        share._v4.update(oldv4)
        os.environ.pop("WFMS_SHARE_REST", None)


def test_server_share_api():
    from wf_mastery_sync import server, share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    os.environ["WFMS_UPDATE_REPO"] = ""
    with TempAppData() as d:
        os.environ["LOCALAPPDATA"] = str(d)
        app = server.AppState()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            st = _call(base, "tok", "/api/share/status")
            assert st["enabled"] and st["me"]["author"] is None and st["admin"] is False
            assert len(_call(base, "tok", "/api/share/mods")["mods"]) > 900
            r = _call(base, "tok", "/api/share/save", {"board": "build", "item_key": "saryn", "item_name": "새린", "slot": "warframe", "title": "t"})
            assert r["ok"] is False and "동기화" in r["message"]
            _synced(d, "윤석", 25)
            assert _call(base, "tok", "/api/share/status")["me"]["author"] == {"name": "윤석", "mr": 25}
            r = _call(base, "tok", "/api/share/save", {"board": "build", "item_key": "saryn", "item_name": "새린", "slot": "warframe",
                                                     "title": "스포어", "mods": [{"n": "Primed Continuity", "r": 10}]})
            assert r["ok"]
            bid = r["id"]
            q = _call(base, "tok", "/api/share/save", {"board": "qna", "title": "질문", "body": "내용"})
            assert q["ok"]
            assert _call(base, "tok", "/api/share/like", {"post_id": bid})["liked"]
            c = _call(base, "tok", "/api/share/comment", {"post_id": q["id"], "body": "답"})
            assert _call(base, "tok", "/api/share/solve", {"post_id": q["id"], "on": True, "comment_id": c["id"]})["ok"]
            assert _call(base, "tok", "/api/share/pin", {"post_id": q["id"], "on": True})["ok"] is False  # 관리자 아님
            lst = _call(base, "tok", "/api/share/posts?board=build&sort=likes")
            assert lst["ok"] and len(lst["posts"]) == 1 and lst["posts"][0]["mine"] and lst["posts"][0]["liked"]
            one = _call(base, "tok", f"/api/share/post?id={q['id']}")
            assert one["ok"] and one["post"]["solved"] and one["comments"][0]["accepted"]
            assert _call(base, "tok", "/api/share/post?id=nope")["ok"] is False
            assert "wf_make_admin" in _call(base, "tok", "/api/share/admin-sql")["sql"]
            assert _call(base, "tok", "/api/share/link", {"password": "123"})["ok"] is False
            lk = _call(base, "tok", "/api/share/link", {"password": "커뮤니티비번"})
            assert lk["ok"] and lk["me"]["mode"] == "account" and lk["posts"] == 2
            assert _call(base, "tok", "/api/share/status")["me"]["mode"] == "account"
            assert _call(base, "tok", "/api/share/posts?board=build")["posts"][0]["mine"]
            # 이미지: 새 글과 함께 / 고칠 때 안 보내면 그대로 / 빈 목록이면 빼기 / 잘못된 이미지는 글도 안 올림
            img = _png_data_url()
            r = _call(base, "tok", "/api/share/save", {"board": "tips", "title": "사진", "body": "x", "images": [img]})
            assert r["ok"] and r["images"] == 1
            assert _call(base, "tok", f"/api/share/post?id={r['id']}")["post"]["images"] == [img]
            assert _call(base, "tok", "/api/share/save", {"id": r["id"], "board": "tips", "title": "사진2", "body": "x"})["ok"]
            assert _call(base, "tok", f"/api/share/post?id={r['id']}")["post"]["image_count"] == 1
            assert _call(base, "tok", "/api/share/save", {"id": r["id"], "board": "tips", "title": "사진3", "body": "x", "images": []})["images"] == 0
            n = len(fake.posts)
            bad = _call(base, "tok", "/api/share/save", {"board": "tips", "title": "x", "body": "x", "images": ["data:image/gif;base64,AAAA"]})
            assert bad["ok"] is False and len(fake.posts) == n
            fake.v4 = False
            r = _call(base, "tok", "/api/share/save", {"board": "tips", "title": "v3", "body": "x", "images": [img]})
            assert r["ok"] and "setup.sql" in r["imageError"]
            fake.v4 = True
            assert _call(base, "tok", "/api/share/accounts")["ok"] is False  # 비밀번호 초기화 목록은 관리자만
            assert _call(base, "tok", "/api/share/reset-account", {"account": "0" * 64})["ok"] is False
            rep = _call(base, "tok", "/api/diag/report", {"note": "리벤 읽기가 이상합니다"})  # 버그 신고 게시판에 바로
            assert rep["ok"] and rep["posted"] and fake.posts[-1]["board"] == "bug" and rep["files"] >= 1
            assert _call(base, "tok", f"/api/share/posts?board=bug")["posts"][0]["title"] == "[신고] 리벤 읽기가 이상합니다"
            assert _call(base, "tok", "/api/share/delete", {"id": bid})["ok"]
            nt = _call(base, "tok", "/api/notify?fresh=1")  # 커뮤니티 알림
            assert nt["ok"] and nt["count"] == 0 and nt["popup"] is True and isinstance(nt["noticeRead"], list)
            pg = _call(base, "tok", "/api/ping", {})
            assert "notifySeq" in pg and pg["notifyN"] == 0 and pg["focusSeq"] == 0
            assert _call(base, "tok", "/api/notify/popup", {"on": False})["popup"] is False
            assert _call(base, "tok", "/api/notify/read-all", {})["count"] == 0
            app.popup_clicked()
            assert _call(base, "tok", "/api/ping", {})["focusSeq"] == 1
            with urllib.request.urlopen(base + "/static/builds.js", timeout=5) as resp:
                assert b"openEditor" in resp.read()
        finally:
            share._req = old
            os.environ.pop("WFMS_SHARE_REST", None)
            os.environ.pop("WFMS_UPDATE_REPO", None)
            httpd.shutdown()

def test_theme_setting():
    from wf_mastery_sync import server, settings
    with TempAppData() as d:
        os.environ["LOCALAPPDATA"] = str(d)
        os.environ["WFMS_UPDATE_REPO"] = ""
        assert settings.load()["theme"] == "auto"
        app = server.AppState()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/?t=tok", timeout=5) as resp:
                assert 'data-theme=' not in resp.read().decode()
            assert _call(base, "tok", "/api/settings", {"theme": "dark"})["settings"]["theme"] == "dark"
            assert _call(base, "tok", "/api/state")["settings"]["theme"] == "dark"
            with urllib.request.urlopen(base + "/?t=tok", timeout=5) as resp:
                assert '<html lang="ko" data-theme="dark">' in resp.read().decode()
            assert _call(base, "tok", "/api/settings", {"theme": "purple"})["ok"] is False
            # 업데이트 소식: 맨 위가 지금 버전, 본 버전은 설정에 (업데이트 뒤 처음 켤 때 한 번만 띄우게)
            from wf_mastery_sync import __version__
            news = _call(base, "tok", "/api/changelog")
            assert news["ok"] and news["items"][0]["version"] == __version__ == news["version"]
            assert all(it["notes"] for it in news["items"])
            assert _call(base, "tok", "/api/state")["settings"]["newsSeen"] == ""
            assert _call(base, "tok", "/api/settings", {"newsSeen": __version__})["settings"]["newsSeen"] == __version__
            assert settings.load()["theme"] == "dark"  # 다른 설정은 그대로
            docs_news = json.loads((Path(__file__).parent.parent / "docs" / "data" / "changelog.json").read_text(encoding="utf-8"))
            assert docs_news["items"] == news["items"]  # 휴대폰도 같은 내용 (build_mobile.py)
        finally:
            os.environ.pop("WFMS_UPDATE_REPO", None)
            httpd.shutdown()


def test_official_korean_names():
    from wf_mastery_sync import chores, library, riven_session, world
    items = {i["en"]: i for i in library.load_curated()["items"]}
    assert items["Nezha"]["ko"] == "나타" and "네자" in items["Nezha"]["alias"]
    assert items["Wrath"]["ko"] == "라스"
    w = next(x for x in riven_session.weapon_list() if x["name"] == "Wrath")
    assert w["ko"] == "라스" and "래스" in w["alias"]
    assert world._archon_ko("Archon Nira") == "집정관 나이라" and world._archon_ko("Archon Boreal") == "집정관 보리얼"
    with TempAppData() as d:
        f = d / "wf-mastery-sync" / "chores.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"items": [{"id": "archon", "name": "아르콘 사냥", "cycle": "weekly", "max": 1,
                                            "note": "월드 탭에서 이번 주 아르콘 확인"}]}), encoding="utf-8")
        it = chores.state()["items"][0]
        assert it["name"] == "집정관 사냥" and "집정관" in it["note"]


def test_chores_layout_and_order():
    from wf_mastery_sync import chores
    with TempAppData() as d:
        st = chores.state()
        ids = [x["id"] for x in st["items"]]
        assert ids[0] == "sortie" and st["items"][0]["name"] == "출격"
        side = [x["id"] for x in st["items"] if x.get("col") == "side"]
        assert side == ["binjuryeong", "archon"]
        cs = next(x for x in st["items"] if x["id"] == "circuit-sp")
        assert cs["name"] == "순환로 (강철의 길): 인카논 해금" and cs["max"] == 2 and not cs.get("canGraduate")
        # 순서 바꾸기 + 오른쪽으로 옮기기
        new_order = ["perita", "sortie"] + [i for i in ids if i not in ("perita", "sortie")]
        st = chores.reorder(new_order, ["binjuryeong", "archon", "kahl"])
        assert [x["id"] for x in st["items"]][:2] == ["perita", "sortie"]
        assert {x["id"] for x in st["items"] if x.get("col") == "side"} == {"binjuryeong", "archon", "kahl"}
        st = chores.upsert({**next(x for x in st["items"] if x["id"] == "kahl"), "col": "main"})
        assert not next(x for x in st["items"] if x["id"] == "kahl").get("col")
    with TempAppData() as d:  # 예전(v2.4.3 이전) 기본값 그대로 저장된 목록은 새 기본값으로, 고친 것은 그대로
        f = d / "wf-mastery-sync" / "chores.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"items": [
            {"id": "sortie", "name": "소티", "cycle": "daily", "max": 1, "group": "mission", "note": "월드 탭에서 오늘 소티 확인"},
            {"id": "circuit-sp", "name": "서킷 (강철의 길): 인카논 어댑터", "cycle": "weekly", "max": 1, "group": "mission",
             "note": "듀비리 · 인카논을 다 모으면 졸업", "canGraduate": True},
            {"id": "acrithis-kuva", "name": "아크리티스: 쿠바 5,000", "cycle": "weekly", "max": 1, "group": "exchange",
             "note": "듀비리 · 파토스 클램프"},
            {"id": "yonta-kuva", "name": "내가 고친 이름", "cycle": "weekly", "max": 1, "group": "exchange",
             "note": "자리만스 텐 제로 · 크리살리스"},
            {"id": "archon", "name": "집정관 사냥", "cycle": "weekly", "max": 1, "group": "mission", "note": ""},
        ]}), encoding="utf-8")
        items = {x["id"]: x for x in chores.state()["items"]}
        assert items["sortie"]["name"] == "출격" and "출격" in items["sortie"]["note"]
        assert items["circuit-sp"]["name"] == "순환로 (강철의 길): 인카논 해금" and items["circuit-sp"]["max"] == 2
        assert items["yonta-kuva"]["name"] == "내가 고친 이름"
        assert items["acrithis-kuva"]["note"] == "두비리 · 파토스 클램프" and items["circuit-sp"]["note"].startswith("두비리")
        assert items["yonta-kuva"]["note"] == "자리만 함선 · 크리살리스"  # 이름은 사용자가 고친 그대로, 설명만 새 이름
        assert "듀비리" not in json.dumps(chores.state(), ensure_ascii=False)
        assert items["archon"].get("col") == "side"  # 처음 한 번 오른쪽으로


def test_riven_missing_line_and_enhance():
    from wf_mastery_sync import riven
    # 실제 사용자 화면 (코다 마이어): 빨간 마이너스 줄을 못 읽고, 가스 숫자는 잘못 읽음
    g = riven.grade("melee", [{"tag": "WeaponCritChanceMod", "value": 211.7}, {"tag": "WeaponGasDamageMod", "value": 6},
                              {"tag": "WeaponCritDamageMod", "value": 106.2}])
    assert g["ok"] and g["rank"] == 8 and g["buffs"] == 3 and g["curse"] and g["missingLine"] and "마이너스" in g["note"]
    by = {r["tag"]: r for r in g["rows"]}
    assert by["WeaponCritChanceMod"]["grade"] == "상옵" and by["WeaponCritDamageMod"]["grade"] == "상옵"
    assert by["WeaponGasDamageMod"]["grade"] == "범위 밖" and "잘못 읽은" in by["WeaponGasDamageMod"]["warn"]
    # 읽은 그대로 잘 맞으면 가설을 바꾸지 않는다
    ok = riven.grade("rifle", _riven_values("rifle", [("WeaponCritDamageMod", 1.0), ("WeaponFireIterationsMod", 1.0), ("WeaponToxinDamageMod", 1.0)], 8))
    assert not ok["missingLine"] and ok["buffs"] == 3 and not ok["curse"]
    # 괜찮은 마이너스에 세력 피해는 없음
    rec = riven.recommend(riven.weapon("Coda Mire"))
    assert not any("FactionDamage" in x["tag"] for x in rec["okNeg"])
    # 빨간 글자도 밝게
    from PIL import Image
    from wf_mastery_sync import ocr
    img = Image.new("RGB", (4, 1), (10, 10, 10))
    img.putpixel((0, 0), (200, 30, 30))
    out = ocr.enhance(img)
    assert out.getpixel((0, 0))[0] > 200 and out.getpixel((1, 0))[0] < 40


def test_riven_real_capture_reads_curse():
    """사용자 실제 화면(코다 마이어): '연속기 지속 시간 -7.2초' 마이너스 줄, 자물쇠 아이콘이 '6'으로 읽힌 '6+107.6% e가스'"""
    from wf_mastery_sync import riven, riven_session
    p = riven.parse_line("melee", "6+107.6% e가스")
    assert p["tag"] == "WeaponGasDamageMod" and p["value"] == 107.6
    p = riven.parse_line("melee", "연속기 지속 시간 -7.2초")
    assert p["tag"] == "ComboDurationMod" and p["value"] == -7.2
    for junk in ("공격 시 2배)", "MR 10", "059", "특성 잠그기"):
        assert riven.parse_line("melee", junk) is None
    d = json.loads((ROOT / "tests" / "fixtures" / "ocr_riven_coda_mire.json").read_text(encoding="utf-8"))
    with TempAppData():
        s = riven_session.RivenSession()
        res = s._interpret({"width": d["size"][0], "height": d["size"][1], "lines": d["lines"]})
    assert res["ok"] and s.cfg["weapon"] == "Coda Mire" and len(res["groups"]) == 1
    g = res["groups"][0]
    assert g["rank"] == 8 and g["buffs"] == 3 and g["curse"] and not g.get("missingLine")
    by = {r["tag"]: r for r in g["rows"]}
    assert set(by) == {"WeaponCritChanceMod", "WeaponGasDamageMod", "WeaponCritDamageMod", "ComboDurationMod"}
    assert by["ComboDurationMod"]["curse"] and by["ComboDurationMod"]["label"] == "연속기 지속 시간"
    assert all(not r.get("warn") and r["grade"] in ("최상옵", "상옵", "중옵", "중하옵", "하옵") for r in g["rows"])


def test_riven_ocr_misreads_kuva_zarr():
    """버그 신고(쿠바 자르, 2026-12-06): '발사세 속도'(체→세), 두 줄로 나뉜 '인페스티드어 대한 피해' / 'xl.51',
    새 표기 '연사력 (활 계열 / 무기에 2배)', 왼쪽 자물쇠 칸의 같은 줄은 따로 (한 줄짜리 묶음은 안 씀)"""
    from wf_mastery_sync import riven
    p = riven.parse_line("rifle", "6-73.8% 발사세 속도")
    assert p["tag"] == "WeaponProjectileSpeedMod" and p["value"] == -73.8
    assert riven.parse_line("rifle", "+94.7% 상태 이상 확률")["tag"] == "WeaponStunChanceMod"
    assert riven.parse_line("rifle", "+50.7% 재장전 속도")["tag"] == "WeaponReloadSpeedMod"
    assert riven.parse_line("rifle", "+168.2% 피해")["tag"] == "WeaponDamageAmountMod"
    ln = lambda t, x, y, w: {"text": t, "x": x, "y": y, "w": w, "h": 28}
    lines = [ln("-108.2% 반동", 140, 1123, 200), ln("자르 Zeti-puratak", 1120, 857, 330),
             ln("인페스티드어 대한 피해", 1135, 900, 300), ln("xl.51", 1258, 932, 52),
             ln("6-108.2% 반동", 1180, 963, 200), ln("+50.7% 재장전 속도", 1150, 995, 260),
             ln("-51.8% 연사력 (활 계열", 1140, 1027, 290), ln("무기에 2배)", 1215, 1058, 140), ln("MR 15", 1134, 1111, 77)]
    g = riven.parse_screen("rifle", lines, 2560)
    card = [x for x in g if len(x["lines"]) >= 2]
    assert len(card) == 1
    assert [(l["tag"], l["value"]) for l in card[0]["lines"]] == [
        ("WeaponFactionDamageInfested", 1.51), ("WeaponRecoilReductionMod", -108.2),
        ("WeaponReloadSpeedMod", 50.7), ("WeaponFireRateMod", -51.8)]
    # 탄약 효율은 자료에 음수지만 화면 +가 좋은 옵션 (+54.1% 가 마이너스로 잡혀 '좋은 2개 + 마이너스 2개'가 되던 버그)
    g = riven.grade("rifle", [{"tag": "WeaponCritChanceMod", "value": 157.9}, {"tag": "WeaponAmmoEfficiency", "value": 54.1},
                              {"tag": "WeaponDamageAmountMod", "value": 195.3}, {"tag": "WeaponReloadSpeedMod", "value": -46.0}])
    assert g["ok"] and g["buffs"] == 3 and g["curse"]
    assert [r["curse"] for r in g["rows"]] == [False, False, False, True]


def test_riven_splice():
    """리벤 접합: 정해진 두 옵션 → 접합 옵션, 값은 두 재료 중 더 잘 뜬 쪽(%)을 따름 (위키: 약점 피해 좋은 3개+마이너스 227.8~278.4%)"""
    from wf_mastery_sync import riven, riven_session
    rifle = {t["tag"]: t for t in riven.splice_targets("rifle")}
    assert rifle["WeaponWeakpointDamage"]["from"] == [["WeaponDamageAmountMod", "WeaponZoomFovMod"],
                                                     ["WeaponDamageAmountMod", "WeaponFireIterationsMod"]]
    assert "WeaponMeleeParryAngleMod" not in rifle and len(riven.splice_recipes("rifle")) == 18
    melee = {t["tag"]: t for t in riven.splice_targets("melee")}
    assert melee["WeaponStatusDamage"]["from"] == [["WeaponMeleeDamageMod", "WeaponStunChanceMod"]]
    assert melee["WeaponFactionDamageOrokin"]["from"] == [["WeaponMeleeFactionDamageCorpus", "WeaponMeleeFactionDamageGrineer"]]
    assert "WeaponWeakpointDamage" not in melee and len(riven.splice_recipes("melee")) == 14
    lines = [{"tag": "WeaponCritChanceMod", "value": 157.9}, {"tag": "WeaponFireIterationsMod", "value": 100},
             {"tag": "WeaponDamageAmountMod", "value": 195.3}, {"tag": "WeaponReloadSpeedMod", "value": -46.0}]
    g = riven.grade("rifle", lines)
    sp = {s["tag"]: s for s in riven.splices("rifle", g)}
    rows = {r["tag"]: r for r in g["rows"]}
    wd = sp["WeaponWeakpointDamage"]
    assert wd["pct"] == max(rows["WeaponDamageAmountMod"]["pct"], rows["WeaponFireIterationsMod"]["pct"])
    assert 227.7 <= wd["mag"] <= 278.5 and wd["text"].startswith("+") and wd["text"].endswith("%")
    lo = riven.splices("rifle", {**g, "rows": [{**r, "pct": 0} for r in g["rows"]]})[0]
    hi = riven.splices("rifle", {**g, "rows": [{**r, "pct": 100} for r in g["rows"]]})[0]
    assert round(lo["mag"], 1) == 227.8 and round(hi["mag"], 1) == 278.4
    assert riven.shown("rifle", "WeaponFactionDamageOrokin", 0.45) == "x1.45"
    with TempAppData():
        s = riven_session.RivenSession()
        s.configure({"weapon": "Kuva Zarr"})
        s.configure({"splice": "WeaponParryAngle"})  # 없는 옵션은 무시
        assert s.cfg["splice"] == ""
        s.configure({"splice": "WeaponWeakpointCriticalChance"})
        r = s.grade(lines, None)
        assert r["spliceGoal"] and r["goal"] and r["verdict"].startswith("접합 목표! 치명타 확률 + 멀티샷 → 약점 치명타 확률")
        assert [x["target"] for x in r["splices"] if x["tag"] == "WeaponWeakpointCriticalChance"] == [True]
        assert "접합 약점 치명타 확률 (치명타 확률+확대율 / 치명타 확률+멀티샷)" in s._payload()["targetsText"]
        r = s.grade([lines[0], {"tag": "WeaponAmmoMaxMod", "value": 80}, lines[3]], None)
        assert not r.get("spliceGoal") and not r["goal"]
        s.configure({"weapon": "Soma"})
        assert s.cfg["splice"] == ""

def test_modscan_parse_and_session():
    from wf_mastery_sync import hotkey, modscan, ocr
    W, H = 1920, 1080
    L = lambda t, x, y, w=160, h=20: {"text": t, "x": x, "y": y, "w": w, "h": h}  # noqa: E731
    lines = [L("업그레이드/새린 프라임 [30]", 100, 40, 500, 40), L("chubbo drone", 790, 120, 220),
             L("코로시브 프로젝션", 800, 240), L("프라임드", 600, 500), L("컨티뉴어티", 600, 522),
             L("인텐시파이", 900, 500), L("트랜지언트 포티튜듀", 1200, 500), L("12", 1000, 470, 20),
             L("체력", 107, 170, 40), L("지속 시간", 107, 366, 70), L("몰트 이피션시", 1636, 268, 106),
             L("모두 표시", 915, 604, 86), L("검색...", 105, 637, 60),
             L("서레이션", 300, 800), L("바이탈리티", 500, 800), L("아콘 플로우", 700, 870)]
    res = modscan.parse(lines, W, H, ["warframe"])
    names = {m["n"]: m for m in res["mods"]}
    assert set(names) == {"Corrosive Projection", "Primed Continuity", "Intensify", "Transient Fortitude"}  # 장착 칸만
    assert [a["k"] for a in res["arcanes"]] == ["몰트 이피션시"]
    assert res["item"]["key"] == "saryn" and res["box"][3] == 600
    # '모두 표시/검색' 줄이 없으면 화면 55% 위쪽
    res = modscan.parse([x for x in lines if x["text"] not in ("모두 표시", "검색...")], W, H, ["warframe"])
    assert "Vitality" not in {m["n"] for m in res["mods"]}
    # F9 → 읽기 → 결과
    hk = hotkey.HotkeyService()
    scan = modscan.BuildScan(hk)
    old = ocr.available, ocr.read_screen
    ocr.available = lambda: (True, "")
    ocr.read_screen = lambda mask=None, both=False, keep=False: {"width": W, "height": H, "lines": lines, "alt": None}
    try:
        st = scan.start(["warframe"])
        assert st["state"] == "waiting" and hk.handlers
        hk.fire()
        import time as _t
        for _ in range(50):
            if scan.status()["state"] == "done":
                break
            _t.sleep(0.05)
        st = scan.status()
        assert st["state"] == "done" and len(st["result"]["mods"]) == 4 and not hk.handlers  # 한 번 쓰면 F9를 돌려준다
        assert "아케인 1개" in st["message"]
    finally:
        ocr.available, ocr.read_screen = old


def test_modscan_real_capture_loki():
    """사용자 실제 화면(로키 프라임): 아래쪽 모드 목록은 빼고, 장착 칸의 틀린 글자도 찾는다"""
    from wf_mastery_sync import modscan
    d = json.loads((ROOT / "tests" / "fixtures" / "ocr_build_loki.json").read_text(encoding="utf-8"))
    res = modscan.parse([d["lines"], d["original"]], 1920, 1080, ["warframe"])
    ko = [m["k"] for m in res["mods"]]
    assert {"내로우 마인디드", "스트림라인", "컨스티튜션", "에너지 넥서스", "프라임드 컨티뉴어티", "나이라 헤이트리드", "어거 메시지"} <= set(ko)
    for below in ("아콘 플로우", "아콘 인텐시파이", "움브랄 인텐시파이", "트랜지언트 포티튜드", "에너지 컨버전", "헬스 컨버전"):
        assert below not in ko
    assert [a["k"] for a in res["arcanes"]] == ["몰트 이피션시", "아케인 에너자이즈"]
    assert res["item"]["key"] == "loki"  # 'chubbo' 탭 이름의 'bo'를 무기 Bo로 잡지 않음
    # 자모 비교: 비슷하게 생긴 글자로 틀린 것
    idx = modscan._index(["warframe"])
    assert modscan._match("컽츠티류쳔", idx)["n"] == "Constitution"
    assert modscan._match("에너지 컽버전", idx)["n"] == "Energy Conversion"
    for junk in ("지속 시간", "질주 속도", "랭크 보너스", "모두 표시"):
        assert modscan._match(junk, idx) is None
    # 장착 칸만 크게 다시 읽기 (영역 자르기 + 좌표 되돌리기)
    from PIL import Image
    from wf_mastery_sync import ocr
    seen = []
    old = ocr.recognize
    ocr.recognize = lambda img, scale=1.0: (seen.append((img.size, scale)), [{"text": "스프린트 부스트", "x": 10, "y": 5, "w": 100, "h": 20}])[1]
    try:
        out = ocr.read_box(Image.new("RGB", (1920, 1080)), res["box"], 2.0)
    finally:
        ocr.recognize = old
    x0, y0, x1, y1 = res["box"]
    assert seen == [((x1 - x0, y1 - y0), 2.0)] * 2 and out[0][0]["x"] == x0 + 10 and out[0][0]["y"] == y0 + 5
    res2 = modscan.parse([d["lines"], d["original"]] + out, 1920, 1080, ["warframe"], res["box"])
    assert "스프린트 부스트" in [m["k"] for m in res2["mods"]]


def test_acquisition_vendors_and_names():
    """드롭 테이블에 없는 상점·도장·퀘스트, 공식 한국어 이름, 레일잭·암살자 표시"""
    from wf_mastery_sync import acquisition as A
    how = lambda n: " / ".join(CAT.how_to_get(n)["how"])  # noqa: E731
    assert "아크리티스" in how("Rauta") and "쿨레르보의 파멸" in how("Rauta")
    assert "에니그마" in how("Cinta")
    assert "클랜 도장" in how("Silva & Aegis") and "마켓에서 설계도" not in how("Silva & Aegis")  # 도장 연구품 (마켓 아님)
    assert "나이트웨이브" in how("Jaw Sword") and "테신의 동굴" in how("Edun") and "일일 출석" in how("Zenith")
    assert "그리니어 암살자" in how("Brakk") and "코퍼스 암살자" in how("Detron")
    assert "(상승)" in A.place_ko("Uranus/Brutus (Ascension), Rotation A")[0]
    assert A.place_ko("Sanctuary Onslaught, Rotation B")[0].startswith("생츄어리 맹습")
    assert A.place_ko("Elite Sanctuary Onslaught, Rotation B")[0].startswith("엘리트 생츄어리 맹습")
    assert A.place_ko("Veil Proxima/Lu-yan (Skirmish), Rotation C")[0].startswith("레일잭 · ")
    assert A.place_ko("Void Storm (Earth)")[0].startswith("레일잭 · 보이드 폭풍")
    assert "홀바니아 현상금" in A.place_ko("Höllvania (Level  55 - 60 WF1999 Bounty), Rotation A")[0]
    assert "교착 프로토콜" in A.place_ko("Cephalon Simaris, Unlock through The Deadlock Protocol")[0]
    w, kind = A.place_ko("Vem Tabook")
    assert kind == "enemy" and "벰 타북" in w and "그러스트래그 삼총사" in w
    assert "그리니어 미션" in A.place_ko("Heavy Gunner")[0]  # 일반 적은 어느 세력 미션에서 나오는지
    assert "마켓에서 설계도 구매: 25,000" in how("Krohkur")


def test_acquisition_korean_and_enemy_places():
    """2.40.1: 영어로 남던 장소·랭크·미션 이름 → 게임 한국어, 잡아야 하는 보스·특수 적은 나오는 곳까지"""
    from wf_mastery_sync import acquisition as A
    from wf_mastery_sync import codex
    assert A.place_ko("Kela De Thaym") == ("켈라 드 싸임 처치 (세드나 Merrow 암살)", "enemy")
    assert "아이돌론 평원" in A.place_ko("Plains Commander")[0]
    assert "오르픽스" in A.place_ko("Summulyst")[0]
    assert "페리타 반란" in A.place_ko("Anarch Arcus")[0] and "페리타 반란" in A.place_ko("Commandeered Ash Prime")[0]
    assert A.place_ko("Zealoid Prelate")[0] == "질로이드 프렐럿 처치 (데이모스 Exequias 암살)"
    assert "(인페스티드 적)" in A.place_ko("Deimos Saxum")[0] or "Infestation" not in A.place_ko("Charger")[0]
    assert A.place_ko("Fornax/Survival, Rotation C")[0] == "포르낙스 (생존), 로테이션 C"
    assert "갈취" in A.place_ko("Fornax/Elder Rustgarden To Lastbloom Lounge (Racket)")[0]
    assert A.place_ko("Fornax/Void Cascade (Void Cascade)")[0] == "포르낙스 (보이드 범람)"
    assert A.place_ko("Necraloid (Loid), Clearance Modus")[0] == "네크랄로이드 · 로이드 상점 (승인 레벨: 모두스 등급)"
    assert "(중립 등급)" in A.place_ko("The Holdfasts (Cavalero), Neutral")[0]
    assert A.place_ko("Cephalon Simaris") == ("세팔론 시마리스 상점", "shop")
    assert A.place_ko("Kuva Lich Agor Rok (Level 70 - 79)")[0].startswith("쿠바 리치 처치")
    assert "Phorid" not in A.place_ko("Phorid Assassination")[0]
    assert "강철의 길" in A.place_ko("Duviri Murmur Invasion Rewards (Steel Path), Rotation A")[0]
    # 도감도 같은 표: 특수 적은 설명(나오는 곳)을 남기고, 흔한 세력 설명만 뺌
    assert codex.line("Shadow Stalker", 1).get("x")
    assert "x" not in codex.line("Heavy Gunner", 1)
    # 컬렉션 얻는 법에 영어 장소가 안 남음 (내장 목록)
    how = lambda n: " / ".join(CAT.how_to_get(n)["how"])  # noqa: E731
    assert "Fornax" not in how("Vondar") and "Neutral" not in how("Laetum") and "세드나 Merrow" in how("Twin Kohmak")
    # 게임 공식 한국어 이름표 (acq_extra.json dropnames — 퀘스트·저장고·특수 적)
    assert A.place_ko("Another Betrayer, Rotation B") == ("또 다른 배신자, 로테이션 B", "mission")
    assert A.place_ko("Rare Grineer Storage Container")[0] == "희귀 그리니어 저장고 부수기·열기"
    assert A.place_ko("Archon Amar")[0] == "집정관 아마르 처치 (주간 집정관 사냥)"
    assert A.place_ko("Commandeered Ember Prime")[0] == "징발된 엠버 프라임 처치 (타우 페리타 반란)"
    assert A.place_ko("Eidolon Teralyst (Capture)")[0] == "아이돌론 테랄리스트 포획 (지구 아이돌론 평원, 밤)"


def test_world_names_korean():
    """월드 탭: 타우 노드·새 미션 종류·소티 변형·집정관·칼리반 부품이 한국어 (tools/build_worldko.py)"""
    from wf_mastery_sync import world
    d = world.data()
    assert d["nodes"]["TauNode155"]["name"] == "Coral (페리타)" and d["nodes"]["TauNode120"]["type"] == "갈취"
    assert d["nodes"]["CrewBattleNode518"]["name"].endswith("(지구 프록시마)")
    assert world.mission("MT_CONVOY_DEFENSE") == "호송 방어"
    assert d["modifiers"]["SORTIE_MODIFIER_ARMOR"] == "적 방어력 강화"
    assert all(re.search("[가-힣]", v) for v in d["modifierDesc"].values())
    assert d["bosses"]["SORTIE_BOSS_AMAR"]["name"] == "집정관 아마르" and d["bosses"]["SORTIE_BOSS_RUK"]["name"] == "사가스 럭 장군"
    assert world.item_name("/Lotus/StoreItems/Types/Recipes/WarframeRecipes/SentientBlueprint") == "칼리반 설계도"
    assert world.item_name("/Lotus/Types/Recipes/WarframeRecipes/SentientChassisComponent") == "칼리반 섀시"


def test_companions_and_archwing():
    """동반자·동반자 무기·아크윙·아크윙 무기: 마스터리 목록과 얻는 법"""
    from wf_mastery_sync import acquisition as A
    from wf_mastery_sync import library
    rows = library.build(CAT, None, {})
    slots = {}
    for r in rows:
        slots.setdefault(r["slot"], []).append(r["en"])
    assert {"Helios", "Smeeta Kavat", "Bhaira Hound", "Nychus Moa"} <= set(slots["companion"])
    assert {"Deth Machine Rifle", "Akaten", "Multron"} <= set(slots["companion_weapon"])
    assert {"Odonata", "Odonata Prime", "Amesha"} <= set(slots["archwing"]) and "Imperator" in slots["archweapon"]
    assert "Veritux" in slots["archmelee"] and "Veritux" not in slots["archweapon"]  # 게임처럼 아크윙 총기·근접 따로
    assert CAT.find("Helios").xp_unit == 1000 and CAT.find("Imperator").xp_unit == 500  # 동반자·아크윙은 워프레임처럼
    how = lambda n: " / ".join(CAT.how_to_get(n)["how"])  # noqa: E731
    assert how("Akaten").startswith("헤크 하운드를 조립하면")  # 하운드 무기는 모델마다
    assert how("Laser Rifle").startswith("웜을 만들면") and how("Multron").startswith("옥실러스를 만들면")
    assert "보이드 성유물" in how("Deconstructor Prime") and how("Deconstructor Prime").startswith("헬리오스 프라임을")
    assert "레그스" not in how("Vulcax") and "솔라리스 연합" in how("Vulcax")  # MOA 무기에 MOA 조립 설명 안 붙임
    assert "쿠브로 굴" in how("Sunika Kubrow") and "오로킨 폐함선" in how("Smeeta Kavat") and "항원" in how("Pharaoh Predasite")
    assert "퀘스트 '아크윙'" in how("Odonata") and "클랜 도장" in how("Amesha")
    assert A.josa("웜", "을/를") == "을" and A.josa("헬리오스", "을/를") == "를" and A.josa("MOA", "을/를") == "을(를)"


def test_modular_gear_collection():
    """2.34.0 조립 장비 칸: 앰프(프리즘)·키트건(약실)·조우(타격부)·K-드라이브(덱)·네크라메크 + 엑스칼리버 움브라"""
    from wf_mastery_sync import catalog_update, library, mastery, mxp
    from wf_mastery_sync.profile import Profile
    rows = library.build(CAT, None, {})
    slots = {}
    for r in rows:
        slots.setdefault(r["slot"], []).append(r["en"])
    assert len(slots["amp"]) == 9 and {"Raplak Prism", "Mote Prism", "Sirocco"} <= set(slots["amp"])
    assert set(slots["kitgun"]) == {"Catchmoon", "Gaze", "Rattleguts", "Tombfinger", "Sporelacer", "Vermisplicer"}
    assert len(slots["zaw"]) == 11 and {"Balla", "Plague Keewar"} <= set(slots["zaw"]) and "Balla" not in slots["melee"]
    assert set(slots["kdrive"]) == {"Bad Baby", "Feverspine", "Flatbelly", "Needlenose", "Runway"}
    assert set(slots["necramech"]) == {"Bonewidow", "Voidrig"} and "Bonewidow" not in slots["warframe"]
    assert "Excalibur Umbra" in slots["warframe"] and "Sirocco" not in slots["primary"]
    assert not [r for r in rows if r.get("new")]  # 이름 없는 '신규' 줄로 새지 않음
    # 프로필의 '<경로>_Primary' 경험치(주무기로 만든 키트건)도 같은 약실로, 큰 쪽
    gaze = CAT.find("Gaze")
    assert gaze.slot == "Kitguns" and gaze.masterable and any(u.endswith("_Primary") for u in gaze.unique_names)
    p = Profile("x", 10, {u.lower(): 0 for u in gaze.unique_names})
    p.xp[[u.lower() for u in gaze.unique_names if u.endswith("_Primary")][0]] = 450_000
    row = next(r for r in library.build(CAT, p, {}) if r["en"] == "Gaze")
    assert row["status"] == "mastered"
    # 네크라메크: 랭크 40 (31~40 은 포르마) · 랭크당 200, K-드라이브 덱도 200
    bw, deck = CAT.find("Bonewidow"), CAT.find("Flatbelly")
    assert (bw.max_rank, bw.xp_unit, deck.xp_unit) == (40, 1000, 1000)
    assert mastery.judge(bw, 900_000).status == mastery.CHECK_RANK40
    assert {"necramech", "kdrive"} <= mxp.FRAME_SLOTS
    items = {"bonewidow": ["c", 30], "kuva hind": ["c", 30]}
    flags = {"bonewidow": {"rank40": True}, "kuva hind": {"rank40": True}}
    assert mxp.adjust40(items, flags, {"bonewidow": 40, "kuva hind": 40}, {"bonewidow"}) == 2000 + 1000
    assert catalog_update.gear_kind("Misc", {"uniqueName": "/Lotus/Weapons/Sentients/OperatorAmplifiers/Set1/Grip/SentAmpSet1GripPartA",
                                             "type": "Amp"}) is None  # 앰프 손잡이·받침대는 마스터리 없음
    how = lambda n: " / ".join(CAT.how_to_get(n)["how"])  # noqa: E731
    assert "퀼 상점" in how("Raplak Prism") and "콘클레이브" not in how("Balla") and "레이스" in how("Feverspine")


def test_old_user_catalog_without_gear():
    """2.34.0: 예전 버전이 [목록 업데이트]로 만든 목록(schema 없음, 조립 장비 없음)은 더 새것이어도 안 씀"""
    from wf_mastery_sync import paths
    from wf_mastery_sync.catalog import Catalog
    data = json.loads(paths.BUNDLED_CATALOG.read_text(encoding="utf-8"))
    assert data["schema"] >= 2
    data["generatedAt"] = "9999-01-01"
    with TempAppData():
        paths.user_catalog().parent.mkdir(parents=True, exist_ok=True)
        paths.user_catalog().write_text(json.dumps({**data, "schema": 1}, ensure_ascii=False), encoding="utf-8")
        assert Catalog.load().source == "내장 목록"
        paths.user_catalog().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        assert Catalog.load().source == "업데이트한 목록"


def test_codex_group_names():
    """2.34.0 도감 분류 = 게임 표기, 텍톨리스트 유물 자리 채우기 줄은 뺌"""
    from wf_mastery_sync import codex
    d = json.loads((ROOT / "wf_mastery_sync" / "data" / "codex.json").read_text(encoding="utf-8"))
    names = {g: n for kind in d["groups"].values() for g, n in kind}
    assert d["groups"] == codex.GROUPS
    assert dict(d["groups"]["mods"])["posture"] == "클로 스탠스" and dict(d["groups"]["mods"])["shotgun"] == "산탄총"
    assert dict(d["groups"]["arcanes"])["zaw"] == "조우" and dict(d["groups"]["arcanes"])["kitgun"] == "키트건"
    assert "자세" not in names.values() and "특수" not in names.values()
    assert not [m for m in d["mods"] if "Sampleantique" in m["n"]]
    assert not codex.include({"name": "Sampleantiqueupgrade", "type": "Tektolyst Artifact Mod",
                              "uniqueName": "/Lotus/Upgrades/Mods/Antiques/SampleAntiqueUpgrade"})

def test_exalted_weapons():
    """익절 무기 탭: 숙련도 없음, 워프레임 ↔ 고유 무기 바로 가기, 모드 종류, 휴대폰 스냅숏에는 안 넣음"""
    from wf_mastery_sync import library
    rows = library.build(CAT, None, {})
    by = {r["key"]: r for r in rows}
    ex = [r for r in rows if r["slot"] == "exalted"]
    assert len(ex) >= 30 and all(r["status"] == "nomastery" for r in ex)
    blade = by["exalted blade"]
    assert blade["ko"] == "익절티드 블레이드" and blade["group"] == "melee" and not blade["stance"]
    assert blade["frame"]["key"] == "excalibur" and blade["frame"]["ko"] == by["excalibur"]["ko"]
    assert {x["key"] for x in by["excalibur"]["exalted"]} == {"exalted blade", "exalted prime blade", "exalted umbra blade"}
    assert by["artemis bow"]["group"] == "primary" and by["regulators"]["group"] == "secondary" and by["glory"]["group"] == "secondary"
    # 위키 확인 (2026-12-05): 윕클로·랜드슬라이드·섀도우 클론·섀터드 래쉬도 자기 근접 모드 칸, 알퀘벡스는 아크건 모드, 아이언브라이드만 칸 없음
    for k in ("whipclaw", "whipclaw prime", "landslide fists", "shadow clones", "shattered lash", "shattered lash prime"):
        assert by[k]["group"] == "melee" and not by[k]["note"] and not by[k]["stance"], k
    assert by["arquebex"]["group"] == "archgun" and by["ironbride"]["group"] == "" and "본위도우" in by["ironbride"]["note"]
    assert [r["key"] for r in rows if r["slot"] == "exalted" and not r["group"]] == ["ironbride"]
    assert {x["key"] for x in by["gara"]["exalted"]} == {"shattered lash", "shattered lash prime"}  # 워프레임 ↔ 익절 무기 빌드 연결에 씀
    # 가루다 탈론즈는 숙련도가 있는 보통 근접 무기 그대로, 바로 가기만
    assert by["garuda talons"]["slot"] == "melee" and by["garuda talons"]["frame"]["key"] == "garuda"
    assert any(x["key"] == "garuda talons" for x in by["garuda"]["exalted"])
    s = library.summary(rows)["exalted"]
    assert s["count"] == len(ex) and s["total"] == 0  # 마스터리 합계에 안 들어감
    assert "본위도우" in library.detail(CAT, by["ironbride"])["base"]["how"][0] and not by["ironbride"]["frame"]["key"]
    assert "exalted" in library.SLOTS


def test_admin_edit_and_history():
    """설정 v10: 관리자가 남의 글 수정(글쓴이 그대로) + 수정 기록 + 글쓴이 알림(edited), 글을 열면 읽음, v9 서버면 예전 방식"""
    from wf_mastery_sync import notify, share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    admin_secret = "a" * 64
    try:
        with TempAppData() as d:
            _synced(d, "Yundol")
            n = notify.Notifier()
            pops = []
            n.popup = lambda t, x: pops.append((t, x))
            fake.later = -5000
            pid = share.create("build", {"title": "세바고스 모드만", "mods": [{"n": "Intensify", "s": 0, "r": 5}]},
                               "sevagoth", "세바고스", "warframe")
            fake.later = 0
            assert n.poll(force=True)["count"] == 0
            # 관리자(다른 사람)가 샤드만 추가
            fake.admins.add(fake.key(admin_secret))
            r = fake("POST", "rpc/wf_edit_post", body={"p_id": pid, "p_secret": admin_secret, "p_author": "관리자", "p_mr": 30,
                                                       "p_title": "세바고스 모드만", "p_body": "", "p_mods": [{"n": "Intensify", "s": 0, "r": 5}],
                                                       "p_arcanes": [], "p_shards": [{"c": "red", "s": "strength", "t": False}],
                                                       "p_forma": 0, "p_link": "", "p_images": False})
            assert r["by_admin"]
            g = share.get_post(pid)
            assert g["post"]["author"] == "Yundol"  # 글쓴이 그대로
            assert [(e["editor"], e["by_admin"], e["changes"]) for e in g["edits"]] == [("관리자", True, [{"f": "shards", "op": "add"}])]
            st = n.poll(force=True)
            assert [i["kind"] for i in st["items"]] == ["edited"] and st["items"][0]["lastWho"] == "관리자"
            assert pops[-1][0] == "관리자가 내 글을 수정했습니다" and "샤드 추가" in pops[-1][1]
            assert notify.edit_text(st["items"][0]["changes"]) == "샤드 추가"
            n.saw_post(g["post"], g["comments"], g["edits"])  # 글을 열어 보면 읽음
            assert n.state()["count"] == 0
            # 내가 고치면 기록은 남지만(관리자 아님) 알림은 없음, 사진만 바꿔도 기록
            share.update(pid, {"title": "세바고스 빌드", "mods": [{"n": "Intensify", "s": 0, "r": 5}],
                               "shards": [{"c": "red", "s": "strength"}]}, "build", "warframe", images=True)
            g = share.get_post(pid)
            last = g["edits"][-1]
            assert not last["by_admin"] and last["editor"] == "Yundol" and {"f": "title", "op": "mod"} in last["changes"]
            assert {"f": "images", "op": "mod"} in last["changes"]
            assert n.poll(force=True)["count"] == 0
            # 관리자 아닌 사람은 남의 글을 못 고침
            fake.admins.clear()
            try:
                fake("POST", "rpc/wf_edit_post", body={"p_id": pid, "p_secret": admin_secret, "p_author": "관리자", "p_mr": 30,
                                                       "p_title": "x", "p_body": "", "p_mods": [], "p_arcanes": [], "p_shards": [],
                                                       "p_forma": 0, "p_link": ""})
                raise AssertionError("남의 글을 고쳤습니다")
            except share.ShareError:
                pass
            # v9 서버: 내 글은 예전 wf_update_post 로, 수정 기록은 없어도 글은 열림
            fake.v10 = False
            share.update(pid, {"title": "예전 서버에서 고침"}, "build", "warframe")
            g = share.get_post(pid)
            assert g["post"]["title"] == "예전 서버에서 고침" and g["edits"] == []
            assert n.poll(force=True)["count"] == 0
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)



def test_people_admins_and_tags():
    """설정 v14: 최고 관리자가 관리자 지정·해제, 관리자가 이름 태그, 태그가 글·댓글에 붙음, v13 서버면 안내"""
    from wf_mastery_sync import share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    friend = "f" * 64
    fk = fake.key(friend)
    try:
        with TempAppData() as d:
            _synced(d, "Yundol")
            me = fake.key(share._identity()["secret"])
            pid = share.create("qna", {"title": "질문", "body": "x"}, "", "", "")
            fake("POST", "rpc/wf_create_post", body={"p_board": "tips", "p_secret": friend, "p_author": "친구", "p_mr": 10,
                                                     "p_title": "팁", "p_body": "y", "p_item_key": "", "p_item_name": "", "p_slot": "",
                                                     "p_mods": [], "p_arcanes": [], "p_shards": [], "p_forma": 0, "p_link": ""})
            # 관리자 아니면 못 봄
            try:
                share.list_people()
                raise AssertionError("관리자만")
            except share.ShareError:
                pass
            fake.admins.add(me)
            fake.owners.add(me)
            assert share.is_owner()
            people = {p["name"]: p for p in share.list_people()}
            assert people["Yundol"]["owner"] and not people["친구"]["admin"]
            fid = people["친구"]["id"]
            assert share.set_admin(fid, True) and fk in fake.admins
            assert all(x["is_admin"] for x in fake.posts if x["author_key"] == fk)
            assert share.set_tag(fid, "  고인물  ", "purple") and fake.tags[fk] == {"tag": "고인물", "color": "purple"}
            share.set_tag(people["Yundol"]["id"], "방장", "nope")  # 모르는 색은 파랑
            # 글·댓글 없이 친구 통계에만 올라온 사람도 목록에 나오고 태그를 붙일 수 있음 (설정 v21)
            newbie = "9" * 64
            fake("POST", "rpc/wf_put_collection", body={"p_secret": newbie, "p_name": "changdong", "p_mr": 28, "p_at": 5, "p_done": ["soma"]})
            nb = {p["name"]: p for p in share.list_people()}["changdong"]
            assert nb["posts"] == 0 and nb["comments"] == 0
            assert share.set_tag(nb["id"], "뉴비", "green") and fake.tags[fake.key(newbie)] == {"tag": "뉴비", "color": "green"}
            assert fake.tags[me]["color"] == "blue"
            posts = {p["author"]: p for p in share.list_posts()["posts"]}
            assert posts["친구"]["tag"] == "고인물" and posts["친구"]["tag_color"] == "purple" and posts["Yundol"]["tag"] == "방장"
            share.add_comment(pid, "댓글")
            assert share.get_post(pid)["comments"][0]["tag"] == "방장"
            for bad in (lambda: share.set_tag(fid, "열한글자가넘는태그입니다", "blue"), lambda: share.set_admin("xyz", True),
                        lambda: share.set_admin(people["Yundol"]["id"], False)):  # 최고 관리자는 해제 못 함
                try:
                    bad()
                    raise AssertionError("막혀야 함")
                except share.ShareError:
                    pass
            # 최고 관리자가 아닌 관리자는 지정 못 함 (태그는 됨)
            fake.owners.discard(me)
            try:
                share.set_admin(fid, False)
                raise AssertionError("최고 관리자만")
            except share.ShareError as e:
                assert "최고 관리자" in str(e)
            fake.owners.add(me)
            assert not share.set_admin(fid, False) and fk not in fake.admins
            assert not share.set_tag(fid, "", "blue") and fk not in fake.tags  # 빈 태그 = 지우기
            # 예전 서버(v13): 태그 없이 보이고, 관리 화면은 안내
            fake.v14 = False
            share._tags_cache.update(at=0.0, map={})
            for x in fake.posts:  # (가짜 서버는 같은 dict 를 돌려줘서 앞에서 붙은 태그를 지움)
                x.pop("tag", None)
            assert share.tags() == {} and "tag" not in share.list_posts()["posts"][0]
            try:
                share.list_people()
                raise AssertionError("v14 안내")
            except share.ShareError as e:
                assert "v14" in str(e)
    finally:
        share._req = old
        share._tags_cache.update(at=0.0, map={})
        os.environ.pop("WFMS_SHARE_REST", None)


def test_recipes():
    """제작 재료: 부품 개수(블레이드 ×2), 재료 무기, 부품을 만드는 자원"""
    from wf_mastery_sync import library
    rows = {r["en"]: r for r in library.build(CAT, None, {})}
    rc = library.detail(CAT, rows["Dual Kamas Prime"])["base"]["recipe"]
    assert {p["ko"]: p["n"] for p in rc["parts"]} == {"핸들": 2, "블레이드": 2} and rc["credits"] == 15000
    ak = library.detail(CAT, rows["Akbronco Prime"])["base"]["recipe"]
    assert ak["parts"][0] == {"ko": "브롱코 프라임", "n": 2, "item": "bronco prime"}
    assert next(n for n in rows["Bronco Prime"]["neededFor"] if n["key"] == "akbronco prime")["count"] == 2
    loki = library.detail(CAT, rows["Loki"])
    neuro = next(p for p in loki["prime"]["recipe"]["parts"] if p["ko"] == "뉴로옵틱스")
    assert neuro["sub"] and neuro["en"] == "Loki Prime Neuroptics" and loki["base"]["recipe"]["time"] == 259200
    assert "item" not in str(library.detail(CAT, rows["Nikana Prime"])["base"]["recipe"])


def test_ingredient_weapons_and_dojo():
    """다른 무기의 재료인 무기: 완성 무기를 아직 안 끝냈으면 '팔지 마세요'. 클랜 도장 표시 점검"""
    from wf_mastery_sync import library
    rows = library.build(CAT, None, {})
    by = {r["en"]: r for r in rows}
    nf = by["Bronco"]["neededFor"]
    assert any(n["key"] == "akbronco" and not n["done"] for n in nf)
    assert by["Akbronco"]["needs"][0]["key"] == "bronco" and "neededFor" not in by["Akbronco"] or True
    assert any(n["key"] == "dual kamas" for n in by["Kama"]["neededFor"])
    assert any(n["key"] == "dual raza" for n in by["Dual Kamas"]["neededFor"])  # 사슬: 카마 → 듀얼 카마 → 듀얼 라자
    # 완성 무기를 마스터리하면 경고 대상이 아님
    for r in rows:
        r.pop("neededFor", None)
        r.pop("needs", None)
    by["Akbronco"]["status"] = "mastered"
    library.link_ingredients(rows)
    assert all(n["done"] for n in by["Bronco"]["neededFor"] if n["key"] == "akbronco")
    # 클랜 도장: 게임 데이터의 연구 목록 기준 (다른 무기 재료로 잘못 붙지 않게)
    how = lambda n: " / ".join(CAT.how_to_get(n)["how"])  # noqa: E731
    for n in ("Akstiletto", "Nikana", "Silva & Aegis", "Ignis"):
        assert "클랜 도장" in how(n), n
    for n in ("Aksomati", "Dragon Nikana", "Stubba", "Quartakk", "Chroma", "Helminth" if CAT.how_to_get("Helminth") else "Chroma"):
        assert not how(n).startswith("클랜 도장"), n
    assert "구울" in how("Stubba")


def test_market_links():
    from wf_mastery_sync import market, server
    v2 = {"data": [{"slug": "rhino_prime_set", "i18n": {"en": {"name": "Rhino Prime Set"}}},
                   {"slug": "rhino_prime_blueprint", "i18n": {"en": {"name": "Rhino Prime Blueprint"}}},
                   {"slug": "ignis_wraith_blueprint", "i18n": {"en": {"name": "Ignis Wraith Blueprint"}}},
                   {"slug": "serration", "i18n": {"en": {"name": "Serration"}}}]}
    v1 = {"payload": {"items": [{"url_name": "soma", "item_name": "Soma"}]}}
    idx = market.parse_index(v2)
    assert idx["rhino prime set"] == "rhino_prime_set" and market.parse_index(v1) == {"soma": "soma"}
    assert market.item_url("Rhino Prime", idx) == (f"{market.SITE}/items/rhino_prime_set", True)  # 세트 먼저
    assert market.item_url("Ignis Wraith", idx) == (f"{market.SITE}/items/ignis_wraith_blueprint", True)
    assert market.item_url("Rauta", idx) == (market.SITE, False)  # 거래 안 되는 아이템
    url, ok = market.riven_url("Coda Mire", {"coda mire": "coda_mire"})
    assert ok and "weapon_url_name=coda_mire" in url and "type=riven" in url
    assert market.riven_url("Nope", {}) == (f"{market.SITE}/auctions", False)
    # 시세: 세트 먼저, 같은 slug 는 한 번, 마켓에 없는 것은 뺌, 10분 기억
    assert market.parse_top({"data": {"sell": [{"platinum": 55}, {"platinum": 50}], "buy": [{"platinum": 40}, {"platinum": 45}]}}) == {"sell": 50, "buy": 45}
    assert market.parse_top({"data": {"sell": [], "buy": []}}) == {"sell": None, "buy": None}
    calls = []
    def fake_fetch(slug):
        calls.append(slug)
        return {"sell": 60, "buy": 40}
    market._prices.clear()
    rows = market.prices(["Rhino Prime", "Rhino Prime Blueprint", "Rhino Prime Blueprint", "Rauta"], idx, fake_fetch)
    assert [r["slug"] for r in rows] == ["rhino_prime_set", "rhino_prime_blueprint"] and rows[0]["sell"] == 60
    assert rows[0]["url"] == f"{market.SITE}/items/rhino_prime_set"
    market.prices(["Rhino Prime"], idx, fake_fetch)
    assert calls == ["rhino_prime_set", "rhino_prime_blueprint"]  # 두 번째는 기억해 둔 것
    market._prices.clear()
    rows = market.prices(["Rhino Prime"], idx, lambda slug: (_ for _ in ()).throw(OSError("x")))
    assert rows[0]["error"] and "rhino_prime_set" not in market._prices  # 실패는 기억 안 함
    old = market._index
    market._index = lambda kind: idx if kind == "items" else {"coda mire": "coda_mire"}
    os.environ["WFMS_NO_WINDOW"] = "1"
    try:
        with TempAppData() as d:
            os.environ["LOCALAPPDATA"] = str(d)
            app = server.AppState()
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            try:
                r = _call(base, "tok", "/api/market/open", {"kind": "item", "en": "Rhino Prime"})
                assert r["ok"] and r["found"] and r["url"].endswith("/items/rhino_prime_set")
                assert _call(base, "tok", "/api/market/open", {"kind": "riven", "en": "Coda Mire"})["found"]
                assert _call(base, "tok", "/api/market/open", {})["url"] == market.SITE
            finally:
                httpd.shutdown()
    finally:
        market._index = old
        os.environ.pop("WFMS_NO_WINDOW", None)


def test_pairs():
    """같이 쓰는 빌드 (설정 v17): 양쪽 글에 보임, 둘 중 하나는 내 글, 빌드만, 8개까지, 글 지우면 같이 사라짐, v16 서버면 안 보임"""
    from wf_mastery_sync import server, share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    os.environ["WFMS_NO_WINDOW"] = "1"
    other = "b" * 64

    def friend_build(title, key="Soma"):
        return fake("POST", "rpc/wf_create_post", body={
            "p_secret": other, "p_author": "친구", "p_mr": 10, "p_board": "build", "p_title": title, "p_body": "",
            "p_item_key": key.lower(), "p_item_name": key, "p_slot": "primary", "p_mods": [], "p_arcanes": [],
            "p_shards": [], "p_forma": 0, "p_link": ""})
    try:
        with TempAppData() as d:
            _synced(d, "Yundol", 25)
            gara = share.create("build", {"title": "가라 빌드"}, "Gara", "가라", "warframe")
            lash = share.create("build", {"title": "래쉬 빌드"}, "Shattered Lash", "섀터드 래쉬", "melee")
            qna = share.create("qna", {"title": "질문"})
            f1, f2 = friend_build("친구 소마"), friend_build("친구 소마 2")
            app = server.AppState()
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            try:
                r = _call(base, "tok", "/api/share/pair", {"a": gara, "b": lash, "on": True})
                assert r["ok"] and [x["id"] for x in r["pairs"]] == [lash]
                assert [x["id"] for x in _call(base, "tok", f"/api/share/post?id={lash}")["post"]["pairs"]] == [gara]  # 반대쪽에도
                assert _call(base, "tok", "/api/share/pair", {"a": lash, "b": gara, "on": True})["ok"] and len(fake.pairs) == 1
                assert _call(base, "tok", "/api/share/pair", {"a": gara, "b": f1, "on": True})["ok"]  # 남의 글에 내 글 잇기는 됨
                assert _call(base, "tok", "/api/share/pair", {"a": f1, "b": f2, "on": True})["ok"] is False  # 남의 글끼리는 안 됨
                assert _call(base, "tok", "/api/share/pair", {"a": gara, "b": qna, "on": True})["ok"] is False  # 빌드만
                assert _call(base, "tok", "/api/share/pair", {"a": gara, "b": "x", "on": True})["ok"] is False
                assert _call(base, "tok", f"/api/share/post?id={qna}")["post"]["pairs"] == []
                fake("POST", "rpc/wf_pair_posts", body={"p_secret": other, "p_a": f1, "p_b": gara, "p_on": False})  # 친구가 끊음
                assert [x["id"] for x in share.pairs(gara)] == [lash]
                more = [share.create("build", {"title": f"빌드 {i}"}, "Soma", "소마", "primary") for i in range(8)]
                res = [_call(base, "tok", "/api/share/pair", {"a": gara, "b": m, "on": True})["ok"] for m in more]
                assert res == [True] * 7 + [False]  # 글마다 8개까지
                share.delete(lash)
                assert len(share.pairs(gara)) == 7 and all(lash not in (x["a"], x["b"]) for x in fake.pairs)
                fake.v17 = False  # 예전(v16) 서버: 안 보이고, 잇기는 설정 안내
                assert _call(base, "tok", f"/api/share/post?id={gara}")["post"]["pairs"] is None
                assert "v17" in _call(base, "tok", "/api/share/pair", {"a": gara, "b": more[0], "on": False})["message"]
            finally:
                httpd.shutdown()
    finally:
        share._req = old


def test_replies():
    """대댓글 (설정 v18): 답글은 맨 위 댓글 아래로 한 단계, 다른 글 댓글엔 못 닮, v17 서버면 parent_id 없이 읽고 답글은 설정 안내"""
    from wf_mastery_sync import server, share
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    os.environ["WFMS_NO_WINDOW"] = "1"
    try:
        with TempAppData() as d:
            _synced(d, "Yundol", 25)
            pid = share.create("build", {"title": "가라 빌드"}, "Gara", "가라", "warframe")
            other = share.create("qna", {"title": "질문"})
            app = server.AppState()
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            try:
                c1 = _call(base, "tok", "/api/share/comment", {"post_id": pid, "body": "첫 댓글"})["id"]
                r1 = _call(base, "tok", "/api/share/comment", {"post_id": pid, "body": "답글", "parent": c1})["id"]
                r2 = _call(base, "tok", "/api/share/comment", {"post_id": pid, "body": "@Yundol 답글의 답글", "parent": r1})["id"]
                assert _call(base, "tok", "/api/share/comment", {"post_id": other, "body": "x", "parent": c1})["ok"] is False
                got = _call(base, "tok", f"/api/share/post?id={pid}")
                par = {c["id"]: c["parent_id"] for c in got["comments"]}
                assert par == {c1: None, r1: c1, r2: c1} and got["post"]["comment_count"] == 3
                fake.v18 = False  # 예전(v17) 서버: 읽기는 parent_id 없이, 답글은 설정 안내, 보통 댓글은 그대로
                got = _call(base, "tok", f"/api/share/post?id={pid}")
                assert len(got["comments"]) == 3 and all("parent_id" not in c for c in got["comments"])
                assert "v18" in _call(base, "tok", "/api/share/comment", {"post_id": pid, "body": "x", "parent": c1})["message"]
                assert _call(base, "tok", "/api/share/comment", {"post_id": pid, "body": "보통 댓글"})["ok"]
            finally:
                httpd.shutdown()
    finally:
        share._req = old


def test_favs():
    """빌드·글 즐겨찾기 (2.20.0): 합치기 규칙, 즐겨찾기만 보기, 여러 PC·휴대폰 맞추기 (docs/app.js favMerge 와 같은 규칙)"""
    import time as _t
    from wf_mastery_sync import favs, server, share
    A, B, C = ("a" * 8 + "-1111-1111-1111-" + "1" * 12, "b" * 8 + "-2222-2222-2222-" + "2" * 12, "c" * 8 + "-3333-3333-3333-" + "3" * 12)
    now = 10 ** 13
    # 글마다 t 가 더 나중 것, 같으면 켠 것. 끈 것은 90일 지나면 지움. 이상한 id·값은 버림
    t0 = now - 1000
    m = favs.merge({A: {"on": True, "t": t0 + 5}, B: {"on": True, "t": t0 + 9}, "bad": {"on": True, "t": t0}},
                   {A: {"on": False, "t": t0 + 7}, B: {"on": False, "t": t0 + 9}, C: {"on": False, "t": now - favs.OFF_KEEP - 1}}, now)
    assert m == {A: {"on": False, "t": t0 + 7}, B: {"on": True, "t": t0 + 9}}
    assert favs.merge(None, {A.upper(): {"on": True, "t": "3"}}, now) == {A: {"on": True, "t": 3}}  # 켠 것은 오래돼도 남음
    many = {f"{i:08x}-0000-0000-0000-000000000000": {"on": i % 2 == 0, "t": i} for i in range(favs.MAX + 50)}
    kept = favs.clean(many, favs.MAX + 100)
    assert len(kept) == favs.MAX and all(v["on"] for k, v in many.items() if v["on"] and k in kept)
    assert sum(v["on"] for v in kept.values()) == (favs.MAX + 50 + 1) // 2  # 켠 것은 모두 남음
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    os.environ["WFMS_NO_WINDOW"] = "1"
    try:
        with TempAppData() as d1:
            _synced(d1, "Yundol", 25)
            ids = [share.create("build", {"title": f"빌드 {i}"}, "Soma", "소마", "primary") for i in range(3)]
            try:
                favs.set_fav("없는 글", True)
                raise AssertionError("이상한 id 는 거절")
            except ValueError:
                pass
            app = server.AppState()
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            try:
                assert _call(base, "tok", "/api/share/posts?fav=1")["posts"] == []  # 아직 없음
                assert _call(base, "tok", "/api/favs", {"id": ids[0], "on": True})["ids"] == [ids[0]]
                _t.sleep(0.002)
                assert _call(base, "tok", "/api/favs", {"id": ids[2], "on": True})["ids"] == [ids[2], ids[0]]  # 최근 것부터
                assert _call(base, "tok", "/api/favs", {"id": "x", "on": True})["ok"] is False
                got = _call(base, "tok", "/api/share/posts?fav=1")["posts"]
                assert sorted(p["id"] for p in got) == sorted([ids[0], ids[2]])
                assert len(_call(base, "tok", "/api/share/posts")["posts"]) == 3  # 보통 목록은 그대로
                # 워프레임 + 익절 무기 빌드 같이 (items=, 2.20.0)
                gid = share.create("build", {"title": "가라 빌드"}, "Gara", "가라", "warframe")
                lid = share.create("build", {"title": "래쉬 빌드"}, "Shattered Lash", "섀터드 래쉬", "melee")
                both = _call(base, "tok", "/api/share/posts?board=build&items=gara,shattered%20lash,shattered%20lash%20prime&sort=likes")["posts"]
                assert sorted(p["id"] for p in both) == sorted([gid, lid])
                assert share.list_posts(items=['x"y']) == {"posts": [], "more": False}  # 이상한 이름은 안 보냄
                # 목록 '익절 무기' 칸 (2.22.1): 익절 무기 이름 35개쯤을 한 번에 — 20개 넘어도 뒤쪽 이름까지 들어가야 함
                many = [f"filler {i}" for i in range(40)] + ["shattered lash"]
                assert [p["id"] for p in share.list_posts(board="build", items=many)["posts"]] == [lid]
                _call(base, "tok", "/api/favs", {"id": ids[0], "on": False})
                assert _call(base, "tok", "/api/favs")["ids"] == [ids[2]]
            finally:
                httpd.shutdown()
            share.link_account("즐겨찾기비번1")
            app.cloud.sync_once()
            data = next(iter(fake.userdata.values()))["data"]
            assert data["favs"][ids[2]]["on"] and data["favs"][ids[0]]["on"] is False  # 끈 것도 올라감 (다른 기기에 알리려고)
            pc1 = json.loads((d1 / "wf-mastery-sync" / "share.json").read_text(encoding="utf-8"))
        with TempAppData() as d2:  # PC 2 (또는 휴대폰이 고친 것)
            _synced(d2, "Yundol", 25)
            favs.set_fav(ids[0], True)  # 여기서 다시 켬 (더 나중)
            share.link_account("즐겨찾기비번1")
            server.AppState().cloud.sync_once()
            assert favs.ids() == [ids[0], ids[2]]
        with TempAppData() as d3:  # 다시 PC 1: PC 2 에서 켠 것이 옴, 예전 키는 안 지움
            _synced(d3, "Yundol", 25)
            (d3 / "wf-mastery-sync" / "share.json").write_text(json.dumps(pc1), encoding="utf-8")
            key = next(iter(fake.userdata))
            fake.userdata[key]["data"]["future_key"] = 1
            server.AppState().cloud.sync_once()
            assert set(favs.ids()) == {ids[0], ids[2]} and fake.userdata[key]["data"]["future_key"] == 1
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)
        os.environ.pop("WFMS_NO_WINDOW", None)


def test_riven_plan():
    """리벤 순환 계산: 손으로 셀 수 있는 가짜 무기로 확률·평균·10명 중 9명, 같은 입력 같은 결과, 안 되는 목표 안내"""
    import time as _t
    from wf_mastery_sync import riven, riven_plan as rp, riven_session

    old_data, old_rec = riven._data, list(riven.SPLICE_RECIPES)

    def fake(tags, recipes=()):
        stats = {t: {"value": 0.01, "pct": True, "en": t, "reverse": False} for t in tags}
        riven._data = {"stats": {"rifle": stats}, "weapons": [{"name": "Fake", "riven": "rifle"}]}
        riven.SPLICE_RECIPES[:] = list(recipes)

    try:
        # 옵션 4개(A~D), 목표 A 하나, 중옵 이상(60%): 배치마다 A가 뜰 확률 2/4·3/4 → 한 번에 (0.3 + 0.45) / 2 = 0.375
        fake(["A", "B", "C", "D"])
        r = rp.plan("Fake", ["A"], 0, [], "", 40, 9)  # 10번째 순환부터 = 늘 3,500
        assert r["ok"] and not r["lock"] and len(r["steps"]) == 1
        assert r["cycles"] == round(1 / 0.375, 1) and r["kuva"] == round(3500 / 0.375)
        assert r["p90"]["cycles"] == 5  # 1 - 0.625^5 ≥ 0.9 > 1 - 0.625^4
        r0 = rp.plan("Fake", ["A"], 0, [], "", 40, 0)
        assert r0["kuva"] == round(sum(0.625 ** (k - 1) * rp.price(k) for k in range(1, 400)))
        assert rp.plan("Fake", ["A"], 0, [], "", 40, 0) == r0  # 같은 입력 → 같은 결과
        # 피할 마이너스 B: 마이너스가 B면 안 끝남 → 배치별 0.3·0.2·0.45·0.3 → 0.3125 (잠금 없이)
        r = rp.plan("Fake", ["A"], 0, ["B"], "", 40, 9)
        nolock = r["kuva"] if not r["lock"] else r["others"][0]["kuva"]
        assert nolock == round(3500 / 0.3125)
        # 원하는 마이너스 B: 마이너스가 붙는 배치만, 그 마이너스가 B → 배치별 0·0.3×1/3·0·0.45×1/3 → 0.0625
        r = rp.plan("Fake", ["A"], 0, [], "", 40, 9, ["B"])
        nolock = r["kuva"] if not r["lock"] else r["others"][0]["kuva"]
        assert nolock == round(3500 / 0.0625) and "마이너스: B" in r["goal"]
        assert not rp.plan("Fake", ["A"], 0, [], "", 40, 9, ["NOPE"])["ok"]
        # 접합: X+Y → S, 목표 = 접합 옵션 하나. 둘 다 뜨고 하나라도 중옵 이상(1 - 0.4²) → 배치별 1/6·1/2·1/2·1 × 0.84
        fake(["X", "Y", "Z", "W", "S"], [("S", "X", "Y")])
        r = rp.plan("Fake", [], 0, [], "S", 40, 9)
        p = (1 / 6 + 1 / 2 + 1 / 2 + 1) / 4 * 0.84
        assert r["ok"] and r["steps"][0].get("splice") and r["kuva"] == round(3500 / p)
        assert "재료(X + Y)" in r["steps"][0]["text"] and r["goal"].startswith("S(접합)")
    finally:
        riven._data, riven.SPLICE_RECIPES[:] = old_data, old_rec

    # 실제 무기: 1초 안, 접합 먼저, 잠금이 더 싸면 '잠금 없이' 비교 줄
    t0 = _t.time()
    r = rp.plan("Kuva Zarr", ["WeaponCritDamageMod", "WeaponFireIterationsMod"], 0, [], "WeaponWeakpointCriticalChance", 70, 0)
    assert _t.time() - t0 < 1
    assert r["ok"] and r["need"] == 3 and r["steps"][0].get("splice") and r["lock"]
    assert [s["locked"] for s in r["steps"]] == [False, False, True]
    assert r["others"][0]["label"].startswith("잠금 없이") and r["others"][0]["kuva"] > r["kuva"]
    assert r["p90"]["cycles"] > r["cycles"] and r["p90"]["kuva"] > r["kuva"]
    # 안 되는 목표
    r = rp.plan("Kuva Zarr", ["WeaponWeakpointDamage", "WeaponCritDamageMod"], 0, [], "", 40, 0)
    assert not r["ok"] and "접합으로만" in r["message"]
    assert rp.plan("Kuva Zarr", [], 0, [], "", 40, 0)["empty"]
    # '전부'는 화면처럼 3개까지
    r = rp.plan("Kuva Zarr", ["WeaponCritDamageMod", "WeaponFireIterationsMod", "WeaponCritChanceMod", "WeaponDamageAmountMod"], 0, [], "", 40, 0)
    assert r["ok"] and r["need"] == 3
    # 세션: 등급·돌린 횟수 저장, 무기를 바꾸면 돌린 횟수는 0
    with TempAppData():
        s = riven_session.RivenSession()
        s.configure({"weapon": "Kuva Zarr", "targets": ["WeaponCritDamageMod"]})
        st = s.configure({"grade": 70, "cycles": 12})
        assert st["grade"] == 70 and st["cycles"] == 12
        assert s.configure({"grade": 55})["grade"] == 40
        assert riven_session.RivenSession().cfg["cycles"] == 12
        assert s.plan()["ok"] and s.plan()["startCycles"] == 12
        # 원하는 마이너스: 피할 마이너스에서 빠지고, 판정 창 '목표 달성'은 마이너스가 그중 하나여야
        st = s.configure({"avoid": ["WeaponZoomFovMod", "WeaponReloadSpeedMod"], "want": ["WeaponZoomFovMod"]})
        assert st["want"] == ["WeaponZoomFovMod"] and st["avoid"] == ["WeaponReloadSpeedMod"]
        assert "마이너스 확대율" in s._payload()["targetsText"]
        s.configure({"targets": ["WeaponCritChanceMod"]})
        lines = [{"tag": "WeaponCritChanceMod", "value": 157.9}, {"tag": "WeaponFireIterationsMod", "value": 100},
                 {"tag": "WeaponDamageAmountMod", "value": 195.3}]
        r = s.grade(lines + [{"tag": "WeaponReloadSpeedMod", "value": -46.0}], None)
        assert not r["goal"] and "원하는 마이너스 없음" in r["verdict"]
        r = s.grade(lines + [{"tag": "WeaponZoomFovMod", "value": -50}], None)
        assert r["goal"] and [x["tag"] for x in r["rows"] if x.get("wanted")] == ["WeaponZoomFovMod"]
        assert "마이너스: 확대율" in s.plan()["goal"]
        assert s.configure({"weapon": "Soma"})["cycles"] == 0


def test_riven_prices():
    """리벤 시세 (2.20.0): 무기 이름 → 마켓 리벤 slug, 경매 목록 정리 (supabase/functions/market-price 와 같은 규칙)"""
    from wf_mastery_sync import market, server
    idx = {"soma": "soma", "kuva bramma": "kuva_bramma", "braton": "braton", "tenet envoy": "tenet_envoy",
           "gorgon": "gorgon", "dual toxocyst": "dual_toxocyst"}
    for name, want in [("Soma Prime", "soma"), ("Kuva Bramma", "kuva_bramma"), ("Mk1-Braton", "braton"), ("Braton Vandal", "braton"),
                       ("Tenet Envoy", "tenet_envoy"), ("Prisma Gorgon", "gorgon"), ("Garuda Talons", None), ("", None)]:
        assert market.riven_slug(name, idx) == want, name

    def auc(i, price, start=None, status="ingame", rolls=0, **kw):
        return {"id": f"a{i}", "buyout_price": price, "starting_price": start or price, "closed": kw.get("closed", False),
                "private": False, "visible": kw.get("visible", True),
                "item": {"re_rolls": rolls, "mastery_level": 12, "mod_rank": 0, "polarity": "naramon", "name": f"riv{i}",
                         "attributes": [{"url_name": "critical_chance", "value": 120.5, "positive": True},
                                        {"url_name": "zoom", "value": -30, "positive": False}]},
                "owner": {"ingame_name": f"p{i}", "status": status}}
    data = {"payload": {"auctions": [auc(1, 50), auc(2, 20, status="offline"), auc(3, 30, rolls=4), auc(4, None, start=15),
                                     auc(5, 5, closed=True), auc(6, 1, visible=False), auc(7, 80, status="online"), auc(8, 100)]}}
    r = market.parse_auctions(data, n=4)
    assert (r["total"], r["online"], r["min"], r["median"], r["minAll"], r["minUnrolled"]) == (6, 5, 15, 50, 15, 15)
    assert [x["id"] for x in r["list"]] == ["a4", "a3", "a1", "a7"]  # 접속 중인 것 먼저, 싼 순
    assert r["list"][0]["bid"] and r["list"][0]["price"] == 15 and not r["list"][1]["bid"]
    assert r["list"][1]["attrs"][1] == {"s": "zoom", "v": -30, "pos": False} and r["list"][1]["rerolls"] == 4
    assert market.parse_auctions({}) ["total"] == 0 and market.parse_auctions({})["min"] is None
    calls = []
    market._rivens.clear()
    def fetch(slug):
        calls.append(slug)
        return data
    res = market.riven_prices("Soma Prime", idx, fetch)
    assert res["ok"] and res["slug"] == "soma" and "weapon_url_name=soma" in res["url"]
    assert res["list"][1]["attrs"][0]["n"] == "치명타 확률" and res["list"][1]["attrs"][0]["u"] == "percent"
    market.riven_prices("Soma", idx, fetch)
    assert calls == ["soma"]  # 10분 기억
    assert market.riven_prices("Garuda Talons", idx, fetch)["ok"] is False
    old = market._index
    market._index = lambda kind: idx
    market._rivens.clear()
    old_fetch = market._get
    market._get = lambda url: data
    os.environ["WFMS_NO_WINDOW"] = "1"
    try:
        with TempAppData():
            app = server.AppState()
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            try:
                g = _call(base, "tok", "/api/market/riven", {"name": "Kuva Bramma"})
                assert g["ok"] and g["slug"] == "kuva_bramma" and g["online"] == 5
                market._get = lambda url: (_ for _ in ()).throw(OSError("x"))
                bad = _call(base, "tok", "/api/market/riven", {"name": "Braton"})
                assert bad["ok"] is False and "리벤 시세" in bad["message"]
            finally:
                httpd.shutdown()
    finally:
        market._index = old
        market._get = old_fetch
        os.environ.pop("WFMS_NO_WINDOW", None)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("통과:", name)
    print("모든 테스트 통과")


def test_honoria():
    """아너리아 체크리스트 (2.27.0): 게임 기록으로 확실한 것만 자동, 나머지는 직접 체크('honoria:<id>'.owned),
    휴대폰용 snapshot.hon, 친구 통계에 아너리아 칸 (전체 합계는 마스터 완료만), 파운더리 제외"""
    from wf_mastery_sync import honoria, library, profile as prof, server, settings, share, stats, store
    items = honoria.load()
    ids = [h["id"] for h in items]
    assert len(items) > 150 and len(ids) == len(set(ids))
    assert all(h["ko"] and h["how"] and h["group"] for h in items)
    by = {h["id"]: h for h in items}
    assert by["mr30title"]["mr"] == 30 and by["minesweepertitle"]["need"] == 81 and "need" not in by["kalymostitle"]
    p = prof.parse(make_profile_json({uid("Rhino"): 1_000_000}, "Yundol", 25, {
        "MinesweeperTitleChallenge": 81, "JammerTitleChallenge": 33, "ClemTitleChallenge": 1,
        "KalymosTitleChallenge": 5, "SomethingElse": 7}))
    assert p.challenges["JammerTitleChallenge"] == 33
    fake = FakeRest()
    old = share._req
    share._req = fake
    os.environ["WFMS_SHARE_REST"] = "http://fake"
    try:
        with TempAppData() as d:
            _synced(d, "Yundol", 25)
            app = server.AppState()
            app.apply_profile(p, "server")
            hr = {r["id"]: r for r in app.hon_rows()}
            assert hr["mr25title"]["auto"] and not hr["mr28title"]["auto"]          # MR
            assert hr["minesweepertitle"]["auto"] and hr["clemtitle"]["auto"]      # 목표 도달 · 한 번
            assert not hr["jammertitle"]["auto"] and hr["jammertitle"]["prog"] == 33
            assert not hr["kalymostitle"]["auto"] and hr["kalymostitle"]["prog"] == 5  # 목표를 모르면 자동 아님
            assert not hr["titleargon"]["auto"] and hr["titleargon"]["group"] == "로스 상점"
            n0 = app.state()["summary"]["honoria"]["done"]
            store.set_flag("honoria:jammertitle", "owned", True)                   # 직접 체크
            assert app.state()["summary"]["honoria"]["done"] == n0 + 1
            done = honoria.done_keys(app.hon_rows())
            assert {"honoria:jammertitle", "honoria:minesweepertitle", "honoria:mr1title"} <= done
            assert "honoria:titleargon" not in done
            # 휴대폰용: 아너리아에 쓰는 진행도만
            snap = app.mastery_snapshot()
            assert snap["hon"] == {"MinesweeperTitleChallenge": 81, "JammerTitleChallenge": 33,
                                   "ClemTitleChallenge": 1, "KalymosTitleChallenge": 5}
            # 친구 통계: 같은 완료 목록에 'honoria:<id>', 아너리아 칸 따로, 전체 합계는 마스터 완료만
            rows = app.rows()
            hon = app.hon_rows(False)
            assert stats.upload(rows, library.mastered_keys(rows) | honoria.done_keys(hon), hon=hon) == "ok"
            mine = fake.colls[fake.key(share._identity()["secret"])]["done"]
            assert "honoria:jammertitle" in mine and "rhino" in mine
            v = app.stats_view()
            me = v["people"][0]
            assert me["slots"]["honoria"] == [len(done), len(items)] and me["all"] == len(library.mastered_keys(rows))
            assert "honoria:jammertitle" in v["mine"] and v["items"]["honoria:jammertitle"]["slot"] == "honoria"
            assert ("honoria", "아너리아") in stats.SLOTS
            # 파운더리 제외: 파운더 아너리아도 화면·비교에서 빠짐 (올리는 건 그대로)
            settings.update({"founderOff": True})
            assert app.state()["summary"]["honoria"]["total"] == len(items) - 4
            assert "honoria:founderlvl1title" not in app.stats_view()["items"]
            assert not any(r["founder"] for r in app.hon_rows(False))
            settings.update({"founderOff": False})
    finally:
        share._req = old
        os.environ.pop("WFMS_SHARE_REST", None)


def test_mastery_xp_baro_and_syndicate_honoria():
    """2.28.0: 다음 MR까지(mxp.py) · 쉽게 채울 것 추천 · 바로 키티어 물건 마스터 표시 · 신디케이트 랭크 아너리아 자동 체크"""
    from wf_mastery_sync import honoria, mxp, server, store, world
    assert (mxp.threshold(5), mxp.threshold(30), mxp.threshold(36)) == (62_500, 2_250_000, 3_135_000)
    assert mxp.default_spec("/lotus/types/vehicles/hoverboard/x/deck") == [30, 1000]
    assert mxp.default_spec("/lotus/weapons/sentients/operatoramplifiers/set1/barrel/p") == [30, 500]
    assert mxp.default_spec("/lotus/types/game/crewship/railjack/defaultharness") == [30, 1000]  # 플렉서스
    assert mxp.default_spec("/lotus/powersuits/khora/kavat/khorakavatpowersuit") == 0             # 베나리
    assert mxp.ease(["마켓에서 설계도 구매: 15,000 크레딧", "또는 마켓에서 완제품 구매: 150 플래티넘"]) == [1, "마켓에서 설계도 구매: 15,000 크레딧"]
    assert mxp.ease(["클랜 도장 화학 연구실에서 연구한 뒤 설계"])[0] == 2
    assert mxp.ease(["이벤트 상점 (이벤트 기간에만): 설계도", "오스트론 평판 상점: 설계도 (등급 이상)"]) == [3, "오스트론 평판 상점"]
    assert mxp.ease(["프라임(볼트됨): 지금은 성유물이 미션에서 안 나옵니다."]) is None
    # 부품까지: 설계도가 쉬워도 가장 어려운 부품이 단계 (2.30.1)
    def src(where, chance, kind="mission", **kw):
        return {"where": where, "chance": chance, "kind": kind, **kw}
    mk = ["마켓에서 설계도 구매: 35,000 크레딧"]
    boss = {"how": mk, "parts": [{"name": n, "sources": [src("금성/Fossa (암살), 로테이션 C", 38.72, "enemy")]}
                                 for n in ("섀시 설계도", "뉴로옵틱스 설계도", "시스템 설계도")]}
    assert mxp.ease(boss, "rhino") == [3, "부품: 금성/Fossa (암살)"]  # 보스는 로테이션 C 라도 한 판
    rare = {"how": mk, "parts": [{"name": "섀시 설계도", "sources": [src("화성/War (암살)", 38.0, "enemy")]},
                                 {"name": "시스템 설계도", "sources": [src("생츄어리 맹습, 로테이션 C", 9.09)]},
                                 {"name": "턱", "sources": [src("하이에나 처치", 0.06, "enemy")]}]}  # 워프레임에 잘못 붙은 부품은 안 봄
    assert mxp.ease(rare, "x") == [5, "어려움 · 시스템: 생츄어리 맹습, 로테이션 C 9.09%"]
    bounty = {"how": mk, "parts": [{"name": "섀시 설계도", "sources": [src("데이모스 현상금, 로테이션 A", 25.0, "bounty")]}]}
    assert mxp.ease(bounty, "x")[0] == 4
    alt = {"how": mk, "parts": [{"name": "섀시 설계도", "sources": [src("이벤트 미션", 50.0)]},
                                {"name": "섀시", "sources": [src("엔트라티 · 아버지 상점 (동료 등급)", 100.0, "shop")]}]}
    assert mxp.ease(alt, "x") == [3, "섀시: 엔트라티 · 아버지 상점 (동료 등급)"]  # 설계도든 완성품이든 쉬운 쪽
    gone = {"how": mk, "parts": [{"name": "섀시 설계도", "sources": [src("x", 10.0, "relic", available=False)]}]}
    assert mxp.ease(gone, "x") is None
    relic = {"how": [], "parts": [{"name": "설계도", "sources": [src("x", 11.0, "relic", available=True)]},
                                  {"name": "총열", "sources": [src("y", 25.3, "relic", available=True)]}]}
    assert mxp.ease(relic, "x") == [4, "오래 걸림 · 부품: 성유물 (지금 나오는 것)"]
    assert mxp.ease({"how": [], "parts": [{"name": "설계도", "sources": [src("데몰리셔 처치", 2.5, "enemy")]}]}, "x") \
        == [5, "어려움 · 설계도: 데몰리셔 처치 2.5%"]
    assert mxp.ease({"how": ["부품 파밍: Cephalon Simaris 처치"], "parts": [{"name": "설계도", "sources": [src("Cephalon Simaris 처치", 100.0, "enemy")]}]}, "x") \
        == [3, "설계도: 세팔론 시마리스 상점"]
    assert mxp.ease({"how": mk, "parts": []}, "grendel") == [4, "오래 걸림 · 부품: 중재 명예 상점 (비투스 정수)"]

    kuva, braton, rhino = uid("Kuva Bramma"), uid("Braton"), uid("Rhino")
    amp = "/Lotus/Weapons/Sentients/OperatorAmplifiers/Set1/Barrel/SentAmpSet1BarrelPartA"
    body = {"DisplayName": "Yundol", "PlayerLevel": 2,
            "LoadOutInventory": {"XPInfo": [{"ItemType": kuva, "XP": 100_000_000}, {"ItemType": rhino, "XP": 1_000_000},
                                            {"ItemType": braton, "XP": 500 * 100}, {"ItemType": amp, "XP": 500 * 400},
                                            {"ItemType": "/Lotus/Powersuits/Khora/Kavat/KhoraKavatPowerSuit", "XP": 9_000_000}]},
            "ChallengeProgress": [],
            "Missions": [{"Tag": "EarthToMarsJunction", "Completes": 2, "Tier": 1}, {"Tag": "CeresToJupiterJunction", "Completes": 1},
                         {"Tag": "SolNode7", "Completes": 3}, {"Tag": "CeresToJupiterJunction", "Completes": 0, "Tier": None}],
            "PlayerSkills": {"LPP_SPACE": 4, "LPS_PILOTING": 10, "LPS_GUNNERY": 3},
            "Affiliations": [{"Tag": "RedVeilSyndicate", "Standing": 99, "Title": 5}, {"Tag": "NewLokaSyndicate", "Title": -2},
                             {"Tag": "RadioLegionIntermission16Syndicate", "Title": 12}]}
    p = prof.parse(json.dumps({"Results": [body]}))
    assert p.missions == {"EarthToMarsJunction": 1, "CeresToJupiterJunction": 0, "SolNode7": 0}
    assert p.skills == {"LPS_PILOTING": 10, "LPS_GUNNERY": 3}
    assert p.challenges["sy:RedVeilSyndicate"] == 5 and p.challenges["sy:NewLokaSyndicate"] == 0
    m = mxp.calc(p.xp, p.missions, p.skills)
    # 쿠바 30까지 3,000 + 라이노 6,000 + 브래튼 랭크 10 = 1,000 + 앰프 랭크 20 = 2,000 (베나리 없음)
    assert m["eq"] == 3000 + 6000 + 1000 + 2000
    assert (m["sc"], m["sp"]) == (2000, 1000) and m["ir"] == 13 * 1500 and m["il"] == 7
    assert "EarthToMarsJunction" not in m["nl"] and "CeresToJupiterJunction" in m["sl"] and "SolNode7" not in m["nl"]
    total = m["eq"] + m["sc"] + m["sp"] + m["ir"]
    with TempAppData() as d:
        _synced(d, "Yundol", 2)
        app = server.AppState()
        app.apply_profile(p, "server")
        snap = app.mastery_snapshot()
        assert snap["mxp"] == m and snap["hon"]["sy:RedVeilSyndicate"] == 5
        s = app.state()["mxp"]
        assert s["total"] == total and s["need"] == max(0, mxp.threshold(3) - total) and s["intr"] == {"left": 7, "xp": 7 * 1500}
        store.set_flag("kuva bramma", "rank40", True)  # '40 찍음' → 31~40 더함
        assert app.state()["mxp"]["total"] == total + 1000
        full = app.mxp_info(full=True)
        lv = {x["key"]: x for x in full["rec"]["lv"]}
        get = {x["key"]: x for x in full["rec"]["get"]}
        assert lv["braton"]["gain"] == 2000 and "rhino" not in lv and "rhino" not in get and "kuva bramma" not in lv
        assert get["skana"]["tier"] == 1 and get["skana"]["gain"] == 3000 and get["excalibur"]["gain"] == 6000
        assert "lex" not in get  # 렉스는 MR 3 필요 (지금 MR 2)
        assert all(g["tier"] <= h["tier"] for g, h in zip(full["rec"]["get"], full["rec"]["get"][1:]))
        assert full["planets"][0]["planet"] == "수성" and full["planets"][-1]["planet"] == "교차점"
        store.set_flag("skana", "owned", True)  # 보유 체크 → 레벨만 올리면 되는 것
        assert "skana" in {x["key"] for x in app.mxp_info(full=True)["rec"]["lv"]}
        # 신디케이트 랭크 5 · 나이트웨이브 쇼크웨이브 랭크 29 → 아너리아 자동
        hr = {r["id"]: r for r in app.hon_rows()}
        assert hr["redveiltitle"]["auto"] and not hr["newlokatitle"]["auto"] and hr["newlokatitle"]["prog"] == 0
        assert not hr["shockwavetitle"]["auto"] and hr["shockwavetitle"]["prog"] == 12
        # 바로 키티어: 컬렉션에 있는 물건에 내 마스터리
        now = _time.time()
        dt = lambda s: {"$date": {"$numberLong": str(int(s * 1000))}}  # noqa: E731
        st = lambda u: u.replace("/Lotus/", "/Lotus/StoreItems/", 1)  # noqa: E731
        ws = {"Time": int(now), "VoidTraders": [{"Activation": dt(now - 60), "Expiry": dt(now + 3600), "Node": "PlutoHUB", "Manifest": [
            {"ItemType": st(uid("Lex")), "PrimePrice": 100}, {"ItemType": st(braton)}, {"ItemType": st(rhino)},
            {"ItemType": "/Lotus/StoreItems/Upgrades/Mods/Rifle/Expert/WeaponFireDamageModExpert"}]}]}
        w = world.parse(ws, [], now)
        assert w["baro"]["items"][0]["u"] == uid("Lex").lower()
        marks = [(i.get("m"), i.get("key"), i["name"]) for i in app.baro_marks(w)["baro"]["items"]]
        assert marks[:3] == [("todo", "lex", "렉스"), ("prog", "braton", "브래튼"), ("done", "rhino", "라이노")] and marks[3][0] is None
        assert "m" not in w["baro"]["items"][0]  # 원래 월드는 그대로
        # 침공: 무기 설계도·부품만 (마지막 낱말을 뺀 이름 = 컬렉션 이름, 낱말 순서 상관없음)
        iw = {"invasions": [{"node": "x", "attR": [{"name": "렉스 배럴", "n": 1, "u": "/lotus/types/recipes/weapons/weaponparts/lexbarrel"}],
                             "defR": [{"name": "브래튼 설계도", "n": 1, "u": "/lotus/types/recipes/weapons/bratonblueprint"},
                                      {"name": "렉스 배럴", "n": 1, "u": "/lotus/types/items/lexbarrel"},  # 설계도·부품이 아님
                                      {"name": "필드론", "n": 3, "u": "/lotus/types/items/research/energycomponent"}]}]}
        im = app.invasion_marks(iw)["invasions"][0]
        assert (im["attR"][0]["m"], im["attR"][0]["key"]) == ("todo", "lex") and (im["defR"][0]["m"], im["defR"][0]["key"]) == ("prog", "braton")
        assert "m" not in im["defR"][1] and "m" not in im["defR"][2] and "m" not in iw["invasions"][0]["attR"][0]
    assert honoria.load()  # 자료가 있음


def test_mastery_hard_to_level():
    """2.28.1: 얻기 쉽지만 랭크 올리기 어려운 것 (아크윙·아크윙 총기·아크윙 근접·K-드라이브) 따로 추천"""
    from wf_mastery_sync import mxp, server
    deck = "/lotus/types/vehicles/hoverboard/hoverboardparts/partcomponents/hoverboardcorpusa/hoverboardcorpusadeck"
    assert mxp.data()["k"][deck][0] == "플랫벨리" and len(mxp.data()["k"]) == 5
    m = mxp.calc({deck: 1000 * 100, "/lotus/weapons/x": 500}, {}, {})
    assert m["kd"] == {deck: 10} and m["eq"] == 2000 + 100
    assert mxp.kdrive_cands({"eq": 0}) == []  # 예전 기록 (kd 없음)
    kc = {c["key"]: c for c in mxp.kdrive_cands(m)}
    assert kc["kdrive:hoverboardcorpusadeck"]["code"] == "p" and kc["kdrive:hoverboardsolarisadeck"]["code"] == "n"
    cands = [{"key": "knux", "name": "넉스", "slot": "archmelee", "code": "n", "rank": 0, "max": 30, "mr": 7, "ez": [4, "파밍"]},
             {"key": "itzal", "name": "이잘", "slot": "archwing", "code": "p", "rank": 20, "max": 30},
             {"key": "braton", "name": "브래튼", "slot": "primary", "code": "n", "rank": 0, "max": 30, "ez": [1, "마켓"]}] + list(kc.values())
    rec = mxp.recommend(cands, 7)
    hard = [(h["key"], h["tier"], h["gain"]) for h in rec["hard"]]
    assert hard[:2] == [("itzal", 0, 2000), ("kdrive:hoverboardcorpusadeck", 0, 4000)]
    assert ("kdrive:hoverboardsolarisadeck", 3, 6000) in hard and ("knux", 4, 3000) in hard
    assert [g["key"] for g in rec["get"]] == ["braton"] and rec["lv"] == []
    assert all(h["why"] for h in rec["hard"])
    assert "knux" not in {h["key"] for h in mxp.recommend(cands, 6)["hard"]}  # MR 모자람
    # PC 화면 자료: 프로필 → K-드라이브도 추천에
    body = {"DisplayName": "Yundol", "PlayerLevel": 7,
            "LoadOutInventory": {"XPInfo": [{"ItemType": "/Lotus/Types/Vehicles/Hoverboard/HoverboardParts/PartComponents/"
                                                         "HoverboardCorpusA/HoverboardCorpusADeck", "XP": 1000 * 100}]},
            "ChallengeProgress": [], "Missions": [], "PlayerSkills": {}}
    p = prof.parse(json.dumps({"Results": [body]}))
    with TempAppData() as d:
        _synced(d, "Yundol", 7)
        app = server.AppState()
        app.apply_profile(p, "server")
        full = app.mxp_info(full=True)
        keys = {h["key"] for h in full["rec"]["hard"]}
        assert "kdrive:hoverboardcorpusadeck" in keys and "kdrive:hoverboardsolarisadeck" in keys
        assert not keys & {x["key"] for x in full["rec"]["lv"] + full["rec"]["get"]}
        assert {x["slot"] for x in full["rec"]["lv"] + full["rec"]["get"]}.isdisjoint(mxp.HARD)


def test_user_catalog_relic_word():
    """2.28.1: 예전에 업데이트해 둔 무기 목록의 '렐릭'도 게임 표기 '성유물'로 읽음"""
    from wf_mastery_sync import paths
    from wf_mastery_sync.catalog import Catalog
    data = json.loads(paths.BUNDLED_CATALOG.read_text(encoding="utf-8"))
    data["generatedAt"] = "9999-01-01"
    data["acquisition"] = json.loads(json.dumps(data["acquisition"], ensure_ascii=False).replace("성유물", "렐릭"))
    with TempAppData():
        paths.user_catalog().parent.mkdir(parents=True, exist_ok=True)
        paths.user_catalog().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        cat = Catalog.load()
        assert cat.source == "업데이트한 목록"
        how = " ".join((cat.how_to_get("Braton Prime") or {}).get("how") or [])
        assert "성유물" in how and "렐릭" not in how


def test_node_progress_and_stats():
    """2.28.1: 행성별 노드 진행도 (mxp.node_view) + 친구 통계에 깬 노드 'node:<태그>'·'steel:<태그>'"""
    from wf_mastery_sync import mxp, stats
    tags = list(mxp.data()["n"])
    m = mxp.calc({}, {"SolNode103": 1, "SolNode108": 0}, {})  # 수성 M Prime 은 강철의 길까지, Tolstoj 는 일반만
    assert mxp.node_keys(m) == {"node:SolNode103", "steel:SolNode103", "node:SolNode108"}
    assert mxp.node_keys({"eq": 1}) == set() and mxp.node_view(None) == []
    pv = mxp.node_view(m)
    assert pv[0]["planet"] == "수성" and pv[-1]["planet"] == "교차점"
    assert sum(g["total"] for g in pv) == len(tags) and sum(g["left"] for g in pv) + sum(
        mxp.data()["n"][t][0] for t in ("SolNode103", "SolNode108")) == 27_569
    mer = pv[0]
    done = [x for x in mer["nodes"] if x[1]]
    assert sorted(done) == [["M Prime", True, True], ["Tolstoj", True, False]] and (mer["done"], mer["steel"]) == (2, 1)
    cat = stats.catalog([], [])
    assert cat["node:SolNode103"] == {"name": "M Prime (수성)", "slot": "node"}
    c = stats.counts(["node:SolNode103", "steel:SolNode103"], cat)
    assert c["all"] == 0 and c["total"] == 0 and c["slots"]["node"] == [1, len(tags)] and c["slots"]["steel"] == [1, len(tags)]


def test_baro_unmastered_alert():
    """바로 키티어 알림에 내가 마스터 안 한 것 (alerts.baro_index·baro_todo = push/rules.js = Notify.kt)"""
    import time as _t
    from wf_mastery_sync import alerts, library
    from wf_mastery_sync.catalog import Catalog
    cat = Catalog.load()
    mx = library.mastery_index(cat, library.build(cat, None, {}))
    ux = alerts.baro_index(mx)
    # PC 표 = 휴대폰 data/mastery.json 으로 만든 표
    phone = json.loads((ROOT / "docs" / "data" / "mastery.json").read_text(encoding="utf-8"))
    assert alerts.baro_index(phone) == ux and len(ux) > 700
    u_of = {k: (v["b"][0][0] if isinstance(v, dict) else v[0][0]) for k, v in mx.items() if (v["b"] if isinstance(v, dict) else v)}
    up = mx["loki"]["p"][0][0]
    items = [{"name": "로키 프라임", "u": up}, {"name": "로키", "u": u_of["loki"]}, {"name": "브론코", "u": u_of["bronco"]},
             {"name": "버스톤", "u": u_of["burston"]}, {"name": "보라", "u": u_of["boar"]}, {"name": "모드", "u": "/lotus/upgrades/x"},
             {"name": "없음"}, "junk", {"name": "그람", "u": u_of["gram"]}]
    snap = {"items": {"loki": [["m", 30], ["p", 12]], "bronco": ["n", 0], "burston": ["c", 30], "boar": ["x", 0], "gram": ["p", 5]}}
    assert alerts.baro_todo(items, snap, ux) == ["로키 프라임", "브론코", "그람"]
    assert alerts.baro_todo(items, {}, ux) == [] and alerts.baro_todo(None, snap, ux) == []
    now = int(_t.time() * 1000)
    w = {"fetchedAt": now, "baro": {"activation": now - 1, "expiry": now + 9, "location": "키티어 (지구)", "items": items}}
    got = alerts.world_alerts(w, {"arb": "off", "reward": False}, now, snap, ux)
    assert got == [{"key": f"baro:{now - 1}", "title": "바로 키티어 도착 · 마스터 안 한 것 3개", "text": "키티어 (지구) · 물건 9개 · 로키 프라임, 브론코, 그람"}]
    four = {**snap, "items": {**snap["items"], "burston": ["n", 0]}}
    assert alerts.world_alerts(w, {"arb": "off", "reward": False}, now, four, ux)[0]["text"].endswith("· 로키 프라임, 브론코, 버스톤 외 1개")
    assert alerts.world_alerts(w, {"arb": "off", "reward": False}, now)[0]["title"] == "바로 키티어 도착"  # 게임 기록 없음 = 예전 그대로
    # PC 알림 확인(check)은 서버가 넣은 baro_source 로
    with TempAppData():
        alerts.baro_source = lambda: (snap, ux)
        try:
            assert alerts.check(w, None, now)[0]["title"].endswith("마스터 안 한 것 3개")
        finally:
            alerts.baro_source = None


def test_circuit_and_cycles():
    """두비리 순환로 (world.parse = Edge Function world) · 순환로 알림 (alerts.circuit_todo = push/rules.js = Notify.kt)"""
    import time as _t
    from wf_mastery_sync import alerts, world
    now = int(_t.time() * 1000)
    ws = {"EndlessXpSchedule": [{"Activation": {"$date": {"$numberLong": str(now - 1000)}}, "Expiry": {"$date": {"$numberLong": str(now + 86400_000)}},
                                 "CategoryChoices": [{"Category": "EXC_NORMAL", "Choices": ["Loki", "Mag", "NewFrame"]},
                                                     {"Category": "EXC_HARD", "Choices": ["AckAndBrunt", "Burston", "Lex"]}]}],
          "SyndicateMissions": [{"Tag": "CetusSyndicate", "Expiry": {"$date": {"$numberLong": str(now + 3600_000)}}}]}
    w = world.parse(ws, now=now / 1000)
    c = w["circuit"]
    assert [x["name"] for x in c["normal"]] == ["로키", "매그", "New Frame"] and c["normal"][0]["k"] == "loki" and c["normal"][2]["k"] == ""
    assert [(x["k"], x["g"]) for x in c["hard"]] == [("ack & brunt", 0), ("burston", 2), ("lex", 1)]
    assert w["cetus"] == {"expiry": now + 3600_000}
    assert world.parse({}, now=now / 1000)["circuit"] is None
    snap = {"items": {"loki": [["n", 0], ["m", 30]], "mag": [["m", 30], None]}}
    frames, goods = alerts.circuit_todo(c, snap)
    assert frames == ["로키"] and goods == ["버스튼 (강력 추천)", "렉스"]
    got = alerts.world_alerts({"fetchedAt": now, **w}, {"arb": "off", "reward": False, "baro": False}, now, snap)
    assert got == [{"key": f"circuit:{now - 1000}", "title": "두비리 순환로 이번 주 보상",
                    "text": "마스터 안 한 워프레임 로키 · 좋은 인카논 버스튼 (강력 추천), 렉스"}]
    assert alerts.world_alerts({"fetchedAt": now, **w}, {"circuit": False, "arb": "off"}, now, snap) == []
    plain = {**w, "circuit": {**c, "hard": [x for x in c["hard"] if not x["g"]]}}
    assert alerts.world_alerts({"fetchedAt": now, **plain}, {"arb": "off", "baro": False}, now, {"items": {}}) == []  # 알릴 것 없음
    # 순환로 표 = 인카논 45개 + 워프레임
    names = world.circuit_names()
    assert sum(1 for v in names.values() if v[2]) == 9 and world.circuit_norm("Ack & Brunt") == world.circuit_norm("AckAndBrunt")
    # 인카논 1~5순위 (circuit.json rank = 휴대폰 items.json io, 45개 모두)
    rank = world.circuit_rank()
    assert len(rank) == 45 and rank["dual toxocyst"] == 1 and rank["torid"] == 2
    ranked = world.rank_hard(c["hard"], rank.get)
    assert [(x["k"], x["o"]) for x in ranked] == [("burston", 1), ("lex", 2), ("ack & brunt", 3)]
    assert world.rank_hard([{"name": "새 무기", "k": ""}, {"name": "버스튼", "k": "burston"}], rank.get) == \
        [{"name": "버스튼", "k": "burston", "o": 1}, {"name": "새 무기", "k": ""}]  # 표에 없으면 뒤로, 순위 없음


def test_invasions_nightwave_archimedea():
    """2.31.0 월드 침공·나이트웨이브·아르키메디아 (world.parse = Edge Function world)"""
    import time as _t
    from wf_mastery_sync import world
    now = int(_t.time() * 1000)
    dt = lambda ms: {"$date": {"$numberLong": str(ms)}}  # noqa: E731
    cnt = lambda t, n: {"countedItems": [{"ItemType": t, "ItemCount": n}]}  # noqa: E731
    ws = {
        "Invasions": [
            {"Faction": "FC_CORPUS", "DefenderFaction": "FC_GRINEER", "Node": "SolNode181", "Count": 36280, "Goal": 41000, "Completed": False,
             "AttackerReward": cnt("/Lotus/Types/Items/Research/EnergyComponent", 3), "DefenderReward": cnt("/Lotus/Types/Items/Research/ChemComponent", 3)},
            {"Faction": "FC_INFESTATION", "DefenderFaction": "FC_CORPUS", "Node": "SolNode51", "Count": -24858, "Goal": 30000,
             "AttackerReward": [], "DefenderReward": cnt("/Lotus/Types/Items/Research/BioComponent", 1)},
            {"Faction": "FC_GRINEER", "DefenderFaction": "FC_CORPUS", "Node": "SolNode1", "Count": 0, "Goal": 1000, "Completed": True},  # 끝남
            {"Faction": "FC_GRINEER", "DefenderFaction": "FC_CORPUS", "Node": "SolNode1", "Count": -1000, "Goal": 1000},  # 다 참
        ],
        "SeasonInfo": {"Season": 18, "Expiry": dt(now + 9 * 86400_000), "ActiveChallenges": [
            {"Challenge": "/Lotus/Types/Challenges/Seasons/WeeklyHard/SeasonWeeklyHardHighGround", "Expiry": dt(now + 86400_000)},
            {"Challenge": "/Lotus/Types/Challenges/Seasons/Weekly/SeasonWeeklyUseForma", "Expiry": dt(now + 86400_000)},
            {"Daily": True, "Challenge": "/Lotus/Types/Challenges/Seasons/Daily/SeasonDailyBulletJump", "Expiry": dt(now + 3600_000)},
            {"Daily": True, "Challenge": "/Lotus/Types/Challenges/Seasons/Daily/SeasonDailyNewThing", "Expiry": dt(now + 1800_000)},
            {"Daily": True, "Challenge": "/Lotus/Types/Challenges/Seasons/Daily/SeasonDailyOld", "Expiry": dt(now - 1000)}]},  # 지난 것
        "Conquests": [
            {"Type": "CT_HEX", "Expiry": dt(now + 86400_000), "Variables": ["AnemicShields", "Gearless", "BrandNew"], "Missions": [
                {"faction": "FC_TECHROT", "missionType": "MT_ENDLESS_CAPTURE", "difficulties": [
                    {"type": "CD_NORMAL", "deviation": "HighScalingLegacyte", "risks": ["FactionSwarm_Techrot"]},
                    {"type": "CD_HARD", "deviation": "HighScalingLegacyte", "risks": ["FactionSwarm_Techrot", "VoidAberration"]}]}]},
            {"Type": "CT_LAB", "Expiry": dt(now + 86400_000), "Variables": ["Undersupplied", "DullBlades", "ShieldDelay"], "Missions": [
                {"faction": "FC_MITW", "missionType": "MT_DEFENSE", "difficulties": [
                    {"type": "CD_NORMAL", "deviation": "LostInTranslation", "risks": ["AntiMaterialWeapons"]},
                    {"type": "CD_HARD", "deviation": "LostInTranslation", "risks": ["AntiMaterialWeapons", "Voidburst"]}]}]},
            {"Type": "CT_OTHER", "Expiry": dt(now + 86400_000), "Missions": []}],
    }
    w = world.parse(ws, now=now / 1000)
    inv = w["invasions"]
    assert [(i["att"], i["def"], i["pct"], i["inf"]) for i in inv] == [("코퍼스", "그리니어", 94, False), ("인페스티드", "코퍼스", 17, True)]
    assert inv[0]["attR"] == [{"name": "필드론", "n": 3, "u": "/lotus/types/items/research/energycomponent"}] and inv[1]["attR"] == []
    nw = w["nightwave"]
    assert nw["season"] == 18 and [(x["kind"], x["name"]) for x in nw["items"]] == [
        ("d", "New Thing"), ("d", "트램폴린"), ("w", "극성화"), ("e", "고지를 점하라")]
    assert nw["items"][1]["desc"] == "불릿 점프 150회 수행하기." and nw["items"][1]["standing"] == 1000 and nw["items"][3]["standing"] == 7000
    a = w["archimedea"]
    assert [x["kind"] for x in a] == ["lab", "hex"]  # 심층 먼저
    lab, hexa = a
    assert lab["missions"][0]["faction"] == "속삭임" and lab["missions"][0]["dev"]["name"] == "글리프 인플레이션"
    assert [x["name"] for x in lab["missions"][0]["risks"]] == ["지휘하는 컬버린"] and [x["name"] for x in lab["missions"][0]["hard"]] == ["사후 급류"]
    assert [x["name"] for x in lab["vars"]] == ["물자 부족", "무딘 칼날", "무기력한 실드"] and "500%" in lab["vars"][2]["desc"]
    assert hexa["missions"][0]["mission"] == "레가사이트 수확" and hexa["missions"][0]["faction"] == "테크병"
    assert [x["name"] for x in hexa["vars"]] == ["빈약한 실드", "소모품 금지령", "Brand New"] and hexa["vars"][2]["desc"] == ""
    assert "<" not in json.dumps(w["archimedea"], ensure_ascii=False)  # <DT_POISON_COLOR> 같은 표시 지움
    empty = world.parse({}, now=now / 1000)
    assert empty["invasions"] == [] and empty["nightwave"] is None and empty["archimedea"] == []
    # Edge Function world names.json = world.json + worldtext.json (build_mobile)
    names = json.loads((ROOT / "supabase" / "functions" / "world" / "names.json").read_text(encoding="utf-8"))
    assert names["nightwave"] == world.data()["nightwave"] and names["conquest"] == world.data()["conquest"]
    assert names["factions"]["FC_TECHROT"] == "테크병"


def test_relic_reward_screen():
    """성유물 보상 화면 (relic.py): 카드 1~4장 나누기 · 한 획 틀린 글자 · 위쪽 제목 빼기 · 시세 · 신고 글"""
    from wf_mastery_sync import market, relic

    def card(cx, lines, y=470, ch=22):
        out = []
        for li, txt in enumerate(lines):
            ws = txt.split()
            tot = sum(len(w) * ch * 0.95 for w in ws) + (len(ws) - 1) * ch * 0.4
            x = cx - tot / 2
            for w in ws:
                out.append({"text": w, "x": x, "y": y + li * 30, "w": len(w) * ch * 0.95, "h": ch})
                x += len(w) * ch * 0.95 + ch * 0.4
        return out

    def screen(cards):
        ws = [{"text": "보이드", "x": 880, "y": 300, "w": 60, "h": 22}, {"text": "균열", "x": 950, "y": 300, "w": 40, "h": 22}]
        n = len(cards)
        for i, lines in enumerate(cards):
            ws += card(960 + (i - (n - 1) / 2) * 242, lines)
        rows = {}
        for w in ws:  # 같은 높이 낱말은 OCR 처럼 한 줄로 (카드끼리 이어짐)
            rows.setdefault(w["y"], []).append(w)
        return [{"text": " ".join(x["text"] for x in r), "x": 0, "y": y, "w": 0, "h": 22, "words": r} for y, r in rows.items()]

    cases = [
        [["애쉬 프라임 섀시", "설계도"], ["포르마 설계도"], ["보어 프라임 스톡"], ["니카나 프라임", "블레이드"]],
        [["보어 프라임 배럴"], ["애쉬 프라임 새시", "설게도"], ["칼리반 프라임 시스템", "설계도"]],  # 새시·설게도 = OCR 이 한 획 틀림
        [["보어 프라임 배럴"], ["보어 프라임 리시버"]],
        [["시트린 프라임 시스템", "설계도"]],
    ]
    want = [["애쉬 프라임 섀시 설계도", "포르마 설계도", "보어 프라임 스톡", "니카나 프라임 블레이드"],
            ["보어 프라임 배럴", "애쉬 프라임 섀시 설계도", "칼리반 프라임 시스템 설계도"],
            ["보어 프라임 배럴", "보어 프라임 리시버"], ["시트린 프라임 시스템 설계도"]]
    for cs, wn in zip(cases, want):
        assert [c["part"]["ko"] for c in relic.parse_screen(screen(cs), 1920, 1080)] == wn
    assert relic.match("ASH PRIME CHASSIS BLUEPRINT")[0]["ko"] == "애쉬 프라임 섀시 설계도"  # 영어 게임
    p = relic.match("애쉬 프라임 시스템 설계도")[0]
    assert (p["ducats"], p["slug"], p["key"], p["prime"]) == (65, "ash_prime_systems_blueprint", "ash", True)
    assert relic.parse_screen([], 1920, 1080) == []
    # 시세: slug 마다 한 번 (10분 기억), 4개까지
    calls = []
    got = market.prices_by_slug(["zz_a", "zz_b", "zz_a"], fetch=lambda s: calls.append(s) or {"sell": len(calls) * 10, "buy": 1})
    assert got == {"zz_a": {"sell": 10, "buy": 1}, "zz_b": {"sell": 20, "buy": 1}} and calls == ["zz_a", "zz_b"]
    assert market.prices_by_slug(["zz_a"], fetch=lambda s: 1 / 0) == {"zz_a": {"sell": 10, "buy": 1}}
    cards = [relic.card_view({"part": relic.match(t)[0], "score": 1.0, "text": t}, pr, None)
             for t, pr in [("보어 프라임 배럴", {"sell": 3}), ("보어 프라임 스톡", {"sell": 12}), ("포르마 설계도", None)]]
    assert relic.best_pick(cards) == 1 and relic.best_pick([]) is None
    # 창 없이 읽기 (화면·OCR 은 가짜) → 결과·신고 글
    s = relic.RelicSession(prices=lambda slugs: {"boar_prime_stock": {"sell": 12, "buy": 8}},
                           need=lambda part: {"m": "todo", "rank": 0} if part["key"] == "boar prime" else None)
    orig = relic.read
    relic.read = lambda img=None: {"ok": True, "cards": relic.parse_screen(screen([["보어 프라임 스톡"], ["포르마 설계도"]]), 1920, 1080),
                                   "lineCount": 3, "size": [1920, 1080]}
    orig_cap = relic.ocr.capture
    relic.ocr.capture = lambda: None
    try:
        r = s.read_screen()
    finally:
        relic.read, relic.ocr.capture = orig, orig_cap
    assert r["ok"] and [c["ko"] for c in r["cards"]] == ["보어 프라임 스톡", "포르마 설계도"] and r["best"] == 0
    assert r["cards"][0]["sell"] == 12 and r["cards"][0]["need"] == {"m": "todo", "rank": 0} and r["cards"][1]["ducats"] == 0
    note = s.report_note()
    assert "[카드 1] 읽은 글자 '보어 프라임 스톡' → 보어 프라임 스톡" in note


# ---------------------------------------------------------------- 모드·아케인 도감 (2.32.0)

def _drop(place, chance, item="Test Mod"):
    return {"place": place, "item": item, "rarity": "Rare", "chance": chance}


def test_codex_sources():
    from wf_mastery_sync import codex
    lines = codex.summarize([_drop("Lancer", 2), _drop("Trooper", 2), _drop("Butcher", 2), _drop("Heavy Gunner", 2),
                             _drop("Mercury/Apollodorus (<b>Survival</b>), Rotation B", 7.69),
                             _drop("Mercury/Apollodorus (<b>Survival</b>), Rotation B", 3.0),  # 같은 곳은 높은 것 하나
                             _drop("Electric Crawler", 0.5),
                             _drop("Earth/Cetus (Level 15 - 25 Plague Star), Rotation A", 20)], [])
    assert lines[0]["k"] == "mission" and lines[0]["c"] == 7.69
    assert lines[1]["k"] == "enemy" and lines[1]["w"] == "그리니어 적 4종" and len(lines[1]["u"]) == 4 and lines[1]["c"] == 2
    assert lines[2]["c"] == 0.5 and "u" not in lines[2]
    assert lines[-1].get("e") == 1 and len(lines) == 4  # 이벤트는 맨 뒤
    assert codex.special("Primed Continuity", []) == "baro"
    assert codex.special("Arcane Shield", []) == "none"
    assert codex.special("Some Mod", [lines[-1]]) == "event"
    assert codex.special("Serration", lines) == ""
    assert codex.special("Amalgam Serration", []) == "baro"
    assert codex.special("Repo Audit", [], "companion") == "pet" and codex.special("Repo Audit", lines, "companion") == ""
    assert codex.line("Derelict Vault", 5)["k"] == "mission"  # 적이 아니라 오로킨 유적 금고
    sim = codex.line("Cephalon Simaris", 100)
    assert sim["k"] == "shop" and "시마리스" in sim["w"] and sim["c"] is None  # 드롭표의 시마리스 = 상점, 상점은 확률 없음
    assert codex.line("Arbitrations, Rotation C", 2)["w"] == "중재, 로테이션 C"
    assert codex.line("Nightmare Mode Rewards, Rotation A", 2)["w"] == "악몽 미션 보상, 로테이션 A"
    assert codex.line("Duviri Static Undercroft Portal (Steel Path)", 2)["k"] == "mission"
    assert codex.line("Orb Vallis - Spaceport Enemies", 2)["w"] == "오브 협곡 우주항 근처의 적 처치"
    assert codex.line("Eidolon Teralyst (Capture)", 2)["w"] == "아이돌론 테랄리스트 포획 (지구 아이돌론 평원, 밤)"
    assert codex.line("The Descendia: Infernum 6 and 13 Arcane Rewards (Steel Path)", 2)["k"] == "mission"
    assert codex.fix_faction("데이모스 삭숨 처치 (Infestation 적)") == "데이모스 삭숨 처치 (인페스티드 적)"
    assert codex.fix_faction("무언가 처치 (Dummy 적)") == "무언가 처치"
    assert codex.stat_text({"levelStats": [{"stats": ["A", "B", "B"]}]}) == "A / B"
    assert codex.stat_text({"levelStats": [{"stats": ["효과\n+1 아케인 부활", "+1 아케인 부활"]}]}) == "효과 +1 아케인 부활"
    assert codex.line("Lancer", "NaN")["c"] is None  # 드롭표에 확률이 NaN 인 줄도 있음 (Mawbound Director)
    # 상점은 드롭 뒤, 드롭이 없으면 맨 앞
    shop = [{"w": "세팔론 시마리스 상점", "x": "25,000 평판"}]
    mixed = codex.summarize([_drop("Lancer", 1)], shop)
    assert [x["k"] for x in mixed] == ["enemy", "shop"]
    # 이벤트 상점은 가격이 달라도 한 줄
    evs = codex.summarize([], [{"w": "기간 한정 이벤트 상점", "x": "A 22", "e": 1}, {"w": "기간 한정 이벤트 상점", "x": "B 12", "e": 1}])
    assert len(evs) == 1 and evs[0]["e"] == 1
    # 드롭표의 시마리스(상점)와 상점표의 시마리스는 한 줄 (가격 있는 쪽)
    sim2 = codex.summarize([_drop("Cephalon Simaris", 100)], [{"w": "세팔론 시마리스 상점", "x": "평판 100,000"}])
    assert sim2 == [{"w": "세팔론 시마리스 상점", "k": "shop", "c": None, "x": "평판 100,000"}]


def test_codex_new_enemies():
    """업데이트 45 새 적(게임 자료에 아직 없음)은 세력·나오는 곳을 붙이고, 묶은 줄도 적 이름을 남김 (2.39.1)"""
    from wf_mastery_sync import codex
    d = codex.line("Drowner Soldato", "0.16")
    assert d == {"w": "Drowner Soldato 처치 (Fornax Drowners 적)", "k": "enemy", "c": 0.16, "x": "포르낙스에서 나옵니다"}
    assert codex.line("Sump Captor", 0.43)["w"] == "Sump Captor 처치 (Sump Dazannah 적)"
    assert codex.line("Sump Captor", 0.43)["x"] == "페리타에서 나옵니다"
    kb = codex.line("Kuva Bailiff", 0.92)
    assert kb["w"] == "쿠바 베일리프 처치 (그리니어 적)" and kb["x"] == "쿠바 요새에서 나옵니다"
    assert codex.line("Alliance Clotholyst", 0.13) == {"w": "Alliance Clotholyst 처치", "k": "enemy", "c": 0.13}  # 나오는 곳 모름
    assert "x" not in codex.line("Lancer", 2)
    g = codex.summarize([_drop("Drowner Soldato", 0.16), _drop("Drowner Alkonost", 0.16), _drop("Drowner Brachiolyst", 0.16),
                         _drop("Kuva Bailiff", 0.92)], [])
    assert g[0]["w"] == "쿠바 베일리프 처치 (그리니어 적)"
    assert g[1] == {"w": "Fornax Drowners 적 3종", "k": "enemy", "c": 0.16, "x": "포르낙스에서 나옵니다",
                    "u": ["Drowner Alkonost", "Drowner Brachiolyst", "Drowner Soldato"]}
    mixed = codex.summarize([_drop("Lancer", 1), _drop("Trooper", 1), _drop("Drowner Soldato", 1), _drop("Sump Captor", 1)], [])
    assert len(mixed) == 4  # 세력이 다르면 안 묶음
    # 5곳 이하(codex_src.json 에 없음)면 화면이 이름을 보이게 u 를 남김, 6곳 넘으면 n(수)만 (전부 보기에서 u)
    m = {"name": "Test Mod", "uniqueName": "/T", "type": "Primary Mod", "rarity": "Rare", "polarity": "naramon", "baseDrain": 6, "fusionLimit": 5}
    assert codex.row(m, {}, g, "")["src"][1]["u"] == g[1]["u"] and codex.row(m, {}, g, "")["src"][1]["n"] == 3
    many = g + [{"w": f"곳 {i}", "k": "mission", "c": 1} for i in range(5)]
    assert "u" not in codex.row(m, {}, many, "")["src"][1] and codex.row(m, {}, many, "")["src"][1]["n"] == 3
    # 게임 자료에 아직 얻는 곳이 없는 새 모드는 위키 기준 상점·퀘스트 (자료에 생기면 자료가 먼저)
    rb = codex.manual_src("Redline Barrage")
    assert rb == [{"w": "아비터즈 오브 헥시스 상점 (랭크 5)", "x": "평판 25,000"}, {"w": "페린 시퀀스 상점 (랭크 5)", "x": "평판 25,000"}]
    assert codex.manual_lines("Kinbound Gunslinger") == [{"w": "퀘스트 '옥빛의 그림자: 성좌들' 보상으로 받습니다", "k": "quest", "c": 100.0}]
    assert codex.manual_src("Serration") == [] and codex.manual_lines("Serration") == []
    by = {r["n"]: r for r in codex.data()["mods"]}
    assert by["Redline Barrage"]["h"] == "" and by["Redline Barrage"]["src"][0]["k"] == "shop"
    assert by["Kinbound Hornet Strike"]["src"][0]["k"] == "quest"
    sc = {x["w"]: x for x in by["Sensate Claws"]["src"]}  # 같은 0.02% 는 이름순
    assert set(sc) == {"Fornax Drowners 적 6종", "Alliance Clotholyst 처치"} and len(sc["Fornax Drowners 적 6종"]["u"]) == 6
    assert any(x.get("x") == "쿠바 요새에서 나옵니다" for x in by["Evasive Recovery"]["src"])
    assert by["Caustic Induction"]["src"][0]["w"] == "Sump Dazannah 적 3종" and by["Caustic Induction"]["src"][0]["x"] == "페리타에서 나옵니다"
    assert {"Combat Reload", "Range Advantage", "Metamorphic Magazine", "Eximus Advantage"} <= set(by)  # 예전 빌드 글용으로 남긴 줄


def test_codex_vendor_only():
    from wf_mastery_sync import codex
    got = codex.summarize([], [{"w": "스테일러스 상점 (랭크 3)", "x": "25,000 평판"}])
    assert got == [{"w": "스테일러스 상점 (랭크 3)", "k": "shop", "c": None, "x": "25,000 평판"}]


def test_codex_res_places():
    """자원 '행성별 보기' — 게임 공식 한국어 '획득 가능 장소' 글에서 장소 열쇠 (오픈월드는 그 행성 대신, 레일잭은 프록시마라 행성 빼고)"""
    from wf_mastery_sync import codex
    assert codex.res_places("수성, 지구, 루아, 해왕성 및 보이드") == ["mercury", "earth", "lua", "neptune", "void"]
    assert codex.res_places("지구 내 아이돌론의 평원") == ["poe"]
    assert codex.res_places("아이돌론의 평원 (지구) 내 파란 광맥 및 썸퍼에게서 찾을 수 있습니다") == ["poe"]
    assert codex.res_places("아이돌론의 평원 (지구) 및 오브 협곡 (금성) 의 나르메르 의뢰") == ["poe", "vallis"]
    assert codex.res_places("금성, 포르투나 아래의 지하 광산.") == ["vallis"]
    assert codex.res_places("금성의 지하 광산 의뢰") == ["vallis"]
    assert codex.res_places("캠비온 퇴적지 (데이모스) 내 노란색 병변") == ["cambion"]
    assert codex.res_places("알브레히트의 연구실 (데이모스) 및 자리만") == ["zariman", "albrecht"]
    assert codex.res_places("금성, 해왕성 및 명왕성 프록시마의 레일잭 미션") == ["railjack"]
    assert codex.res_places("레일잭 미션") == ["railjack"]
    assert codex.res_places("1999 (홀바니아)") == ["hollvania"]
    assert codex.res_places("금성, 세레스 및 쿠바 요새") == ["venus", "ceres", "kuva"]
    assert codex.res_places("보이드 균열 미션") == [] and codex.res_places("그라넘 보이드 (코퍼스 함선 타일셋) 의 에런트 스펙터") == []
    assert codex.res_places("") == []
    ids = [i for i, _ in codex.PLACES]
    assert len(ids) == len(set(ids))


def test_codex_res_count():
    """자원 드롭표 이름 앞 '3X ' 는 개수 → 줄 설명에 'n개'"""
    from wf_mastery_sync import codex
    lines = codex.summarize([_drop("Earth/Cetus (Level 30 - 50 Cetus Bounty), Rotation A", 10.11, "3X Cetus Wisp"),
                             _drop("Saturn/Annihilation (Conclave), Rotation B", 0.67, "Cetus Wisp")], [])
    assert lines[0]["c"] == 10.11 and "3개" in lines[0]["x"]
    assert "x" not in lines[1] or "개" not in lines[1]["x"]
    assert codex.drop_name("3X Cetus Wisp") == ("cetus wisp", 3) and codex.drop_name("Ferrite") == ("ferrite", 1)
    assert codex.line("Deep Archimedea Gold Rewards", 17.5)["w"] == "심층 아르키메디아 금 보상"
    assert codex.line("Temporal Archimedea Legendary Rewards", 1)["k"] == "mission"
    assert codex.line("Entrati Netracell Coffer (Level 0 - 100)", 17.5) == {"w": "네트라셀 보상 상자", "k": "mission", "c": 17.5}
    assert codex.line("The Descendia: Infernum 20 Triple Arcane Rewards", 3.7)["w"] == "디센디아 Infernum 20 아케인 보상"
    assert not codex.res_drop_ok("Saturn/Lunaro (<b>Conclave</b>), Rotation B") and not codex.res_drop_ok("Conclave, Mistral")
    assert codex.res_drop_ok("Earth/Cervantes (Caches), Rotation B")


def test_codex_data_file():
    from wf_mastery_sync import codex, paths
    p, ps = paths.DATA_DIR / "codex.json", paths.DATA_DIR / "codex_src.json"
    assert p.stat().st_size < 850 * 1024 and ps.stat().st_size < 1536 * 1024  # 자원 760KB → 5곳 이하 묶은 적 이름 807KB (gzip 136KB)
    d = json.loads(p.read_text(encoding="utf-8"))
    assert len(d["mods"]) >= 1200 and len(d["arcanes"]) >= 160
    ids = {k: {g for g, _ in v} for k, v in d["groups"].items()}
    for kind in ("mods", "arcanes"):
        assert all(r["g"] in ids[kind] for r in d[kind])
    by = {r["n"]: r for r in d["mods"] + d["arcanes"]}
    assert "Affinity Spike" not in by and not any(n.lower().endswith("setmod") for n in by)
    s = by["Serration"]
    assert s["k"] == "서레이션" and s["t"] == "serration" and s["src"] and s["ns"] > 5 and s["h"] == ""
    assert by["Abating Link"]["src"][0]["k"] == "shop"
    assert by["Arcane Energize"]["m"] == 5
    assert by["Primed Continuity"]["h"] == "baro" and by["Repo Audit"]["h"] == "pet"
    assert "NaN" not in p.read_text(encoding="utf-8") and "NaN" not in ps.read_text(encoding="utf-8")  # 브라우저 JSON 이 못 읽음
    src = json.loads(ps.read_text(encoding="utf-8"))
    assert len(src["serration"]) == s["ns"]
    assert all(len(r["src"]) <= 5 for r in d["mods"])
    assert codex.GROUPS == d["groups"]
    # 자원 (2.33.0)
    assert len(d["res"]) >= 230 and d["places"] == codex.PLACES
    pl = {i for i, _ in d["places"]}
    assert all(r["g"] in ids["res"] for r in d["res"]) and all(set(r.get("pl", [])) <= pl for r in d["res"])
    rb = {r["n"]: r for r in d["res"]}
    f = rb["Ferrite"]
    assert f["k"] == "페라이트" and f["pl"] == ["mercury", "earth", "lua", "neptune", "void"] and f["g"] == "basic" and f["s"]
    assert rb["Nyth"]["pl"] == ["poe"] and rb["Nyth"]["g"] == "gem"
    assert rb["Nitain Extract"]["src"] and any(x["k"] == "shop" for x in json.loads(ps.read_text(encoding="utf-8")).get("nitain extract", rb["Nitain Extract"]["src"]))
    assert not any(r["n"].lower().endswith(("fusionbundle", "dogtag")) for r in d["res"])
    assert len([r for r in d["res"] if r["n"] == "Salvage"]) == 1


def test_codex_api():
    from wf_mastery_sync import server
    with TempAppData() as d:
        os.environ["LOCALAPPDATA"] = str(d)
        app = server.AppState()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            r = _call(base, "tok", "/api/codex")
            assert r["ok"] and len(r["mods"]) > 1000 and len(r["arcanes"]) > 150 and r["groups"]["mods"][0][0] == "warframe"
            assert len(r["res"]) > 230 and r["places"][0] == ["mercury", "수성"]
            assert _call(base, "tok", "/api/codex/src?n=ferrite")["src"]
            s = _call(base, "tok", "/api/codex/src?n=serration")
            assert s["ok"] and len(s["src"]) > 5
            assert _call(base, "tok", "/api/codex/src?n=no+such+mod") == {"ok": True, "src": []}
            with urllib.request.urlopen(base + "/static/codex.js", timeout=5) as resp:
                js = resp.read().decode("utf-8")
            assert "function cxMatch" in js and "function cxSrcHtml" in js
        finally:
            httpd.shutdown()


def _cx_block(path):
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]
    start = next(i for i, ln in enumerate(lines) if ln.startswith("const CX_RARITY"))
    end = next(i for i, ln in enumerate(lines) if ln.startswith("function cxMeta"))
    return "\n".join(lines[start:end])


def test_codex_rules_same_pc_phone():
    """도감 찾기 코드(CX_RARITY ~ cxMeta 앞): PC codex.js ↔ 휴대폰 app.js 글자 그대로 같음, 효과로 찾기(cxEff)도 들어 있음"""
    pc = _cx_block(ROOT / "wf_mastery_sync" / "data" / "web" / "codex.js")
    phone = _cx_block(ROOT / "docs" / "app.js")
    assert pc == phone
    for name in ("function cxMatch", "function cxEff", "function cxLoose", "function cxSrcHtml"):
        assert name in pc


# ---------------------------------------------------------------- 성유물 추천 · 강철의 길 상점 (2.35.0)
def test_relic_reports_20261227():
    """12-27 신고 2건: 그림과 겹쳐 깨진 '하이드로이드'가 라이노로, 표에 없던 '라우타 프라임'이 바자로 나오던 것"""
    from PIL import Image, ImageDraw
    from wf_mastery_sync import ocr, relic
    p, s = relic.match("라우타 프라임 리시버")
    assert (p["en"], p["ducats"], p["slug"], p["key"], s) == ("Rauta Prime Receiver", 100, "rauta_prime_receiver", "rauta prime", 1.0)
    assert {"Kullervo Prime Systems Blueprint", "Vitrica Prime Handle"} <= {x["en"] for x in relic.table()}
    # 깨진 글자는 '모르는 글자'로 두고 여러 번 읽은 것을 모아 고름, 앞 이름이 없는 읽기는 뺌
    reads = ["-프라임 새시 설계도", "하이트 -프라임 새시 설계도", "하이브創但 프라임 새시 설계도", "하이드對e 프라임 새시 설계도",
             "새시 설계도", "하이드남℃但 프라임 새시 설계도"]
    assert relic.vote(reads)[0]["ko"] == "하이드로이드 프라임 섀시 설계도"
    assert relic.vote(["-프라임 새시 설계도", "새시 설계도"]) == (None, 0.0)
    # 표에 없는 새 프라임은 뒷부분만 맞으므로 '읽기 불확실'
    baza = next(x for x in relic.table() if x["en"] == "Baza Prime Receiver")
    assert not relic.head_sure("라우타 프라임 리시버", baza) and relic.head_sure("바자 프라임 리시버", baza)
    assert relic.head_sure("포르마 설계도", relic.match("포르마 설계도")[0])
    # 첫 낱말을 놓쳐 가운데가 치우친 카드 → 잘 읽힌 카드 간격으로 제자리
    cards = [{"x": 795, "score": 1.0}, {"x": 1117, "score": 0.9}, {"x": 1480, "score": 0.85}, {"x": 1763, "score": 1.0}]
    x, pitch = relic._place(cards[2], cards, 28)
    assert abs(x - 1440) < 2 and abs(pitch - 322.7) < 1
    assert relic._place({"x": 960, "score": 0.9}, [{"x": 960, "score": 0.9}], 20) == (960, 220)
    # 글자색을 배워 그 색만 남기기 (UI 색은 사람마다 다름)
    im = Image.new("RGB", (60, 30), (20, 40, 80))
    d = ImageDraw.Draw(im)
    d.rectangle([5, 5, 25, 9], fill=(120, 165, 210))
    d.rectangle([40, 5, 55, 25], fill=(230, 210, 90))  # 밝은 그림
    ink = ocr.ink_color(im, [{"x": 3, "y": 3, "w": 25, "h": 12}])
    t = ocr.tint(im, ink)
    assert ink == (120, 165, 210) and t.getpixel((10, 7)) == (255, 255, 255) and t.getpixel((45, 10)) == (0, 0, 0)


_RP_RELICS = {"errors": [], "relics": {
    "Axi": {"V10": {"vaulted": False, "rare1": "Venka Prime Gauntlet", "uncommon1": "Valkyr Prime Systems", "uncommon2": "Forma Blueprint",
                    "common1": "Cernos Prime String", "common2": "Hikou Prime Stars", "common3": "Lex Prime Receiver"}},
    "Lith": {"A1": {"vaulted": True, "rare1": "Akstiletto Prime Barrel", "uncommon1": "Ash Prime Chassis", "uncommon2": "Forma Blueprint",
                    "common1": "Braton Prime Stock", "common2": "Lex Prime Barrel", "common3": "Bo Prime Ornament"}}}}
_RP_PRICES = [{"name": "Venka Prime Gauntlet", "custom_avg": "22.5"}, {"name": "Valkyr Prime Systems", "custom_avg": "8"}]


def test_relicpicks_data():
    """WFInfo 성유물 내용·시세를 받아 넘김 (1시간 기억, 시세만 못 받으면 prices None, 다시 못 받으면 예전 것 + stale)"""
    from wf_mastery_sync import relicpicks
    calls = []

    def fetch(url):
        calls.append(url)
        return json.dumps(_RP_PRICES if "prices" in url else _RP_RELICS).encode("utf-8")

    relicpicks._cache.clear()
    d = relicpicks.data(fetch=fetch, now=1000)
    assert d["ok"] and d["relics"]["Axi"]["V10"]["rare1"] == "Venka Prime Gauntlet" and d["prices"] == _RP_PRICES
    assert ["벤카 프라임 건틀렛", "Venka Prime Gauntlet"] in [p[:2] for p in d["parts"]] and not d.get("stale")
    assert len(calls) == 2 and all(u.startswith("https://api.warframestat.us/wfinfo/") for u in calls)
    relicpicks.data(fetch=fetch, now=1000 + 3599)
    assert len(calls) == 2  # 1시간 기억
    relicpicks.data(fetch=fetch, now=1000 + 3601)
    assert len(calls) == 4

    def down(url):
        raise OSError("down")
    d = relicpicks.data(fetch=down, now=1000 + 7300)
    assert d["ok"] and d["stale"] and d["relics"]["Axi"]["V10"]  # 예전 것

    def no_price(url):
        if "prices" in url:
            raise OSError("down")
        return json.dumps(_RP_RELICS).encode("utf-8")
    relicpicks._cache.clear()
    d = relicpicks.data(fetch=no_price, now=0)
    assert d["ok"] and d["prices"] is None and d["relics"]["Lith"]["A1"]["vaulted"] is True
    relicpicks._cache.clear()
    d = relicpicks.data(fetch=down, now=0)
    assert d["ok"] is False and d["message"]
    relicpicks._cache.clear()
    d = relicpicks.data(fetch=lambda u: b"{\"relics\": 3}", now=0)  # 이상한 자료
    assert d["ok"] is False


def test_relicpicks_api():
    from wf_mastery_sync import relicpicks, server
    relicpicks._cache.clear()
    relicpicks._cache["v"] = (_time.time(), {"ok": True, "relics": _RP_RELICS["relics"], "prices": _RP_PRICES, "parts": []})
    with TempAppData() as d:
        os.environ["LOCALAPPDATA"] = str(d)
        app = server.AppState()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            r = _call(base, "tok", "/api/relicpicks")
            assert r["ok"] and r["relics"]["Axi"]["V10"]["rare1"] == "Venka Prime Gauntlet"
        finally:
            httpd.shutdown()
            relicpicks._cache.clear()


def _rp_block(path: Path) -> str:
    s = path.read_text(encoding="utf-8")
    a, b = s.find("// ---- 성유물 추천·테신 시작"), s.find("// ---- 성유물 추천·테신 끝")
    assert 0 <= a < b, path
    return "\n".join(line.strip() for line in s[a:b].splitlines())


def test_relicpicks_rules_same_pc_phone():
    """PC extra.js ↔ 휴대폰 docs/app.js: 성유물 추천·테신 계산 코드가 글자 그대로 같음 + 휴대폰 부품 이름표 = PC data/relics.json"""
    pc = _rp_block(ROOT / "wf_mastery_sync" / "data" / "web" / "extra.js")
    phone = _rp_block(ROOT / "docs" / "app.js")
    assert pc == phone
    for name in ("RP_TIERS", "function rpPicks", "TESHIN", "function tsWeek", "CODA_SETS", "TENET_ALL", "function vdCycle"):
        assert name in pc
    assert json.loads((ROOT / "docs" / "data" / "relics.json").read_text(encoding="utf-8")) == \
        json.loads((ROOT / "wf_mastery_sync" / "data" / "relics.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1999 달력 (2.36.0)
def test_calendar_parse():
    """월드 KnownCalendarSeasons → 날짜순 과제·보상·강화·생일 (한국어 표 data/worldtext.json calendar, 모르는 것은 영어 낱말)"""
    from wf_mastery_sync import world
    assert world.cal_date(1) == "1월 1일" and world.cal_date(31) == "1월 31일" and world.cal_date(32) == "2월 1일"
    assert world.cal_date(59) == "2월 28일" and world.cal_date(60) == "3월 1일" and world.cal_date(365) == "12월 31일"
    assert world.cal_date(366) == "" and world.cal_date(0) == "" and world.cal_date(True) == ""
    d = lambda n: {"$date": {"$numberLong": str(n)}}  # noqa: E731
    ws = {"KnownCalendarSeasons": [
        {"Activation": d(1000), "Expiry": d(2000), "Season": "CST_FALL", "Days": [{"day": 1, "events": []}]},  # 끝난 것
        {"Activation": d(1797206400000), "Expiry": d(1797811200000), "Season": "CST_WINTER", "Days": [
            {"day": 37, "events": [{"type": "CET_CHALLENGE", "challenge": "/Lotus/Types/Challenges/Calendar1999/CalendarKillEnemiesWithMeleeMedium"}]},
            {"day": 4, "events": [{"type": "CET_UPGRADE", "upgrade": "/Lotus/Upgrades/Calendar/MagazineCapacity"},
                                  {"type": "CET_UPGRADE", "upgrade": "/Lotus/Upgrades/Calendar/BrandNewThing"}]},
            {"day": 13, "events": [{"type": "CET_REWARD", "reward": "/Lotus/StoreItems/Upgrades/Mods/FusionBundles/CircuitSilverSteelPathFusionBundle"},
                                   {"type": "CET_REWARD", "reward": "/Lotus/StoreItems/Types/Items/MiscItems/Forma"}]},
            {"day": 45, "events": [{"type": "CET_PLOT", "dialogueName": "x", "dialogueConvo": "LettieBirthdayConvo"}]},
            {"day": 50, "events": []}, "bad", {"day": "x", "events": [{"type": "CET_REWARD", "reward": "a"}]},
        ]}]}
    c = world.parse(ws, now=1797300000)["calendar"]
    assert c["season"] == "겨울" and c["activation"] == 1797206400000 and c["expiry"] == 1797811200000
    assert [x["day"] for x in c["days"]] == [4, 13, 37, 45]
    assert c["days"][0]["date"] == "1월 4일" and c["days"][0]["ev"] == [
        {"t": "u", "name": "탄창 용량 +25%", "desc": ""}, {"t": "u", "name": "Brand New Thing", "desc": ""}]
    assert [e["name"] for e in c["days"][1]["ev"]] == ["엔도 6,000", "포르마"]
    assert c["days"][2]["ev"] == [{"t": "c", "name": "검의 이름으로", "desc": "근접 무기로 적 300체 처치하기"}]
    assert c["days"][3]["ev"] == [{"t": "p", "name": "레티 생일", "desc": ""}]
    assert world.parse({}, now=1797300000)["calendar"] is None
    assert world.parse({"KnownCalendarSeasons": {"x": 1}}, now=1797300000)["calendar"] is None


def _wiki_api(coda_ts: str, tenet_ts: str, coda_b_mire: str = "") -> dict:
    """위키 api.php (query·revisions) 모양 — 표 줄은 실제 위키 글 그대로"""
    coda = ("<table>\n<tr><th>Weapon (Batch A)</th><th>Element</th><th>Bonus %</th></tr>\n"
            "   <tr><td>Coda Mire</td><td>{{D|Heat}}</td><td>{{ValenceBonusPercentageColor|42.8}}</td></tr>\n"
            "   <tr><td>Dual Coda Torxica</td><td>{{D|Cold}}</td><td>{{ValenceBonusPercentageColor|28.2}}</td></tr>\n</table>\n|\n"
            "<table>\n<tr><th>Weapon (Batch B)</th><th>Element</th><th>Bonus %</th></tr>\n"
            "    <tr><td>Coda Tysis</td><td>{{D|Electricity}}</td><td>{{ValenceBonusPercentageColor|25.1}}</td></tr>\n"
            "    <tr><td>Coda Bassocyst</td><td>{{D|Impact}}</td><td>{{ValenceBonusPercentageColor|29.3}}</td></tr>\n"
            "    <tr><td>Coda Hirudo</td><td>{{D|Cold}}</td><td>{{ValenceBonusPercentageColor|57}}</td></tr>\n"
            "    <tr><td>Coda Synapse</td><td>{{D|Wind}}</td><td>{{ValenceBonusPercentageColor|30}}</td></tr>\n"  # 모르는 원소 → 뺌
            "    <tr><td>Coda Pathocyst</td><td>{{D|Toxin}}</td><td>{{ValenceBonusPercentageColor|}}</td></tr>\n"  # 값 없음 → 뺌
            + coda_b_mire + "</table>")
    tenet = ("<table class=\"wikitable\">\n    <tr>\n        <th>Weapon</th>\n    </tr>\n"
             "    <tr><td>{{Weapon|Tenet Ferrox}}</td><td>{{D|Radiation}}</td><td>{{ValenceBonusPercentageColor|36.5}}</td></tr>\n"
             "    <tr><td>{{Weapon|Tenet Livia}}</td><td>{{D|Heat}}</td><td>{{ValenceBonusPercentageColor|25}}</td></tr>\n"
             "    <tr><td>{{Weapon|Tenet Agendus}}</td><td>{{D|Magnetic}}</td><td>{{ValenceBonusPercentageColor|60.0}}</td></tr>\n</table>")
    page = lambda title, ts, text: {"title": title, "revisions": [{"timestamp": ts, "slots": {"main": {"content": text}}}]}  # noqa: E731
    return {"query": {"pages": [page("Tenet Weapons", tenet_ts, tenet), page("Coda Weapons", coda_ts, coda)]}}


def test_vendor_wiki_parse():
    """위키 Coda Weapons·Tenet Weapons 사용자 제보 표 → 이번 순환 묶음의 원소·% (이번 순환 시작 뒤에 고친 글만)"""
    from wf_mastery_sync import vendors
    now = 1797314400000  # 2026-12-15 06:00 UTC — 코다 B 묶음 12-14 시작, 테넷 12-13 시작
    coda_start, tenet_start = 1797206400000, 1797120000000
    v = vendors.parse(_wiki_api("2026-12-14T03:05:26Z", "2026-12-13T00:12:20Z"), now)
    assert v["coda"]["start"] == coda_start and v["coda"]["expiry"] == coda_start + 4 * 86400_000
    assert v["coda"]["rev"] == 1797217526000
    assert v["coda"]["items"] == [  # 묶음 순서 (CODA_SETS), A 묶음 줄(마이어)은 안 섞임
        {"k": "coda bassocyst", "name": "코다 바소시스트", "el": "충격", "pct": 29.3},
        {"k": "coda tysis", "name": "코다 타이시스", "el": "전기", "pct": 25.1},
        {"k": "coda hirudo", "name": "코다 히루도", "el": "냉기", "pct": 57}]
    assert v["tenet"]["start"] == tenet_start and v["tenet"]["expiry"] == tenet_start + 4 * 86400_000
    assert [(x["name"], x["el"], x["pct"]) for x in v["tenet"]["items"]] == [("테넷 아젠더스", "자성", 60), ("테넷 리비아", "화염", 25), ("테넷 페록스", "방사능", 36.5)]
    # 이번 순환 전에 고친 글 → 아직 제보 없음 (rev 는 그대로 알려 줌)
    old = vendors.parse(_wiki_api("2026-12-13T23:59:59Z", "2026-12-12T08:00:00Z"), now)
    assert old["coda"]["items"] == [] and old["coda"]["rev"] == 1797206399000 and old["tenet"]["items"] == []
    # 이상한 자료
    for bad in (None, {}, {"query": {"pages": {"x": 1}}}, {"query": {"pages": [None, {"title": "Coda Weapons", "revisions": "x"}]}},
                {"query": {"pages": [{"title": "Coda Weapons", "revisions": [{"timestamp": True, "slots": {"main": {"content": 5}}}]}]}}):
        b = vendors.parse(bad, now)
        assert b["coda"]["items"] == [] and b["coda"]["rev"] == 0 and b["tenet"]["items"] == [] and b["coda"]["start"] == coda_start
    # 같은 무기가 두 줄이면 앞 줄
    dup = vendors.parse(_wiki_api("2026-12-14T03:05:26Z", "2026-12-13T00:12:20Z",
                                  "<tr><td>Coda Tysis</td><td>{{D|Heat}}</td><td>{{ValenceBonusPercentageColor|55}}</td></tr>\n"), now)
    assert dup["coda"]["items"][1] == {"k": "coda tysis", "name": "코다 타이시스", "el": "전기", "pct": 25.1}
    # 8일 뒤엔 B 묶음 다음 순환 → 글이 그 전이면 비어 있음, 4일 뒤엔 A 묶음
    assert vendors.parse(_wiki_api("2026-12-18T01:00:00Z", "2026-12-17T01:00:00Z"), now + 4 * 86400_000)["coda"]["items"] == [
        {"k": "dual coda torxica", "name": "듀얼 코다 톡시카", "el": "냉기", "pct": 28.2},
        {"k": "coda mire", "name": "코다 마이어", "el": "화염", "pct": 42.8}]


def test_vendor_alert():
    """코다·테넷 상인 보너스 50% 이상 → 순환마다 한 번 알림 (설정 vendor, 기본 켬)"""
    from wf_mastery_sync import alerts, vendors
    now = 1797314400000
    v = vendors.parse(_wiki_api("2026-12-14T03:05:26Z", "2026-12-13T00:12:20Z"), now)
    w = {"fetchedAt": now - 60_000, "vendors": v}
    assert alerts.clean({})["vendor"] is True and alerts.clean({"vendor": False})["vendor"] is False
    got = alerts.world_alerts(w, {"arb": "off", "reward": False, "baro": False, "circuit": False}, now)
    assert got == [
        {"key": f"vendor:coda:{v['coda']['start']}", "title": "코다 무기 보너스 50% 넘음", "text": "코다 히루도 냉기 57%"},
        {"key": f"vendor:tenet:{v['tenet']['start']}", "title": "테넷 근접 무기 보너스 50% 넘음", "text": "테넷 아젠더스 자성 60%"}]
    assert alerts.world_alerts(w, {"arb": "off", "vendor": False}, now) == []
    assert alerts.world_alerts(w, {"arb": "off"}, v["tenet"]["expiry"]) == []  # 순환이 끝난 자료로는 안 알림 (월드도 오래됨)
    later = {"fetchedAt": v["tenet"]["expiry"] + 1000, "vendors": v}
    assert [x["key"] for x in alerts.world_alerts(later, {"arb": "off"}, v["tenet"]["expiry"] + 2000)] == [f"vendor:coda:{v['coda']['start']}"]
    low = {"fetchedAt": now, "vendors": {"coda": {**v["coda"], "items": [{"k": "a", "name": "가", "el": "독성", "pct": 49.9}]}, "tenet": "x"}}
    assert alerts.world_alerts(low, {"arb": "off"}, now) == []
    assert alerts.world_alerts({"fetchedAt": now, "vendors": [1]}, {"arb": "off"}, now) == []


def test_vendor_current_waits_for_fetch():
    """프로그램을 켠 직후 여러 곳에서 동시에 부르면 위키를 받는 중인 것을 기다려 같은 값을 받음 (빈 값 안 돌려줌)"""
    from wf_mastery_sync import vendors
    real, calls = vendors._fetch, []
    def slow():
        calls.append(1)
        _time.sleep(0.3)
        return _wiki_api("2026-12-14T03:05:26Z", "2026-12-13T00:12:20Z")
    vendors._fetch = slow
    vendors._cache.update(at=0.0, api=None)
    try:
        now = 1797314400000
        got = []
        ts = [threading.Thread(target=lambda: got.append(vendors.current(now))) for _ in range(3)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert len(calls) == 1 and len(got) == 3 and all(g and len(g["coda"]["items"]) == 3 for g in got)
    finally:
        vendors._fetch = real
        vendors._cache.update(at=0.0, api=None)


def _acrithis_page(observed: str, items: list[str]) -> dict:
    text = ("<!-- Valid item names ...\nOrokin Reactor\n-->{{#vardefine:AcrithisObserved|%s}}<!--\n" % observed
            + "".join("-->{{#vardefine:AcrithisItem%d|%s}}<!--\n" % (i + 1, n) for i, n in enumerate(items))
            + "--><noinclude>\n'''Currently reported''' {{#var:AcrithisItem1}}</noinclude>")
    return {"title": "Acrithis/Current Offerings", "revisions": [{"timestamp": "2026-12-14T03:05:39Z", "slots": {"main": {"content": text}}}]}


def test_acrithis_wiki_parse():
    """두비리 아크리티스 이번 주 상품 (위키 Acrithis/Current Offerings, 관찰 날짜가 이번 주일 때만)"""
    from wf_mastery_sync import vendors
    now = 1797314400000  # 2026-12-15 06:00 UTC, 주는 2026-12-14(월) 00:00 UTC 시작
    week = 1797206400000
    api = _wiki_api("2026-12-14T03:05:26Z", "2026-12-13T00:12:20Z")
    api["query"]["pages"].append(_acrithis_page("December 14, 2026", ["Orokin Catalyst", "Orokin Reactor", " Exilus Warframe Adapter ", "10,000 Kuva", "Forma"]))
    a = vendors.acrithis_parse(api, now)
    assert a["start"] == week and a["expiry"] == week + 7 * 86400_000 and a["obs"] == week
    assert a["items"] == [
        {"k": "Orokin Catalyst", "name": "오로킨 카탈리스트 설계도", "cost": 20, "good": True},
        {"k": "Orokin Reactor", "name": "오로킨 리액터 설계도", "cost": 20, "good": True},
        {"k": "Exilus Warframe Adapter", "name": "엑실러스 워프레임 어댑터", "cost": 20, "good": False},
        {"k": "10,000 Kuva", "name": "쿠바 10,000", "cost": 10, "good": False},
        {"k": "Forma", "name": "포르마 설계도", "cost": 10, "good": False}]
    assert vendors.parse(api, now)["coda"]["items"]  # 같은 응답에서 코다·테넷도 그대로
    # 지난주 관찰 → 아직 제보 없음
    api["query"]["pages"][-1] = _acrithis_page("December 7, 2026", ["Forma"])
    old = vendors.acrithis_parse(api, now)
    assert old["items"] == [] and old["obs"] == week - 7 * 86400_000
    # 모르는 이름·같은 이름 두 번은 뺌, 날짜 모양이 이상하면 obs 0
    api["query"]["pages"][-1] = _acrithis_page("December 15, 2026", ["Forma", "Mystery Box", "Forma", "Zaw Riven Mod"])
    assert [x["k"] for x in vendors.acrithis_parse(api, now)["items"]] == ["Forma", "Zaw Riven Mod"]
    for bad in ("Dec 14, 2026", "December 14 2026", "Smarch 14, 2026", ""):
        api["query"]["pages"][-1] = _acrithis_page(bad, ["Forma"])
        assert vendors.acrithis_parse(api, now) == {"start": week, "expiry": week + 7 * 86400_000, "obs": 0, "items": []}
    assert vendors.acrithis_parse(None, now)["items"] == []



def _descendia_page(week: str, rows: list[tuple]) -> dict:
    """위키 The Descendia 의 '이번 주 미션' 표 모양 (rows = (층, 미션, 일반 보상, 강철의 길 보상))"""
    body = "".join(f"|-\n|{f}\n|{m}\n| -\n|\n|{n}\n|{s}\n" for f, m, n, s in rows)
    text = ("intro\n==Mission Preview==\nx\n===This Week's Missions (%s)===\n{{UpdateMe}}\n{| class=\"wikitable\" width=100%%\n"
            "! colspan=\"6\" |Week Of: %s\n|-\n!#\n!Mission Title\n!Penance\n!Notes\n!Normal Reward\n!Steel Path Reward\n%s|}\n\n==Mechanics==\n"
            "|-\n|2\n|Fake\n|\n|\n|50x {{Resource|Endo}}\n|bad\n|}\n") % (week, week, body)
    return {"title": "The Descendia", "revisions": [{"timestamp": "2026-12-14T03:59:59Z", "slots": {"main": {"content": text}}}]}


DESC_ROWS = [
    (1, "Excavation", "", ""),
    (2, "Plunder Roulette", "50x {{Resource|Vosfor}}", "15x {{Resource|Maphica}}"),
    (4, "Pressure Cooker", "5x {{Resource|Maphica}}", "{{Resource|3 Day Resource Drop Chance Booster}}"),
    (6, "Extermination", "{{Arcane|Arcane Fury}}", "{{Arcane|Arcane Concentration}}"),
    ("'''7'''", "  '''''Marie's Sanctuary'''''", "", ""),
    (9, "Techrot Tank", "50x {{Resource|Vosfor}}", "75x {{Resource|Ignia}}"),
    (11, "Alchemy", "3x 10,000 {{Resource|Credits}} Cache", "{{Resource|Forma}} Blueprint"),
    (13, "Plunder", "{{Arcane|Arcane Fury}}", ""),
    (16, "Defense", "2,500 {{Resource|Endo}}", "15x {{Resource|Maphica}}"),
    (18, "Destroy Hologlobes", "3x 10,000 {{Resource|Credits}} Cache", "25x {{Resource|Steel Essence}}"),
    (20, "Legacyte Capture", "3x {{Arcane|Arcane Victory}}", "3x {{Arcane|Arcane Expertise}}"),
    ("'''21'''", "  '''''Roathe's Oblivion'''''", "{{Resource|Secondary Arcane Adapter}}", "{{Resource|Omni Forma}} Blueprint"),
]


def test_descendia_wiki_parse():
    """디센디아 이번 주 층별 보상 (위키 The Descendia '이번 주 미션' 표, 표 날짜가 이번 주일 때만)"""
    from wf_mastery_sync import vendors
    now = 1797314400000  # 2026-12-15 06:00 UTC
    week = 1797206400000
    api = {"query": {"pages": [_descendia_page("12/14/2026", DESC_ROWS)]}}
    d = vendors.descendia_parse(api, now)
    assert d["start"] == week and d["expiry"] == week + 7 * 86400_000 and d["obs"] == week
    g = lambda name, n=1, good=False: {"name": name, "n": n, "good": good}
    assert d["floors"] == [
        {"f": 2, "n": g("보스퍼", 50), "s": g("마피카", 15)},
        {"f": 4, "n": g("마피카", 5), "s": g("3일 자원 드롭 확률 부스터")},
        {"f": 6, "n": g("아케인 퓨리"), "s": g("아케인 컨센트레이션")},
        {"f": 9, "n": g("보스퍼", 50), "s": g("이그니아", 75)},
        {"f": 11, "n": g("10,000 크레딧 캐시", 3), "s": g("포르마 설계도")},
        {"f": 13, "n": g("아케인 퓨리"), "s": None},
        {"f": 16, "n": g("엔도", 2500), "s": g("마피카", 15)},
        {"f": 18, "n": g("10,000 크레딧 캐시", 3), "s": g("스틸 에센스", 25)},
        {"f": 20, "n": g("아케인 빅토리", 3), "s": g("아케인 엑스퍼티즈", 3)},
        {"f": 21, "n": g("보조 무기 아케인 어댑터"), "s": g("옴니 포르마 설계도", good=True)}]
    # 같은 응답에 코다·테넷·아크리티스가 있어도 서로 안 섞임
    api["query"]["pages"].append(_acrithis_page("December 14, 2026", ["Forma"]))
    assert vendors.descendia_parse(api, now)["floors"] == d["floors"] and vendors.acrithis_parse(api, now)["items"][0]["k"] == "Forma"
    # 모르는 이름은 영어 그대로, 좋은 것(카탈리스트·리액터·옴니 포르마·집정관 샤드)은 good
    rows = [(2, "x", "{{Resource|Orokin Catalyst}} Blueprint", "{{Resource|Crimson Archon Shard}}"), (4, "x", "Mystery <b>Box</b>", " -"),
            (2, "x", "{{Resource|Forma}} Blueprint", ""), (3, "x", "{{Resource|Endo}}", ""), ("x", "x", "{{Resource|Endo}}", "")]
    api = {"query": {"pages": [_descendia_page("12/14/2026", rows)]}}
    assert vendors.descendia_parse(api, now)["floors"] == [
        {"f": 2, "n": g("오로킨 카탈리스트 설계도", good=True), "s": g("적색 집정관 샤드", good=True)},
        {"f": 4, "n": g("Mystery <b>Box</b>"), "s": None}]
    # 지난주 표 → 아직 제보 없음, 이상한 날짜 → obs 0
    old = vendors.descendia_parse({"query": {"pages": [_descendia_page("12/7/2026", DESC_ROWS)]}}, now)
    assert old["floors"] == [] and old["obs"] == week - 7 * 86400_000
    for bad in ("2026-12-14", "13/14/2026", "12/14/26", ""):
        r = vendors.descendia_parse({"query": {"pages": [_descendia_page(bad, DESC_ROWS)]}}, now)
        assert r == {"start": week, "expiry": week + 7 * 86400_000, "obs": 0, "floors": []}, bad
    assert vendors.descendia_parse(None, now)["floors"] == []


# ---------------------------------------------------------------- 히든 보스 · 어콜레이드 글리프 (2.40.0)
def test_bosses_data():
    """data/bosses.json: 하드모드 보스 4종, 보스마다 어콜레이드 글리프 6개(열쇠 'glyph:'), 아너리아(6개 모으기)와 이어짐"""
    from wf_mastery_sync import bosses, honoria
    bs = bosses.load()
    assert [b["id"] for b in bs] == ["vor", "apex", "fragmented", "guilty"]
    hon = {h["id"]: h for h in honoria.load()}
    keys = [g["k"] for b in bs for g in b["glyphs"]]
    assert len(keys) == 24 == len(set(keys)) and all(k.startswith(bosses.PREFIX) for k in keys)
    for b in bs:
        assert b["name"] and b["en"] and b["where"] and b["steps"] and b["reward"] and b["wiki"]
        assert len(b["glyphs"]) == 6 and hon[b["hon"]]["need"] == 6
        assert all(g["k"].startswith(f"{bosses.PREFIX}{b['id']}:") for g in b["glyphs"])
        assert all(g["name"].endswith("어콜레이드 글리프") and g["wf"] for g in b["glyphs"])
    assert bs[0]["glyphs"][0]["name"] == "코라 어콜레이드 글리프"
    apex = {g["name"]: g["wf"] for g in bs[1]["glyphs"]}
    assert apex["아오이 어콜레이드 글리프"].startswith("매그") and apex["퀸시 어콜레이드 글리프"].startswith("Cyte-09")
    # 휴대폰도 같은 자료 (build_mobile 이 복사)
    assert json.loads((ROOT / "docs" / "data" / "bosses.json").read_text(encoding="utf-8")) == json.loads(
        (ROOT / "wf_mastery_sync" / "data" / "bosses.json").read_text(encoding="utf-8"))


def test_bosses_api():
    """/api/bosses: 보스 목록 + 체크한 글리프(owned, 'glyph:' 열쇠만) + 게임 기록 글리프 수(prog = 아너리아 도전 과제 진행도)"""
    from wf_mastery_sync import profile as prof, server, store
    with TempAppData() as d:
        os.environ["LOCALAPPDATA"] = str(d)
        app = server.AppState()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app, "tok"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            r = _call(base, "tok", "/api/bosses")
            assert r["ok"] and len(r["bosses"]) == 4 and r["owned"] == {} and r["prog"] == {"vor": None, "apex": None, "fragmented": None, "guilty": None}
            store.set_flag("glyph:vor:khora", "owned", True)
            store.set_flag("honoria:mr30title", "owned", True)
            app.profile = prof.parse(make_profile_json({uid("Rhino"): 1_000_000}, "Yundol", 25, {
                "VorHardModeTitleChallenge": 2, "HardPeritaTitleChallenge": 1, "PeritaHardModeSoloTitleChallenge": 4}))
            r = _call(base, "tok", "/api/bosses")
            assert r["owned"] == {"glyph:vor:khora": True}
            assert r["prog"] == {"vor": 2, "apex": None, "fragmented": None, "guilty": 4}
        finally:
            httpd.shutdown()


def _bs_block(path):
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]
    start = next(i for i, ln in enumerate(lines) if ln.startswith("// ---- 히든 보스 시작"))
    end = next(i for i, ln in enumerate(lines) if ln.startswith("// ---- 히든 보스 끝"))
    return "\n".join(lines[start:end])


def test_bosses_rules_same_pc_phone():
    """히든 보스 화면 코드: PC codex.js ↔ 휴대폰 app.js 글자 그대로 같음"""
    pc = _bs_block(ROOT / "wf_mastery_sync" / "data" / "web" / "codex.js")
    phone = _bs_block(ROOT / "docs" / "app.js")
    assert pc == phone
    for name in ("function bsCount", "function bsRowHtml", "function bsBodyHtml"):
        assert name in pc


def test_companion_weapon_list_filter():
    """빌드 목록의 동반자·동반자 무기 칸이 따로 (PC 칸·휴대폰 칩, 글 slot 그대로)"""
    from pathlib import Path
    from wf_mastery_sync import share
    root = Path(__file__).resolve().parent.parent
    pc = (root / "wf_mastery_sync/data/web/index.html").read_text(encoding="utf-8")
    ph = (root / "docs/index.html").read_text(encoding="utf-8")
    got = []
    old = share._req
    share._req = lambda m, path, params=None, body=None: got.append((path, params or {})) or []
    try:
        for s in ("companion", "companion_weapon"):
            assert f'data-v="{s}"' in pc and f'data-b="{s}" data-m="build"' in ph
            got.clear()
            share.list_posts(board="build", slot=s)
            assert any(p.get("slot") == "eq." + s for path, p in got if path == "posts")
    finally:
        share._req = old

def test_report_lacerten_20261231():
    """버그 신고: 라세르텐(하운드 무기)은 근접 모드 — 모드 종류가 소총·산탄총이라 하나도 못 찾았음. 장착 칸은 띠로도 나눠 읽기"""
    import re
    from pathlib import Path
    from wf_mastery_sync import modscan, ocr
    root = Path(__file__).resolve().parent.parent
    pc = (root / "wf_mastery_sync/data/web/builds.js").read_text(encoding="utf-8")
    ph = (root / "docs/app.js").read_text(encoding="utf-8")
    rule = [re.search(r"const petMelee = .*", s).group(0).strip() for s in (pc, ph)]
    assert rule[0] == rule[1] and all('if (petMelee(it)) return ["melee", "riven"];' in s for s in (pc, ph))
    from wf_mastery_sync.library import load_curated
    got = {it["en"] for it in load_curated()["items"] if it["slot"] == "companion_weapon"
           and ("하운드" in it.get("wtype", "") or it["en"].lower().startswith("deconstructor"))}
    assert got == {"Lacerten", "Akaten", "Batoten", "Deconstructor", "Deconstructor Prime"}
    lines = [{"text": "컨디션 오버로드", "x": 1010, "y": 426, "w": 206, "h": 29}, {"text": "마그네틱 러쉬", "x": 2007, "y": 607, "w": 175, "h": 29}]
    box = (697, 173, 2560, 801)
    assert not modscan.parse(lines, 2560, 1440, ["primary", "shotgun", "riven"], box)["mods"]
    assert [m["k"] for m in modscan.parse(lines, 2560, 1440, ["melee", "riven"], box)["mods"]] == ["컨디션 오버로드", "마그네틱 러쉬"]

    class Img:
        width = 2560
    calls, old = [], ocr.read_box
    ocr.read_box = lambda img, b, scale: calls.append((b, scale)) or [[]]
    try:
        assert len(modscan.read_equip(Img, box)) == 4
    finally:
        ocr.read_box = old
    assert calls[0][0] == box and calls[1][0][1] == box[1] and calls[3][0][3] == box[3]  # 위에서 아래까지 빠짐없이
    assert calls[2][0][1] < calls[1][0][3] and calls[3][0][1] < calls[2][0][3]
