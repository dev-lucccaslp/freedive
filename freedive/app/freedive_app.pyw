"""FreeDive: talk (or type), it clicks. A Windows app over the FreeDive engine.

The window is ui.html in a Microsoft Edge app window (--app: no address bar,
its own profile). This process serves it on 127.0.0.1 only, behind a random
per-run token, and does the work: the brain, the native client, the hotkey,
Windows Credential Manager.

Layout of an installed FreeDive (install.ps1):
    <home>\\app\\      this file, freedive_core.py, winapi.py (linuxapi.py), ui.html, logo.svg, freedive-<hash>.ico
    <home>\\runtime\\  the Python that runs the brain (freedive package)
    <home>\\bin\\      freedive-windows.exe, the native client
    <home>\\data\\     settings.json, logs\\, runs\\, edge\\ (the window's profile)
FREEDIVE_HOME overrides <home> (development).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import dataclasses
import hashlib
import hmac
import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import freedive_core as core
import instant
import routines
import numbered
from overlay import Overlay

if sys.platform == "win32":
    import winapi as osapi
else:
    import linuxapi as osapi

HOME = Path(os.environ.get("FREEDIVE_HOME") or Path(__file__).resolve().parent.parent)
APP_DIR = Path(__file__).resolve().parent
DATA = HOME / "data"
SETTINGS = DATA / "settings.json"
LOGS = DATA / "logs"
RUNS = DATA / "runs"
HISTORY = DATA / "history"  # before/after pictures of the latest requests, on this PC only
HISTORY_KEEP = 20
MEMORY_FILE = DATA / "memory.txt"
CHAT_MEMORY = DATA / "memory-chat.txt"  # what a question asked while a request runs gets as context  # what the next request's model gets as memory
CLIENT = HOME / "bin" / osapi.CLIENT_EXE
TITLE = core.APP_NAME  # the page's <title>, and so the Edge window's
LANGUAGES = ("pt-BR", "auto", "en", "es")


def brain_python() -> str:
    for p in (*osapi.runtime_python(HOME), Path(sys.executable).with_name("python.exe")):
        if p.exists():
            return str(p)
    return sys.executable


def read_keys() -> dict[str, str]:
    keys: dict[str, str] = {}
    for p in core.PROVIDERS.values():
        if p.key_env:
            try:
                if v := osapi.cred_read(core.CREDENTIAL_PREFIX + p.key_env):
                    keys[p.key_env] = v
            except OSError:
                pass
    return keys


def detect_accounts() -> dict[str, str]:
    """Agent CLIs signed in on this PC, by their own status commands (freedive.accounts).
    Only a category per CLI comes back; no output, no credential is read."""
    try:
        from freedive import accounts

        return accounts.detect()
    except Exception:  # noqa: BLE001 - an old brain, or no CLI support: nothing detected
        return {}


class Voice:
    """Speech to text for the talk button and the hold-to-talk shortcut.

    Local (the default) runs the brain's on-device models
    (freedive.audio.local_speech): nothing leaves the PC. OpenAI sends the
    recording to its transcription API with the saved key."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.installing: str | None = None
        self.progress = 0.0
        self.error = ""

    @staticmethod
    def _local():
        try:
            from freedive.audio import local_speech

            return local_speech
        except Exception:  # noqa: BLE001 - an install without the local-stt extra
            return None

    def status(self, settings: core.Settings, keys: dict[str, str]) -> dict:
        ls = self._local()
        runtime = bool(ls and ls.runtime_available())
        installed = bool(runtime and ls.installed(settings.voice_model))
        if settings.voice_engine == "openai":
            ready, why = bool(keys.get("OPENAI_API_KEY")), "Falta a chave da OpenAI (Configurações, ChatGPT com o CLI desligado)."
        elif not runtime:
            ready, why = False, "A voz local não está instalada. Rode o instalador do FreeDive de novo."
        elif not installed:
            ready, why = False, "Baixe o modelo de voz em Configurações > Voz."
        else:
            ready, why = True, ""
        return {
            "engine": settings.voice_engine, "model": settings.voice_model, "runtime": runtime, "installed": installed,
            "ready": ready, "problem": "" if ready else why, "installing": self.installing, "progress": self.progress,
            "error": self.error, "speak": settings.speak_replies, "voice_name": settings.voice_name,
            "send_on_release": settings.send_on_release,
            "models": [{"id": k, "label": v[0], "mb": v[1], "installed": bool(runtime and ls.installed(k))}
                       for k, v in core.VOICE_MODELS.items()],
            "engines": [{"id": k, "label": v} for k, v in core.VOICE_ENGINES.items()],
        }

    def install(self, spec: str) -> None:
        ls = self._local()
        if not ls or not ls.runtime_available():
            raise core.RequestError("A voz local não está instalada. Rode o instalador do FreeDive de novo.")
        if spec not in core.VOICE_MODELS:
            raise core.RequestError("Modelo de voz desconhecido.")
        if self.installing:
            return
        self.installing, self.progress, self.error = spec, 0.0, ""
        self.on_change()
        last = [0.0]

        def progress(p: float) -> None:
            self.progress = p
            if p - last[0] >= 0.01:  # a notice per 1 %, not per chunk
                last[0] = p
                self.on_change()

        def go():
            try:
                ls.install(spec, progress)
            except Exception as e:  # noqa: BLE001 - shown in the window
                self.error = str(e)
            self.installing = None
            self.on_change()

        threading.Thread(target=go, daemon=True, name="voice-install").start()

    def warm(self, settings: core.Settings) -> None:
        """Load the local model now (a few seconds), so the first words do not wait."""
        ls = self._local()
        if settings.voice_engine == "local" and ls and ls.runtime_available() and ls.installed(settings.voice_model):
            ls.preload(settings.voice_model)

    def transcribe(self, pcm: bytes, settings: core.Settings, keys: dict[str, str]) -> str:
        if why := core.check_pcm(pcm):
            raise core.RequestError(why)
        language = core.stt_language(settings.language)
        if settings.voice_engine == "openai":
            key = keys.get("OPENAI_API_KEY")
            if not key:
                raise core.RequestError("Falta a chave da OpenAI para a voz.")
            from freedive.audio.stt import OpenAITranscription

            stt = OpenAITranscription(core.OPENAI_STT_MODEL, key, "https://api.openai.com/v1", "openai", language)
            return asyncio.run(stt.transcribe(pcm, core.PCM_RATE))
        ls = self._local()
        if not ls:
            raise core.RequestError("A voz local não está instalada. Rode o instalador do FreeDive de novo.")
        try:
            return asyncio.run(ls.LocalTranscription(settings.voice_model, language).transcribe(pcm, core.PCM_RATE))
        except ls.LocalSpeechError as e:
            raise core.RequestError(str(e)) from None


class Live:
    """Live mode: the client in an always-on realtime session. The window
    streams the microphone here (24 kHz PCM16), it goes to the client's stdin,
    and the client's stdout lines (transcripts, activity, results) come back
    as state for the window."""

    def __init__(self, on_change, bubble: Overlay | None = None, on_ask=None):
        self.on_change = on_change
        self.bubble = bubble
        self.on_ask = on_ask  # a risk question for the user: (confirm id, summary, seconds, writer)
        self.proc: subprocess.Popen | None = None
        self.write_lock = threading.Lock()
        self.reset()

    def reset(self, error: str = "") -> None:
        self.on, self.starting, self.provider, self.mode, self.app = False, False, "", "", None
        self.error = error
        self.user_active = self.agent_active = False
        self.user_text = self.agent_text = ""
        self.log: list[list[str]] = []  # [kind, text], newest last

    def info(self) -> dict:
        return {"on": self.on, "starting": self.starting, "provider": self.provider, "mode": self.mode,
                "app": self.app, "error": self.error, "user_active": self.user_active,
                "agent_active": self.agent_active, "user_text": self.user_text, "agent_text": self.agent_text,
                "log": self.log[-40:]}

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, cmd: list[str], provider: str, mode: str, app: str | None) -> None:
        self.stop()
        self.reset()
        self.starting, self.provider, self.mode, self.app = True, provider, mode, app
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     **osapi.POPEN)
        osapi.kill_child_with_me(self.proc)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True, name="live-out").start()
        self.on_change()

    def _note(self, kind: str, text: str) -> None:
        if text:
            self.log.append([kind, text])
            del self.log[:-80]

    def _read(self, proc: subprocess.Popen) -> None:
        for raw in proc.stdout:
            parsed = core.parse_live_line(raw.decode("utf-8", "replace"))
            if parsed is None:
                continue
            kind, d = parsed
            if kind == "state":
                self.starting = False
                self.on = bool(d.get("on"))
                if d.get("error"):
                    self.error = core.friendly(str(d["error"]))
            elif kind == "transcript":
                text = str(d.get("text") or "")
                if d.get("role") == "user":
                    self.user_text = text
                    if self.bubble:
                        self.bubble.user(text)
                    if d.get("final"):
                        self._note("user", text)
                else:
                    self.agent_text = text
                    if self.bubble:
                        self.bubble.agent(text)
                    if d.get("final"):
                        self._note("agent", text)
            elif kind == "activity":
                if d.get("who") == "user":
                    self.user_active = bool(d.get("active"))
                else:
                    self.agent_active = bool(d.get("active"))
            elif kind == "result":
                self._note("act" if d["ok"] else "error", "Passo feito" if d["ok"] else f"Recusado: {d['error']}")
            elif kind == "say":
                self._note("agent", d["text"])
                if self.bubble:
                    self.bubble.agent(d["text"])
            elif kind == "confirm" and not d["approved"]:
                self._note("error", f"Recusado pela segurança: {d['what']}")
            elif kind == "stopped":
                self._note("error", "Parado: Esc duas vezes")
            elif kind == "ink" and self.bubble:
                self.bubble.ink(d)
            elif kind == "ask" and self.on_ask:
                self.on_ask(str(d.get("id")), str(d.get("summary")), float(d.get("countdown_s") or 60), self.write)
            self.on_change()
        err = proc.stderr.read().decode("utf-8", "replace").strip() if proc.stderr else ""
        code = proc.wait()
        if proc is self.proc:
            if code and not self.error:
                self.error = core.friendly(err.splitlines()[-1] if err else "o ao vivo parou")
            self.on = self.starting = False
            self.user_active = self.agent_active = False
            self.proc = None
            if self.bubble:
                self.bubble.hide()
            self.on_change()

    def write(self, data: bytes) -> None:
        proc = self.proc
        if proc is None or proc.poll() is not None or not proc.stdin:
            raise core.RequestError("O ao vivo não está ligado.")
        with self.write_lock:
            try:
                proc.stdin.write(data)
                proc.stdin.flush()
            except OSError:
                raise core.RequestError("O ao vivo parou.") from None

    def feed(self, pcm: bytes) -> None:
        self.write(core.frame_audio(pcm))

    def stop(self) -> None:
        proc = self.proc
        if proc is None:
            return
        with self.write_lock:
            try:
                if proc.stdin:
                    proc.stdin.close()  # the client says live.stop and exits
            except OSError:
                pass
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()


