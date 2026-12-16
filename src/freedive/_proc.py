"""Child processes without a window.

The brain runs without a console on Windows (Free Dive starts it hidden), so
every console program it starts (the Claude Code and Codex CLIs, their status
commands) would get a console window of its own, flashing open and shut on
each planning turn. HIDDEN keeps them out of sight; it is empty elsewhere.
"""

from __future__ import annotations

import os

CREATE_NO_WINDOW = 0x08000000
HIDDEN: dict = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
