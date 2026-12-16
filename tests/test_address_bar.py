"""Typing an address after Ctrl+L needs no confirmation; anything unknown asks."""

import asyncio

from brain_host import as_brain_host
from freedive.commands import parse_line
from freedive.safety.gate import SafetyGate, address_line


def gate_for(monkeypatch, platform):
    as_brain_host(monkeypatch, platform)
    return SafetyGate(platform=platform)


def run(gate, *lines):
    asked = []

    async def confirm(cmd, verdict):
        asked.append(cmd.raw)
        return False

    gate.confirm, gate.live = confirm, True

    async def go():
        out = []
        for line in lines:
            out.append(await gate.check(parse_line(line)))
        return out

    return asyncio.run(go()), asked


def test_address_line():
    assert address_line("web.whatsapp.com\n") and address_line("cotação do euro\r")
    assert not address_line("web.whatsapp.com") and not address_line("\n")
    assert not address_line("a\nb\n") and not address_line("a\tb\n")


def test_an_address_after_ctrl_l_goes_without_asking(monkeypatch):
    gate = gate_for(monkeypatch, "windows")
    verdicts, asked = run(gate, "press ctrl+l", 'type "web.whatsapp.com\\n"')
    assert asked == [] and verdicts[-1].action == "allow"
    assert verdicts[-1].reason == "typed into the browser's address bar"


def test_a_new_tab_or_a_wait_in_between_still_counts(monkeypatch):
    _, asked = run(gate_for(monkeypatch, "windows"), "press ctrl+t", "wait 300", 'type "cotação do euro\\n"')
    assert asked == []


def test_on_a_mac_it_is_cmd_l(monkeypatch):
    _, asked = run(gate_for(monkeypatch, "macos"), "press cmd+l", 'type "example.com\\n"')
    assert asked == []


def test_it_asks_when_it_does_not_know_where_the_return_lands(monkeypatch):
    _, asked = run(gate_for(monkeypatch, "windows"), 'type "oi, tudo bem?\\n"')
    assert asked == ['type "oi, tudo bem?\\n"']
    # Something else ran after Ctrl+L: the focus may have moved.
    _, asked = run(gate_for(monkeypatch, "windows"), "press ctrl+l", "click 500 400", 'type "oi\\n"')
    assert asked == ['type "oi\\n"']
    # More than one line: the second Return lands on the page.
    _, asked = run(gate_for(monkeypatch, "windows"), "press ctrl+l", 'type "a.com\\nenviar\\n"')
    assert asked == ['type "a.com\\nenviar\\n"']


def test_dangerous_text_is_still_refused_in_the_address_bar(monkeypatch):
    verdicts, _ = run(gate_for(monkeypatch, "windows"), "press ctrl+l", 'type "powershell -c Remove-Item C:\\\\ -Recurse\\n"')
    assert verdicts[-1].action == "deny"