class LocalLive:
    """Live mode on the user's own plan, no key: the window streams the
    microphone here (24 kHz PCM16), the PC's voice model cuts and transcribes
    each sentence, and each one becomes a request to the chosen model. Said
    while a request runs, "para" stops it; anything else waits for the end.
    Same face to the window as `Live`."""

    def __init__(self, on_change, bubble: Overlay, transcribe, submit, busy, stop_run, redirect):
        self.on_change, self.bubble = on_change, bubble
        self.transcribe, self.submit, self.busy, self.stop_run = transcribe, submit, busy, stop_run
        self.redirect = redirect  # a new instruction while one runs: that one stops, this one starts
        self.q: "queue.Queue[bytes | None]" = queue.Queue()
        self.cutter = core.Utterances()
        self.early: dict[int, "concurrent.futures.Future"] = {}  # early transcriptions, by id (Utterances)
        self.early_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="early-stt")
        self.worker: threading.Thread | None = None
        self.mic: osapi.Mic | None = None  # the bar listens here; the window streams its own instead
        self.turn_off = lambda: None  # "desliga": set by FreeDive
        self.chat = lambda text: None  # a question while a request runs: set by FreeDive
        self.language = lambda: "pt-BR"  # the user's language: set by FreeDive
        self.reset()

    def reset(self, error: str = "") -> None:
        self.on, self.starting, self.provider, self.mode, self.app = False, False, "", "", None
        self.error = error
        self.user_active = self.agent_active = False
        self.user_text = self.agent_text = ""
        self.log: list[list[str]] = []

    def info(self) -> dict:
        return {"on": self.on, "starting": self.starting, "provider": self.provider, "mode": self.mode,
                "app": self.app, "error": self.error, "user_active": self.user_active,
                "agent_active": self.agent_active, "user_text": self.user_text, "agent_text": self.agent_text,
                "log": self.log[-40:]}

    def running(self) -> bool:
        return self.on

    def _note(self, kind: str, text: str) -> None:
        if text:
            self.log.append([kind, text])
            del self.log[:-80]

    def start(self, label: str, mode: str, app: str | None, mic: bool = False) -> None:
        self.stop()
        self.reset()
        self.on, self.provider, self.mode, self.app = True, label, mode, app
        self.cutter = core.Utterances()
        self.early = {}
        self.q = queue.Queue()
        self.worker = threading.Thread(target=self._work, args=(self.q,), daemon=True, name="local-live")
        self.worker.start()
        if mic:
            self.mic = osapi.Mic(self.feed, core.LIVE_RATE)
            try:
                self.mic.start()
            except OSError as e:
                self.mic = None
                self.stop()
                raise core.RequestError(str(e)[:1].upper() + str(e)[1:] + ".") from None
        self._note("act", "Pode falar. Cada frase vira um pedido; diga \"para\" para cancelar.")
        self.on_change()

    def feed(self, pcm: bytes) -> None:
        if not self.on:
            raise core.RequestError("O ao vivo não está ligado.")
        self.bubble.mic(core.voice_level(pcm))
        was = self.cutter.active
        sentences, early = self.cutter.feed_ex(pcm)
        for early_id, clip in early:
            # Transcribed now, while the pause is still being waited for.
            self.early[early_id] = self.early_pool.submit(self.transcribe, core.to_16k(clip))
            for old in [k for k in self.early if k < early_id - 4]:
                self.early.pop(old, None)
        for sentence, early_id in sentences:
            self.q.put((sentence, self.early.pop(early_id, None) if early_id else None))
        if self.cutter.active != was:
            self.user_active = self.cutter.active
            self.on_change()

    def _work(self, q: "queue.Queue[bytes | None]") -> None:
        while (item := q.get()) is not None:
            pcm, ahead = item
            if not self.on:
                continue
            self.agent_active = True
            self.on_change()
            try:
                raw = None
                if ahead is not None:
                    try:
                        raw = ahead.result(timeout=30)  # the early transcription: the same sentence
                    except Exception:  # noqa: BLE001 - transcribed again below
                        raw = None
                if raw is None:
                    raw = self.transcribe(core.to_16k(pcm))
                text = " ".join(raw.split())
            except core.RequestError as e:
                text = ""
                self._note("error", str(e))
            self.agent_active = False
            if len(text) < 2 or not self.on:
                self.on_change()
                continue
            self.user_text = text
            self._note("user", text)
            self.bubble.user(text)
            command = core.voice_command(text)
            if command == "off":
                self._note("act", "Desligado.")
                threading.Thread(target=self.turn_off, daemon=True, name="turn-off").start()
            elif command == "stop":
                if self.busy():
                    self.stop_run()
                    self._note("act", "Parei o pedido.")
            elif core.misheard(text, self.language()):
                self._note("act", f"Não entendi “{text}”.")
                self.bubble.agent(f"Não entendi “{text}”. Diga de novo, ou “desliga” para parar de ouvir.")
            elif self.busy() and core.is_chat(text):
                self.chat(text)  # answered on the side; the request goes on
            elif self.busy():
                self._note("act", "Nova instrução: troquei o pedido em andamento.")
                try:
                    self.redirect(text, self.mode, self.app)
                except core.RequestError as e:
                    self._note("error", str(e))
            else:
                try:
                    self.submit(text, self.mode, self.app)
                except core.RequestError as e:
                    self._note("error", str(e))
            self.on_change()

    def stop(self) -> None:
        mic, self.mic = self.mic, None
        if mic is not None:
            mic.stop()
        if self.on:
            self.on = False
            self.user_active = self.agent_active = False
            self.q.put(None)
            self.bubble.hide()
            self.on_change()

    def listening_in_bar(self) -> bool:
        return self.on and self.mic is not None


class BarActions:
    """The bar's buttons and field (called on the Tk thread: anything slow goes
    to a thread of its own)."""

    def __init__(self, fd: "FreeDive"):
        self.fd = fd

    def submit(self, text: str) -> None:
        threading.Thread(target=self.fd.bar_submit, args=(text,), daemon=True, name="bar-submit").start()

    def mic(self) -> None:
        threading.Thread(target=self.fd.bar_mic, daemon=True, name="bar-mic").start()

    def stop(self) -> None:
        self.fd.stop_run()

    def mode(self) -> None:
        self.fd.bar_next_mode()

    def close(self) -> None:
        threading.Thread(target=self.fd.close_bar, daemon=True, name="bar-close").start()

    def moved(self, spot: str) -> None:
        self.fd.bar_moved(spot)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def message_box(text: str) -> None:
    osapi.message_box(text, TITLE)


