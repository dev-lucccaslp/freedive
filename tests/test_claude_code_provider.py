"""The claude-code: provider: lockdown flags, input shape, stream parsing (no real CLI)."""

import asyncio
import json

import pytest

from freedive.providers import claude_code, get_provider
from freedive.providers.base import Message, ProviderError
from freedive.types import Frame


def test_argv_is_locked_down():
    a = claude_code.argv("/x/claude", "haiku", "/w/system.txt")
    joined = " ".join(a)
    for flag in ("--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
        assert flag in a
    assert a[a.index("--tools") + 1] == "" and a[a.index("--setting-sources") + 1] == ""
    assert a[a.index("--system-prompt-file") + 1] == "/w/system.txt"
    assert a[a.index("--model") + 1] == "haiku"
    assert "--model" not in claude_code.argv("/x/claude", "", "/w/s.txt")
    assert claude_code.argv("/x/claude", "", "/w/s.txt", "high")[-2:] == ["--effort", "high"]
    assert "--effort" not in claude_code.argv("/x/claude", "", "/w/s.txt", "turbo")
    assert "--dangerously" not in joined and "bypass" not in joined


def test_user_message_carries_frames_and_text():
    msgs = [Message("system", "rules"), Message("user", "do it")]
    system, msg = claude_code.user_message(msgs, [Frame(jpeg=b"\xff\xd8x", width=2, height=2, t=0.0)])
    assert system == "rules"
    content = msg["message"]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/jpeg"
    assert content[-1] == {"type": "text", "text": "do it"}


def test_spec_needs_no_model():
    p = get_provider("claude-code:")
    assert p.name == "claude-code:default" and p.supports_images


class FakeStream:
    def __init__(self, lines):
        self.lines = [json.dumps(x).encode() + b"\n" for x in lines]

    async def readline(self):
        return self.lines.pop(0) if self.lines else b""

    async def read(self, n=-1):
        return b""


class FakeStdin:
    def __init__(self):
        self.data = b""

    def write(self, b):
        self.data += b

    async def drain(self):
        pass

    def close(self):
        pass


class FakeProc:
    def __init__(self, events):
        self.stdin, self.stdout, self.stderr = FakeStdin(), FakeStream(events), FakeStream([])
        self.returncode = None

    async def wait(self):
        self.returncode = 0
        return 0

    def kill(self):
        self.returncode = -9


def run(events, monkeypatch, tmp_path):
    proc = FakeProc(events)

    async def fake_exec(*argv, **kw):
        assert "OPENAI_API_KEY" not in kw["env"] and "ANTHROPIC_API_KEY" not in kw["env"]
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-pass")
    p = claude_code.ClaudeCodeProvider("haiku", claude_bin="/x/claude", workdir=str(tmp_path), prewarm=False)

    async def collect():
        return [d async for d in p.stream([Message("system", "s"), Message("user", "u")])]

    return asyncio.run(collect()), proc


def delta(text):
    return {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}}


def test_streams_text_deltas(monkeypatch, tmp_path):
    out, proc = run([{"type": "system", "subtype": "init", "tools": [], "mcp_servers": []},
                     delta("click 1"), delta("0 20\n"), {"type": "result", "subtype": "success", "is_error": False}],
                    monkeypatch, tmp_path)
    assert "".join(out) == "click 10 20\n"
    assert json.loads(proc.stdin.data)["type"] == "user"
    assert not list(tmp_path.glob("system-*.txt")), "the prompt file is removed"


def test_tools_or_mcp_fail_closed(monkeypatch, tmp_path):
    with pytest.raises(ProviderError, match="tools or MCP"):
        run([{"type": "system", "subtype": "init", "tools": ["Bash"], "mcp_servers": []}], monkeypatch, tmp_path)
    with pytest.raises(ProviderError, match="tool"):
        run([{"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "tool_use"}}}],
            monkeypatch, tmp_path)


def test_errors_and_early_exit(monkeypatch, tmp_path):
    with pytest.raises(ProviderError, match="not signed in"):
        run([{"type": "result", "is_error": True, "result": "Invalid API key · Please run /login"}], monkeypatch, tmp_path)
    with pytest.raises(ProviderError, match="stopped mid-turn"):
        run([delta("click")], monkeypatch, tmp_path)


def test_next_turn_uses_the_cli_started_ahead(monkeypatch, tmp_path):
    """After a turn, the next turn's CLI starts at once; the next turn with the
    same prompt uses it (no new start), and a different prompt does not."""
    ok = [{"type": "system", "subtype": "init", "tools": [], "mcp_servers": []}, delta("done\n"),
          {"type": "result", "subtype": "success", "is_error": False}]
    started = []

    async def fake_exec(*argv, **kw):
        started.append(FakeProc(list(ok)))
        return started[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    p = claude_code.ClaudeCodeProvider("haiku", claude_bin="/x/claude", workdir=str(tmp_path))

    async def turn(system):
        return "".join([d async for d in p.stream([Message("system", system), Message("user", "u")])])

    async def go():
        assert await turn("s") == "done\n"
        await asyncio.sleep(0)  # the spare starts
        assert len(started) == 2, "the next turn's CLI is started ahead"
        assert await turn("s") == "done\n"
        assert json.loads(started[1].stdin.data)["type"] == "user", "the second turn ran in the spare"
        await asyncio.sleep(0)
        n = len(started)
        assert await turn("other prompt") == "done\n"
        assert started[n - 1].stdin.data == b"", "a spare for another prompt is not used"
        await asyncio.sleep(0)
        assert len(claude_code._SPARES) <= claude_code.SPARES_MAX
        await p.close()
        assert all(x.returncode is not None for x in started[n - 1:] if not x.stdin.data), "close ends the waiting ones"

    asyncio.run(go())


def test_the_next_request_uses_the_spare_too(monkeypatch, tmp_path):
    """Each request gets a new provider; the waiting CLI is shared, so the next
    request's first turn starts warm and no CLI is left behind."""
    ok = [{"type": "system", "subtype": "init", "tools": [], "mcp_servers": []}, delta("done\n"),
          {"type": "result", "subtype": "success", "is_error": False}]
    started = []

    async def fake_exec(*argv, **kw):
        started.append(FakeProc(list(ok)))
        return started[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    def provider():
        return claude_code.ClaudeCodeProvider("haiku", claude_bin="/x/claude", workdir=str(tmp_path))

    async def go():
        first, second = provider(), provider()
        await asyncio.wait_for(_drain(first.stream([Message("system", "s"), Message("user", "a")])), 5)
        await asyncio.sleep(0)
        assert len(started) == 2
        await asyncio.wait_for(_drain(second.stream([Message("system", "s"), Message("user", "b")])), 5)
        assert json.loads(started[1].stdin.data)["type"] == "user", "the new request ran in the shared spare"
        await asyncio.sleep(0)
        claude_code.close_spare()
        assert all(p.returncode is not None for p in started), "no CLI left waiting"

    async def _drain(gen):
        return [d async for d in gen]

    asyncio.run(go())
