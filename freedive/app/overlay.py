"""What Free Dive puts on the screen: the companion (the Drop, in
companion.py: its states, pill and speech bubble), Guide's drawings, and the
bar at the top. None of it is ever focused by the agent's work, and Windows
leaves all of it out of every screen capture (WDA_EXCLUDEFROMCAPTURE), so the
model never sees, or clicks, Free Dive's own things.

Guide's drawings (circle, arrow, rectangle) go on a window that covers every
screen, shown only while something is drawn; a point is the Drop flying there.

Tk runs on the thread that calls `run()` (Free Dive's main thread); other
threads call `agent()`, `user()`, `hide()` and `ink()`, which only queue.
"""

from __future__ import annotations

import ctypes
import queue
import time
from ctypes import wintypes

KEY = "#010203"  # the transparent colour: the bubble's rounded corners
GWL_EXSTYLE = -20
WS_EX = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000  # LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE
WDA_EXCLUDEFROMCAPTURE = 0x11
SHOW_S = 6.0  # a reply stays this long after its last change
WIDTH = 340
INK_S = 10.0  # a drawing stays this long
CORAL = "#e8756d"

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wintypes.UINT]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0010, 0x0040
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HANDLE


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetSystemMetrics.argtypes = [ctypes.c_int]


def virtual_screen() -> tuple[int, int, int, int]:
    """x, y, width, height of all monitors together, in physical pixels."""
    return tuple(user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))


def check_ink(d: dict) -> dict | None:
    """An `ink {...}` line from the client, checked: known shape, numbers
    for points, a short label. None when it is not a drawing."""
    if not isinstance(d, dict) or d.get("shape") not in ("point", "circle", "arrow", "rect", "clear"):
        return None

    def pt(k):
        v = d.get(k)
        if not (isinstance(v, list) and len(v) == 2 and all(isinstance(n, (int, float)) for n in v)):
            raise ValueError(k)
        return [int(v[0]), int(v[1])]

    out = {"shape": d["shape"]}
    try:
        if d["shape"] != "clear":
            out["at"] = pt("at")
        if d["shape"] == "arrow":
            out["from"] = pt("from")
        if d["shape"] == "rect":
            out["to"] = pt("to")
        if d["shape"] == "circle":
            r = d.get("r")
            if not isinstance(r, (int, float)):
                return None
            out["r"] = max(4, min(int(r), 2000))
    except ValueError:
        return None
    if isinstance(d.get("label"), str) and d["label"].strip():
        out["label"] = " ".join(d["label"].split())[:80]
    return out


def make_overlay(window) -> int:
    """A Tk window made into an overlay: never focused or clicked, and left
    out of every screen capture. Returns its HWND."""
    import os

    window.update_idletasks()
    hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, user32.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX)
    # Development only: FREEDIVE_DEV=1 and FREEDIVE_BUBBLE_CAPTURE=1 keep the
    # overlay in screenshots, to look at it. Otherwise no capture sees it.
    if not (os.environ.get("FREEDIVE_DEV") == "1" and os.environ.get("FREEDIVE_BUBBLE_CAPTURE") == "1"):
        user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
    user32.ShowWindow(hwnd, 0)  # SW_HIDE
    return hwnd


