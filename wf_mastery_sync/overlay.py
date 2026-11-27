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
VK_F9, MOD_NOREPEAT, WM_HOTKEY, WM_QUIT = 0x78, 0x4000, 0x0312, 0x0012


class Overlay:
    def __init__(self, on_read, on_close=None):
        self.on_read = on_read          # F9 / [읽기] → 서버가 화면을 읽고 update() 로 결과를 보낸다
        self.on_close = on_close
        self.q: queue.Queue = queue.Queue()
        self.thread: threading.Thread | None = None
        self.hotkey_thread: threading.Thread | None = None
        self.hotkey_tid = None
        self.hotkey_ok = False
        self.running = False
        self.geom: tuple[int, int, int, int] | None = None  # (x, y, w, h) 화면 픽셀, 캡처할 때 가린다

    # ------------------------------------------------------------------ 바깥에서 부르는 것
    def start(self, payload: dict) -> None:
        if self.running:
            self.update(payload)
            return
        self.running = True
        self.thread = threading.Thread(target=self._run, args=(payload,), daemon=True)
        self.thread.start()
        if sys.platform == "win32":
            self.hotkey_thread = threading.Thread(target=self._hotkey_loop, daemon=True)
            self.hotkey_thread.start()

    def update(self, payload: dict) -> None:
        self.q.put(("update", payload))

    def stop(self, wait: float = 2.0) -> None:
        if not self.running:
            return
        self.q.put(("close", None))
        self._stop_hotkey()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(wait)

    # ------------------------------------------------------------------ 단축키
    def _hotkey_loop(self) -> None:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self.hotkey_tid = kernel32.GetCurrentThreadId()
        self.hotkey_ok = bool(user32.RegisterHotKey(None, 1, MOD_NOREPEAT, VK_F9))
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    threading.Thread(target=self.on_read, daemon=True).start()
        finally:
            if self.hotkey_ok:
                user32.UnregisterHotKey(None, 1)

    def _stop_hotkey(self) -> None:
        if sys.platform == "win32" and self.hotkey_tid:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.hotkey_tid, WM_QUIT, 0, 0)
            self.hotkey_tid = None

    # ------------------------------------------------------------------ 창
    def _run(self, payload: dict) -> None:
        import tkinter as tk
        from tkinter import font as tkfont

        root = tk.Tk()
        self.root = root
        root.title("리벤 판정")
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
        title = tk.Label(head, text="  리벤 판정", bg="#20252c", fg=FG, font=self.f_title, anchor="w")
        title.pack(side="left", pady=4)
        tk.Button(head, text="✕", command=self._close, bg="#20252c", fg=DIM, bd=0, font=self.f_body,
                  activebackground="#2b313a", activeforeground=FG, cursor="hand2").pack(side="right", padx=4)
        tk.Button(head, text="읽기 (F9)", command=lambda: threading.Thread(target=self.on_read, daemon=True).start(),
                  bg="#e2b35a", fg="#1a1406", bd=0, font=self.f_small, padx=8, cursor="hand2",
                  activebackground="#f0c876").pack(side="right", padx=4, pady=3)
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
        if not self.hotkey_ok and sys.platform == "win32" and self.hotkey_tid:
            self._label(self.body, "F9 단축키를 등록하지 못했어요. [읽기]를 눌러 주세요.", fg="#f0a24a", font=self.f_small).pack(anchor="w")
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
                mark = "✓ " if r.get("target") else ("✗ " if r.get("unwanted") else "")
                sign = "−" if r["curse"] else "+"
                line = tk.Frame(col, bg=BG)
                line.pack(fill="x")
                self._label(line, f"{mark}{sign} {r['label']}", fg=FG if not r["curse"] else "#f0a24a").pack(side="left")
                self._label(line, f"  {'≈' if r.get('approx') else ''}{r['grade']}{'' if r.get('warn') else ' ' + str(r['pct'])}", fg=GRADE_COLOR.get(r["grade"], FG),
                            font=self.f_title).pack(side="right")
            if g.get("verdict"):
                self._label(col, g["verdict"], fg="#4cc286" if g.get("goal") else DIM, font=self.f_small,
                            wraplength=200).pack(anchor="w", pady=(4, 0))
        if not groups and not status:
            self._label(self.body, "리벤 순환 화면에서 F9를 누르면 옵션을 읽어요.", fg=DIM, font=self.f_small).pack(anchor="w", pady=(6, 0))
        self.root.update_idletasks()
        self._remember_geom()


def now_text() -> str:
    return time.strftime("%H:%M:%S")
