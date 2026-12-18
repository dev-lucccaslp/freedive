"""Live voice without headphones: FreeDive's own spoken reply comes back
through the microphone and must not become a new request."""

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import freedive_core as core  # noqa: E402


def _tone(ms, amp, rate=24000):
    import numpy as np

    t = np.arange(int(rate * ms / 1000)) / rate
    return (amp * np.sin(2 * np.pi * 220 * t)).astype("<i2").tobytes()


def test_echo_guard_knows_its_own_voice():
    g = core.EchoGuard()
    g.speaking(True, 10.0)
    g.speaking(False, 13.0)
    assert g.heard_own(10.5, 12.5), "said entirely while FreeDive spoke"
    assert g.heard_own(11.0, 13.3), "the room's echo just after the voice still counts"
    assert not g.heard_own(14.0, 16.0), "after it went quiet: the user"
    assert not g.heard_own(8.0, 11.0), "mostly before it spoke: the user"
    assert not g.heard_own(5.0, 5.0)


def test_echo_guard_while_still_speaking():
    g = core.EchoGuard()
    g.speaking(True, 1.0)
    g.speaking(True, 1.5)  # a second sentence queued: still one stretch
    assert len(g.spans) == 1
    assert g.heard_own(1.2, 2.0), "the reply is still being read"
    g.speaking(False, 3.0)
    g.speaking(False, 3.1)
    assert g.spans == [[1.0, 3.0]]


def test_echo_guard_keeps_a_short_memory():
    g = core.EchoGuard(keep=3)
    for i in range(10):
        g.speaking(True, float(i))
        g.speaking(False, i + 0.5)
    assert len(g.spans) == 3


class _Bubble:
    def mic(self, level):
        pass


def _live():
    app_voice = pytest.importorskip("app_voice")
    live = app_voice.LocalLive(lambda: None, _Bubble(), transcribe=lambda pcm: "x", submit=lambda *a: None,
                               busy=lambda: False, stop_run=lambda: None, redirect=lambda *a: None)
    live.on = True
    return live


def _say(live, ms=1200):
    live.feed(_tone(1000, 60))
    live.feed(_tone(ms, 4000))
    live.feed(_tone(1000, 60))


def test_own_reply_heard_by_the_mic_is_dropped():
    live = _live()
    live.echo.speaking(True, time.monotonic() - 5)
    _say(live)
    assert live.q.empty(), "FreeDive's own voice is not a request"
    assert any("própria voz" in t for _, t in live.log)


def test_the_user_after_the_reply_is_heard():
    live = _live()
    live.echo.speaking(True, time.monotonic() - 10)
    live.echo.speaking(False, time.monotonic() - 8)
    _say(live)
    assert live.q.qsize() == 1


def test_with_headphones_talking_over_the_reply_is_heard():
    live = _live()
    live.barge_in = lambda: True
    live.echo.speaking(True, time.monotonic() - 5)
    _say(live)
    assert live.q.qsize() == 1
