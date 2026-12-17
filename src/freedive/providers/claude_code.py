"""Claude Code provider: plans through the user's own signed-in `claude` CLI.

`claude-code:` (or `claude-code:sonnet`, `claude-code:haiku`, a full model
id) runs the Claude Code CLI the user installed and signed in with, in
headless print mode, once per planner turn. The user's own CLI, account and
plan; FreeDive never reads, copies or forwards its credentials.

Boundary, as for the Codex provider (providers/chatgpt.py):

- `claude` is found in the usual install folders, then absolute PATH folders,
  and only run when `chatgpt.trusted_executable` passes (POSIX modes, or the
  owner and ACL check in freedive._win32 on Windows). An explicit
  FREEDIVE_CLAUDE_BIN must be an absolute path to a trusted executable.
- It runs with a trimmed environment (`chatgpt.child_env`: no API keys, so the
  CLI's own sign-in is used) and an empty working folder.
- Locked down: no built-in tools (`--tools ""`), no MCP servers
  (`--strict-mcp-config` with none given), no user or project settings and so
  no settings hooks (`--setting-sources ""`), no skills or slash commands, no
  saved session. The system prompt is FreeDive's own, from a file.
- What it writes is plain text, parsed by the same LineParser, safety gate and
  mode as every other provider. If the CLI reports any tool use, the step fails.

Whether a plan may be used this way is between the user and Anthropic's terms.
"""

from __future__ import annotations

from freedive._proc import HIDDEN
import asyncio
import atexit
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, AsyncIterator, Sequence

from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec
from . import chatgpt

SIGN_IN_HINT = "Run `claude` in a terminal and sign in (or `claude auth login`)."
INSTALL_HINT = (
    "FreeDive could not find a trusted Claude Code CLI. Install it yourself (see code.claude.com), "
    "sign in, or set FREEDIVE_CLAUDE_BIN to its absolute path."
)
_CONFIG_VARS = ("CLAUDE_CONFIG_DIR",)  # where the CLI keeps its own settings; never a key
# A CLI started ahead of the next turn, waiting on stdin: about 0.7 s less per
# turn (the CLI's own start). Used only for the same prompt, loop and settings,
# and while fresh; it ends by itself when its stdin closes.
SPARE_MAX_AGE_S = 300.0


def find_claude(env: dict[str, str] | None = None, home: Path | None = None) -> str | None:
    """Absolute path to a trusted `claude`, or None. Looks only; never installs."""
    if chatgpt.ownership_issue():
        return None
    env = os.environ if env is None else env
    explicit = (env.get("FREEDIVE_CLAUDE_BIN") or "").strip()
    if explicit:
        p = os.path.expanduser(explicit)
        return chatgpt.trusted_executable(p) if os.path.isabs(p) else None
    seen: set[str] = set()
    for folder in [*chatgpt._candidate_dirs(home or Path.home()), *chatgpt._path_dirs(env)]:
        if folder in seen or not chatgpt._safe_owner(Path(folder)):
            continue
        seen.add(folder)
        found = chatgpt.trusted_executable(os.path.join(folder, chatgpt.exe_name("claude")))
        if found:
            return found
    return None


EFFORTS = ("low", "medium", "high", "xhigh", "max")


def argv(claude: str, model: str, system_file: str, effort: str = "") -> list[str]:
    """The locked-down headless command line."""
    out = [
        claude, "-p",
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--include-partial-messages",
        "--tools", "",
        "--strict-mcp-config",
        "--setting-sources", "",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--permission-mode", "default",
        "--system-prompt-file", system_file,
    ]
    if model:
        out += ["--model", model]
    if effort in EFFORTS:
        out += ["--effort", effort]
    return out


