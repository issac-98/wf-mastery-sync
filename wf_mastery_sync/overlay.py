"""게임 위에 떠 있는 작은 리벤 판정 창 + 전역 단축키(F9).

- 창은 tkinter 로 만든 '항상 위' 창. 게임이 '테두리 없는 창' 모드일 때 게임 위에 보인다.
- F9 는 윈도우 RegisterHotKey 로 등록 (게임에 키 입력을 보내거나 가로채지 않는다).
- 판정 로직은 RivenSession(서버 쪽)에 있고, 이 창은 결과를 그리기만 한다.
"""
from __future__ import annotations

import queue
import sys
import threading
import time

BG, FG, DIM, LINE = "#15181d", "#e9ebee", "#9aa3ad", "#2a3038"
GRADE_COLOR = {"최상옵": "#f0c35c", "상옵": "#4cc286", "중옵": "#79a8ff", "중하옵": "#a0a8b2", "하옵": "#f07167"}


class Overlay:
    TITLE = "리벤 판정"

    def __init__(self, on_read, on_close=None, hotkeys=None, on_report=None):
        self.on_read = on_read          # F9 / [읽기] → 서버가 화면을 읽고 update() 로 결과를 보낸다
        self.on_close = on_close
        self.on_report = on_report      # [신고] 두 번 → 버그 신고 (읽은 화면·기록, RivenSession.report)
        self._armed = 0.0               # [신고]를 한 번 누른 시각 (4초 안에 한 번 더 누르면 올림)
        self._report_btn = None
        self.hotkeys = hotkeys          # hotkey.HotkeyService (F9를 다른 기능과 나눠 씀)
        self._hk = None
        self.q: queue.Queue = queue.Queue()
        self.thread: threading.Thread | None = None
        self.running = False
        self.geom: tuple[int, int, int, int] | None = None  # (x, y, w, h) 화면 픽셀, 캡처할 때 가린다

    @property
    def hotkey_ok(self) -> bool:
        return bool(self.hotkeys and self.hotkeys.ok)

    # ------------------------------------------------------------------ 바깥에서 부르는 것
    def start(self, payload: dict) -> None:
        if self.running:
            self.update(payload)
            return
        self.running = True
        if self.hotkeys and self._hk is None:
            self._hk = self.hotkeys.push(self.on_read)
        self.thread = threading.Thread(target=self._run, args=(payload,), daemon=True)
        self.thread.start()

    def update(self, payload: dict) -> None:
        self.q.put(("update", payload))

    def stop(self, wait: float = 2.0) -> None:
        if not self.running:
            return
        self.q.put(("close", None))
        self._stop_hotkey()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(wait)

    def _stop_hotkey(self) -> None:
        if self.hotkeys and self._hk is not None:
            self.hotkeys.pop(self._hk)
            self._hk = None

    # ------------------------------------------------------------------ 창
    def _run(self, payload: dict) -> None:
        import tkinter as tk
        from tkinter import font as tkfont

        root = tk.Tk()
        self.root = root
        root.title(self.TITLE)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        try:
            root.attributes("-alpha", 0.94)
        except tk.TclError:
            pass
        root.configure(bg=BG)
        fams = set(tkfont.families(root))
        fam = next((f for f in ("Malgun Gothic", "맑은 고딕", "Noto Sans CJK KR", "NanumGothic") if f in fams), "TkDefaultFont")
        self.f_title = (fam, 10, "bold")
        self.f_body = (fam, 9)
        self.f_small = (fam, 8)
        x, y = payload.get("pos") or (40, 120)
        root.geometry(f"+{int(x)}+{int(y)}")

        head = tk.Frame(root, bg="#20252c")
        head.pack(fill="x")
        title = tk.Label(head, text="  " + self.TITLE, bg="#20252c", fg=FG, font=self.f_title, anchor="w")
        title.pack(side="left", pady=4)
        tk.Button(head, text="✕", command=self._close, bg="#20252c", fg=DIM, bd=0, font=self.f_body,
                  activebackground="#2b313a", activeforeground=FG, cursor="hand2").pack(side="right", padx=4)
        tk.Button(head, text="읽기 (F9)", command=lambda: threading.Thread(target=self.on_read, daemon=True).start(),
                  bg="#e2b35a", fg="#1a1406", bd=0, font=self.f_small, padx=8, cursor="hand2",
                  activebackground="#f0c876").pack(side="right", padx=4, pady=3)
        if self.on_report:  # 잘 안 읽혔을 때 바로 버그 신고 (실제로 읽는 화면이 여기라서)
            self._report_btn = tk.Button(head, text="신고", command=self._report, bg="#2b313a", fg=DIM, bd=0,
                                         font=self.f_small, padx=8, cursor="hand2",
                                         activebackground="#3a414b", activeforeground=FG)
            self._report_btn.pack(side="right", padx=(4, 0), pady=3)
        for w in (head, title):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)

        self.body = tk.Frame(root, bg=BG, padx=10, pady=8)
        self.body.pack(fill="both", expand=True)
        self._render(payload)
        root.after(150, self._poll)
        try:
            root.mainloop()
        finally:
            self.running = False
            # Tk 객체는 만든 스레드에서 없애야 한다 (다른 스레드에서 지워지면 프로그램이 통째로 죽음)
            self.root = self.body = None
            del root, head, title
            import gc
            gc.collect()

    def _report(self) -> None:
        """[신고]: 한 번 누르면 '한 번 더 누르면 신고', 4초 안에 다시 누르면 올린다 (게임 중 잘못 누르는 것 막기)"""
        b = self._report_btn
        if time.time() - self._armed > 4:
            self._armed = time.time()
            b.configure(text="한 번 더 누르면 신고", bg="#7a3b3b", fg=FG)
            self.root.after(4000, self._disarm)
            return
        self._armed = 0.0
        b.configure(text="신고 중…", state="disabled", bg="#2b313a", fg=DIM)
        threading.Thread(target=self._run_report, daemon=True).start()

    def _run_report(self) -> None:
        try:
            self.on_report()
        finally:
            self.q.put(("report-done", None))

    def _disarm(self) -> None:
        if self._report_btn is not None and self._armed and time.time() - self._armed >= 3.9:
            self._armed = 0.0
            self._report_btn.configure(text="신고", bg="#2b313a", fg=DIM)

    def _drag_start(self, e) -> None:
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag_move(self, e) -> None:
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _close(self) -> None:
        self._stop_hotkey()
        pos = (self.root.winfo_x(), self.root.winfo_y())
        self.root.destroy()
        self.running = False
        self.geom = None
        if self.on_close:
            self.on_close(pos)

    def _remember_geom(self) -> None:
        try:
            r = self.root
            self.geom = (r.winfo_rootx(), r.winfo_rooty(), r.winfo_width(), r.winfo_height())
        except Exception:  # noqa: BLE001
            pass

    def _poll(self) -> None:
        self._remember_geom()
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "close":
                    self._close()
                    return
                if kind == "report-done":
                    if self._report_btn is not None:
                        self._report_btn.configure(text="신고", state="normal", bg="#2b313a", fg=DIM)
                    continue
                self._render(payload)
        except queue.Empty:
            pass
        self.root.after(150, self._poll)

    def _label(self, parent, text, fg=FG, font=None, **kw):
        import tkinter as tk
        lb = tk.Label(parent, text=text, bg=BG, fg=fg, font=font or self.f_body, anchor="w", justify="left", **kw)
        return lb

    def _render(self, p: dict) -> None:
        for w in self.body.winfo_children():
            w.destroy()
        weapon = p.get("weapon") or "무기를 고르세요 (프로그램의 리벤 탭)"
        self._label(self.body, weapon, font=self.f_title).pack(anchor="w")
        tg = p.get("targetsText")
        if tg:
            self._label(self.body, f"목표: {tg}", fg=DIM, font=self.f_small, wraplength=300).pack(anchor="w", pady=(2, 4))
        if not self.hotkey_ok and sys.platform == "win32" and self._hk is not None:
            self._label(self.body, "F9 단축키를 등록하지 못했습니다. [읽기]를 눌러 주세요.", fg="#f0a24a", font=self.f_small).pack(anchor="w")
        status = p.get("status")
        if status:
            self._label(self.body, status, fg="#79a8ff" if not p.get("error") else "#f07167", font=self.f_small,
                        wraplength=300).pack(anchor="w", pady=(4, 0))
        groups = p.get("groups") or []
        import tkinter as tk
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", pady=(6, 0))
        names = ["현재", "새 옵션"] if len(groups) == 2 else [f"리벤 {i + 1}" for i in range(len(groups))]
        for name, g in zip(names, groups):
            col = tk.Frame(row, bg=BG, highlightthickness=1, highlightbackground=LINE, padx=8, pady=6)
            col.pack(side="left", fill="both", expand=True, padx=(0, 6))
            head = name + (f"  ·  랭크 {g['rank']}{'(추정)' if g.get('rankGuessed') else ''}" if g.get("rank") is not None else "")
            self._label(col, head, fg=DIM, font=self.f_small).pack(anchor="w")
            if not g.get("ok"):
                self._label(col, g.get("message", "판정 불가"), fg="#f07167", font=self.f_small, wraplength=200).pack(anchor="w")
                continue
            for r in g["rows"]:
                if r.get("error"):
                    continue
                mark = "✓ " if r.get("target") or r.get("wanted") else ("✗ " if r.get("unwanted") else "")
                sign = "−" if r["curse"] else "+"
                line = tk.Frame(col, bg=BG)
                line.pack(fill="x")
                self._label(line, f"{mark}{sign} {r['label']}", fg=FG if not r["curse"] else "#f0a24a").pack(side="left")
                self._label(line, f"  {'≈' if r.get('approx') else ''}{r['grade']}{'' if r.get('warn') else ' ' + str(r['pct'])}", fg=GRADE_COLOR.get(r["grade"], FG),
                            font=self.f_title).pack(side="right")
                if r.get("show"):  # 현재 값 · 이 랭크에서 나올 수 있는 범위 (riven.show_text)
                    cur, rng = r["show"]
                    self._label(col, f"    현재 {cur} · 범위 {rng}", fg=DIM, font=self.f_small).pack(anchor="w")
            if g.get("note"):
                self._label(col, g["note"], fg="#f0a24a", font=self.f_small, wraplength=200).pack(anchor="w", pady=(4, 0))
            if g.get("verdict"):
                self._label(col, g["verdict"], fg="#4cc286" if g.get("goal") else DIM, font=self.f_small,
                            wraplength=200).pack(anchor="w", pady=(4, 0))
        if not groups and not status:
            self._label(self.body, "리벤 순환 화면에서 F9를 누르면 옵션을 읽습니다.", fg=DIM, font=self.f_small).pack(anchor="w", pady=(6, 0))
        notice = p.get("notice")
        if notice:  # 신고 결과
            self._label(self.body, notice, fg="#f07167" if p.get("noticeError") else "#4cc286", font=self.f_small,
                        wraplength=300).pack(anchor="w", pady=(6, 0))
        self.root.update_idletasks()
        self._remember_geom()


