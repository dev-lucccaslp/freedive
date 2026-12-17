"""winapi.py and linuxapi.py offer the app the same names, and the Linux
pieces that need no screen behave. Runs on any OS: the modules are read as
text where they cannot be imported.

    python -m pytest freedive/tests
"""

import ast
import re
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))


def top_level_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


APP_MODULES = ["freedive_app.pyw"] + sorted(p.name for p in APP.glob("app_*.py"))


def test_both_platforms_have_every_name_the_app_uses():
    app = "\n".join((APP / m).read_text(encoding="utf-8") for m in APP_MODULES)
    used = set(re.findall(r"osapi\.(\w+)\b", app)) - {"py"}
    assert used, "the app goes through osapi"
    assert "winapi." not in app.replace("winapi.py", ""), "no direct Windows calls left in the app"
    for module in ("winapi.py", "linuxapi.py"):
        missing = used - top_level_names(APP / module)
        assert not missing, f"{module} lacks {sorted(missing)}"


@pytest.mark.skipif(sys.platform == "win32", reason="linuxapi imports fcntl")
def test_linux_hotkeys_parse_like_windows():
    import linuxapi as L

    assert L.parse_hotkey("ctrl+space") == (frozenset({"ctrl"}), "space")
    assert L.parse_hotkey("Ctrl + Shift + Space") == (frozenset({"ctrl", "shift"}), "space")
    assert L.parse_hotkey("alt+shift+space")[0] == frozenset({"alt", "shift"})
    assert L.parse_hotkey("win+f9") == (frozenset({"super"}), "F9")
    with pytest.raises(ValueError, match="desconhecida"):
        L.parse_hotkey("ctrl+banana")
    with pytest.raises(ValueError, match="modificador"):
        L.parse_hotkey("space")
    assert L.gnome_accel(frozenset({"shift", "ctrl"}), "space") == "<Control><Shift>space"
    assert L.gnome_accel(frozenset({"alt"}), "v") == "<Alt>v"


@pytest.mark.skipif(sys.platform == "win32", reason="linuxapi imports fcntl")
def test_gnome_shortcut_list_is_read_and_kept():
    import linuxapi as L

    assert L.parse_gvariant_paths("@as []") == []
    assert L.parse_gvariant_paths("['/a/', '/b/']") == ["/a/", "/b/"]


@pytest.mark.skipif(sys.platform == "win32", reason="linuxapi imports fcntl")
def test_input_watch_sees_a_touch_from_the_idle_time(monkeypatch):
    import linuxapi as L

    clock = [100.0]
    idle = [5000]
    monkeypatch.setattr(L.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(L, "_idle_ms", lambda: idle[0])
    w = L.InputWatch()
    clock[0], idle[0] = 101.0, 6000  # nothing touched: idle grew with the clock
    assert w.moved() is False
    clock[0], idle[0] = 102.0, 300  # a touch 0.3 s ago
    assert w.moved() is True
    monkeypatch.setattr(L, "_idle_ms", lambda: None)
    assert w.moved() is None and L.can_watch_input() is False


@pytest.mark.skipif(sys.platform == "win32", reason="linuxapi imports fcntl")
def test_snap_browsers_get_their_own_profile_folder(tmp_path):
    import linuxapi as L

    default = tmp_path / "edge"
    assert L.browser_profile("/usr/bin/true", default) == default
    assert L.browser_profile("/snap/bin/chromium", default) == Path.home() / "snap" / "chromium" / "common" / "freedive-profile"


@pytest.mark.skipif(sys.platform == "win32", reason="linuxapi imports fcntl")
def test_one_freedive_and_commands_go_to_it(tmp_path, monkeypatch):
    import os
    import signal

    import linuxapi as L

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert L.single_instance("x") is True
    assert (tmp_path / "freedive.lock").read_text() == str(os.getpid())
    got = []
    old = signal.getsignal(signal.SIGUSR1)
    try:
        signal.signal(signal.SIGUSR1, lambda *a: got.append("bar"))
        assert L.forward(["--bar"]) is True
        import time

        time.sleep(0.05)
        assert got == ["bar"]
    finally:
        signal.signal(signal.SIGUSR1, old)


def test_guide_drawings_render_where_they_go():
    pytest.importorskip("PIL")
    import overlay

    inks = [{"shape": "circle", "at": [500, 400], "r": 40, "label": "Aqui"},
            {"shape": "arrow", "from": [300, 300], "at": [480, 390]},
            {"shape": "rect", "at": [600, 600], "to": [700, 650]},
            {"shape": "point", "at": [800, 200]}]
    img, x0, y0 = overlay.render_ink(inks)
    assert img.mode == "RGBA" and x0 < 300 and y0 < 200
    assert x0 + img.width > 800 and y0 + img.height > 650
    # The circle's ring is coral at its edge, and its middle stays see-through.
    assert img.getpixel((500 + 40 - 2 - x0, 400 - y0))[3] > 0
    assert img.getpixel((500 - x0, 400 - y0))[3] == 0


def test_every_installer_copies_every_app_module():
    """install.ps1, install.sh (and so the Linux package) and the Windows
    installer's payload each list the app's files by hand: none may miss one."""
    import re as _re

    root = APP.parent
    lists = {
        "install.ps1": (root / "install.ps1").read_text(encoding="utf-8"),
        "install.sh": (root / "install.sh").read_text(encoding="utf-8"),
        "windows-installer.yml": (root.parent / ".github" / "workflows" / "windows-installer.yml").read_text(encoding="utf-8"),
    }
    imported = set()
    for m in APP_MODULES:
        for name in _re.findall(r"^(?:from|import) (\w+)", (APP / m).read_text(encoding="utf-8"), _re.M):
            if (APP / f"{name}.py").exists():
                imported.add(f"{name}.py")
    assert {"app_paths.py", "app_window.py", "freedive_core.py"} <= imported
    shared = imported - {"winapi.py", "linuxapi.py", "bar.py", "x11layer.py"}
    for where, text in lists.items():
        missing = sorted(f for f in shared if f not in text)
        assert not missing, f"{where} does not copy {missing}"
