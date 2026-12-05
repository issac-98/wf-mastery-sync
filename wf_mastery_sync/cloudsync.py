"""여러 PC의 체크 맞추기 — '여러 PC에서 쓰기'(워프레임 계정 + 커뮤니티 비밀번호)를 켰을 때만.

맞추는 것: 보유·프라임 보유·헬민스 흡수·40랭크 체크 (항목마다 더 나중에 바꾼 쪽), 숙제 (통째로 더 나중 것),
          커뮤니티 알림 읽음 기록 (notify.py, 늘기만 하는 규칙으로 합치기), 월드·숙제 알림 설정 (alerts.py, 더 나중 것), 즐겨찾기 (favs.py, 글마다 더 나중 것).
마스터리 완료는 게임 동기화로 PC마다 똑같이 받아오므로 맞추지 않는다. 화면 테마 같은 설정도 PC마다 따로.
휴대폰용: PC가 게임 동기화로 받은 마스터리 결과(snapshot)도 같이 올린다 — 휴대폰은 그걸 보여 준다 (가장 나중에 받은 것).
휴대폰용 월드: 켜져 있는 PC가 받은 월드 상태(균열·중재·출격…)를 모두가 보는 한 칸에 올린다 (더 새것일 때만, 10분마다).
언제: 켤 때, 체크를 바꾸고 몇 초 뒤, 켜 둔 동안 5분마다. 서버에는 계정 + 비밀번호로 만든 열쇠로만 저장한다.
"""
from __future__ import annotations

import threading
import time

from . import alerts, chores, favs, notify, share, store

PERIOD = 300     # 초
DEBOUNCE = 3     # 체크를 바꾸고 이만큼 뒤에 (여러 번 눌러도 한 번만)
WORLD_PERIOD = 600  # 월드 올리기 (초)