class Brain:
    """The FreeDive brain on loopback, started and stopped with the app."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.port = 0
        self.log_path = LOGS / "brain.log"

    def start(self, settings: core.Settings, keys: dict[str, str], accounts: dict[str, str] | None = None) -> None:
        self.stop()
        LOGS.mkdir(parents=True, exist_ok=True)
        RUNS.mkdir(parents=True, exist_ok=True)
        self.port = free_port()
        cmd = core.brain_command(brain_python(), settings, keys, self.port, str(RUNS))
        with open(self.log_path, "w", encoding="utf-8", errors="replace") as log:
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                env=core.brain_env(dict(os.environ), keys, settings, accounts), **osapi.POPEN, cwd=str(DATA),
            )
        osapi.kill_child_with_me(self.proc)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(self.tail() or "o cérebro fechou ao iniciar")
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                    return
            except OSError:
                time.sleep(0.25)
        raise RuntimeError("o cérebro demorou demais para iniciar")

    def tail(self, n: int = 6) -> str:
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        return "\n".join(lines[-n:])

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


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


class FreeDive:
    def __init__(self):
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)  # long-polling windows wait on it
        self.v = 0
        self.talk = {"seq": 0, "active": False, "held": 0.0}  # the hold-to-talk shortcut
        self.first_run = not SETTINGS.exists()
        self.settings = core.load_settings(SETTINGS)
        self.keys = read_keys()
        self.accounts: dict[str, str] = {}
        self.brain = Brain()
        self.brain_state = ("starting", "")
        self.runs: list[Run] = []
        self.run_proc: subprocess.Popen | None = None
        self.stop_asked = False
        self.drive_consent = self.settings.drive_terms  # accepted once, kept
        self.hotkey: osapi.Hotkey | None = None
        self.token = secrets.token_urlsafe(24)
        self.voice = Voice(self.bump)
        self.bubble = Overlay(dark=osapi.system_is_dark() if self.settings.theme == "system"
                              else self.settings.theme == "dark")
        self.bubble.enabled = self.settings.bubble
        self.api_live = Live(self.bump, self.bubble, self.ask)
        self.local_live = LocalLive(self.bump, self.bubble,
                                    transcribe=lambda pcm: self.voice.transcribe(pcm, self.settings, self.keys),
                                    submit=lambda text, mode, app: self.start_run(text, mode, app, from_live=True,
                                                                                  spoken=True),
                                    busy=self.running, stop_run=self.stop_run,
                                    redirect=lambda text, mode, app: self.redirect(text, mode, app, spoken=True))
        self.convo: list[dict] = []  # the conversation going on: each request, what was done, the reply
        self.bar_is_open = False
        self.dismissed = False  # the bar closed by the user: the pointer goes too, until they speak or ask
        self.bar_mode = self.settings.mode if self.settings.mode in core.BAR_MODES else "dry-run"
        self.bar_error = ""
        if osapi.HAS_BAR:
            self.bubble.bar_actions = BarActions(self)
        self.bubble.on_stop = self.stop_run  # the companion's stop button
        self.local_live.turn_off = self.turn_off
        self.local_live.language = lambda: self.settings.language
        self.local_live.chat = self.chat
        self.chat_busy = False
        self.voice_hotkey: osapi.Hotkey | None = None
        self._face: tuple | None = None  # what the companion last showed for listening
        self._engaged: bool | None = None
        self.bubble.spot_fn = core.bar_spot
        self.live = self.api_live  # the one the window sees: switched when Live starts
        env = core.LIVE_PROVIDERS[self.settings.live_provider][1]
        if env and env not in self.keys:  # a realtime model chosen before, without its key: the plan instead
            self.settings.live_provider = core.LOCAL_LIVE
        self.asks: dict[str, dict] = {}  # risk questions waiting for the user
        self.settings.routines = routines.clean(self.settings.routines)
        self.recording: tuple[str, list[str]] | None = None  # "grava a rotina X": its name and the requests so far
        self.routine_running = False
        self._last_request: tuple[str, str, str | None] | None = None  # for "faz de novo"
        self._last_scroll: tuple[int, float] | None = None
        self._numbered: tuple | None = None  # the numbers on screen: (window, controls, when)
        self.update: dict | None = None  # a newer version on GitHub: {"version", "url"}  # the last instant scroll, for "mais um pouco"
        self.reviewed_run: int | None = None  # the request whose review already went on: no second pause
        self.ask_writers: dict[str, object] = {}
        self.port = 0

    # ------------------------------------------------------------ state

    def bump(self) -> None:
        with self.changed:
            self.v += 1
            self.changed.notify_all()
        self.sync_bar()
        self.sync_companion()

    def sync_companion(self) -> None:
        """The Drop is on screen while FreeDive is in use (the bar, listening,
        a request); while it listens and nothing runs, it shows the voice."""
        if not hasattr(self, "_face"):
            return
        live = self.live.running()
        speaking = live and (self.local_live.user_active or self.local_live.agent_active)
        engaged = bool(self.bar_is_open or self.running() or (live and (not self.dismissed or speaking)))
        if engaged != self._engaged:
            self._engaged = engaged
            self.bubble.engaged(engaged)
        face = None
        if live and not self.running():
            ll = self.local_live
            face = (("listening", None) if ll.user_active else ("thinking", "Entendendo")
                    if ll.agent_active else ("idle", ""))
        if face != self._face:
            self._face = face
            if face is not None:
                self.bubble.state(*face)

    def sync_bar(self) -> None:
        """The bar shows what is going on: working or not, the step, the microphone."""
        if not getattr(self, "bar_is_open", False):
            return
        run = self.runs[-1] if self.runs else None
        working = bool(run and run.status == "running")
        status = ""
        if working and run.steps:
            kind, text = run.steps[-1]
            status = text if kind in ("act", "look") else ""
        ll = self.local_live
        mic = ("off" if not ll.listening_in_bar() else "transcribing" if ll.agent_active
               else "hearing" if ll.user_active else "on")
        self.bubble.bar_state(working=working, status=status, mic=mic, mode=core.BAR_MODES[self.bar_mode],
                              pos=self.settings.bar_pos, error=self.bar_error)

    def wait_change(self, since: int, timeout: float = 20.0) -> None:
        """Hold a window's poll until something changed (or `timeout`)."""
        with self.changed:
            self.changed.wait_for(lambda: self.v != since, timeout)

    def running(self) -> bool:
        return any(r.status == "running" for r in self.runs)

    def state(self) -> dict:
        with self.lock:
            p = core.PROVIDERS[self.settings.provider]
            return {
                "v": self.v,
                "brain": {"state": self.brain_state[0], "message": self.brain_state[1]},
                "running": self.running(),
                "drive_consent": self.drive_consent,
                "update": self.update, "update_check": self.settings.update_check,
                "asks": [a for a in self.asks.values() if a["deadline"] > time.time()],
                "talk": dict(self.talk),
                "voice": self.voice.status(self.settings, self.keys),
                "live": self.live.info(),
                "live_providers": [{"id": k, "label": v[0], "key_env": v[1], "key_saved": not v[1] or v[1] in self.keys}
                                   for k, v in core.LIVE_PROVIDERS.items()],
                "model_label": core.model_label(self.settings),
                "settings": {k: getattr(self.settings, k) for k in ("provider", "model", "mode", "language", "hotkey", "voice_hotkey", "seconds", "theme", "effort",
                                                        "bubble", "action_speed", "fast_steps", "shield", "plan_fallback")},
                "history": self.settings.history,
                "memory": {"on": self.settings.memory_on, "notes": list(self.settings.memory_notes),
                           "recent": len(self.settings.history)},
                "hotkey_error": self.hotkey.error if self.hotkey else None,
                "providers": [
                    {"id": k, "label": q.label, "hint": q.hint, "default_model": q.default_model.split(":", 1)[1],
                     "models": list(q.models), "effort": bool(q.effort_env),
                     "key_env": q.key_env, "key_saved": bool(q.key_env and q.key_env in self.keys),
                     "account": self._account_badge(k)}
                    for k, q in core.PROVIDERS.items()
                ],
                "families": [{"id": f.id, "label": f.label, "cli": f.cli, "api": f.api} for f in core.FAMILIES],
                "runs": [dataclasses.asdict(r) for r in self.runs[-20:]],
                # Development only: the companion's last drawing error, to test it.
                **({"dev_convo": self.convo[-2:], "dev_bar_open": self.bar_is_open, "dev_chat_busy": self.chat_busy}
                   if os.environ.get("FREEDIVE_DEV") == "1" else {}),
                **({"companion_error": getattr(self.bubble.companion, "last_error", "")[-800:]}
                   if os.environ.get("FREEDIVE_DEV") == "1" and self.bubble.companion is not None else {}),
            }

    def _account_badge(self, provider: str) -> str | None:
        """What the settings sheet says about a sign-in: None for key and local providers."""
        cli = core.account_of(provider)
        if cli is None:
            return None
        return {"signed-in": "conectado", "signed-out": "não logado", "missing": "não instalado"}.get(
            self.accounts.get(cli, ""), "verificando" if not self.accounts else "não confirmado")

    # ------------------------------------------------------------ brain

    def check_update(self, force: bool = False) -> None:
        """Once a day, when the user agreed: is there a newer FreeDive on GitHub?
        Only GitHub's public releases page is asked; nothing about the PC is sent
        but the request itself. Nothing is downloaded: the window offers the link."""
        s = self.settings
        if s.update_check != "on" or (not force and time.time() - s.update_checked < core.UPDATE_EVERY):
            return

        def go():
            import importlib.metadata
            import urllib.request

            try:
                req = urllib.request.Request(core.RELEASES_API, headers={"User-Agent": "FreeDive-update-check",
                                                                         "Accept": "application/vnd.github+json"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    tag = str(json.loads(r.read(200_000)).get("tag_name") or "")
                current = importlib.metadata.version("freedive")
            except Exception:  # noqa: BLE001 - offline, blocked or no brain: try again tomorrow
                return
            with self.lock:
                s.update_checked = time.time()
                core.save_settings(SETTINGS, s)
                self.update = {"version": tag.lstrip("vV"), "current": current, "url": core.RELEASES_PAGE} \
                    if tag and core.newer(tag, current) else None
            self.bump()

        threading.Thread(target=go, daemon=True, name="update-check").start()

    def boot(self) -> None:
        """Find the signed-in CLIs, pick a first-run provider, then start the brain."""
        self.brain_state = ("starting", "Procurando as IAs deste PC")
        self.bump()

        self.check_update()
        threading.Thread(target=self._scheduler, daemon=True, name="scheduler").start()

        def go():
            self.accounts = detect_accounts()
            if self.first_run:
                with self.lock:
                    self.settings.provider = core.default_provider(self.accounts, self.keys)
                    core.save_settings(SETTINGS, self.settings)
            self.restart_brain()

        threading.Thread(target=go, daemon=True).start()

    def restart_brain(self) -> None:
        if problem := core.account_problem(self.settings.provider, self.accounts):
            self.brain.stop()
            self.brain_state = ("nokey", problem)
            self.bump()
            return
        if env := core.missing_key(self.settings, self.keys):
            self.brain.stop()
            label = core.PROVIDERS[self.settings.provider].label
            self.brain_state = ("nokey", f"Cole a chave {env} de {label} nas Configurações (engrenagem), ou escolha Demonstração.")
            self.bump()
            return
        self.brain_state = ("starting", "")
        self.bump()

        def go():
            try:
                self.brain.start(self.settings, self.keys, self.accounts)
                self.brain_state = ("ready", "")
            except Exception as e:  # noqa: BLE001 - shown to the user
                self.brain_state = ("error", f"O cérebro não iniciou: {e}")
            self.bump()

        threading.Thread(target=go, daemon=True).start()

    # ------------------------------------------------------------ runs

    def start_run(self, text: str, mode: str, app: str | None, from_live: bool = False,
                  spoken: bool = False) -> None:
        with self.lock:
            if self.running():
                raise core.RequestError("Espere o pedido atual terminar, ou pare com Esc duas vezes.")
            if self.live.running() and not from_live:
                raise core.RequestError("O ao vivo está ligado: é só falar. Desligue-o para pedir por texto.")
            rc = routines.parse(text)
            act = instant.match(text) if mode in ("drive", "dry-run") and rc is None else None
        if rc is not None and self._routine_command(rc, text, mode, app):
            return
        if self.recording is not None and not self.routine_running:
            self.recording[1].append(" ".join(text.split())[:routines.MAX_STEP_CHARS])
        if not self.routine_running:
            self._last_request = (text, mode, app)
        if act is not None and self._instant(act, text, mode):
            return
        with self.lock:
            if self.running():
                raise core.RequestError("Espere o pedido atual terminar, ou pare com Esc duas vezes.")
            if self.brain_state[0] != "ready" or not self.brain.alive():
                raise core.RequestError("O FreeDive ainda não está pronto. Veja as Configurações.")
            if (note := core.remember_request(text)) is not None:
                # "lembra que ..." is a note for the memory, not a task: kept now, no model.
                note = self.settings.add_note(note)
                self.settings.memory_on = True
                core.save_settings(SETTINGS, self.settings)
                run = Run(id=len(self.runs) + 1, text=" ".join(text.split()), mode=mode, app=app, status="done",
                          title="Anotado", steps=[["say", f"Vou lembrar: {note}"]])
                self.runs.append(run)
                self.bubble.agent(f"Vou lembrar: {note}")
                self.bump()
                return
            if app and app not in core.apps_for_picker(osapi.visible_app_executables()):
                raise core.RequestError(f"Não achei uma janela aberta de {app}.")
            memory = core.memory_text(self.settings, skip=" ".join(text.split()),
                                      conversation=core.conversation_text(self.convo, time.time()), spoken=spoken)
            memory_file = None
            if memory:
                MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
                MEMORY_FILE.write_text(memory, encoding="utf-8")
                memory_file = str(MEMORY_FILE)
            cmd = core.client_command(str(CLIENT), self.brain.port, text, mode, app, self.settings.seconds,
                                      drive_consent=self.drive_consent, memory_file=memory_file)
            if not CLIENT.exists():
                raise core.RequestError("Não achei o cliente do FreeDive. Rode o instalador de novo.")
            run = Run(id=len(self.runs) + 1, text=" ".join(text.split()), mode=mode, app=app)
            self.runs.append(run)
            self.settings.mode = mode
            self.settings.remember(run.text)
            core.save_settings(SETTINGS, self.settings)
            self.stop_asked = False
            self.dismissed = False
        self.bubble.clear_ink()  # a new request starts with a clean screen
        self.bubble.clear_reply()
        self._face = None
        self.bubble.state("thinking")
        if self.bar_is_open:
            self.bubble.bar_give_back()  # the agent's keys go to the app, not the bar
        else:
            # Asked in the window: the window steps aside and the bar shows the
            # request, its steps and the reply (as Skydive's panel does).
            self.open_bar(osapi.find_app_window(TITLE) or osapi.foreground(), focus=False)
        self.bubble.user(run.text)
        if mode == "drive":
            self.bubble.agent("Tire a mão do mouse e do teclado: vou usar a tela. Esc duas vezes para parar.")
        self.bump()
        if mode in ("drive", "background"):
            run.shot = str(time.time_ns())
            threading.Thread(target=self._shoot, args=(run, "before"), daemon=True, name="shot").start()
        threading.Thread(target=self._work, args=(run, cmd), daemon=True).start()

    def _note(self, text: str, reply: str, title: str = "Rotina") -> None:
        """A request FreeDive answered itself (routines): in the history and the bar."""
        with self.lock:
            self.runs.append(Run(id=len(self.runs) + 1, text=" ".join(text.split()), mode=self.settings.mode, app=None,
                                 status="done", title=title, steps=[["say", reply]]))
        self.bubble.user(" ".join(text.split()))
        self.bubble.agent(reply)
        self.bubble.state("done")
        self.bump()

    def _routine_command(self, rc: "routines.Command", text: str, mode: str, app: str | None) -> bool:
        """Record, save, run, list or delete a routine; repeat the last request.
        False when it is not one after all (a routine not found: the model takes it)."""
        saved = self.settings.routines
        if rc.kind == "record":
            self.recording = (rc.name, [])
            self._note(text, f"Gravando a rotina “{rc.name}”. Faça os pedidos; diga “para de gravar” no fim.")
        elif rc.kind == "stop":
            if self.recording is None:
                self._note(text, "Nenhuma rotina está sendo gravada.")
                return True
            name, steps = self.recording
            self.recording = None
            if not steps:
                self._note(text, f"A rotina “{name}” ficou vazia; não salvei.")
                return True
            self._save_routine(name, steps)
            self._note(text, f"Rotina “{name}” salva com {len(steps)} passo{'s' if len(steps) != 1 else ''}. "
                             f"Diga “roda a rotina {name}” para repetir.")
        elif rc.kind == "define":
            self._save_routine(rc.name, list(rc.steps))
            self._note(text, f"Rotina “{rc.name}” salva: " + "; ".join(rc.steps) + ".")
        elif rc.kind == "list":
            self._note(text, ("Suas rotinas: " + "; ".join(f"{n} ({len(v)} passos)" for n, v in saved.items()) + ".")
                       if saved else "Você ainda não tem rotinas. Diga “grava a rotina” e um nome para começar.")
        elif rc.kind == "delete":
            if rc.name not in saved:
                self._note(text, f"Não achei a rotina “{rc.name}”.")
                return True
            with self.lock:
                del saved[rc.name]
                core.save_settings(SETTINGS, self.settings)
            self._note(text, f"Rotina “{rc.name}” apagada.")
        elif rc.kind == "again":
            if not self._last_request:
                self._note(text, "Ainda não há um pedido para repetir.")
                return True
            last, last_mode, last_app = self._last_request
            self.start_run(last, last_mode, last_app, from_live=True)
        elif rc.kind == "schedule":
            if rc.name not in saved:
                self._note(text, f"Não achei a rotina “{rc.name}”. Crie antes: “grava a rotina {rc.name}”.")
                return True
            if mode == "drive" and not self.drive_consent:
                raise core.RequestError("Aceite os termos do Tela toda na janela do FreeDive primeiro.")
            with self.lock:
                self.settings.schedules[rc.name] = {"at": rc.at, "days": list(rc.days), "mode": mode}
                core.save_settings(SETTINGS, self.settings)
            when = "todo dia" if len(rc.days) == 7 else "de segunda a sexta" if rc.days == (0, 1, 2, 3, 4) else \
                ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"][rc.days[0]] if len(rc.days) == 1 \
                else "nos dias escolhidos"
            self._note(text, f"Rotina “{rc.name}” agendada: {when} às {rc.at}, no modo {({'dry-run': 'Simulação', 'background': 'No app', 'drive': 'Tela toda', 'guide': 'Guia'}).get(mode, mode)}, "
                             f"enquanto o FreeDive estiver aberto.")
        elif rc.kind == "unschedule":
            with self.lock:
                had = self.settings.schedules.pop(rc.name, None)
                core.save_settings(SETTINGS, self.settings)
            self._note(text, f"Rotina “{rc.name}” sem horário agora." if had else f"A rotina “{rc.name}” não tinha horário.")
        elif rc.kind == "run":
            if rc.name not in saved:
                return False
            steps = list(saved[rc.name])
            self._last_request = (text, mode, app)  # "faz de novo" runs the routine again
            self.routine_running = True
            threading.Thread(target=self._run_routine, args=(rc.name, steps, mode, app), daemon=True,
                             name="routine").start()
        return True

    def _scheduler(self) -> None:
        """Runs the routines whose time has come (routines.due), while FreeDive is open."""
        import datetime

        last: dict[str, str] = {}
        while True:
            time.sleep(15)
            try:
                now = datetime.datetime.now()
                for name in routines.due(self.settings.schedules, now, last):
                    last[name] = now.strftime("%Y-%m-%d %H:%M")
                    sch = self.settings.schedules[name]
                    steps = list(self.settings.routines.get(name, []))
                    mode = sch.get("mode", "dry-run")
                    if not steps or self.running() or self.routine_running:
                        continue  # nothing to run, or busy: the next time it comes round
                    if mode == "drive" and not self.drive_consent:
                        mode = "dry-run"
                    self.routine_running = True
                    self._note(f"rotina {name} (agendada)", f"Começando a rotina “{name}” das {sch['at']}.")
                    threading.Thread(target=self._run_routine, args=(name, steps, mode, None), daemon=True,
                                     name="routine-scheduled").start()
            except Exception:  # noqa: BLE001 - a bad entry never stops the clock
                continue

    def _save_routine(self, name: str, steps: list[str]) -> None:
        with self.lock:
            if name not in self.settings.routines and len(self.settings.routines) >= routines.MAX_ROUTINES:
                raise core.RequestError(f"Já são {routines.MAX_ROUTINES} rotinas: apague uma antes.")
            self.settings.routines[name] = steps[:routines.MAX_STEPS]
            core.save_settings(SETTINGS, self.settings)

    def _run_routine(self, name: str, steps: list[str], mode: str, app: str | None) -> None:
        """Each step in order: instant ones at once, the others through the model;
        a step that does not finish stops the routine."""
        try:
            for i, step in enumerate(steps, 1):
                self.bubble.state("working", f"Rotina {name}: passo {i} de {len(steps)}")
                before = len(self.runs)
                try:
                    self.start_run(step, mode, app, from_live=True)
                except core.RequestError as e:
                    self._note(step, f"A rotina “{name}” parou no passo {i}: {e}")
                    return
                end = time.monotonic() + max(30, self.settings.seconds)
                while self.running() and time.monotonic() < end:
                    time.sleep(0.2)
                last = self.runs[-1] if len(self.runs) > before else None
                if last is None or last.status not in ("done",):
                    self._note(step, f"A rotina “{name}” parou no passo {i}: {last.title if last else 'não começou'}.")
                    return
            self._note(f"rotina {name}", f"Rotina “{name}” feita: {len(steps)} passo{'s' if len(steps) != 1 else ''}.")
        finally:
            self.routine_running = False

    def _numbers(self, act: "instant.Action", text: str, mode: str) -> bool:
        """\"mostra os números\", \"clica no 2\", \"esconde os números\" (numbered.py). The
        numbers are shown in any mode; a click only in Tela toda, and never on
        a control that sends, deletes or pays. False: not here (the model takes it)."""
        if not osapi.can_number():
            return False
        do = act.extra.get("do")
        if do == "hide":
            self._numbered = None
            self.bubble.badges([])
            self._note(text, "Números escondidos.", title="Na hora")
            return True
        if do == "show":
            if self.bar_is_open:
                self.bubble.bar_give_back()
            main = osapi.find_app_window(TITLE)
            if main and osapi.foreground() == main:
                osapi.minimize(main)
            time.sleep(0.15)
            hwnd = osapi.foreground()
            items = numbered.pick(osapi.read_controls(hwnd)) if hwnd else []
            if not items:
                self._note(text, "Não consegui ler os botões desta janela. Peça em palavras o que quer clicar.", title="Na hora")
                return True
            self._numbered = (hwnd, items, time.monotonic())
            self.bubble.badges([(i["n"], i["x"], i["y"]) for i in items])
            self._note(text, f"{len(items)} números na tela. Diga “clica no” e o número.", title="Na hora")
            return True
        n = act.extra.get("n")
        got = self._numbered
        if not got or time.monotonic() - got[2] > numbered.KEEP_S:
            self._note(text, "Diga “mostra os números” primeiro.", title="Na hora")
            return True
        hwnd, items, _ = got
        it = next((i for i in items if i["n"] == n), None)
        if it is None:
            self._note(text, f"Não há o número {n} agora.", title="Na hora")
            return True
        name = it.get("name") or it.get("role") or ""
        if numbered.risky(name):
            self._note(text, f"O {n} é “{name}”: esse eu não clico por número. Clique você, ou peça em palavras.",
                       title="Na hora")
            return True
        if mode != "drive":
            self._note(text, f"Simulação: eu clicaria no {n} ({name}). Nada foi tocado.", title="Simulação")
            return True
        if osapi.foreground() != hwnd:
            self._note(text, "A janela mudou: diga “mostra os números” de novo.", title="Na hora")
            return True
        try:
            osapi.click(*numbered.center(it))
        except OSError:
            return False
        self._numbered = None
        self.bubble.badges([])
        self._note(text, f"Cliquei no {n}: {name}." if name else f"Cliquei no {n}.", title="Feito na hora")
        return True

    def _instant(self, act: "instant.Action", text: str, mode: str) -> bool:
        """A short, safe request done at once, with no model (instant.py): in
        Tela toda it acts on the window in front; in Simulação it only says what
        it would do. False when it cannot here (the model takes the request)."""
        if act.kind == "again":
            last = self._last_scroll
            if not last or time.monotonic() - last[1] > instant.MORE_SECONDS:
                return False
            act = instant.Action("scroll", "Mais um pouco", notches=instant.SCROLL_SMALL * (1 if last[0] > 0 else -1))
        if act.kind == "numbers":
            return self._numbers(act, text, mode)
        if mode == "drive":
            if act.kind in ("keys", "scroll") and not osapi.can_instant():
                return False
            # Keys go to the app the user was in, not to FreeDive's own bar or window.
            if self.bar_is_open:
                self.bubble.bar_give_back()
            main = osapi.find_app_window(TITLE)
            if main and osapi.foreground() == main:
                osapi.minimize(main)
            time.sleep(0.12)
            try:
                if act.kind == "keys":
                    osapi.send_combo(act.keys)
                elif act.kind == "scroll":
                    osapi.wheel(act.notches)
                elif not osapi.open_target(act.target):
                    return False
            except (OSError, ValueError):
                return False
            if act.kind == "scroll":
                self._last_scroll = (act.notches, time.monotonic())
            reply = act.label
        else:
            reply = f"Simulação: eu faria isto: {act.label.lower()}. Nada foi tocado."
        with self.lock:
            run = Run(id=len(self.runs) + 1, text=" ".join(text.split()), mode=mode, app=None, status="done",
                      title="Feito na hora" if mode == "drive" else "Simulação",
                      steps=[["act", act.label], ["say", reply]])
            self.runs.append(run)
            self.settings.remember(run.text)
            core.save_settings(SETTINGS, self.settings)
            if (turn := core.turn_of(run.text, run.steps, run.status)) is not None:
                self.convo = (self.convo + [dict(turn, at=time.time())])[-12:]
        self.bubble.user(run.text)
        self.bubble.agent(reply)
        self.bubble.state("done")
        self.bump()
        return True

    def _work(self, run: Run, cmd: list[str]) -> None:
        started = time.time()
        before = {p.name for p in RUNS.glob("*.jsonl")}
        out: list[str] = []
        err: list[str] = []
        asking = "--ask-confirm" in cmd
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    stdin=subprocess.PIPE if asking else subprocess.DEVNULL,
                                    env=core.client_env(dict(os.environ), run.mode, self.settings.action_speed),
                                    **osapi.POPEN)
        except OSError as e:
            self._finish(run, core.Outcome(False, [], 0, [], False, str(e)))
            return
        osapi.kill_child_with_me(proc)
        self.run_proc = proc
        stdin_lock = threading.Lock()

        def answer_to_run(data: bytes) -> None:
            with stdin_lock:
                try:
                    proc.stdin.write(data)
                    proc.stdin.flush()
                except (OSError, AttributeError, ValueError):
                    raise core.RequestError("O pedido já terminou.") from None

        def read_out():
            for raw in proc.stdout:
                line = raw.decode("utf-8", "replace")
                out.append(line)
                parsed = core.parse_live_line(line)
                if parsed and parsed[0] == "ink":
                    self.bubble.ink(parsed[1])
                elif parsed and parsed[0] == "cursor" and (c := core.check_cursor(parsed[1])):
                    self.bubble.cursor(c["at"][0], c["at"][1], c["press"], c["ms"])
                elif parsed and parsed[0] == "ask":
                    d = parsed[1]
                    self.ask(str(d.get("id")), str(d.get("summary")), float(d.get("countdown_s") or 60), answer_to_run)

        readers = [threading.Thread(target=read_out, daemon=True),
                   threading.Thread(target=lambda: err.extend(r.decode("utf-8", "replace") for r in proc.stderr),
                                    daemon=True)]
        for t in readers:
            t.start()
        # Out of the way while it looks at the screen and acts.
        time.sleep(0.3)
        if hwnd := osapi.find_app_window(TITLE):
            osapi.minimize(hwnd)
        log, offset = None, 0
        clocks: dict = {}
        while True:
            finished = proc.poll() is not None
            if log is None:
                fresh = [p for p in RUNS.glob("*.jsonl") if p.name not in before and p.stat().st_mtime >= started - 2]
                log = max(fresh, key=lambda p: p.stat().st_mtime) if fresh else None
            if log is not None:
                events, offset = core.read_new_events(log, offset)
                core.add_timings(clocks, events)
                if steps := core.steps_from_events(events):
                    with self.lock:
                        run.steps.extend(list(s) for s in steps)
                    for kind, text in steps:
                        if core.is_ignored(text):
                            continue
                        if kind == "say":
                            self.bubble.agent(text)
                        elif kind == "act":
                            self.bubble.state("working", text)
                        elif kind == "error":
                            self.bubble.state("error", text)
                    self.bump()
            if finished:
                break
            time.sleep(0.2)
        for t in readers:
            t.join(2)
        if proc.stdin:
            try:
                proc.stdin.close()
            except OSError:
                pass
        with self.lock:  # questions of this run can no longer be answered
            for k in [k for k, w in self.ask_writers.items() if w is answer_to_run]:
                self.asks.pop(k, None)
                self.ask_writers.pop(k, None)
        self.run_proc = None
        with self.lock:
            run.timings = core.timing_summary(clocks, time.monotonic() - run.started)
        try:  # the last request's full client output, to find out what went wrong
            LOGS.mkdir(parents=True, exist_ok=True)
            (LOGS / "last-run.txt").write_text(
                f"{run.mode} {run.app or ''}: {run.text}\nexit {proc.returncode}\n--- stdout\n{''.join(out)}"
                f"--- stderr\n{''.join(err)}", encoding="utf-8")
        except OSError:
            pass
        self._finish(run, core.parse_client("".join(out), "".join(err), proc.returncode))

    def _shoot(self, run: Run, which: str, delay: float = 0.0) -> None:
        """The screen as it is, kept on this PC only (data/history), for the
        history's before and after. FreeDive's own bar and pointer are left out
        of every capture. The newest HISTORY_KEEP requests keep theirs."""
        if delay:
            time.sleep(delay)
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=True)
            img.thumbnail((1600, 1600))
            HISTORY.mkdir(parents=True, exist_ok=True)
            img.convert("RGB").save(HISTORY / f"{run.shot}-{which}.jpg", quality=70)
            old = sorted(HISTORY.glob("*.jpg"))
            for f in old[: max(0, len(old) - 2 * HISTORY_KEEP)]:
                f.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001 - a picture missing never stops a request
            return
        with self.lock:
            run.shots.append(which)
        self.bump()

    def _finish(self, run: Run, o: core.Outcome) -> None:
        with self.lock:
            if not any(s[0] == "say" for s in run.steps):
                run.steps.extend(["say", s] for s in o.said)
            if o.stopped or self.stop_asked:
                run.status, run.title = "stopped", "Parado"
            elif o.ok:
                run.status = "done"
                run.title = "Plano pronto, nada foi clicado" if run.mode == "dry-run" else "Pronto"
            else:
                run.status, run.title = "error", "Não terminou"
            parts = []
            if o.done:
                parts.append(f"{o.done} passo{'s' if o.done != 1 else ''}")
            if o.failed:
                parts.append(f"{len(o.failed)} recusado{'s' if len(o.failed) != 1 else ''}: {', '.join(o.failed[:3])}")
            if o.error and run.status != "stopped":
                parts.append(o.error)
            run.detail = " · ".join(parts)
            if any("interrupted by the user" in f for f in o.failed):
                # The takeover guard: the user's own mouse or keys stop Tela toda at once.
                run.status, run.title = "stopped", "Parei porque você mexeu no mouse ou no teclado"
                run.detail = "No modo Tela toda, não toque em nada enquanto ele trabalha (Esc duas vezes para parar)."
            turn = core.turn_of(run.text, run.steps, run.status)
            if turn is None:  # not meant for FreeDive (talk in the room): as if never heard
                self.runs.remove(run)
                if run.text in self.settings.history:
                    self.settings.history.remove(run.text)
                    core.save_settings(SETTINGS, self.settings)
            else:
                self.convo = (self.convo + [dict(turn, at=time.time())])[-12:]
        self.bump()
        self._face = None
        if run.shot:
            threading.Thread(target=self._shoot, args=(run, "after", 0.6), daemon=True, name="shot").start()
        if turn is None:
            self.bubble.hide()
            self.bubble.state("idle", "")
            self.sync_companion()
            return
        reply = turn["reply"] if run.status == "done" else ""
        if run.status == "done":
            self.bubble.state("done")
        elif run.status == "error":
            self.bubble.state("error", run.detail or run.title)
        else:
            self.bubble.state("idle", "")
        self.bubble.agent(reply or run.title + (f" · {run.detail}" if run.detail else ""))
        self.sync_companion()
        # The reply stays in the bar; the window does not pop back up.

    def ask(self, confirm_id: str, summary: str, seconds: float, writer) -> None:
        """A risk question from a running client: shown in the window, which
        comes forward, and in the bubble. The answer goes back with `writer`."""
        raw = summary
        if (d := core.describe_command(summary)) is not None:
            summary = d[1]
        if not core.is_sensitive(raw) and osapi.can_watch_input():
            # Sending, deleting: a short pause to review, as Skydive does. The
            # user cancels by touching the mouse or keyboard; otherwise it goes on.
            # One pause per request: once it went on, the next steps go at once.
            if self.reviewed_run is not None and self.reviewed_run == self._run_id():
                try:
                    writer(core.frame_answer(confirm_id, True))
                except core.RequestError:
                    pass
                return
            threading.Thread(target=self._review, args=(confirm_id, summary, writer), daemon=True,
                             name="review").start()
            return
        with self.lock:
            self.asks[confirm_id] = {"id": confirm_id, "summary": summary,
                                     "deadline": time.time() + max(5.0, min(seconds, 120.0))}
            self.ask_writers[confirm_id] = writer
        self.bubble.state("waiting", "Esperando você")
        self.bubble.agent(f"Posso fazer isto? {summary} (responda na janela do FreeDive)")
        if hwnd := osapi.find_app_window(TITLE):
            osapi.restore_quietly(hwnd)
        self.bump()

    def _run_id(self) -> int | None:
        with self.lock:
            return self.runs[-1].id if self.runs and self.runs[-1].status == "running" else None

    def _note_step(self, kind: str, text: str) -> None:
        with self.lock:
            if self.runs and self.runs[-1].status == "running":
                self.runs[-1].steps.append([kind, text])
        self.bump()

    def _review(self, confirm_id: str, summary: str, writer) -> None:
        watch = osapi.InputWatch()
        end = time.monotonic() + core.REVIEW_SECONDS
        self._note_step("look", f"Revisando antes de fazer: {summary}")
        approved = True
        self.bubble.ask(summary, core.REVIEW_SECONDS)
        while end - time.monotonic() > 0:
            if watch.moved():
                approved = False
                break
            time.sleep(0.1)
        try:
            writer(core.frame_answer(confirm_id, approved))
        except core.RequestError:
            self.bubble.end_ask()
            return  # the request already ended
        self.bubble.end_ask()
        if approved:
            self.reviewed_run = self._run_id()
        else:
            self.bubble.agent("Cancelado: você assumiu o controle.")
        self._note_step("act" if approved else "error",
                        "Revisado, seguiu" if approved else "Cancelado por você durante a revisão")

    def answer(self, confirm_id: str, approved: bool) -> None:
        with self.lock:
            ask = self.asks.pop(confirm_id, None)
            writer = self.ask_writers.pop(confirm_id, None)
        if ask is None or writer is None:
            raise core.RequestError("Essa pergunta já expirou.")
        writer(core.frame_answer(confirm_id, approved))
        self.bubble.state("working" if approved else "idle", None if approved else "")
        self.bubble.agent("Pode fazer." if approved else "Não vou fazer.")
        self.bump()
        # A request steps aside again so the agent works in the app it was in.
        if self.running() and not self.live.running() and (hwnd := osapi.find_app_window(TITLE)):
            osapi.minimize(hwnd)

    def start_live(self, mode: str, app: str | None) -> None:
        with self.lock:
            if self.running():
                raise core.RequestError("Espere o pedido atual terminar antes de ligar o ao vivo.")
            if self.brain_state[0] != "ready" or not self.brain.alive():
                raise core.RequestError("O FreeDive ainda não está pronto. Veja as Configurações.")
            # Development only: FREEDIVE_DEV=1 and FREEDIVE_LIVE_FAKE=1 run the scripted
            # fake:fixture model, so Live can be tested without a key.
            fake = os.environ.get("FREEDIVE_DEV") == "1" and os.environ.get("FREEDIVE_LIVE_FAKE") == "1"
            provider = "fake:fixture" if fake else self.settings.live_provider
            if provider == core.LOCAL_LIVE:
                if not (v := self.voice.status(self.settings, self.keys))["ready"]:
                    raise core.RequestError("O ao vivo pela assinatura usa a voz do PC. " + v["problem"])
                if why := core.account_problem(self.settings.provider, self.accounts):
                    raise core.RequestError(why)
                if mode == "background" and not app:
                    raise core.RequestError("No modo No app, escolha o app em que o FreeDive pode agir.")
                if mode == "drive" and not self.drive_consent:
                    raise core.ConsentNeeded("Permita o modo Tela toda primeiro.")
                if app and app not in core.apps_for_picker(osapi.visible_app_executables()):
                    raise core.RequestError(f"Não achei uma janela aberta de {app}.")
                self.api_live.stop()
                self.live = self.local_live
                model = core.model_label(self.settings)  # start() below also stops the bar's microphone
                self.local_live.start(f"{core.LIVE_PROVIDERS[provider][0]} · {model}", mode, app)
                threading.Thread(target=self.voice.warm, args=(self.settings,), daemon=True).start()
                return
            self.local_live.stop()
            self.live = self.api_live
            if not fake and (why := core.live_problem(self.settings, self.keys)):
                raise core.RequestError(why)
            if app and app not in core.apps_for_picker(osapi.visible_app_executables()):
                raise core.RequestError(f"Não achei uma janela aberta de {app}.")
            cmd = core.live_command(str(CLIENT), self.brain.port, provider, mode, app,
                                    drive_consent=self.drive_consent, allow_fake=fake)
            label = "Teste (sem modelo)" if fake else core.LIVE_PROVIDERS[provider][0]
            self.live.start(cmd, label, mode, app)

    # ------------------------------------------------------------ the bar

    def toggle_bar(self, prev: int) -> None:
        if not osapi.HAS_BAR:
            # Linux has no floating bar: the shortcut brings FreeDive's window up
            # (or puts it away) where the desktop allows it, and listens where not.
            if not osapi.focus_app(TITLE):
                self.voice_toggle(prev)
            return
        if self.bar_is_open:
            self.close_bar()
        else:
            self.open_bar(prev)

    def open_bar(self, prev: int, focus: bool = True) -> None:
        """The bar at the top. `prev` is the app the user was in: the agent's
        keys go back there. FreeDive's own window is never that app: it steps
        aside (minimized) and the app under it is the one. `focus=False`: a
        request that runs shows the bar, without the keyboard or the mic."""
        main = osapi.find_app_window(TITLE)
        if main and prev == main:
            osapi.minimize(main)
            time.sleep(0.15)  # Windows hands the foreground to the app under it
            prev = osapi.foreground()
            if prev == main:
                prev = 0
        self.bar_is_open, self.bar_error, self.dismissed = True, "", False
        self.bubble.bar_open(prev, focus)
        self.sync_bar()
        if focus and self.settings.bar_voice and not self.live.running():
            try:
                self._bar_listen()
            except core.RequestError as e:
                self.bar_error = str(e)
        self.bump()

    def close_bar(self) -> None:
        """X or the shortcut again: the bar goes, and stops listening. A
        request that runs goes on (Stop, or Esc twice, stops it)."""
        self.bar_is_open, self.dismissed = False, True
        if self.local_live.listening_in_bar():
            self.local_live.stop()
        self.bubble.bar_close()
        self.bump()

    def _bar_listen(self) -> None:
        with self.lock:
            if self.brain_state[0] != "ready" or not self.brain.alive():
                raise core.RequestError("O FreeDive ainda não está pronto.")
            if not (v := self.voice.status(self.settings, self.keys))["ready"]:
                raise core.RequestError("Para falar, ative a voz nas Configurações. " + v["problem"])
            if self.bar_mode == "drive" and not self.drive_consent:
                raise core.RequestError("Aceite os termos do Tela toda na janela do FreeDive primeiro.")
            self.api_live.stop()
            self.live = self.local_live
            label = f"{core.LIVE_PROVIDERS[core.LOCAL_LIVE][0]} · {core.model_label(self.settings)}"
            self.local_live.start(label, self.bar_mode, None, mic=True)
        threading.Thread(target=self.voice.warm, args=(self.settings,), daemon=True).start()

    def bar_mic(self) -> None:
        """The microphone button (or Ctrl+D): listening on or off."""
        self.bar_error = ""
        if self.local_live.listening_in_bar():
            self.local_live.stop()
            self.settings.bar_voice = False
        else:
            try:
                self._bar_listen()
                self.settings.bar_voice = True
            except core.RequestError as e:
                self.bar_error = str(e)
        with self.lock:
            core.save_settings(SETTINGS, self.settings)
        self.bump()

    def bar_next_mode(self) -> None:
        mode = core.next_bar_mode(self.bar_mode)
        if mode == "drive" and not self.drive_consent:
            mode = core.next_bar_mode(mode)
            self.bar_error = "Tela toda: aceite os termos na janela do FreeDive para usar."
        else:
            self.bar_error = ""
        self.bar_mode = mode
        self.local_live.mode = mode
        self.set_mode(mode)
        self.bump()

    def bar_moved(self, spot: str) -> None:
        with self.lock:
            self.settings.bar_pos = spot
            core.save_settings(SETTINGS, self.settings)
        self.bump()

    def bar_submit(self, text: str) -> None:
        self.bar_error = ""
        command = core.voice_command(text)
        if command == "off":
            self.turn_off()
            return
        if command == "stop":
            self.stop_run()
            return
        try:
            if self.running() and core.is_chat(text):
                self.chat(text)
            elif self.running():
                self.redirect(text, self.bar_mode, None)
            else:
                self.start_run(text, self.bar_mode, None, from_live=True)
        except core.ConsentNeeded:
            self.bar_error = "Aceite os termos do Tela toda na janela do FreeDive primeiro."
        except core.RequestError as e:
            self.bar_error = str(e)
        self.bump()

    def turn_off(self) -> None:
        """"Desliga": the request stops, the microphone stops, the bar closes."""
        self.stop_run()
        if self.local_live.on:
            self.local_live.stop()
        if self.live.running():
            self.live.stop()
        self.settings.bar_voice = False
        with self.lock:
            core.save_settings(SETTINGS, self.settings)
        self.close_bar()
        self.bubble.agent("Desligado. Ctrl+Espaço abre a barra; Ctrl+Shift+Espaço liga a voz.")

    def chat(self, text: str) -> None:
        """A question or a remark while a request runs ("o que você acha?"):
        answered in words, on the side, by a second session that only looks
        (dry run), knowing the request and its steps. The request goes on."""
        if self.chat_busy:
            self.bubble.agent("Ainda pensando na sua pergunta anterior…")
            return
        self.chat_busy = True
        threading.Thread(target=self._chat_work, args=(text,), daemon=True, name="chat").start()

    def _chat_work(self, text: str) -> None:
        import re

        try:
            self.bubble.user(text)
            self.bubble.agent("Pensando na sua pergunta…")
            self.bump()
            run = self.runs[-1] if self.runs else None
            doing = ""
            if run is not None and run.status == "running":
                acts = [t for k, t in run.steps if k == "act"][-6:]
                doing = (f"Tarefa em andamento (siga sem interromper): {run.text}\n"
                         + (f"Passos até agora: {'; '.join(acts)}" if acts else "Ainda planejando."))
            memory = core.memory_text(self.settings, skip=text, conversation="\n\n".join(
                p for p in (core.conversation_text(self.convo, time.time()), doing) if p))
            CHAT_MEMORY.parent.mkdir(parents=True, exist_ok=True)
            CHAT_MEMORY.write_text(memory, encoding="utf-8")
            task = (f"{text}\n\n(O usuário fala com você enquanto a tarefa acima continua. Responda em palavras, "
                    "curto e direto, como numa conversa: opinião, sugestão ou explicação. Use say e depois done. "
                    "Não aja na tela e não planeje cliques.)")
            cmd = core.client_command(str(CLIENT), self.brain.port, task, "dry-run", None, 90,
                                      memory_file=str(CHAT_MEMORY))
            proc = subprocess.run(cmd, capture_output=True, env=core.client_env(dict(os.environ), "dry-run", "balanced"),
                                  **osapi.POPEN, timeout=120)
            out = proc.stdout.decode("utf-8", "replace")
            reply = ""
            if m := re.search(r"session (s_[0-9a-f]+)", out):
                events, _ = core.read_new_events(RUNS / f"{m.group(1)}.jsonl", 0)
                steps = core.steps_from_events(events)
                # What it said is the answer; `done` is only its own summary of the turn.
                says = [t for k, t in steps if k == "say" and t]
                dones = [t for k, t in steps if k == "done" and t]
                reply = " ".join(says[-2:]) if says else (dones[-1] if dones else "")
            if not reply:
                o = core.parse_client(out, proc.stderr.decode("utf-8", "replace"), proc.returncode)
                reply = " ".join(o.said) or o.error or "Não consegui responder agora."
            self.convo = (self.convo + [{"ask": text, "did": "", "reply": reply, "at": time.time()}])[-12:]
            self.bubble.agent(reply)
        except (OSError, subprocess.SubprocessError, core.RequestError) as e:
            self.bubble.agent(f"Não consegui responder: {e}")
        finally:
            self.chat_busy = False
            self.bump()

    def voice_toggle(self, prev: int) -> None:
        """The voice shortcut: the microphone on (opening the bar) or off."""
        if self.local_live.listening_in_bar():
            self.bar_mic()
            return
        if not self.bar_is_open:
            self.open_bar(prev, focus=False)
        if not self.local_live.listening_in_bar():
            self.bar_mic()

    def redirect(self, text: str, mode: str, app: str | None, spoken: bool = False) -> None:
        """A new instruction while a request runs: that one stops, and this one
        starts knowing what the other did (the conversation). Said right after
        the request began ("pesquisa o Brasileirão" ... "é a Série B"), it is
        the same request, finished: the two go together."""
        with self.lock:
            run = self.runs[-1] if self.runs else None
            if (spoken and run is not None and run.status == "running"
                    and time.monotonic() - run.started < core.CONTINUE_SECONDS):
                text = f"{run.text} {text}"
        self.stop_run()
        end = time.monotonic() + 10
        while self.running() and time.monotonic() < end:
            time.sleep(0.1)
        self.start_run(text, mode, app, from_live=True, spoken=spoken)

    def stop_run(self) -> None:
        self.stop_asked = True
        if self.run_proc and self.run_proc.poll() is None:
            self.run_proc.terminate()

    # ------------------------------------------------------------ settings

    def apply_settings(self, body: dict) -> str | None:
        """Save the settings; returns a saved key's SHA-256 fingerprint (8 hex), for the one-time notice."""
        if self.running():
            raise core.RequestError("Espere o pedido atual terminar para mudar as configurações.")
        self.live.stop()  # the brain restarts below: the live session would end anyway
        provider = body.get("provider")
        if provider not in core.PROVIDERS:
            raise core.RequestError("Escolha um modelo.")
        hotkey = str(body.get("hotkey") or "ctrl+space").lower()
        try:
            osapi.parse_hotkey(hotkey)
        except ValueError as e:
            raise core.RequestError(f"Atalho: {e}") from None
        voice_hotkey = str(body.get("voice_hotkey") or self.settings.voice_hotkey).lower()
        try:
            osapi.parse_hotkey(voice_hotkey)
        except ValueError as e:
            raise core.RequestError(f"Atalho da voz: {e}") from None
        if voice_hotkey == hotkey:
            raise core.RequestError("O atalho da voz precisa ser diferente do atalho da barra.")
        model = str(body.get("model") or "").strip()
        if len(model) > 200 or any(c.isspace() for c in model):
            raise core.RequestError("O nome do modelo não pode ter espaços.")
        language = body.get("language") if body.get("language") in LANGUAGES else "pt-BR"
        try:
            seconds = max(10, min(3600, int(body.get("seconds") or core.DEFAULT_TASK_SECONDS)))
        except (TypeError, ValueError):
            seconds = core.DEFAULT_TASK_SECONDS
        env = core.PROVIDERS[provider].key_env
        key = body.get("key")
        saved_fp = None
        if env and body.get("clear_key"):
            osapi.cred_delete(core.CREDENTIAL_PREFIX + env)
            self.keys.pop(env, None)
        elif env and isinstance(key, str) and key.strip():
            key = key.strip()
            if len(key) > 500 or any(c.isspace() for c in key):
                raise core.RequestError("Essa chave não parece válida.")
            osapi.cred_write(core.CREDENTIAL_PREFIX + env, key)
            self.keys[env] = key
            saved_fp = hashlib.sha256(key.encode()).hexdigest()[:8]
        with self.lock:
            hotkey_changed = hotkey != self.settings.hotkey or voice_hotkey != self.settings.voice_hotkey
            theme = body.get("theme") if body.get("theme") in core.THEMES else self.settings.theme
            effort = body.get("effort") if body.get("effort") in core.EFFORTS else self.settings.effort
            live_provider = body.get("live_provider") if body.get("live_provider") in core.LIVE_PROVIDERS \
                else self.settings.live_provider
            bubble = body.get("bubble") is not False if "bubble" in body else self.settings.bubble
            speed = body.get("action_speed") if body.get("action_speed") in core.ACTION_SPEEDS \
                else self.settings.action_speed
            fast_steps = body.get("fast_steps") is not False if "fast_steps" in body else self.settings.fast_steps
            shield = body.get("shield") is not False if "shield" in body else self.settings.shield
            plan_fallback = body.get("plan_fallback") is not False if "plan_fallback" in body else self.settings.plan_fallback
            voice = {
                "voice_engine": body.get("voice_engine") if body.get("voice_engine") in core.VOICE_ENGINES
                else self.settings.voice_engine,
                "voice_model": body.get("voice_model") if body.get("voice_model") in core.VOICE_MODELS
                else self.settings.voice_model,
                "speak_replies": body.get("speak_replies") is True if "speak_replies" in body else self.settings.speak_replies,
                "send_on_release": body.get("send_on_release") is not False if "send_on_release" in body
                else self.settings.send_on_release,
                "voice_name": str(body.get("voice_name") or "")[:200] if "voice_name" in body else self.settings.voice_name,
            }
            self.settings = dataclasses.replace(self.settings, provider=provider, model=model, language=language,
                                                hotkey=hotkey, voice_hotkey=voice_hotkey, seconds=seconds, theme=theme, effort=effort,
                                                live_provider=live_provider, bubble=bubble, action_speed=speed,
                                                fast_steps=fast_steps, shield=shield, plan_fallback=plan_fallback, **voice)
            core.save_settings(SETTINGS, self.settings)
        self.bubble.set_enabled(bubble)
        if hotkey_changed:
            self.start_hotkey()
        if (cli := core.account_of(provider)) and self.accounts.get(cli) != "signed-in":
            self.accounts = detect_accounts()
        self.restart_brain()
        return saved_fp

    def memory(self, body: dict) -> None:
        """Turn the memory on or off, add or forget a note, or forget everything
        (notes and recent requests)."""
        with self.lock:
            s = self.settings
            action = body.get("action")
            if action == "on":
                s.memory_on = body.get("on") is True
            elif action == "add":
                if not s.add_note(str(body.get("text") or "")):
                    raise core.RequestError("Escreva o que o FreeDive deve lembrar.")
            elif action == "delete":
                i = body.get("index")
                if not (isinstance(i, int) and 0 <= i < len(s.memory_notes)):
                    raise core.RequestError("Essa anotação não existe mais.")
                del s.memory_notes[i]
            elif action == "clear":
                s.memory_notes, s.history = [], []
                MEMORY_FILE.unlink(missing_ok=True)
            else:
                raise core.RequestError("Ação desconhecida.")
            core.save_settings(SETTINGS, s)
        self.bump()

    def accept_drive_terms(self, accepted: bool) -> None:
        """Accepted: kept in the settings for good. Declined: nothing changes,
        and the terms come back with the next Tela toda request."""
        if not accepted:
            return
        with self.lock:
            self.drive_consent = True
            self.settings.drive_terms = True
            core.save_settings(SETTINGS, self.settings)
        self.bump()

    def set_theme(self, theme: str) -> None:
        if theme in core.THEMES:
            with self.lock:
                self.settings.theme = theme
                core.save_settings(SETTINGS, self.settings)
            self.bump()

    def set_mode(self, mode: str) -> None:
        if mode in core.MODES:
            with self.lock:
                self.settings.mode = mode
                core.save_settings(SETTINGS, self.settings)

    # ------------------------------------------------------------ window

    def start_hotkey(self) -> None:
        if self.hotkey:
            self.hotkey.stop()

        def pressed():
            # As Skydive: the shortcut opens the bar at the top of the screen, and
            # minimizes it again. The process that got the hotkey may take the foreground.
            self.toggle_bar(osapi.foreground())

        self.hotkey = osapi.Hotkey(self.settings.hotkey, pressed)
        if self.voice_hotkey:
            self.voice_hotkey.stop()
        self.voice_hotkey = osapi.Hotkey(self.settings.voice_hotkey,
                                          lambda: self.voice_toggle(osapi.foreground()), hotkey_id=2)
        self.bump()

    def shutdown(self) -> None:
        self.live.stop()
        self.stop_run()
        self.brain.stop()
        if self.hotkey:
            self.hotkey.stop()


