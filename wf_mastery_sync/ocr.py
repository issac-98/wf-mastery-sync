"""화면 캡처 + 윈도우 기본 글자 인식(Windows.Media.Ocr, 한국어).

- 게임 파일이나 메모리는 건드리지 않고, 사람이 보는 화면을 찍어서 글자만 읽는다.
- 게임이 '테두리 없는 창'이어야 화면이 제대로 찍힌다 (전체 화면 독점 모드는 검은 화면일 수 있음).
- 문제 확인용으로 마지막 캡처(축소본)와 인식 결과를 %APPDATA%\\wf-mastery-sync\\ocr 에 남긴다.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from . import paths


class OcrError(Exception):
    pass


def debug_dir() -> Path:
    d = paths.user_dir() / "ocr"
    d.mkdir(parents=True, exist_ok=True)
    return d


def capture():
    """주 모니터 화면 캡처 (PIL.Image)."""
    try:
        from PIL import ImageGrab
    except ImportError as e:
        raise OcrError("화면 캡처 기능을 불러오지 못했습니다.") from e
    try:
        return ImageGrab.grab()
    except Exception as e:  # noqa: BLE001
        raise OcrError(f"화면을 찍지 못했습니다: {e}") from e


def _engine():
    if sys.platform != "win32":
        raise OcrError("글자 인식은 윈도우에서만 됩니다.")
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
    except ImportError as e:
        raise OcrError("윈도우 글자 인식 기능을 불러오지 못했습니다.") from e
    for tag in ("ko", "ko-KR"):
        try:
            lang = Language(tag)
            if OcrEngine.is_language_supported(lang):
                eng = OcrEngine.try_create_from_language(lang)
                if eng:
                    return eng
        except Exception:  # noqa: BLE001
            continue
    raise OcrError("윈도우에 한국어 글자 인식(OCR)이 설치돼 있지 않습니다. 설정 → 시간 및 언어 → 언어 → 한국어 → 언어 옵션에서 '광학 문자 인식'을 설치해 주세요.")


async def _recognize(img):
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap

    eng = _engine()
    rgba = img.convert("RGBA")
    r, g, b, a = rgba.split()
    from PIL import Image
    bgra = Image.merge("RGBA", (b, g, r, a)).tobytes()
    bmp = SoftwareBitmap.create_copy_from_buffer(bgra, BitmapPixelFormat.BGRA8, rgba.width, rgba.height,
                                                 BitmapAlphaMode.PREMULTIPLIED)
    return await eng.recognize_async(bmp)


def recognize(img, scale: float = 1.0) -> list[dict]:
    """이미지 → OCR 줄 [{text, x, y, w, h}] (원래 화면 좌표)."""
    try:
        from winrt.windows.media.ocr import OcrEngine
        limit = int(OcrEngine.max_image_dimension)
    except Exception:  # noqa: BLE001
        limit = 10000
    work = img
    if scale != 1.0:
        work = img.resize((int(img.width * scale), int(img.height * scale)))
    if max(work.size) > limit:
        f = limit / max(work.size)
        work = work.resize((int(work.width * f), int(work.height * f)))
        scale *= f
    try:
        result = asyncio.run(_recognize(work))
    except OcrError:
        raise
    except Exception as e:  # noqa: BLE001
        raise OcrError(f"글자 인식에 실패했습니다: {e}") from e
    lines = []
    for line in result.lines:
        rects = [w.bounding_rect for w in line.words]
        if not rects:
            continue
        x0 = min(r.x for r in rects) / scale
        y0 = min(r.y for r in rects) / scale
        x1 = max(r.x + r.width for r in rects) / scale
        y1 = max(r.y + r.height for r in rects) / scale
        text = " ".join(w.text for w in line.words)
        words = [{"text": clean(w.text), "x": r.x / scale, "y": r.y / scale, "w": r.width / scale, "h": r.height / scale}
                 for w, r in zip(line.words, rects)]  # 낱말 자리 (성유물 보상 카드 나누기)
        lines.append({"text": clean(text), "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "words": words})
    return lines


def clean(text: str) -> str:
    """OCR이 자주 헷갈리는 글자 정리."""
    return (text.replace("十", "+").replace("×", "x").replace("％", "%").replace("，", ",")
            .replace("ㅇ%", "0%").replace(" %", "%").replace("+ ", "+").replace("- ", "-"))


_avail: tuple[float, tuple[bool, str]] | None = None


def available() -> tuple[bool, str]:
    """(쓸 수 있는지, 안 되면 이유) — 리벤 탭이 2초마다 묻기 때문에 1분 동안 기억한다."""
    global _avail
    import time
    if _avail and time.time() - _avail[0] < 60:
        return _avail[1]
    try:
        _engine()
        from PIL import ImageGrab  # noqa: F401
        res = (True, "")
    except OcrError as e:
        res = (False, str(e))
    except ImportError:
        res = (False, "화면 캡처 기능을 불러오지 못했습니다.")
    _avail = (time.time(), res)
    return res


def enhance(img):
    """빨간 글자(리벤 마이너스 옵션 등)도 잘 읽히게: 세 색 중 가장 밝은 값으로 흑백을 만들고 대비를 늘린다."""
    from PIL import ImageChops, ImageOps
    r, g, b = img.convert("RGB").split()
    gray = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return ImageOps.autocontrast(gray, cutoff=1).convert("RGB")


def ink_color(img, words: list[dict]) -> tuple[int, int, int] | None:
    """잘 읽힌 낱말들의 글자색 (게임 UI 색은 사람마다 다르게 고를 수 있어서 화면에서 배운다)"""
    got = []
    for w in words:
        c = img.crop((int(w["x"]), int(w["y"]), int(w["x"] + w["w"]) + 1, int(w["y"] + w["h"]) + 1)).convert("RGB")
        raw = c.tobytes()
        px = sorted(zip(raw[0::3], raw[1::3], raw[2::3]), key=max, reverse=True)
        top = px[:max(5, len(px) // 12)]  # 낱말 칸에서 가장 밝은 점들 = 글자 획
        got.append([sorted(p[i] for p in top)[len(top) // 2] for i in range(3)])
    return tuple(sorted(g[i] for g in got)[len(got) // 2] for i in range(3)) if got else None


def tint(img, color: tuple[int, int, int], k: float = 3.0):
    """글자색에 가까운 점만 밝게 남긴다 (글자 뒤에 밝은 그림이 있을 때 그림을 지움)"""
    from PIL import Image, ImageChops
    r, g, b = ImageChops.difference(img.convert("RGB"), Image.new("RGB", img.size, tuple(color))).split()
    far = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return far.point([max(0, int(255 - v * k)) for v in range(256)]).convert("RGB")


def read_box(img, box, scale: float = 2.0, both: bool = True, ink=None) -> list[list[dict]]:
    """찍어 둔 화면의 한 영역만 크게 키워서 다시 읽는다 → [밝게 한 쪽 줄, 원본 줄] (원래 화면 좌표)
    ink = 글자색: 그 색만 남긴 그림 두 가지(약하게·세게)로 읽는다"""
    x0, y0 = max(0, int(box[0])), max(0, int(box[1]))
    x1, y1 = min(img.width, int(round(box[2]))), min(img.height, int(round(box[3])))
    if x1 - x0 < 40 or y1 - y0 < 30:
        return []
    crop = img.crop((x0, y0, x1, y1))
    out = []
    srcs = [tint(crop, ink, 2.5), tint(crop, ink, 3.0)] if ink else [enhance(crop), crop] if both else [enhance(crop)]
    for src in srcs:
        lines = recognize(src, scale)
        for ln in lines:
            ln["x"] += x0
            ln["y"] += y0
            for w in ln.get("words") or []:
                w["x"] += x0
                w["y"] += y0
        out.append(lines)
    return out


def read_screen(mask: list[tuple[int, int, int, int]] | None = None, both: bool = False, keep: bool = False) -> dict:
    """화면을 찍고 글자를 읽는다. mask 영역(우리 판정 창)은 검게 지운다. 진단용 파일도 남긴다.
    keep=True 면 찍은 화면(image)도 돌려준다 (한 영역만 다시 읽을 때)."""
    img = capture()
    if mask:
        from PIL import ImageDraw
        dr = ImageDraw.Draw(img)
        for x, y, w, h in mask:
            dr.rectangle([x - 4, y - 4, x + w + 4, y + h + 4], fill=(0, 0, 0))
    scale = 1.5 if img.width <= 2560 else 1.0  # 작은 글자는 키워서 읽으면 더 잘 읽힌다
    lines = recognize(enhance(img), scale)
    alt = recognize(img, scale) if both else None  # 원본 그대로도 한 번 (둘 중 더 잘 읽힌 쪽을 쓴다)
    try:
        d = debug_dir()
        small = img.copy()
        small.thumbnail((1600, 1600))
        small.save(d / "last_capture.jpg", quality=80)
        (d / "last_ocr.json").write_text(json.dumps({"size": [img.width, img.height], "lines": lines, "original": alt},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    out = {"width": img.width, "height": img.height, "lines": lines, "alt": alt}
    if keep:
        out["image"] = img
    return out
