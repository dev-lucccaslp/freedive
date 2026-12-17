"""Records FreeDive's demo GIF on this PC: a clean Edge window with page.html
(nothing of yours on it), a Guia request (FreeDive points, never clicks), then
"mostra os números" / "esconde os números".

Run it with FreeDive's own Python while you are away from the computer
(about 30 seconds):

    & "$HOME\\FreeDive\\runtime\\Scripts\\python.exe" tools\\demo\\record_demo.py

It restarts FreeDive with its bar and pointer visible to screen capture (they
are hidden from every capture otherwise), and back to normal at the end. If
any other window comes to the front while it records, the recording is thrown
away. Output: tools/demo/out/freedive-demo.gif (not committed until you have
looked at it).
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ["USERPROFILE"]) / "FreeDive"
sys.path.insert(0, str(HOME / "app"))
import winapi  # noqa: E402

winapi.dpi_aware()
from PIL import Image, ImageGrab  # noqa: E402

user32 = ctypes.windll.user32
EDGE = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
OUT = HERE / "out"
REQUEST = "onde eu salvo isso sem enviar?"


def bring(hwnd: int) -> bool:
    """The window in front for real (winapi.focus_app does nothing on Windows)."""
    fg = user32.GetForegroundWindow()
    theirs = user32.GetWindowThreadProcessId(fg, None)
    ours = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(ours, theirs, True)
    try:
        user32.ShowWindow(hwnd, 9)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        user32.AttachThreadInput(ours, theirs, False)
    time.sleep(0.4)
    return user32.GetForegroundWindow() == hwnd


def freedive_procs() -> list[int]:
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*freedive_app*' -or "
          "($_.Name -eq 'msedge.exe' -and $_.CommandLine -like '*--app=http://127.0.0.1*') } | "
          "ForEach-Object { $_.ProcessId }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    return [int(x) for x in out.split()]


def restart_freedive(capture: bool) -> None:
    for pid in freedive_procs():
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    time.sleep(3)
    env = dict(os.environ)
    env.pop("FREEDIVE_DEV", None)
    env.pop("FREEDIVE_BUBBLE_CAPTURE", None)
    if capture:
        env.update(FREEDIVE_DEV="1", FREEDIVE_BUBBLE_CAPTURE="1")
    subprocess.Popen([str(HOME / "runtime" / "Scripts" / "pythonw.exe"), str(HOME / "app" / "freedive_app.pyw")],
                     env=env, cwd=str(HOME))
    time.sleep(20)


def api():
    """call(path, body) against the running FreeDive window (its token is on the Edge command line)."""
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'msedge.exe' -and "
          "$_.CommandLine -like '*--app=http://127.0.0.1*' } | Select-Object -First 1 -ExpandProperty CommandLine")
    line = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    url = line.split("--app=")[1].split()[0].strip('"')
    base, token = url.split("/?t=")

    def call(path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-FD": token, "Content-Type": "application/json", "Origin": base},
                                     method="GET" if body is None else "POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"{}")

    return call


def main() -> int:
    rc = wintypes.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rc), 0)  # the primary monitor's work area
    area = (rc.left, rc.top, rc.right, rc.bottom)
    profile = OUT / "edge-profile"
    shutil.rmtree(profile, ignore_errors=True)
    OUT.mkdir(exist_ok=True)

    restart_freedive(capture=True)
    edge = None
    try:
        call = api()
        edge = subprocess.Popen([str(EDGE), f"--app={(HERE / 'page.html').as_uri()}", f"--user-data-dir={profile}",
                                 "--no-first-run", "--lang=pt-BR", "--start-maximized", "--disable-features=Translate"])
        time.sleep(4)
        hwnd = winapi.find_app_window("Curso de fotografia - inscrição")
        if not hwnd:
            print("a janela da demonstração não abriu")
            return 1
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # always on top, same place and size
        if not bring(hwnd):
            print("a janela da demonstração não veio para a frente (tela bloqueada?): nada foi gravado")
            return 2
        time.sleep(0.6)

        frames: list[tuple[float, Image.Image]] = []
        stop, intruded = threading.Event(), threading.Event()
        ours = {hwnd}

        def rec() -> None:
            while not stop.is_set():
                t = time.monotonic()
                fg = user32.GetForegroundWindow()
                cls = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(fg, cls, 64)
                # The demo window, or FreeDive's own bar and pointer (Tk windows): anything else is yours.
                if fg not in ours and not cls.value.startswith("Tk"):
                    intruded.set()
                    return
                frames.append((t, ImageGrab.grab(bbox=area, include_layered_windows=True)))
                time.sleep(max(0.0, 0.125 - (time.monotonic() - t)))

        th = threading.Thread(target=rec)
        th.start()

        def wait_done(limit: float = 90) -> dict:
            t0 = time.monotonic()
            while time.monotonic() - t0 < limit and not intruded.is_set():
                r = call("/api/state")["runs"][-1]
                if r["status"] != "running":
                    return r
                time.sleep(0.5)
            return call("/api/state")["runs"][-1]

        time.sleep(1.5)
        call("/api/run", {"text": REQUEST, "mode": "guide"})
        r = wait_done()
        time.sleep(4)
        call("/api/run", {"text": "mostra os números", "mode": "dry-run"})
        time.sleep(5)
        call("/api/run", {"text": "esconde os números", "mode": "dry-run"})
        time.sleep(1.5)
        stop.set()
        th.join()
        if intruded.is_set():
            frames.clear()
            print("outra janela veio para a frente: gravação descartada, nada foi salvo. Rode de novo longe do PC.")
            return 2
        print("Guia:", r["status"], "|", " / ".join(s[1] for s in r["steps"][-3:]))
    finally:
        if edge:
            edge.terminate()
        restart_freedive(capture=False)

    # The GIF: 1100 px wide, the bottom strip of the screen left out.
    t0 = frames[0][0]
    pics, durs = [], []
    for i, (t, im) in enumerate(frames):
        w, h = im.size
        im = im.crop((0, 0, w, int(h * 0.86)))
        im.thumbnail((1100, 1100))
        pics.append(im.convert("P", palette=Image.Palette.ADAPTIVE, colors=128))
        nxt = frames[i + 1][0] if i + 1 < len(frames) else t + 1.5
        durs.append(max(40, int((nxt - t) * 1000)))
    gif = OUT / "freedive-demo.gif"
    pics[0].save(gif, save_all=True, append_images=pics[1:], duration=durs, loop=0, optimize=True)
    print(f"{gif} ({gif.stat().st_size / 1e6:.1f} MB, {len(pics)} quadros, {frames[-1][0] - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
