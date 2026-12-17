"""One request, as the window shows it."""

from __future__ import annotations

import dataclasses
import time


@dataclasses.dataclass
class Run:
    id: int
    text: str
    mode: str
    app: str | None
    status: str = "running"  # running, done, error, stopped
    steps: list = dataclasses.field(default_factory=list)
    title: str = ""
    detail: str = ""
    started: float = dataclasses.field(default_factory=time.monotonic)
    shot: str = ""  # its before/after pictures in data/history (Tela toda and No app only)
    shots: list = dataclasses.field(default_factory=list)  # which are there: "before", "after"
    timings: list = dataclasses.field(default_factory=list)  # the timings panel: [label, value] rows
