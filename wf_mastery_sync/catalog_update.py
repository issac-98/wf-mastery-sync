"""WFCD 데이터로 무기·워프레임 목록과 '얻는 법' 데이터를 만든다.

- 프로그램의 [목록 업데이트]와 명령줄 update-catalog, 개발용 tools/build_catalog.py 가 쓴다.
- 결과는 기본적으로 %APPDATA%\\wf-mastery-sync\\weapons_catalog.json (exe 안의 파일은 바꿀 수 없으므로).
"""
from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, acquisition, net, paths

ITEMS_URL = "https://raw.githubusercontent.com/WFCD/warframe-items/master/data/json/{}.json"
DROPS_URL = "https://raw.githubusercontent.com/WFCD/warframe-drop-data/gh-pages/data/all.slim.json"
FILES = ["Primary", "Secondary", "Melee", "Misc", "Warframes", "Archwing", "Arch-Gun", "Arch-Melee", "Pets", "Sentinels",
         "SentinelWeapons"]
FRAME_LIKE = {"Warframes", "Archwing", "Pets", "Sentinels"}  # 워프레임처럼 랭크당 경험치가 2배 (1000 × n²)
ONLY_MASTERABLE = {"Archwing", "Arch-Gun", "Arch-Melee", "Pets", "Sentinels", "SentinelWeapons"}  # 동반자 부품·장식 등은 뺀다
MIN_ITEMS = 500  # 이보다 적으면 받다가 잘못된 것으로 보고 저장하지 않는다.

# Misc.json에서는 무기처럼 보이는 것만 가져온다 (가루다 탈론 등 체크리스트에 있는 항목).
MISC_KEEP = ("/Lotus/Powersuits/Garuda/GarudaClaws", "/Lotus/Powersuits/Garuda/GarudaPrimeClaws")
WARFRAME_XP_UNIT = 1000  # 워프레임은 랭크 n까지 1000 × n² (무기는 500 × n²)
# 2.34.0 컬렉션 칸이 생긴 조립 장비 (마스터리는 부품 하나로 셈): 앰프 = 프리즘(+ 드리프터 시로코), 키트건 = 약실(보조무기 쪽),
#  조우 = 타격부, K-드라이브 = 덱, 네크라메크. 이 목록 모양이 바뀌면 SCHEMA 를 올린다 (예전 버전이 만든 목록은 Catalog.load 가 안 씀)
SCHEMA = 2
GEAR_FRAME_LIKE = {"K-Drives", "Necramechs"}
GEAR_MAX_RANK = {"Necramechs": 40}  # 31~40 은 포르마로 (쿠바 무기처럼 경험치로 알 수 없음)
GEAR_FORCE_MASTERABLE = {"Amps", "Kitguns"}  # WFCD 가 프리즘·감염체 약실을 마스터리 없음으로 적음 (게임은 있음)
PRIMARY_TWIN = {"Amps", "Kitguns"}  # 프로필에 '<경로>_Primary' 경험치가 따로 있음 → 같은 이름으로 묶어 큰 것


def gear_kind(file: str, it: dict) -> str | None:
    """조립 장비면 카탈로그 slot 이름, 아니면 None"""
    u, t = it.get("uniqueName", ""), it.get("type")
    if file == "Misc":
        if t == "Amp" and "/OperatorAmplifiers/" in u and ("/Barrel/" in u or u.endswith("TrainingBarrel")):  # 모트 = 연습용
            return "Amps"
        if "/SUModularSecondarySet1/Barrel/" in u or ("/InfKitGun/Barrels/" in u and u.endswith("Part")):
            return "Kitguns"
        if t == "K-Drive Component" and u.endswith("Deck"):
            return "K-Drives"
        return None
    if it.get("productCategory") == "OperatorAmps":
        return "Amps"
    if file == "Melee" and t == "Zaw Component" and "/Tip" in u:
        return "Zaws"
    if file == "Warframes" and t == "Necramech":
        return "Necramechs"
    return None


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": f"wf-mastery-sync/{__version__}"})
    with net.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _load(name: str, src_dir: Path | None):
    if src_dir:
        return json.loads((Path(src_dir) / f"{name}.json").read_text(encoding="utf-8"))
    return _get(ITEMS_URL.format(name))


def _load_drops(src_dir: Path | None):
    if src_dir:
        f = Path(src_dir) / "all.slim.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    return _get(DROPS_URL)


def build(src_dir: Path | None = None, with_drops: bool = True) -> dict:
    raw_items, items = [], []
    for name in FILES:
        for it in _load(name, src_dir):
            unique = it.get("uniqueName", "")
            if not unique or not it.get("name"):
                continue
            gear = gear_kind(name, it)
            if name == "Misc" and unique not in MISC_KEEP and not gear:
                continue
            if name == "Warframes" and "/Powersuits/" not in unique:
                continue
            if name in ONLY_MASTERABLE and not it.get("masterable"):
                continue
            raw_items.append(it)
            row = {
                "name": it["name"],
                "uniqueName": unique,
                "slot": gear or name,
                "masterable": bool(it.get("masterable", False)) or gear in GEAR_FORCE_MASTERABLE,
                "maxRank": GEAR_MAX_RANK.get(gear) or int(it.get("maxLevelCap") or 30),
                "xpUnit": WARFRAME_XP_UNIT if (name in FRAME_LIKE and not gear) or gear in GEAR_FRAME_LIKE else 500,
                "mr": it.get("masteryReq"),
                "prime": bool(it.get("isPrime")) or it["name"].endswith(" Prime"),
                "vaulted": it.get("vaulted"),
                "wiki": it.get("wikiaUrl"),
                "image": it.get("imageName"),
                "released": it.get("releaseDate"),
            }
            items.append(row)
            if gear in PRIMARY_TWIN and not unique.endswith("_Primary"):
                items.append({**row, "uniqueName": unique + "_Primary"})
    if len(items) < MIN_ITEMS:
        raise ValueError(f"받은 항목 수가 너무 적습니다({len(items)}개). 잠시 뒤 다시 시도하세요.")
    acq = acquisition.build(raw_items, _load_drops(src_dir)) if with_drops else {}
    return {
        "source": "WFCD/warframe-items + WFCD/warframe-drop-data",
        "schema": SCHEMA,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "items": items,
        "acquisition": acq,
    }


def write(data: dict, dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(dest)
    return dest


def update(dest: Path | None = None, src_dir: Path | None = None) -> tuple[int, Path]:
    """최신 목록을 받아 저장하고 (항목 수, 저장 위치)를 돌려준다."""
    data = build(src_dir)
    out = write(data, dest or paths.user_catalog())
    return len(data["items"]), out
