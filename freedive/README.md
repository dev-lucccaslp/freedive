# Free Dive app: internals

What you use, and how to install it, is in the [main README](../README.md). This page is for
working on the app itself.

## Files

| File | What it does |
|---|---|
| `app/freedive_app.pyw` | Starts everything: the brain (`freedive serve` on loopback), the local server for the window (127.0.0.1, a new random token per run, the Host header checked, a fixed port so Edge keeps the microphone permission), the Edge app window, the runs of the native client, the bar and Live. |
| `app/freedive_core.py` | Every decision with no UI, tested in `tests/`: settings, providers, the client's command line and environment, parsing the client's output, the conversation and memory text, review and sensitive questions, speech cutting. |
| `app/companion.py` | The companion, a diver's drop (dive, bubbles, water, splash, states, tag, speech bubble) drawn with Pillow into a per-pixel-alpha window, left out of screen captures. |
| `app/overlay.py` | The Tk thread: the bar at the top of the screen, Guide's drawings, and the queue the other threads use to reach the companion. |
| `app/winapi.py` | ctypes for Windows: Credential Manager, the global shortcut, the microphone (winmm), open windows, the job object, last input. |
| `app/ui.html` | The window and Settings (one HTML file, no build step). |
| `install.ps1`, `uninstall.ps1` | Install to `%USERPROFILE%\FreeDive` and remove it. |
| `../site/` | The site, freedive.run: static files in `public/`, served by nginx on Fly.io (`fly deploy` from `site/`). |

## The client's output the app reads

The native client (`clients/windows`) prints one line per event. Among them:

| Line | Means |
|---|---|
| `ask {"id", "summary", "countdown_s"}` | a risky step waits for an answer (`--ask-confirm`); the app writes the answer back on stdin as a frame (kind 2, `{"id","approved"}`) |
| `ink {"shape", ...}` | a Guide drawing in global pixels |
| `cursor {"at":[x,y],"press":b,"ms":n}` | Whole screen: the companion flies to `at` for `ms`, then the client clicks (`FREEDIVE_AGENT_CURSOR` set to the speed in percent) |
| `takeover <event> (tag N)` | why a Whole screen request stopped (tag 0 is the user) |

## Testing

```powershell
python -m pytest freedive/tests
```

The tests that need numpy (speech cutting) run with the installed runtime:
`%USERPROFILE%\FreeDive\runtime\Scripts\python.exe -m pytest freedive/tests`, with pytest on the
path.

| Variable | Does |
|---|---|
| `FREEDIVE_HOME` | points the app at another install |
| `FREEDIVE_DEV=1` | writes the window's address to `data/dev-url.txt`, so a script can drive the app through its API; the state then includes the companion's last drawing error |
| `FREEDIVE_DEV=1` and `FREEDIVE_BUBBLE_CAPTURE=1` | lets screen captures see the bar and the companion, to take screenshots of them (the model then sees them too) |
| `FREEDIVE_DEV=1` and `FREEDIVE_LIVE_FAKE=1` | Live with the scripted `fake:fixture` model, no key |

The last request's full client output is in `data/logs/last-run.txt`; each run's events are in
`data/runs/*.jsonl`.