class RelicOverlay(Overlay):
    """성유물 보상 창: 카드마다 이름 · 플래티넘 · 두캇 · 마스터 필요 (relic.RelicSession)"""
    TITLE = "성유물 보상"

    def _render(self, p: dict) -> None:
        import tkinter as tk
        for w in self.body.winfo_children():
            w.destroy()
        if not self.hotkey_ok and sys.platform == "win32" and self._hk is not None:
            self._label(self.body, "F9 단축키를 등록하지 못했습니다. [읽기]를 눌러 주세요.", fg="#f0a24a", font=self.f_small).pack(anchor="w")
        status = p.get("status")
        if status:
            self._label(self.body, status, fg="#79a8ff" if not p.get("error") else "#f07167", font=self.f_small,
                        wraplength=320).pack(anchor="w")
        cards = p.get("cards") or []
        if cards:
            row = tk.Frame(self.body, bg=BG)
            row.pack(fill="x", pady=(4, 0))
            for i, c in enumerate(cards):
                best = i == p.get("best")
                col = tk.Frame(row, bg=BG, highlightthickness=2 if best else 1,
                               highlightbackground="#e2b35a" if best else LINE, padx=8, pady=6)
                col.pack(side="left", fill="both", expand=True, padx=(0, 6))
                self._label(col, c.get("ko") or "?", font=self.f_title, wraplength=150).pack(anchor="w")
                sell = c.get("sell")
                plat = f"{sell}p" if isinstance(sell, (int, float)) else ("시세 없음" if c.get("slug") else "마켓 없음")
                self._label(col, plat, fg="#f0c35c" if best else FG, font=(self.f_title[0], 13, "bold")).pack(anchor="w")
                self._label(col, f"두캇 {c.get('ducats') or 0}", fg=DIM, font=self.f_small).pack(anchor="w")
                need = c.get("need") or {}
                m = need.get("m")
                if m:
                    txt, fg = {"todo": ("마스터 안 함", "#f0a24a"), "prog": (f"랭크 {need.get('rank') or 0} (마스터 중)", "#79a8ff"),
                               "done": ("마스터 완료", "#4cc286")}.get(m, ("", DIM))
                    if txt:
                        self._label(col, txt, fg=fg, font=self.f_small).pack(anchor="w")
                if not c.get("sure", True):  # 이름 일부만 읽힘 · 표에 없는 새 프라임일 수 있음
                    self._label(col, "읽기 불확실 (틀리면 신고)", fg="#f0a24a", font=self.f_small).pack(anchor="w")
                if best:
                    self._label(col, "★ 시세 가장 높음", fg="#e2b35a", font=self.f_small).pack(anchor="w", pady=(2, 0))
            if p.get("priceError"):
                self._label(self.body, "마켓 시세를 받지 못했습니다 (이름·두캇만).", fg="#f0a24a", font=self.f_small).pack(anchor="w", pady=(4, 0))
            self._label(self.body, "시세 = 워프레임 마켓 판매 최저가 (10분마다 새로)", fg=DIM, font=self.f_small).pack(anchor="w", pady=(4, 0))
        elif not status:
            self._label(self.body, "성유물 보상을 고르는 화면에서 F9를 누르면\n카드마다 시세·두캇을 보여 줍니다 (1~4명).",
                        fg=DIM, font=self.f_small).pack(anchor="w")
        notice = p.get("notice")
        if notice:
            self._label(self.body, notice, fg="#f07167" if p.get("noticeError") else "#4cc286", font=self.f_small,
                        wraplength=320).pack(anchor="w", pady=(6, 0))
        self.root.update_idletasks()
        self._remember_geom()


def now_text() -> str:
    return time.strftime("%H:%M:%S")