class Overlay:
    def __init__(self, dark: bool = False):
        self.q: queue.Queue = queue.Queue()
        self.dark = dark
        self.root = None
        self.agent_text = ""
        self.user_text = ""
        self.until = 0.0
        self.enabled = True
        self.hwnd = None
        self.shown = False
        self.inks: list[tuple[float, dict]] = []  # (until, drawing)
        self.ink_shown = False
        self.ink_dirty = False
        self.bar = None
        self.companion = None
        self.on_stop = None  # the pill's stop button (called on the Tk thread)
        self.bar_actions = None  # set before run(): the bar's buttons call it (on the Tk thread)
        self.spot_fn = None

    # ---- the bar, from any thread
    def bar_open(self, prev: int, focus: bool = True) -> None:
        self.q.put(("bar_open", (prev, focus)))

    def bar_close(self) -> None:
        self.q.put(("bar_close", None))

    def bar_state(self, **state) -> None:
        self.q.put(("bar_state", state))

    def bar_give_back(self) -> None:
        self.q.put(("bar_give_back", None))

    def clear_reply(self) -> None:
        self.q.put(("clear_reply", None))

    # ---- the companion (the Drop), from any thread
    def cursor(self, x: int, y: int, press: bool, ms: int) -> None:
        """Tela toda: the Drop flies to where the agent acts; stamped now, so
        it lands when the client clicks, however late Tk reads it."""
        self.q.put(("fly", (x, y, press, ms, time.monotonic())))

    def state(self, state: str, text: str | None = None) -> None:
        self.q.put(("state", (state, text)))

    def mic(self, level: float) -> None:
        self.q.put(("mic", level))

    def ask(self, summary: str, seconds: float) -> None:
        self.q.put(("ask", (summary, seconds)))

    def end_ask(self) -> None:
        self.q.put(("end_ask", None))

    def engaged(self, on: bool) -> None:
        self.q.put(("engaged", on))

    # ---- any thread
    def agent(self, text: str) -> None:
        self.q.put(("agent", " ".join(str(text).split())[:400]))

    def user(self, text: str) -> None:
        self.q.put(("user", " ".join(str(text).split())[:200]))

    def hide(self) -> None:
        self.q.put(("hide", ""))

    def ink(self, drawing: dict) -> None:
        if (d := check_ink(drawing)) is not None:
            self.q.put(("ink", d))

    def clear_ink(self) -> None:
        self.q.put(("ink", {"shape": "clear"}))

    def set_enabled(self, on: bool) -> None:
        self.q.put(("enabled", on))

    # ---- the Tk thread
    def run(self, tick, every_ms: int = 1000) -> None:
        """Build the window and run Tk; `tick()` is called every `every_ms`
        and returns False to quit."""
        import tkinter as tk

        root = self.root = tk.Tk()
        root.overrideredirect(True)
        root.geometry("1x1-32000-32000")  # mapped for Tk, off every screen until needed
        root.attributes("-topmost", True)
        root.configure(bg=KEY)
        root.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(root, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.hwnd = make_overlay(root)
        layer = self.ink_win = tk.Toplevel(root)
        layer.overrideredirect(True)
        layer.attributes("-topmost", True)
        layer.configure(bg=KEY)
        layer.attributes("-transparentcolor", KEY)
        self.ink_canvas = tk.Canvas(layer, bg=KEY, highlightthickness=0, bd=0)
        self.ink_canvas.pack(fill="both", expand=True)
        self.ink_hwnd = make_overlay(layer)
        if self.bar_actions is not None:
            self.bar = Bar(root, self.bar_actions, self.spot_fn, self.dark)
        from companion import Companion

        self.companion = Companion(root, dark=self.dark, on_stop=lambda: self.on_stop and self.on_stop())

        def loop():
            self._drain()
            self._draw_ink()
            if self.bar is not None:
                self.bar.texts(self.user_text, self.agent_text)
                self.bar.tick()
            root.after(60, loop)

        def ticker():
            if tick() is False:
                root.destroy()
                return
            root.after(every_ms, ticker)

        root.after(60, loop)
        root.after(every_ms, ticker)
        root.mainloop()

    def _drain(self) -> None:
        while True:
            try:
                kind, value = self.q.get_nowait()
            except queue.Empty:
                return
            if kind == "agent" and value:
                self.agent_text, self.until = value, time.monotonic() + SHOW_S
                if self.companion is not None:
                    self.companion.say(value)
            elif kind == "user" and value:
                self.user_text, self.until = value, time.monotonic() + SHOW_S
                if self.companion is not None:
                    self.companion.transcript(value)
            elif kind == "hide":
                self.agent_text = self.user_text = ""
                self.until = 0
                if self.companion is not None:
                    self.companion.clear_bubble()
            elif kind == "enabled":
                self.enabled = bool(value)
                if self.companion is not None:
                    self.companion.set_enabled(bool(value))
            elif self.companion is not None and kind in ("fly", "state", "mic", "ask", "end_ask", "engaged"):
                cp = self.companion
                {"fly": lambda v: cp.fly(*v), "state": lambda v: cp.set_state(*v), "mic": cp.mic_level,
                 "ask": lambda v: cp.ask(*v), "end_ask": lambda v: cp.end_ask(),
                 "engaged": cp.set_engaged}[kind](value)
            elif kind == "clear_reply":
                self.agent_text = self.user_text = ""
                if self.companion is not None:
                    self.companion.clear_bubble()
            elif self.bar is not None and kind == "bar_open":
                self.bar.show(*value)
                if self.companion is not None:
                    self.companion.set_quiet(True)
            elif self.bar is not None and kind == "bar_close":
                self.bar.hide()
                if self.companion is not None:
                    self.companion.set_quiet(False)
            elif self.bar is not None and kind == "bar_state":
                self.bar.update(value)
            elif self.bar is not None and kind == "bar_give_back":
                self.bar.give_back()
            elif kind == "ink" and value["shape"] == "point" and self.companion is not None:
                self.companion.point(value["at"][0], value["at"][1], value.get("label", ""))
            elif kind == "ink":
                if value["shape"] == "clear":
                    self.inks = []
                else:
                    self.inks = (self.inks + [(time.monotonic() + INK_S, value)])[-12:]
                self.ink_dirty = True

    def _draw_ink(self) -> None:
        now = time.monotonic()
        live = [(u, d) for u, d in self.inks if u > now]
        if len(live) != len(self.inks):
            self.inks, self.ink_dirty = live, True
        if not self.ink_dirty:
            return
        self.ink_dirty = False
        c = self.ink_canvas
        c.delete("all")
        if not self.inks or not self.enabled:
            if self.ink_shown:
                user32.ShowWindow(self.ink_hwnd, 0)
                self.ink_shown = False
            return
        vx, vy, vw, vh = virtual_screen()
        for _, d in self.inks:
            self._shape(c, d, vx, vy)
        c.configure(width=vw, height=vh)
        self.ink_win.update_idletasks()
        user32.SetWindowPos(self.ink_hwnd, HWND_TOPMOST, vx, vy, vw, vh, SWP_NOACTIVATE | SWP_SHOWWINDOW)
        self.ink_shown = True

    def _label(self, c, x: int, y: int, text: str) -> None:
        """A small pill with the label, its top-left at x, y."""
        t = c.create_text(x + 10, y + 5, text=text, anchor="nw", fill="#ffffff", font=("Segoe UI Semibold", 11))
        x1, y1, x2, y2 = c.bbox(t)
        r = 9
        x1, y1, x2, y2 = x1 - 10, y1 - 5, x2 + 10, y2 + 5
        pill = c.create_polygon([x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
                                 x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1], smooth=True, fill=CORAL, outline="")
        c.tag_raise(t, pill)

    def _shape(self, c, d: dict, vx: int, vy: int) -> None:
        x, y = d["at"][0] - vx, d["at"][1] - vy
        w = 4
        if d["shape"] == "point":
            # The logo's pointer: a coral arrowhead whose tip is the spot.
            s = 1.6
            pts = [0, 0, 0, 22, 6, 17, 10, 26, 14, 24, 10, 15, 17, 15]
            poly = [x + p * s if i % 2 == 0 else y + p * s for i, p in enumerate(pts)]
            c.create_polygon(poly, fill=CORAL, outline="#ffffff", width=2)
            if d.get("label"):
                self._label(c, x + 32, y + 30, d["label"])
        elif d["shape"] == "circle":
            r = d["r"]
            c.create_oval(x - r, y - r, x + r, y + r, outline=CORAL, width=w)
            if d.get("label"):
                self._label(c, x + r + 8, y - 12, d["label"])
        elif d["shape"] == "rect":
            x2, y2 = d["to"][0] - vx, d["to"][1] - vy
            c.create_rectangle(x - 4, y - 4, x2 + 4, y2 + 4, outline=CORAL, width=w)
            if d.get("label"):
                self._label(c, x - 4, y2 + 10, d["label"])
        elif d["shape"] == "arrow":
            fx, fy = d["from"][0] - vx, d["from"][1] - vy
            c.create_line(fx, fy, x, y, fill=CORAL, width=w + 1, arrow="last", arrowshape=(18, 22, 8),
                          capstyle="round", smooth=True)
            if d.get("label"):
                self._label(c, fx + 6, fy - 34, d["label"])


# ---------------------------------------------------------------- the bar

BAR_W, BAR_H = 600, 52  # at 96 DPI; scaled to the screen's
WS_EX_BAR = 0x00080000 | 0x00000080  # LAYERED | TOOLWINDOW: no taskbar button, but it takes typing
user32.GetDpiForSystem.restype = wintypes.UINT
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.IsWindow.argtypes = [wintypes.HWND]


def _rounded(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
           x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


class Bar:
    """Free Dive's bar, the way Skydive opens: at the top of the screen (middle,
    or a top corner it is dragged to), a field to type or speak, the
    microphone, the mode, Stop while working and X to minimize. Replies and
    what it heard show in a card below it. Left out of every screen capture,
    so the model never sees or clicks it.

    Built and drawn on the Tk thread by `Overlay`; `actions` gets the user's
    clicks: submit(text), mic(), stop(), mode(), close(), moved(spot)."""

    def __init__(self, root, actions, spot_fn, dark: bool):
        import tkinter as tk

        self.tk, self.actions, self.spot_fn, self.dark = tk, actions, spot_fn, dark
        self.s = max(1.0, user32.GetDpiForSystem() / 96)
        self.w, self.h = int(BAR_W * self.s), int(BAR_H * self.s)
        self.state = {"working": False, "status": "", "mic": "off", "mode": "", "pos": "center", "error": ""}
        self.user_text = self.agent_text = ""
        self.open = False
        self.prev = 0  # the window that had the keyboard before the bar opened
        self.work = (0, 0, 1920, 1080)
        self.pulse = 0
        self.last_esc = 0.0
        win = self.win = tk.Toplevel(root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=KEY)
        win.attributes("-transparentcolor", KEY)
        c = self.c = tk.Canvas(win, bg=KEY, highlightthickness=0, bd=0)
        c.pack(fill="both", expand=True)
        self.var = tk.StringVar()
        self.entry = tk.Entry(win, textvariable=self.var, relief="flat", bd=0, highlightthickness=0,
                              font=("Segoe UI", 12))
        self.placeholder = True
        self.entry.bind("<Return>", self._enter)
        self.entry.bind("<KeyPress>", self._key)
        self.entry.bind("<Escape>", self._esc)
        self.entry.bind("<Control-d>", lambda e: (self.actions.mic(), "break")[1])
        self.entry.bind("<Control-D>", lambda e: (self.actions.mic(), "break")[1])
        win.update_idletasks()
        self.hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
        user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE) | WS_EX_BAR)
        import os
        if not (os.environ.get("FREEDIVE_DEV") == "1" and os.environ.get("FREEDIVE_BUBBLE_CAPTURE") == "1"):
            user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE)
        win.withdraw()
        self.drag = None
        self.dirty = True

    # ---- colours
    def colours(self):
        if self.dark:
            return {"card": "#151b22", "line": "#2a3440", "ink": "#eef3f8", "muted": "#93a1ae", "chip": "#222b35",
                    "blue": "#7cb7f0"}
        return {"card": "#ffffff", "line": "#dce6ee", "ink": "#1d2733", "muted": "#6b7785", "chip": "#eef4fa",
                "blue": "#3d8bd9"}

    # ---- open, close, place
    def show(self, prev: int, focus: bool = True) -> None:
        """Up at the top of the screen. `focus`: take the keyboard (the
        shortcut); a request that runs shows it without taking anything."""
        self.prev = prev
        p = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        user32.GetMonitorInfoW(user32.MonitorFromPoint(p, 2), ctypes.byref(info))
        w = info.rcWork
        self.work = (w.left, w.top, w.right, w.bottom)
        self.open, self.dirty = True, True
        self.win.deiconify()
        self.draw()
        if not focus:
            self._placeholder()
            return
        user32.SetForegroundWindow(self.hwnd)
        self.entry.focus_force()
        self._placeholder()

    def hide(self) -> None:
        self.open = False
        self.win.withdraw()

    def give_back(self) -> None:
        """The keyboard back to the app it came from, when the bar has it: the
        agent's keys must reach that app, not the bar."""
        if user32.GetForegroundWindow() == self.hwnd and self.prev and user32.IsWindow(self.prev):
            user32.SetForegroundWindow(self.prev)

    def _xy(self, height: int) -> tuple[int, int]:
        left, top, right, _ = self.work
        m = int(16 * self.s)
        x = {"left": left + m, "right": right - self.w - m}.get(self.state["pos"], (left + right - self.w) // 2)
        return x, top + int(10 * self.s)

    # ---- typing
    def _placeholder(self) -> None:
        if self.var.get() and not self.placeholder:
            return
        text = ("Diga ou escreva outra instrução…" if self.state["working"]
                else "Fale, ou escreva o que o Free Dive deve fazer…")
        self.placeholder = True
        self.var.set(text)
        self.entry.configure(fg=self.colours()["muted"])
        self.entry.icursor(0)

    def _key(self, e):
        if self.placeholder and (e.char and e.char.isprintable() or e.keysym in ("BackSpace", "Delete")):
            self.placeholder = False
            self.var.set("")
            self.entry.configure(fg=self.colours()["ink"])
        return None

    def _enter(self, _e):
        text = "" if self.placeholder else self.var.get().strip()
        if text:
            self.var.set("")
            self._placeholder()
            self.give_back()
            self.actions.submit(text)
        return "break"

    def _esc(self, _e):
        now = time.monotonic()
        if self.state["working"]:
            if now - self.last_esc < 1.0:
                self.actions.stop()  # Esc twice: stop, as in Tela toda
            self.last_esc = now
        else:
            self.actions.close()
        return "break"

    # ---- drag to a top corner
    def _press(self, e):
        self.drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _move(self, e):
        if self.drag:
            self.win.geometry(f"+{e.x_root - self.drag[0]}+{e.y_root - self.drag[1]}")

    def _release(self, e):
        if not self.drag:
            return
        self.drag = None
        left, _, right, _ = self.work
        self.state["pos"] = self.spot_fn(self.win.winfo_x() + self.w / 2, left, right)
        self.actions.moved(self.state["pos"])
        self.dirty = True
        self.draw()

    # ---- drawing
    def update(self, state: dict) -> None:
        was = self.state.get("working")
        self.state.update(state)
        if was != self.state["working"] and self.placeholder:
            self.placeholder = False
            self.var.set("")
            self._placeholder()
        self.dirty = True

    def texts(self, user: str, agent: str) -> None:
        if (user, agent) != (self.user_text, self.agent_text):
            self.user_text, self.agent_text, self.dirty = user, agent, True

    def tick(self) -> None:
        if self.open and (self.dirty or self.state["working"] or self.state["mic"] in ("hearing", "transcribing")):
            self.pulse += 1
            self.draw()

    def draw(self) -> None:
        if not self.open:
            return
        self.dirty = False
        k, c, s, w, h = self.colours(), self.c, self.s, self.w, self.h
        c.delete("all")
        _rounded(c, 1, 1, w - 1, h - 1, h // 2, fill=k["card"], outline=k["line"], tags=("drag",))
        # The logo's coral dot: breathing while it works.
        import math
        r = 7 * s + (2 * s * (1 + math.sin(self.pulse / 3)) / 2 if self.state["working"] else 0)
        cx, cy = 26 * s, h / 2
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=CORAL, outline="", tags=("drag",))
        # Right side, from the edge: X, microphone, Stop (while working), the mode.
        x_x, mic_x, stop_x = w - 26 * s, w - 64 * s, w - 104 * s
        c.create_text(x_x, cy, text="×", fill=k["muted"], font=("Segoe UI", 15), tags=("x",))
        mic = self.state["mic"]
        on = mic != "off"
        rr = 16 * s
        ring = mic == "hearing" and self.pulse % 6 < 3
        c.create_oval(mic_x - rr, cy - rr, mic_x + rr, cy + rr, fill=CORAL if on else k["chip"],
                      outline=CORAL if ring else "", width=3 if ring else 0, tags=("mic",))
        ink = "#ffffff" if on else k["muted"]
        c.create_line(mic_x, cy - 7 * s, mic_x, cy + 1 * s, fill=ink, width=6 * s, capstyle="round", tags=("mic",))
        c.create_arc(mic_x - 7 * s, cy - 8 * s, mic_x + 7 * s, cy + 6 * s, start=200, extent=140, style="arc",
                     outline=ink, width=2 * s, tags=("mic",))
        c.create_line(mic_x, cy + 6 * s, mic_x, cy + 10 * s, fill=ink, width=2 * s, tags=("mic",))
        if not on:
            c.create_line(mic_x - 9 * s, cy - 9 * s, mic_x + 9 * s, cy + 9 * s, fill=k["muted"], width=2 * s,
                          tags=("mic",))
        right = stop_x - rr - 10 * s
        if self.state["working"]:
            c.create_oval(stop_x - rr, cy - rr, stop_x + rr, cy + rr, fill=k["ink"], outline="", tags=("stop",))
            q = 5 * s
            c.create_rectangle(stop_x - q, cy - q, stop_x + q, cy + q, fill=k["card"], outline="", tags=("stop",))
        else:
            right = mic_x - rr - 10 * s
        t = c.create_text(right - 12 * s, cy, text=self.state["mode"] + "  ▾", anchor="e", fill=k["blue"],
                          font=("Segoe UI Semibold", 10), tags=("mode",))
        x1, y1, x2, y2 = c.bbox(t)
        pill = _rounded(c, x1 - 10 * s, cy - 13 * s, x2 + 10 * s, cy + 13 * s, 12 * s, fill=k["chip"], outline="",
                        tags=("mode",))
        c.tag_raise(t, pill)
        left_edge = 44 * s
        self.entry.configure(bg=k["card"], insertbackground=k["ink"], disabledbackground=k["card"],
                             fg=k["muted"] if self.placeholder else k["ink"])
        c.create_window(left_edge, cy, window=self.entry, anchor="w", width=max(80, x1 - 22 * s - left_edge),
                        height=28 * s)
        for tag, fn in (("x", self.actions.close), ("mic", self.actions.mic), ("stop", self.actions.stop),
                        ("mode", self.actions.mode)):
            c.tag_bind(tag, "<Button-1>", lambda _e, f=fn: f())
            c.tag_bind(tag, "<Enter>", lambda _e: c.configure(cursor="hand2"))
            c.tag_bind(tag, "<Leave>", lambda _e: c.configure(cursor=""))
        c.tag_bind("drag", "<ButtonPress-1>", self._press)
        c.tag_bind("drag", "<B1-Motion>", self._move)
        c.tag_bind("drag", "<ButtonRelease-1>", self._release)
        # The card below: what it heard, what it is doing, its reply.
        lines = []
        if self.state["error"]:
            lines.append((self.state["error"], CORAL, ("Segoe UI Semibold", 10)))
        if self.user_text:
            lines.append(("“" + self.user_text + "”", k["muted"], ("Segoe UI", 10, "italic")))
        if mic == "transcribing":
            lines.append(("Entendendo o que você disse…", k["muted"], ("Segoe UI", 10)))
        if self.state["working"] and self.state["status"]:
            lines.append((self.state["status"], k["muted"], ("Segoe UI", 10)))
        if self.agent_text:
            lines.append((self.agent_text, k["ink"], ("Segoe UI Semibold", 11)))
        total = h
        if lines:
            y = h + 8 * s + 12 * s
            items = []
            for text, fill, font in lines:
                items.append(c.create_text(22 * s, y, text=text, anchor="nw", width=w - 44 * s, fill=fill, font=font))
                y = c.bbox(items[-1])[3] + 6 * s
            card = _rounded(c, 1, h + 8 * s, w - 1, y + 6 * s, 16 * s, fill=k["card"], outline=k["line"])
            c.tag_lower(card)
            total = int(y + 8 * s)
        c.configure(width=w, height=total)
        x, yy = self._xy(total)
        if not self.drag:
            self.win.geometry(f"{w}x{total}+{x}+{yy}")