def user_message(messages: Sequence[Message], images: Sequence[Frame]) -> tuple[str, dict]:
    """(system prompt, one stream-json user message with the frames and the turn text)."""
    system = "\n\n".join(m.content for m in messages if m.role == "system" and m.content)
    convo = [m for m in messages if m.role != "system" and m.content]
    text = convo[0].content if len(convo) == 1 else "\n\n".join(f"[{m.role}]\n{m.content}" for m in convo)
    content: list[dict[str, Any]] = [
        {"type": "image", "source": {"type": "base64", "media_type": f.mime, "data": f.b64()}} for f in images
    ]
    content.append({"type": "text", "text": text or "Look at the screen and choose the next commands."})
    return system, {"type": "user", "message": {"role": "user", "content": content}}


class ClaudeCodeProvider:
    """Plans with the user's Claude Code sign-in through their own CLI."""

    supports_images = True
    supports_audio_in = False
    coordinate_space = "pixels"

    def __init__(self, model: str = "", *, claude_bin: str | None = None, workdir: str | None = None,
                 turn_timeout_s: float = 90.0, effort: str = "", prewarm: bool = True):
        self.model = "" if model in ("", "default") else model
        self.name = f"claude-code:{self.model or 'default'}"
        self.claude_bin = claude_bin
        self.workdir = workdir or tempfile.mkdtemp(prefix="freedive-claude-")
        self.turn_timeout_s = turn_timeout_s
        self.effort = effort if effort in EFFORTS else ""
        self.timing = StreamTiming()
        self.prewarm = prewarm

    def _key(self, system: str) -> tuple:
        return (self.claude_bin, self.model, self.effort, self.workdir, system)

    async def _spawn(self, system: str):
        Path(self.workdir).mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, system_file = tempfile.mkstemp(prefix="system-", suffix=".txt", dir=self.workdir)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(system)
        env = chatgpt.child_env(self.claude_bin)
        env.update({k: os.environ[k] for k in _CONFIG_VARS if k in os.environ})
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv(self.claude_bin, self.model, system_file, self.effort),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                cwd=self.workdir, env=env, limit=8 << 20, **HIDDEN,
            )
        except BaseException:
            _unlink(system_file)
            raise
        return proc, system_file

    def _take_spare(self, system: str):
        """The CLI started ahead, if it fits this turn; else it goes."""
        global _SPARE
        spare, _SPARE = _SPARE, None
        if spare is None:
            return None
        key, proc, system_file, loop, born = spare
        if (key == self._key(system) and loop is asyncio.get_running_loop() and proc.returncode is None
                and time.monotonic() - born < SPARE_MAX_AGE_S):
            return proc, system_file
        _discard(spare)
        return None

    def _start_spare(self, system: str) -> None:
        """Starts the next turn's CLI now, while this turn's commands run. One
        for the whole process: the next request's first turn uses it too."""
        global _SPARE_TASK
        if not self.prewarm or (_SPARE_TASK is not None and not _SPARE_TASK.done()):
            return
        loop = asyncio.get_running_loop()
        key = self._key(system)

        async def go():
            global _SPARE
            try:
                proc, system_file = await self._spawn(system)
            except Exception:  # noqa: BLE001 - the next turn simply starts its own
                return
            if _SPARE is not None:
                _discard(_SPARE)
            _SPARE = (key, proc, system_file, loop, time.monotonic())

        _SPARE_TASK = loop.create_task(go())

    async def close(self) -> None:
        close_spare()

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        self.timing = StreamTiming()
        if not self.claude_bin:
            raise ProviderError(chatgpt.ownership_issue() or INSTALL_HINT)
        system, msg = user_message(messages, images)
        taken = self._take_spare(system)
        proc, system_file = taken if taken else await self._spawn(system)
        finished = False
        wrote = False
        try:
            assert proc.stdin and proc.stdout
            proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
            await proc.stdin.drain()
            proc.stdin.close()
            self.timing.mark_headers()
            deadline = asyncio.get_running_loop().time() + self.turn_timeout_s
            while True:
                left = deadline - asyncio.get_running_loop().time()
                if left <= 0:
                    raise TimeoutError
                raw = await asyncio.wait_for(proc.stdout.readline(), left)
                if not raw:
                    break
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                kind = event.get("type")
                if kind == "system" and event.get("subtype") == "init":
                    if event.get("tools") or event.get("mcp_servers"):
                        raise ProviderError("Claude Code started with tools or MCP servers on; the step was stopped")
                elif kind == "stream_event":
                    e = event.get("event") or {}
                    delta = e.get("delta") or {}
                    if e.get("type") == "content_block_start" and (e.get("content_block") or {}).get("type") == "tool_use":
                        raise ProviderError("Claude Code tried to use a tool, which FreeDive does not allow")
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        self.timing.mark_token()
                        wrote = True
                        yield delta["text"]
                elif kind == "assistant" and not wrote:
                    # No partial messages (an older CLI): the whole reply at once.
                    for block in (event.get("message") or {}).get("content") or []:
                        if block.get("type") == "text" and block.get("text"):
                            self.timing.mark_token()
                            wrote = True
                            yield block["text"]
                elif kind == "result":
                    finished = True
                    if not event.get("is_error"):
                        self._start_spare(system)  # the next turn's CLI starts while these commands run
                    usage = event.get("usage") or {}
                    self.timing.input_tokens = usage.get("input_tokens", self.timing.input_tokens)
                    self.timing.output_tokens = usage.get("output_tokens", self.timing.output_tokens)
                    if event.get("is_error"):
                        text = str(event.get("result") or event.get("subtype") or "unknown")
                        if "login" in text.lower() or "auth" in text.lower():
                            raise ProviderError(f"Claude Code is not signed in. {SIGN_IN_HINT}")
                        raise ProviderError(f"Claude Code error: {text[:200]}")
                    break
            if not finished:
                err = (await proc.stderr.read(2000)).decode("utf-8", "replace").strip() if proc.stderr else ""
                raise ProviderError("Claude Code stopped mid-turn" + (f": {err[:200]}" if err else ""))
        except TimeoutError as exc:
            raise ProviderError(f"the Claude Code turn took longer than {self.turn_timeout_s:.0f} s") from exc
        finally:
            if proc.returncode is None and not finished:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            try:
                # Reap it, so its pipes close here and not when the loop is gone.
                await asyncio.wait_for(proc.wait(), 5)
            except (asyncio.TimeoutError, asyncio.CancelledError, RuntimeError):
                if proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
            _unlink(system_file)
            self.timing.mark_done()