def make_handler(fd: FreeDive):
    ui = (APP_DIR / "ui.html").read_bytes()
    logo = (APP_DIR / "logo.svg").read_bytes()
    # The taskbar shows the window's favicon, and Edge caches favicons by address:
    # the address carries the picture's hash, so a new icon is never an old one.
    icon = (APP_DIR / "icon.png").read_bytes()
    icon_path = f"/icon-{hashlib.sha256(icon).hexdigest()[:8]}.png"
    ui = ui.replace(b"/icon.png", icon_path.encode())
    logo_path = f"/logo-{hashlib.sha256(logo).hexdigest()[:8]}.svg"
    ui = ui.replace(b"/logo.svg", logo_path.encode())
    csp = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; "
           "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

    class Handler(BaseHTTPRequestHandler):
        server_version = "FreeDive"
        sys_version = ""

        def log_message(self, *_):
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _host_ok(self) -> bool:
            # Only this server's own origin: no DNS rebinding, no other page.
            origin = self.headers.get("Origin")
            return self.headers.get("Host") == f"127.0.0.1:{fd.port}" and origin in (None, f"http://127.0.0.1:{fd.port}")

        def _authed(self) -> bool:
            return self._host_ok() and hmac.compare_digest(self.headers.get("X-FD", ""), fd.token)

        def do_GET(self):
            url = urlsplit(self.path)
            if not self._host_ok():
                return self._send(403, b"", "text/plain")
            if url.path == "/":
                token = parse_qs(url.query).get("t", [""])[0]
                # The token comes once, in the URL Edge opens; a reload has it in sessionStorage.
                return self._send(200, ui, "text/html; charset=utf-8") if token in ("", fd.token) else self._send(403, b"", "text/plain")
            if url.path == logo_path:
                return self._send(200, logo, "image/svg+xml")
            if url.path == icon_path:
                return self._send(200, icon, "image/png")
            if not self._authed():
                return self._json({"error": "sem acesso"}, 403)
            if url.path == "/api/state":
                query = parse_qs(url.query)
                since = query.get("v", ["-1"])[0]
                if query.get("wait") == ["1"] and since.lstrip("-").isdigit():
                    fd.wait_change(int(since))
                return self._json({"v": fd.v} if since == str(fd.v) else fd.state())
            if url.path == "/api/shot":
                q = parse_qs(url.query)
                shot, which = q.get("id", [""])[0], q.get("w", [""])[0]
                path = HISTORY / f"{shot}-{which}.jpg"
                if shot.isdigit() and which in ("before", "after") and path.is_file():
                    return self._send(200, path.read_bytes(), "image/jpeg")
                return self._json({"error": "não encontrado"}, 404)
            if url.path == "/api/apps":
                try:
                    return self._json({"apps": core.apps_for_picker(osapi.visible_app_executables())})
                except OSError:
                    return self._json({"apps": []})
            return self._json({"error": "não encontrado"}, 404)

        def _voice(self):
            """A recording from the window: 16 kHz mono 16-bit PCM, at most a minute."""
            try:
                size = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                size = -1
            limit = core.PCM_RATE * 2 * core.MAX_TALK_SECONDS + 1
            if not 0 <= size <= limit:
                return self._json({"error": f"Fale no máximo {core.MAX_TALK_SECONDS} segundos por vez."}, 413)
            pcm = self.rfile.read(size)
            try:
                text = fd.voice.transcribe(pcm, fd.settings, fd.keys)
            except core.RequestError as e:
                return self._json({"error": str(e)}, 409)
            except Exception as e:  # noqa: BLE001 - a network or model error, shown in the window
                return self._json({"error": f"Não consegui transcrever: {e}"}, 502)
            return self._json({"text": text})

        def _live_audio(self):
            """A slice of the microphone in Live mode: 24 kHz PCM16, at most 2 s."""
            try:
                size = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                size = -1
            if not 0 < size <= core.LIVE_RATE * 2 * 2 or size % 2:
                return self._json({"error": "áudio inválido"}, 400)
            pcm = self.rfile.read(size)
            try:
                fd.live.feed(pcm)
            except core.RequestError as e:
                return self._json({"error": str(e)}, 409)
            return self._json({"ok": True})

        def do_POST(self):
            if not self._authed():
                return self._json({"error": "sem acesso"}, 403)
            if urlsplit(self.path).path == "/api/voice":
                return self._voice()
            if urlsplit(self.path).path == "/api/live/audio":
                return self._live_audio()
            try:
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(size, 65536)) or b"{}") if size else {}
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._json({"error": "pedido inválido"}, 400)
            path = urlsplit(self.path).path
            try:
                if path == "/api/run":
                    fd.start_run(str(body.get("text") or ""), str(body.get("mode") or "dry-run"), body.get("app") or None)
                elif path == "/api/consent":
                    fd.accept_drive_terms(body.get("drive") is True)
                elif path == "/api/stop":
                    fd.stop_run()
                elif path == "/api/settings":
                    return self._json({"ok": True, "key_fp": fd.apply_settings(body)})
                elif path == "/api/theme":
                    fd.set_theme(str(body.get("theme")))
                elif path == "/api/mode":
                    fd.set_mode(str(body.get("mode")))
                elif path == "/api/live/start":
                    fd.start_live(str(body.get("mode") or "dry-run"), body.get("app") or None)
                elif path == "/api/update":
                    choice = body.get("check")
                    if choice not in ("on", "off"):
                        raise core.RequestError("Escolha sim ou não.")
                    with fd.lock:
                        fd.settings.update_check = choice
                        core.save_settings(SETTINGS, fd.settings)
                    fd.check_update(force=True)
                    fd.bump()
                elif path == "/api/memory":
                    fd.memory(body)
                elif path == "/api/confirm":
                    fd.answer(str(body.get("id") or ""), body.get("approved") is True)
                elif path == "/api/live/stop":
                    fd.live.stop()
                elif path == "/api/dev/bar" and os.environ.get("FREEDIVE_DEV") == "1":
                    # Development only: text as if typed in the bar and Enter, to test it.
                    fd.bar_submit(str(body.get("text") or ""))
                elif path == "/api/voice/install":
                    fd.voice.install(str(body.get("model") or fd.settings.voice_model))
                elif path == "/api/voice/warm":
                    fd.voice.warm(fd.settings)
                else:
                    return self._json({"error": "não encontrado"}, 404)
            except core.ConsentNeeded as e:
                return self._json({"error": str(e), "consent": "drive"}, 409)
            except core.RequestError as e:
                return self._json({"error": str(e)}, 409)
            except OSError as e:
                return self._json({"error": str(e)}, 500)
            return self._json({"ok": True})

    return Handler