class Syncer:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.seq = 0          # 다른 PC 것이 들어와서 화면을 새로 그려야 할 때마다 +1
        self.state = "off"    # off / ok / error / syncing
        self.last_ok = 0.0
        self.error = ""
        self._due = 0.0
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.snapshot_provider = None  # () -> {"at": ms, ...} | None  (PC의 마스터리 결과, 휴대폰에서 보기용)
        self.world_provider = None     # () -> 화면용 월드 상태 dict | None  (휴대폰에서 보기용)
        self.world_sent = 0            # 마지막으로 올린 월드의 받은 시각 (ms)
        self.world_error = ""
        self.login_state = ""          # 휴대폰 닉네임 로그인 등록 결과 (share.register_login) — 켤 때 한 번
        store.on_change.append(self.kick)
        chores.on_change.append(self.kick)
        notify.on_change.append(self.kick)
        alerts.on_change.append(self.kick)
        favs.on_change.append(self.kick)

    # ------------------------------------------------------------------ 바깥에서
    def start(self) -> None:
        if self._thread is None:
            self._due = time.time() + 2  # 켜고 조금 뒤 한 번
            self._thread = threading.Thread(target=self._loop, name="cloudsync", daemon=True)
            self._thread.start()

    def kick(self, delay: float = DEBOUNCE) -> None:
        self._due = time.time() + delay
        self._wake.set()

    def status(self) -> dict:
        on = share.data_enabled()
        return {"enabled": on, "state": self.state if on else "off", "lastOk": int(self.last_ok * 1000) or None,
                "error": self.error if on else "", "seq": self.seq}

    # ------------------------------------------------------------------ 맞추기
    def sync_once(self) -> dict:
        if not share.data_enabled():
            self.state = "off"
            return self.status()
        with self.lock:
            self.state = "syncing"
            try:
                remote = share.load_data()
                mine = None
                if self.snapshot_provider:
                    try:
                        mine = self.snapshot_provider()
                    except Exception:  # noqa: BLE001 - 마스터리 결과는 덤
                        mine = None
                for _ in range(3):  # 그 사이 다른 PC가 먼저 저장했으면 다시 합쳐서
                    data = remote.get("data") or {}
                    coll, c1 = store.merge_remote(data.get("collection"))
                    ch, c2 = chores.merge_remote(data.get("chores"))
                    if c1 or c2:
                        self.seq += 1
                    nt, _ = notify.merge_remote(data.get("notify"))  # 바뀌면 알림 목록만 새로 (체크 화면은 그대로)
                    al = alerts.merge_remote(data.get("alerts"))
                    al = al if al["at"] else data.get("alerts")  # 한 번도 안 정했으면 서버 것 그대로
                    fv = favs.merge_remote(data.get("favs"))  # 즐겨찾기: 글마다 더 나중 것
                    fv = fv if fv or data.get("favs") is not None else None
                    snap = data.get("snapshot")
                    if mine and int(mine.get("at") or 0) > int((snap or {}).get("at") or 0):
                        snap = mine  # 이 PC가 게임 동기화를 더 나중에 함
                    if data.get("collection") == coll and data.get("chores") == ch and data.get("snapshot") == snap \
                            and data.get("notify") == nt and data.get("alerts") == al and data.get("favs") == fv:
                        break  # 서버 것과 같음
                    payload = {**data, "v": 1, "collection": coll, "chores": ch, "notify": nt, "at": int(time.time() * 1000)}
                    if snap:
                        payload["snapshot"] = snap
                    if al:
                        payload["alerts"] = al
                    if fv is not None:
                        payload["favs"] = fv
                    res = share.save_data(int(remote.get("rev") or 0), payload)
                    if res.get("ok"):
                        break
                    remote = {"rev": res.get("rev", 0), "data": res.get("data")}
                self.state, self.error, self.last_ok = "ok", "", time.time()
                if self.login_state in ("", "error"):
                    try:
                        self.login_state = share.register_login()
                    except Exception:  # noqa: BLE001 - 닉네임 등록은 덤 (다음 동기화에서 다시)
                        self.login_state = "error"
            except share.ShareError as e:
                self.state, self.error = "error", str(e)
            except Exception as e:  # noqa: BLE001 - 동기화 실패가 프로그램을 멈추면 안 됨
                self.state, self.error = "error", f"{type(e).__name__}: {e}"
        return self.status()

    # ------------------------------------------------------------------ 월드 (휴대폰용)
    def publish_world(self) -> bool:
        """지금 PC가 받은 월드 상태를 서버의 공용 칸에 올린다 (서버 것보다 새것일 때만). 올렸으면 True"""
        if not share.data_enabled() or not self.world_provider:
            return False
        try:
            w = self.world_provider()
        except Exception as e:  # noqa: BLE001 - 월드는 덤
            self.world_error = f"{type(e).__name__}: {e}"
            return False
        if not w or not w.get("ok") or w.get("error") or not w.get("fetchedAt"):
            return False  # 새로 받지 못한 옛 정보는 올리지 않음
        at = int(w["fetchedAt"])
        if at <= self.world_sent:
            return False
        data = {k: v for k, v in w.items() if k not in ("ok", "error", "detail", "stale")}
        try:
            sent = share.put_world(at, data)
            self.world_sent, self.world_error = at, ""
            return sent
        except share.ShareError as e:
            self.world_error = str(e)
            return False

    def _loop(self) -> None:
        next_periodic = time.time() + PERIOD
        next_world = time.time() + 20
        while True:
            now = time.time()
            wait = max(0.2, min(next_periodic, next_world, self._due or next_periodic) - now)
            self._wake.wait(wait)
            self._wake.clear()
            now = time.time()
            if self._due and now >= self._due or now >= next_periodic:
                self._due = 0.0
                next_periodic = now + PERIOD
                self.sync_once()
            if now >= next_world:
                next_world = now + WORLD_PERIOD
                self.publish_world()


_one: Syncer | None = None


def get() -> Syncer:
    """프로그램에 하나만"""
    global _one
    if _one is None:
        _one = Syncer()
    return _one