_SPARE: tuple | None = None  # (key, proc, system file, loop, born): one CLI waiting, for the whole process
_SPARE_TASK: asyncio.Task | None = None


def _discard(spare: tuple) -> None:
    _, proc, system_file, loop, _ = spare
    if proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        try:
            if loop is asyncio.get_running_loop():
                loop.create_task(_reap(proc))
        except RuntimeError:
            pass
    _unlink(system_file)


def close_spare() -> None:
    """Ends the waiting CLI (shutdown, tests)."""
    global _SPARE
    if _SPARE_TASK is not None and not _SPARE_TASK.done():
        _SPARE_TASK.cancel()
    spare, _SPARE = _SPARE, None
    if spare is not None:
        _discard(spare)


atexit.register(close_spare)


def _unlink(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


async def _reap(proc) -> None:
    try:
        await asyncio.wait_for(proc.wait(), 5)
    except (asyncio.TimeoutError, asyncio.CancelledError, RuntimeError):
        pass


def create(model: str, config: Any) -> ClaudeCodeProvider:
    data_dir = Path(getattr(config, "data_dir", "") or Path.home() / ".freedive").expanduser()
    # Effort per planner turn: FREEDIVE_CLAUDE_EFFORT (low, medium, high, xhigh, max); unset = the CLI's default.
    effort = (os.environ.get("FREEDIVE_CLAUDE_EFFORT") or "").strip().lower()
    return ClaudeCodeProvider(model, claude_bin=find_claude(), workdir=str(data_dir / "claude-code-workdir"), effort=effort)
