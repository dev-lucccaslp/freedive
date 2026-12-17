"""On-screen layers for Linux: what companion.py and overlay.py draw with
Pillow goes to the screen here, as Win32's UpdateLayeredWindow does on Windows.

A layer is an X11 window with a 32-bit ARGB visual: override-redirect (no
frame, never in the taskbar, never focused), always above, and click-through
(an empty input shape) except for the rectangle set with `set_clickable`.
Per-pixel transparency needs a compositing manager, which GNOME, KDE and
most desktops run; without one a layer would be a black box, so `available()`
is False and the companion stays off. On Wayland the layers live in XWayland:
the compositor shows them above everything, but XWayland only knows the
pointer while it is over an X11 window, so the Drop rests in the corner of
the screen there instead of following the pointer.

Every call happens on the Tk thread (one X connection, python-xlib is not
thread-safe). Windows leaves its layers out of screen captures; X11 has no
such flag, so on Linux the model may see the Drop in a screenshot.
"""

from __future__ import annotations

import os

_d = None


def display():
    global _d
    if _d is None:
        from Xlib import display as xdisplay

        _d = xdisplay.Display()
    return _d


def wayland() -> bool:
    return (os.environ.get("XDG_SESSION_TYPE") or "").lower() == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def available() -> bool:
    """An X display with a compositing manager (for real transparency) and the SHAPE extension."""
    if os.environ.get("FREEDIVE_LAYER_FORCE") == "1":
        return True
    try:
        d = display()
        if not d.has_extension("SHAPE"):
            return False
        owner = d.get_selection_owner(d.intern_atom(f"_NET_WM_CM_S{d.get_default_screen()}"))
        return bool(owner) and owner != 0
    except Exception:  # noqa: BLE001
        return False


def _monitors() -> list[tuple[int, int, int, int]]:
    d = display()
    root = d.screen().root
    try:
        if d.has_extension("RANDR"):
            from Xlib.ext import randr  # noqa: F401

            mons = d.xrandr_get_monitors(root, is_active=True).monitors
            out = [(m.x, m.y, m.width_in_pixels, m.height_in_pixels) for m in mons]
            if out:
                return out
    except Exception:  # noqa: BLE001
        pass
    s = d.screen()
    return [(0, 0, s.width_in_pixels, s.height_in_pixels)]


def virtual_screen() -> tuple[int, int, int, int]:
    mons = _monitors()
    x0, y0 = min(m[0] for m in mons), min(m[1] for m in mons)
    x1, y1 = max(m[0] + m[2] for m in mons), max(m[1] + m[3] for m in mons)
    return x0, y0, x1 - x0, y1 - y0


def _workarea() -> tuple[int, int, int, int] | None:
    from Xlib import X

    d = display()
    try:
        p = d.screen().root.get_full_property(d.intern_atom("_NET_WORKAREA"), X.AnyPropertyType)
        if p and len(p.value) >= 4:
            x, y, w, h = (int(v) for v in p.value[:4])
            return x, y, x + w, y + h
    except Exception:  # noqa: BLE001
        pass
    return None


def work_area(x: float, y: float) -> tuple[int, int, int, int]:
    """left, top, right, bottom of the monitor at x, y, minus panels where the desktop says."""
    mons = _monitors()
    mon = next((m for m in mons if m[0] <= x < m[0] + m[2] and m[1] <= y < m[1] + m[3]), mons[0])
    left, top, right, bottom = mon[0], mon[1], mon[0] + mon[2], mon[1] + mon[3]
    if (wa := _workarea()) is not None:
        left, top = max(left, wa[0]), max(top, wa[1])
        right, bottom = min(right, wa[2]), min(bottom, wa[3])
        if right - left < 200 or bottom - top < 200:  # a work area for another monitor: the monitor
            left, top, right, bottom = mon[0], mon[1], mon[0] + mon[2], mon[1] + mon[3]
    return left, top, right, bottom


def scale_at(x: float, y: float) -> float:
    """Pixels per point (Xft.dpi / 96, or GDK_SCALE)."""
    import re

    with __import__("contextlib").suppress(Exception):
        if os.environ.get("GDK_SCALE"):
            return max(1.0, float(os.environ["GDK_SCALE"]))
        d = display()
        res = d.screen().root.get_full_property(d.intern_atom("RESOURCE_MANAGER"), d.intern_atom("STRING"))
        if res:
            raw = res.value if isinstance(res.value, bytes) else bytes(res.value)
            if m := re.search(rb"Xft\.dpi:\s*([0-9.]+)", raw):
                return max(1.0, float(m.group(1)) / 96)
    return 1.0


