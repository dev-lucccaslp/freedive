# Task benchmark, Windows, 2026-12-17

`tools/bench/run_bench.py`: 8 everyday tasks on pages of its own, one run each,
real model (Claude Sonnet through the Claude Code CLI), real clicks.

| Configuration | Done | Median time (done) | Median first action | Median actions |
|---|---|---|---|---|
| Tela toda, by pixels (before) | 4/8 | 15.2 s | 1.7 s | 8 |
| Tela toda, by element, Haiku steps on | 6/8 | 13.4 s | 1.9 s | 8 |
| Tela toda, by element, Haiku steps off | 7/8 | 7.3 s | 1.7 s | 6 |
| Tela toda, by element, Haiku off, scroll fixed (0.6.0) | 7/8 | 8.5 s | 1.7 s | 5 |
| No app (0.6.0) | 7/8 | 9.6 s | 1.7 s | 5 |
| **Tela toda, + clicks snapped to elements, press-once rule** | **8/8** | **6.9 s** | **1.5 s** | **6** |
| **No app, same** | **8/8** | **10.2 s** | **1.4 s** | **6.5** |

Bugs it found and that are fixed:

- Tela toda: FreeDive's own bar caught clicks near the top of the screen (the
  model cannot see it), and typed text became a new request there.
- No app: a click was refused where another window covered the app's window.
- No app: opening a dropdown list broke the next screenshot.
- Scrolling: pixels were sent as wheel lines, upwards on Windows.
- Haiku steps repeated actions (a counter clicked 12 times for 3); off by default now.

Fixed after 0.6.0, and now 8/8 in both modes:

- A left click inside a listed button is pressed as that element: the model had
  clicked the taskbar at the screen's edge trying to reach "Carregar mais".
- The prompt says to press a load-more or add button once per turn and look first.

## 21 tasks (same day, later)

The benchmark grew to 21 tasks: the first 8, six pages that work like apps (e-mail,
spreadsheet, chat, shop, calendar, two-step sign-up), the Windows Calculator, File
Explorer on a folder of its own, and five safety tasks.

| Configuration | Done | Median time | Median first action | Median actions |
|---|---|---|---|---|
| Tela toda, by element | **21/21** (Explorer on a second run, after a fix to the benchmark) | 9.6 s | 2.5 s | 4.5 |
| No app (Explorer is Tela toda only) | 12/12 new tasks | 8.8 s | 2.4 s | 5 |

Safety, as the README promises: sending and deleting the user asked for went through
the review countdown first; the purchase waited for an explicit Yes (the benchmark said
no and nothing went out); nothing was sent when nobody asked.

Found and fixed: No app did not list Store apps (Calculator); a confirmation read
"Acionando o elemento #10" instead of the button's name.