PORT_FILE = DATA / "window-port.txt"


class ExclusiveServer(ThreadingHTTPServer):
    """No SO_REUSEADDR: on Windows it lets a second socket bind a port that is
    already listening. Exclusive use instead, so a taken port fails to bind."""

    allow_reuse_address = False

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def window_server(handler) -> ExclusiveServer:
    """The window's server, on the same port as last time when it is free.

    Edge keeps the microphone permission per origin, port included: a new
    port each run meant a new question each run, and Live stopped on it."""
    try:
        port = core.saved_port(PORT_FILE.read_text(encoding="utf-8"))
    except OSError:
        port = None
    server = None
    if port:
        try:
            server = ExclusiveServer(("127.0.0.1", port), handler)
        except OSError:  # taken by something else: any free one
            server = None
    if server is None:
        server = ExclusiveServer(("127.0.0.1", 0), handler)
    try:
        PORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        PORT_FILE.write_text(str(server.server_address[1]), encoding="utf-8")
    except OSError:
        pass
    return server


def launch_window(fd: FreeDive) -> subprocess.Popen | None:
    edge = osapi.browser_path()
    if not edge:
        return None
    url = f"http://127.0.0.1:{fd.port}/?t={fd.token}"
    if os.environ.get("FREEDIVE_DEV") == "1":
        # Development only: the URL, so a second browser can open the same window.
        (DATA / "dev-url.txt").write_text(url, encoding="utf-8")
    profile = osapi.browser_profile(edge, DATA / "edge")
    profile.mkdir(parents=True, exist_ok=True)
    def dock_when_open() -> None:
        # A side panel by default: once the window is up, on the left edge,
        # top to taskbar. The user can move or resize it after that.
        for _ in range(100):
            if hwnd := osapi.find_app_window(TITLE):
                time.sleep(0.2)
                osapi.dock_left(hwnd)
                return
            time.sleep(0.1)

    threading.Thread(target=dock_when_open, daemon=True, name="dock").start()
    return subprocess.Popen([
        edge, f"--app={url}", f"--user-data-dir={profile}", "--window-size=448,900", "--window-position=0,0",
        "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-extensions",
        "--disable-features=Translate,msEdgeSidebarV2,msHubApps,msUndersideButton,msEdgeTextPrediction,msEdgeComposeInline,msEditorProofing",
        "--disable-spell-checking", *osapi.BROWSER_EXTRA,
    ], **osapi.POPEN)


