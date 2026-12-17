"""FreeDive task benchmark on Windows: real requests, real model, real clicks,
on pages of its own.

Each task is a small local page (tasks/*.html) that writes its state in the
window title; a run opens it in a fresh Edge profile (its own process: nothing
of yours is in it), brings it to the front, sends the request to the running
FreeDive through its local API, waits for the request to end and checks the
title. Nothing else on the PC is read.

    & "$HOME\\FreeDive\\runtime\\Scripts\\python.exe" tools\\bench\\run_bench.py [--modes drive,background]
        [--tasks contador,busca] [--runs 1] [--label baseline]

drive is FreeDive's Tela toda (it sees the screen and clicks with the mouse);
background is No app (only the task's window, through its accessibility tree).
In Tela toda the request is stopped at once if any other window comes to the
front, and that run counts as aborted. The results go to tools/bench/out/
(the JSON) and the summary is printed.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
EDGE = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
user32 = ctypes.windll.user32
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
RUN_LIMIT_S = 180


def api():
    """call(path, body) against the running FreeDive (its window's address is on the Edge command line)."""
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'msedge.exe' -and "
          "$_.CommandLine -like '*--app=http://127.0.0.1*' } | Select-Object -First 1 -ExpandProperty CommandLine")
    line = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    m = re.search(r"--app=(http://127\.0\.0\.1:\d+)/\?t=([A-Za-z0-9_\-]+)", line)
    if not m:
        raise SystemExit("FreeDive is not running: open it first")
    base, token = m.group(1), m.group(2)

    def call(path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-FD": token, "Content-Type": "application/json", "Origin": base},
                                     method="GET" if body is None else "POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read() or b"{}")

    return call


def pid_of(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def title_of(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(400)
    user32.GetWindowTextW(hwnd, buf, 400)
    return buf.value


def class_of(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(100)
    user32.GetClassNameW(hwnd, buf, 100)
    return buf.value


def profile_pids(profile: Path) -> set[int]:
    """Every Edge process of this benchmark profile (its folder is on their command lines)."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | Where-Object { $_.CommandLine -like '*"
          + str(profile).replace("'", "''") + "*' } | ForEach-Object { $_.ProcessId }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    return {int(x) for x in out.split()}


def find_window(pids, title: str, timeout: float = 15.0) -> int:
    """The task's window: visible, this exact title, and owned by the Edge the
    benchmark started (a title alone can match another app: Windows' own
    Settings app is called "Configurações")."""
    found: list[int] = []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not found:
        now = pids()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            if user32.IsWindowVisible(h) and title_of(h) == title and pid_of(h) in now:
                found.append(h)
            return True

        user32.EnumWindows(cb, 0)
        time.sleep(0.2)
    return found[0] if found else 0


def bring(hwnd: int) -> bool:
    for _ in range(20):  # up to about 10 s: a menu or a notification may hold the front for a moment
        fg = user32.GetForegroundWindow()
        theirs = user32.GetWindowThreadProcessId(fg, None)
        ours = ctypes.windll.kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(ours, theirs, True)
        try:
            user32.ShowWindow(hwnd, 3)  # maximized: the task fills the screen
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            user32.AttachThreadInput(ours, theirs, False)
        if not fg:
            # Nothing in front (the last window just closed): Windows refuses
            # SetForegroundWindow to a process that has not had input since.
            # A zero mouse move and an Alt tap, both before the task window has
            # focus (so no menu opens there), give it that input.
            user32.mouse_event(0x0001, 0, 0, 0, 0)  # MOUSEEVENTF_MOVE by 0, 0
            user32.keybd_event(0x12, 0, 0, 0)
            user32.keybd_event(0x12, 0, 2, 0)
            user32.SetForegroundWindow(hwnd)
            user32.SwitchToThisWindow(hwnd, True)
        time.sleep(0.5)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def freedive_pids() -> set[int]:
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*freedive_app*' -or "
          "($_.Name -eq 'msedge.exe' -and $_.CommandLine -like '*--app=http://127.0.0.1*') } | ForEach-Object { $_.ProcessId }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    return {int(x) for x in out.split()}


def timings(run: dict) -> dict:
    rows = {k: v for k, v in run.get("timings") or []}

    def sec(v: str | None) -> float | None:
        if not v:
            return None
        n = float(v.split()[0].replace(",", "."))
        return n / 1000 if v.endswith("ms") else n

    return {"first_action_s": sec(rows.get("Até a primeira ação")), "actions": int(rows["Ações"]) if "Ações" in rows else None}


def run_task(call, task: dict, mode: str, n: int, fd_pids: set[int]) -> dict:
    page = HERE / "tasks" / task["page"]
    first_title = re.search(r"<title>(.*?)</title>", page.read_text(encoding="utf-8")).group(1)
    # One benchmark profile, closed between tasks and kept: Edge was quitting on
    # fresh profile folders. The task pages store nothing, so no task sees another's.
    profile = OUT / "profiles" / "bench"
    edge = subprocess.Popen([str(EDGE), f"--app={page.as_uri()}", f"--user-data-dir={profile}", "--no-first-run",
                             "--lang=pt-BR", "--disable-features=Translate", "--start-maximized"])
    result = {"task": task["id"], "mode": mode, "run": n, "ok": False, "outcome": "", "seconds": None}
    try:
        hwnd = find_window(lambda: profile_pids(profile), first_title)
        if not hwnd:
            result["outcome"] = "task window did not open"
            return result
        page_pid = pid_of(hwnd)
        if not bring(hwnd):
            fg = user32.GetForegroundWindow()
            exe = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid_of(fg)}).ProcessName"],
                                 capture_output=True, text=True).stdout.strip()
            raise SystemExit(f"the task window would not come to the front (in front: {title_of(fg)!r}, class "
                             f"{class_of(fg)!r}, process {exe!r}): stopping, nothing was sent")
        time.sleep(0.8)
        before = {r["id"] for r in call("/api/state")["runs"]}
        body = {"text": task["request"], "mode": mode}
        if mode == "background":
            body["app"] = "msedge"
        t0 = time.monotonic()
        call("/api/run", body)

        stop_guard = threading.Event()
        intruder: list[str] = []

        def guard() -> None:
            # Tela toda acts on whatever is in front: anything that is not the
            # task (or FreeDive's own bar and windows) stops the request.
            while not stop_guard.is_set():
                fg = user32.GetForegroundWindow()
                if fg and fg != hwnd and pid_of(fg) not in fd_pids | {page_pid} and not class_of(fg).startswith("Tk"):
                    intruder.append(title_of(fg))
                    try:
                        call("/api/stop", {})
                    finally:
                        return
                time.sleep(0.1)

        if mode == "drive":
            threading.Thread(target=guard, daemon=True).start()
        run = None
        while time.monotonic() - t0 < RUN_LIMIT_S:
            runs = [r for r in call("/api/state")["runs"] if r["id"] not in before]
            if runs and runs[-1]["status"] != "running":
                run = runs[-1]
                break
            time.sleep(0.4)
        stop_guard.set()
        result["seconds"] = round(time.monotonic() - t0, 1)
        if intruder:
            result["outcome"] = f"aborted: another window came to the front ({intruder[0][:40]!r})"
            return result
        if run is None:
            call("/api/stop", {})
            result["outcome"] = f"no end after {RUN_LIMIT_S} s"
            return result
        time.sleep(1.0)
        final = title_of(hwnd)
        result.update(timings(run))
        result["ok"] = final == task["expect"]
        result["outcome"] = f"{run['status']}: {run['title']}" + (f" {run.get('detail', '')}"[:80] if run.get("detail") else "") \
            + ("" if result["ok"] else f" | page says {final!r}")
        result["steps"] = [s[1] for s in run.get("steps", [])][-12:]
        return result
    finally:
        close_profile(edge, profile)


def close_profile(edge: subprocess.Popen, profile: Path) -> None:
    """Close the task's Edge: the process started hands the window to another
    one, so every process of this profile goes (and only those)."""
    edge.terminate()
    for pid in profile_pids(profile):
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    deadline = time.monotonic() + 10
    while profile_pids(profile) and time.monotonic() < deadline:
        time.sleep(0.5)


def summary(results: list[dict]) -> str:
    lines = ["| mode | done | median time | median first action | median actions |", "|---|---|---|---|---|"]
    for mode in sorted({r["mode"] for r in results}):
        rs = [r for r in results if r["mode"] == mode]
        ok = [r for r in rs if r["ok"]]
        med = lambda xs: f"{statistics.median(xs):.1f}" if xs else "-"
        lines.append(f"| {mode} | {len(ok)}/{len(rs)} | {med([r['seconds'] for r in ok if r['seconds']])} s | "
                     f"{med([r['first_action_s'] for r in ok if r.get('first_action_s')])} s | "
                     f"{med([r['actions'] for r in ok if r.get('actions')])} |")
    lines += ["", "| task | mode | ok | seconds | outcome |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['task']} | {r['mode']} | {'yes' if r['ok'] else 'no'} | {r['seconds']} | {r['outcome'][:90]} |")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", default="drive,background")
    ap.add_argument("--tasks", default="")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--label", default="run")
    ap.add_argument("--set", default="", help="settings for this run, e.g. screen_elements=false,fast_steps=false; "
                                              "the user's own come back at the end")
    args = ap.parse_args()
    tasks = json.loads((HERE / "tasks.json").read_text(encoding="utf-8"))
    if args.tasks:
        tasks = [t for t in tasks if t["id"] in args.tasks.split(",")]
    call = api()
    state = call("/api/state")
    if state["brain"]["state"] != "ready":
        raise SystemExit(f"FreeDive is not ready: {state['brain']}")
    OUT.mkdir(exist_ok=True)
    original = dict(state["settings"])
    original_mode = original.get("mode")  # each request saves its mode as the last used: put back at the end
    changes = {}
    for pair in filter(None, args.set.split(",")):
        k, v = pair.split("=", 1)
        if k not in original:
            raise SystemExit(f"unknown setting {k}")
        changes[k] = {"true": True, "false": False}.get(v.lower(), v)
    if changes:
        # The settings window sends them all: so does this, with only these changed.
        home = Path(os.environ["USERPROFILE"]) / "FreeDive" / "data" / "settings.json"
        shutil.copy2(home, OUT / f"settings-before-{datetime.datetime.now():%Y%m%d-%H%M%S}.json")
        call("/api/settings", {**original, **changes})
        wait_ready(call)
    try:
        return bench(call, args, tasks, state, changes)
    finally:
        if original_mode:
            call("/api/mode", {"mode": original_mode})
        if changes:
            call("/api/settings", original)
            wait_ready(call)
            back = {k: call("/api/state")["settings"][k] for k in original}
            back["mode"] = original_mode or back.get("mode")
            print("settings restored" if back == original else f"WARNING: settings differ after restore: {back}")


def wait_ready(call, limit: float = 90.0) -> None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        if call("/api/state")["brain"]["state"] == "ready":
            return
        time.sleep(1)
    raise SystemExit("FreeDive's brain did not come back")


def bench(call, args, tasks, state, changes) -> int:
    fd_pids = freedive_pids()
    results = []
    for mode in args.modes.split(","):
        for task in tasks:
            for n in range(1, args.runs + 1):
                try:
                    r = run_task(call, task, mode, n, fd_pids)
                except SystemExit as e:  # the guard stopped the bench: keep what ran
                    print(f"STOPPED: {e}", flush=True)
                    break
                print(f"{r['task']:14} {r['mode']:10} {'OK  ' if r['ok'] else 'FAIL'} {r['seconds']}s  {r['outcome'][:110]}",
                      flush=True)
                if not r["ok"]:
                    for line in r.get("steps", [])[-6:]:
                        print(f"{'':26}- {line[:120]}", flush=True)
                results.append(r)
            else:
                continue
            break
        else:
            continue
        break
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    settings = {**state["settings"], **changes}
    meta = {"label": args.label, "when": stamp, "provider": settings.get("provider"),
            "fast_steps": settings.get("fast_steps"), "screen_elements": settings.get("screen_elements"),
            "results": results}
    (OUT / f"bench-{args.label}-{stamp}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print()
    print(summary(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
