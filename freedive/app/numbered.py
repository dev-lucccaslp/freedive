"""Numbers on the controls: "mostra os números", then "clica no 2".

The window in front is read with Windows' UI Automation (controls.ps1: names
and places only, never values, password fields skipped); up to MAX controls
get a number, top to bottom, left to right; "clica no N" clicks the middle of
that one. A control whose name sends, deletes, pays or signs out is not
clicked from a number: the user does it, or asks FreeDive in words and its
review takes it. Windows only for now.

`pick` and `risky` are pure and tested.
"""

from __future__ import annotations

import re

MAX = 48
KEEP_S = 60.0  # "clica no N" works this long after the numbers were shown
_RISKY = re.compile(r"(?i)\b(?:enviar|envia|send|excluir|exclui|apagar|apaga|deletar|delete|remover|remove|pagar|pague"
                    r"|pay|comprar|compre|buy|checkout|finalizar compra|confirmar|confirm|transferir|transfer|pix"
                    r"|sair|logout|log out|sign out|publicar|publish|postar|post|tweet|eliminar|borrar|enviar ahora"
                    r"|fechar|close|cerrar)\b")  # closing a window can lose unsaved work


def risky(name: str) -> bool:
    """A control a number never clicks (it sends, deletes, pays, signs out...)."""
    return bool(_RISKY.search(name or ""))


def pick(items: list[dict], limit: int = MAX, min_gap: int = 18) -> list[dict]:
    """Up to `limit` controls, numbered from 1 top to bottom, left to right:
    no two at the same place, none whose number would sit on another's."""
    seen, out = set(), []
    for it in sorted(items, key=lambda i: (round(i["y"] / 12), i["x"])):
        if it.get("w", 0) < 6 or it.get("h", 0) < 6:
            continue
        key = (it["x"], it["y"], it["w"], it["h"])
        if key in seen:
            continue
        if any(abs(it["x"] - o["x"]) < min_gap and abs(it["y"] - o["y"]) < min_gap for o in out):
            continue
        seen.add(key)
        out.append(dict(it, n=len(out) + 1))
        if len(out) >= limit:
            break
    return out


def center(it: dict) -> tuple[int, int]:
    return int(it["x"] + it["w"] / 2), int(it["y"] + it["h"] / 2)
