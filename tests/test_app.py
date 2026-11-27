"""동작 검증. 실행: python -m pytest tests   (또는 python tests/test_app.py)"""
from __future__ import annotations

import json
import os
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


def make_profile_json(xp: dict[str, int], name: str = "Tester", mr: int = 25) -> str:
    return json.dumps({"Results": [{
        "DisplayName": name, "PlayerLevel": mr,
        "LoadOutInventory": {"XPInfo": [{"ItemType": k, "XP": v} for k, v in xp.items()]},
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
    assert s["primary"]["total"] == 196 and s["melee"]["total"] == 225  # 가루다 탈론 2개 제외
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
        assert store.load() == {}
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
        finally:
            os.environ.pop("WFMS_UPDATE_REPO", None)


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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("통과:", name)
    print("모든 테스트 통과")
