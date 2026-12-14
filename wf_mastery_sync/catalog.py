"""무기·워프레임 카탈로그: 영문명 → 게임 내부 ID(uniqueName), 최대 랭크, 얻는 법.

불러오는 순서
1. %APPDATA%\\wf-mastery-sync\\weapons_catalog.json ([목록 업데이트]로 받은 것) — 내장본보다 새것일 때만
2. 프로그램에 들어 있는 data\\weapons_catalog.json
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

DATA_FILE = paths.BUNDLED_CATALOG

# 엑셀/목록 표기와 WFCD 이름이 다른 경우. 사용자는 %APPDATA%\wf-mastery-sync\aliases.json 으로 추가할 수 있다.
ALIASES = {
    "vinquibus (primary)": "vinquibus",
    "dark split-sword (dual swords)": "dark split-sword",
}


@dataclass
class CatalogEntry:
    name: str
    unique_names: list[str]
    max_rank: int
    masterable: bool
    xp_unit: int = 500
    slot: str = ""
    info: dict = field(default_factory=dict)  # mr, prime, vaulted, wiki, image, released


def _read(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data.get("items"), list) or not data["items"]:
        raise ValueError(f"무기 목록 형식이 아닙니다: {path}")
    return data


def _user_aliases() -> dict[str, str]:
    try:
        raw = json.loads(paths.user_aliases().read_text(encoding="utf-8"))
        return {str(k).strip().lower(): str(v).strip().lower() for k, v in raw.items()}
    except (OSError, ValueError, AttributeError):
        return {}


class Catalog:
    def __init__(self, items: list[dict], generated_at: str = "", source: str = "", acquisition: dict | None = None):
        self.generated_at = generated_at
        self.source = source
        self.acquisition = acquisition or {}
        self.aliases = {**ALIASES, **_user_aliases()}
        self._by_name: dict[str, CatalogEntry] = {}
        for it in items:
            key = it["name"].strip().lower()
            entry = self._by_name.get(key)
            if entry is None:
                self._by_name[key] = CatalogEntry(
                    name=it["name"],
                    unique_names=[it["uniqueName"]],
                    max_rank=it["maxRank"],
                    masterable=it["masterable"],
                    xp_unit=it.get("xpUnit", 500),
                    slot=it.get("slot", ""),
                    info={k: it.get(k) for k in ("mr", "prime", "vaulted", "wiki", "image", "released")},
                )
            else:
                # 같은 이름이 여러 개(예: Grimoire)면 ID를 모두 모아서 가장 높은 XP를 쓴다.
                entry.unique_names.append(it["uniqueName"])
                entry.max_rank = max(entry.max_rank, it["maxRank"])
                entry.masterable = entry.masterable or it["masterable"]

    def __len__(self) -> int:
        return len(self._by_name)

    def entries(self) -> list[CatalogEntry]:
        return list(self._by_name.values())

    @classmethod
    def load(cls, path: Path | None = None) -> "Catalog":
        if path is not None:
            data = _read(path)
            return cls(data["items"], data.get("generatedAt", ""), str(path), data.get("acquisition"))

        bundled = _read(paths.BUNDLED_CATALOG)
        try:
            user = _read(paths.user_catalog())
        except (OSError, ValueError):
            user = None
        # 예전 버전이 만든 목록(schema 없음)은 앰프·키트건 등 조립 장비가 없어서 안 씀 (2.34.0)
        if user and user.get("schema", 1) >= bundled.get("schema", 1) and user.get("generatedAt", "") >= bundled.get("generatedAt", ""):
            if "렐릭" in json.dumps(user.get("acquisition") or {}, ensure_ascii=False):  # 2.28.0 까지 만든 목록 → 게임 표기 '성유물'
                user["acquisition"] = json.loads(json.dumps(user["acquisition"], ensure_ascii=False).replace("렐릭", "성유물"))
            return cls(user["items"], user.get("generatedAt", ""), "업데이트한 목록", user.get("acquisition"))
        return cls(bundled["items"], bundled.get("generatedAt", ""), "내장 목록", bundled.get("acquisition"))

    def describe(self) -> str:
        date = self.generated_at[:10] if self.generated_at else "날짜 모름"
        return f"무기 목록 {len(self)}종 · {date} 기준 · {self.source}"

    def _key(self, english_name: str | None) -> str | None:
        if not english_name:
            return None
        key = english_name.strip().lower()
        return self.aliases.get(key, key)

    def find(self, english_name: str | None) -> CatalogEntry | None:
        key = self._key(english_name)
        return self._by_name.get(key) if key else None

    def how_to_get(self, english_name: str | None) -> dict | None:
        key = self._key(english_name)
        return self.acquisition.get(key) if key else None