def pointer() -> tuple[int, int]:
    """Where the pointer is. On Wayland XWayland may not know: the Drop rests
    at the bottom right of the screen there."""
    if wayland():
        left, top, right, bottom = work_area(0, 0)
        return right - 160, bottom - 120
    d = display()
    p = d.screen().root.query_pointer()
    return int(p.root_x), int(p.root_y)


def _argb_visual():
    from Xlib import X

    d = display()
    for depth in d.screen().allowed_depths:
        if depth.depth == 32:
            for v in depth.visuals:
                if v.visual_class == X.TrueColor:
                    return v.visual_id
    return None


def premultiplied_bgra(img) -> bytes:
    """Pillow RGBA to the premultiplied BGRA an ARGB window shows."""
    import numpy as np

    a = np.asarray(img.convert("RGBA"), dtype=np.uint16)
    alpha = a[..., 3:4]
    pre = (a[..., :3] * alpha // 255).astype(np.uint8)
    return np.dstack([pre[..., 2], pre[..., 1], pre[..., 0], alpha[..., 0].astype(np.uint8)]).tobytes()


class Layer:
    """One always-on-top, never-focused, click-through window that shows a Pillow image."""

    def __init__(self, name: str = "FreeDive"):
        from Xlib import X, Xatom

        d = self.d = display()
        self.visual = _argb_visual()
        if self.visual is None:
            raise OSError("no 32-bit visual")
        root = d.screen().root
        cmap = root.create_colormap(self.visual, X.AllocNone)
        self.win = root.create_window(-10, -10, 1, 1, 0, 32, X.InputOutput, self.visual, colormap=cmap,
                                      background_pixel=0, border_pixel=0, override_redirect=True,
                                      event_mask=X.ButtonPressMask)
        self.win.set_wm_name(name)
        self.win.set_wm_class("freedive-layer", "FreeDive")
        self.win.change_property(d.intern_atom("_NET_WM_WINDOW_TYPE"), Xatom.ATOM, 32,
                                 [d.intern_atom("_NET_WM_WINDOW_TYPE_NOTIFICATION")])
        self.gc = self.win.create_gc()
        self.size = (1, 1)
        self.pos = (-10, -10)
        self.mapped = False
        self.clickable: tuple[int, int, int, int] | None = ()  # () forces the first input shape
        self.set_clickable(None)

    def set_clickable(self, rect) -> None:
        """Clicks reach this layer only inside `rect` (global pixels); elsewhere they go through."""
        from Xlib import X
        from Xlib.ext import shape

        if rect is not None:
            rect = tuple(int(v) for v in rect)
        if rect == self.clickable:
            return
        self.clickable = rect
        rects = []
        if rect:
            x0, y0, x1, y1 = rect
            rects = [(x0 - self.pos[0], y0 - self.pos[1], max(1, x1 - x0), max(1, y1 - y0))]
        self.win.shape_rectangles(shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0, rects)

    def show(self, img, x: int, y: int) -> None:
        from Xlib import X

        w, h = img.size
        if (w, h) != self.size or (x, y) != self.pos:
            self.win.configure(x=int(x), y=int(y), width=max(1, w), height=max(1, h))
            self.size, self.pos = (w, h), (int(x), int(y))
            rect, self.clickable = self.clickable, ()
            self.set_clickable(rect or None)
        data = premultiplied_bgra(img)
        # python-xlib sends no big requests: the image goes in strips under 256 KB.
        rows = max(1, 250_000 // (w * 4))
        for y0 in range(0, h, rows):
            n = min(rows, h - y0)
            self.win.put_image(self.gc, 0, y0, w, n, X.ZPixmap, 32, 0, data[y0 * w * 4:(y0 + n) * w * 4])
        if not self.mapped:
            self.win.map()
            self.mapped = True
        self.win.configure(stack_mode=X.Above)
        self.d.flush()

    def hide(self) -> None:
        if self.mapped:
            self.win.unmap()
            self.mapped = False
            self.d.flush()

    def clicks(self) -> list[tuple[int, int]]:
        """Button presses on the clickable rectangle since the last call, in global pixels."""
        from Xlib import X

        out = []
        while self.d.pending_events():
            ev = self.d.next_event()
            if ev.type == X.ButtonPress and getattr(ev, "window", None) is not None and ev.window.id == self.win.id:
                out.append((int(ev.root_x), int(ev.root_y)))
        return out


def font_file(weight: str) -> str | None:
    """A system font for a weight (fontconfig), for Pillow."""
    import shutil
    import subprocess

    pattern = {"semibold": "sans:weight=semibold", "medium": "sans:weight=medium", "bold": "sans:weight=bold",
               "regular": "sans", "mono": "monospace:weight=bold"}.get(weight, "sans")
    if shutil.which("fc-match"):
        try:
            r = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True, timeout=3)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(p):
            return p
    return None