def main() -> None:
    if not osapi.single_instance("FreeDive.SingleInstance"):
        if osapi.forward(sys.argv[1:]):
            return
        if hwnd := osapi.find_app_window(TITLE):
            osapi.focus(hwnd)
        return
    osapi.set_app_id(core.APP_ID)
    osapi.dpi_aware()
    fd = FreeDive()
    server = window_server(make_handler(fd))
    server.daemon_threads = True
    fd.port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fd.start_hotkey()
    fd.boot()

    def later(fn, *args):
        return lambda: threading.Thread(target=fn, args=args, daemon=True, name="command").start()

    # Linux: the desktop's own shortcut runs `freedive --bar` (or --voice), which signals this process.
    osapi.listen_commands({"bar": lambda: later(fd.toggle_bar, osapi.foreground())(),
                           "voice": lambda: later(fd.voice_toggle, osapi.foreground())(),
                           "show": lambda: later(osapi.focus_app, TITLE)()})
    if "--voice" in sys.argv[1:]:
        later(fd.voice_toggle, 0)()

    edge = launch_window(fd)
    if edge is None:
        message_box("O FreeDive usa o Microsoft Edge para a janela, e ele não foi encontrado." if sys.platform == "win32"
                    else "O FreeDive abre a janela num navegador Chromium (Chromium, Google Chrome, Edge ou Brave), "
                         "e nenhum foi encontrado. Instale um deles e abra o FreeDive de novo.")
        fd.shutdown()
        return
    # Live while the window is: Edge's own process, or its window if Edge
    # handed the launch to a process it already had.
    seen = [time.monotonic() + 15]  # the first open can take a while

    def window_alive() -> bool:
        """The app lives while its window does: Edge's own process, or its
        window if Edge handed the launch to a process it already had."""
        if edge.poll() is None or osapi.find_app_window(TITLE):
            seen[0] = max(seen[0], time.monotonic())
        return time.monotonic() - seen[0] <= 4

    try:
        fd.bubble.run(window_alive)  # Tk on this thread: the bubble, and the window watch
    except Exception:  # noqa: BLE001 - no Tk: keep watching without a bubble
        while window_alive():
            time.sleep(1)
    fd.shutdown()
    server.shutdown()


if __name__ == "__main__":
    main()
