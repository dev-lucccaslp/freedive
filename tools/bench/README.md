# Task benchmark (Windows)

Real requests, the real model, real clicks, on small pages of its own. It
answers one question with numbers: how many everyday tasks does FreeDive get
right, and how fast.

```powershell
# FreeDive open and ready; for Tela toda, hands off the mouse and keyboard
& "$HOME\FreeDive\runtime\Scripts\python.exe" tools\bench\run_bench.py --modes drive,background --label baseline
# one setting changed for the run, put back at the end
& "$HOME\FreeDive\runtime\Scripts\python.exe" tools\bench\run_bench.py --modes drive --set screen_elements=false --label pixels
```

| Task | Request (Portuguese, as a user says it) | Done when the page says |
|---|---|---|
| contador | clica em Somar 1 três vezes | Contador: 3 |
| formulario | preenche o nome e o e-mail, depois Salvar rascunho | Rascunho: Ana Souza <ana@exemplo.com> |
| busca | pesquisa por bicicleta e abre o segundo resultado | Aberto: bicicleta 2 |
| configuracoes | liga o modo escuro, na aba Aparência, e salva | Tema: escuro (salvo) |
| lista | escolhe Curitiba na lista de cidades e Aplicar | Cidade: Curitiba |
| caixas | marca Café e Chá e desmarca Suco | Bebidas: Café, Chá |
| rolar | rola até o fim e clica em Carregar mais | Itens: 40 |
| nota | escreve uma nota e Guardar | Nota: Reunião às 15h |

How it keeps out of your things:

- Each page opens in a fresh Edge profile: its own process, with nothing of
  yours in it. No app mode is bound to that process only.
- The result is read from the page's window title; nothing else on the PC is read.
- A request is sent only while the task's window is in front. In Tela toda,
  if any other window comes to the front during a run, FreeDive is stopped at
  once and the run counts as aborted. A locked screen stops the benchmark.
- `--set` sends your settings back exactly as they were, and keeps a copy of
  `settings.json` in `out/` first.

Results go to `tools/bench/out/` (ignored by git); the summaries worth
keeping go to `benchmarks/`.
