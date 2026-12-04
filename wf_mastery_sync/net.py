"""인터넷 요청 공통 (월드 상태 · 커뮤니티 · 새 버전 확인 · 마켓 · 목록 받기).

윈도우에서는 브라우저는 잘 되는데 이 프로그램만 "인터넷 연결을 확인해 주세요"가 뜨는 경우가 있다.
대부분 HTTPS 인증서 확인 문제다:
  - 사이트가 새 루트 인증서로 바뀌었는데, 그 인증서가 아직 PC에 내려받아져 있지 않음
    (브라우저는 알아서 받지만 파이썬 기본 방식은 PC에 이미 있는 것만 봄)
  - 백신·회사·학교 네트워크가 HTTPS를 중간에서 검사함
그래서 아래 순서로 시도하고, 처음 성공한 방식을 기억한다.
  1) 윈도우 인증서 확인 그대로 (truststore: 브라우저와 같은 방식)
  2) 파이썬 기본
  3) 프로그램에 넣어 둔 인증서 묶음 (certifi)
잠깐 끊기거나 서버가 바쁠 때(시간 초과·5xx·429)는 GET 요청만 조금 쉬었다가 다시 해 본다.
"""
from __future__ import annotations

import socket
import ssl
import threading
import time
import urllib.error
import urllib.request

RETRY_CODES = {429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
_lock = threading.Lock()
_contexts: list[tuple[str, ssl.SSLContext]] | None = None
_good = {"i": 0}


def contexts() -> list[tuple[str, ssl.SSLContext]]:
    global _contexts
    with _lock:
        if _contexts is None:
            out: list[tuple[str, ssl.SSLContext]] = []
            try:
                import truststore
                out.append(("system", truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)))
            except Exception:  # noqa: BLE001 - 없으면 다음 방식
                pass
            out.append(("default", ssl.create_default_context()))
            try:
                import certifi
                out.append(("certifi", ssl.create_default_context(cafile=certifi.where())))
            except Exception:  # noqa: BLE001
                pass
            _contexts = out
        return _contexts


def is_cert_error(e: BaseException) -> bool:
    r = getattr(e, "reason", e)
    if isinstance(r, ssl.SSLCertVerificationError):
        return True
    return isinstance(r, ssl.SSLError) and "CERTIFICATE" in str(r).upper()


def urlopen(req: urllib.request.Request | str, timeout: float = 20, retries: int | None = None):
    """urllib.request.urlopen 과 같다. 인증서 확인 방식을 바꿔 가며 시도하고, GET은 한 번 더 시도한다."""
    if isinstance(req, str):
        req = urllib.request.Request(req)
    tries = (2 if req.get_method() == "GET" else 1) if retries is None else retries + 1
    ctxs = contexts()
    last: BaseException | None = None
    for attempt in range(tries):
        start = _good["i"] if _good["i"] < len(ctxs) else 0
        for i in [start] + [j for j in range(len(ctxs)) if j != start]:
            try:
                resp = urllib.request.urlopen(req, timeout=timeout, context=ctxs[i][1])  # noqa: S310 - https 주소만 씀
                _good["i"] = i
                return resp
            except urllib.error.HTTPError as e:  # 서버가 대답은 함
                if e.code in RETRY_CODES and attempt + 1 < tries:
                    last = e
                    break
                raise
            except (urllib.error.URLError, ssl.SSLError) as e:
                last = e
                if is_cert_error(e):
                    continue  # 다른 인증서 방식으로
                break  # 연결 문제 → 잠깐 쉬고 다시
            except (TimeoutError, socket.timeout, ConnectionError) as e:
                last = e
                break
        if attempt + 1 < tries:
            time.sleep(1.5 * (attempt + 1))
    assert last is not None
    raise last


def describe(e: BaseException) -> str:
    """오류 → 알기 쉬운 이유"""
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 429:
            return "요청이 너무 잦다고 서버가 잠시 막았습니다. 조금 뒤 다시 해 주세요."
        if e.code in (401, 403):
            return f"서버가 요청을 거절했습니다 (HTTP {e.code})."
        if e.code == 404:
            return "서버 주소를 찾지 못했습니다 (HTTP 404)."
        return f"서버가 지금 응답하지 않습니다 (HTTP {e.code}). 잠시 뒤 다시 해 주세요."
    if is_cert_error(e):
        return ("보안 인증서를 확인하지 못했습니다. 백신·회사·학교 네트워크가 HTTPS를 검사하고 있거나 "
                "PC 날짜·시간이 틀렸을 수 있습니다.")
    r = getattr(e, "reason", e)
    if isinstance(r, (TimeoutError, socket.timeout)) or "timed out" in str(r).lower():
        return "서버 응답이 너무 늦습니다. 인터넷이 느리거나 서버가 바쁜 것 같습니다."
    if isinstance(r, socket.gaierror):
        return "서버 주소를 찾지 못했습니다. 인터넷 연결(DNS)을 확인해 주세요."
    if isinstance(r, ConnectionRefusedError):
        return "연결이 거부되었습니다. 방화벽·백신이 이 프로그램을 막고 있는지 확인해 주세요."
    if isinstance(r, (ConnectionResetError, ConnectionAbortedError)):
        return "연결이 중간에 끊겼습니다. 잠시 뒤 다시 해 주세요."
    if isinstance(e, ValueError):
        return "받은 데이터를 읽지 못했습니다."
    return "인터넷 연결을 확인해 주세요."


def method_name() -> str:
    """지금 쓰는 인증서 확인 방식 (진단용)"""
    c = contexts()
    return c[_good["i"]][0] if _good["i"] < len(c) else ""
