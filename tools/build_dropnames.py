"""(개발용) 드롭표 장소 이름 중 영어로 남는 것 → 게임 공식 한국어 (export-plus dict).

사용법: python tools/build_dropnames.py <export-plus 폴더> <all.slim.json>
결과: data/acq_extra.json 의 "dropnames" {영문 소문자: 한국어} 만 바꿈 (다른 칸은 그대로)
      — acquisition.place_ko 가 다른 규칙으로 못 바꾼 장소·적 이름을 이 표로 찾는다. 그다음 build_catalog·build_codex.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wf_mastery_sync import acquisition, paths  # noqa: E402

HANGUL = re.compile("[가-힣]")


def bases(place: str) -> list[str]:
    """드롭표 장소 → 사전에서 찾아볼 이름들 ('X, Rotation A' → X, 'X 처치' 의 X)"""
    p = re.sub(r"\s+", " ", acquisition._HTML.sub("", place)).strip()
    p = re.sub(r", Rotation \w$", "", p)
    out = [p]
    m = re.fullmatch(r"(.+?) (?:Storage Container|\(.*\))", p)
    if m:
        out.append(m.group(1))
    return out


def main(ep: Path, drops: Path) -> None:
    ko = json.loads((ep / "dict.ko.json").read_text(encoding="utf-8"))
    en = json.loads((ep / "dict.en.json").read_text(encoding="utf-8"))
    en2ko: dict[str, str] = {}
    for k, v in en.items():
        t = ko.get(k)
        if isinstance(v, str) and t and HANGUL.search(t) and "|" not in t and len(v) <= 60:
            en2ko.setdefault(v.strip().lower(), t.strip())
    acquisition.extra()["dropnames"] = {}  # 예전 표 없이 규칙만으로 본 결과에서 찾음
    places = {e["place"] for e in json.loads(drops.read_text(encoding="utf-8"))}
    out = {}
    for pl in sorted(places):
        text, _ = acquisition.place_ko(pl)
        if HANGUL.search(text.split(" 처치")[0].split(",")[0]):
            continue  # 이미 한국어
        for b in bases(pl):
            t = en2ko.get(b.lower())
            if t:
                out[b.lower()] = t
                break
    path = paths.DATA_DIR / "acq_extra.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["dropnames"] = out
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"드롭표 이름 {len(out)}개 → {path}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
