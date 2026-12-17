"""Routines: requests saved under a name and done again in order.

    "grava a rotina bom dia"  ...requests...  "para de gravar"
    "cria a rotina bom dia: abre o Chrome; nova aba; abre a pasta Downloads"
    "roda a rotina bom dia"   (or just "rotina bom dia")
    "lista as rotinas", "apaga a rotina bom dia", "faz de novo"

A step that is an instant command (instant.py) runs with no model; any other
step goes to the model as an ordinary request. `parse(text)` is pure: it says
which routine command a request is, or None.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from instant import normalize

MAX_ROUTINES = 50
MAX_STEPS = 20
MAX_NAME = 40
MAX_STEP_CHARS = 300


@dataclass(frozen=True)
class Command:
    kind: str  # record | stop | run | define | list | delete | again
    name: str = ""
    steps: tuple[str, ...] = ()


_R = r"(?:a |uma |la |una |the |a )?(?:rotina|routine|rutina)"
_RECORD = re.compile(rf"^(?:grava(?:r)?|comeca a gravar|comecar a gravar|inicia(?:r)? a gravacao da|record|start recording"
                     rf"|graba(?:r)?|empieza a grabar) {_R} (?P<name>.+)$")
_STOP = re.compile(r"^(?:para de gravar|parar de gravar|pare de gravar|termina(?:r)? (?:a )?(?:rotina|gravacao)"
                   r"|fim da (?:rotina|gravacao)|stop recording|deja de grabar|termina la rutina|salva a gravacao)$")
_RUN = re.compile(rf"^(?:(?:roda(?:r)?|executa(?:r)?|faz(?:er)?|faca|run|play|do|ejecuta(?:r)?|haz) )?{_R} (?P<name>.+)$")
_LIST = re.compile(r"^(?:lista(?:r)?|mostra(?:r)?|quais sao|ver|list|show|muestra) (?:as |minhas |my |mis |las )?"
                   r"(?:rotinas|routines|rutinas)$|^(?:minhas|my|mis) (?:rotinas|routines|rutinas)$")
_DELETE = re.compile(rf"^(?:apaga(?:r)?|deleta(?:r)?|remove(?:r)?|exclui(?:r)?|delete|remove|borra(?:r)?|elimina(?:r)?) "
                     rf"{_R} (?P<name>.+)$")
_DEFINE = re.compile(r"^\s*(?:cria(?:r)?|salva(?:r)?|crie|create|save|crea(?:r)?|guarda(?:r)?)\s+(?:a\s+|uma\s+|la\s+|una\s+|the\s+|a\s+)?"
                     r"(?:rotina|routine|rutina)\s+(?P<name>[^:]+?)\s*:\s*(?P<steps>.+)$", re.I | re.S)
_AGAIN = re.compile(r"^(?:faz de novo|faca de novo|de novo|repete|repetir|repete isso|faz outra vez|outra vez|again"
                    r"|do it again|repeat(?: that)?|otra vez|repite(?: eso)?|hazlo de nuevo)$")


def name_of(raw: str) -> str:
    """The routine's name as kept: plain words, no accents, at most MAX_NAME."""
    return normalize(raw)[:MAX_NAME].strip()


def split_steps(raw: str) -> tuple[str, ...]:
    """'abre o Chrome; nova aba, depois rola pra baixo' -> its steps."""
    parts = re.split(r"\s*;\s*|\s*\n\s*|\s*,?\s+(?:e\s+)?depois\s+|\s*,?\s+(?:and\s+)?then\s+|\s*,?\s+(?:y\s+)?luego\s+", raw)
    return tuple(p.strip()[:MAX_STEP_CHARS] for p in parts if p and p.strip())[:MAX_STEPS]


def parse(text: str) -> Command | None:
    """Which routine command `text` is, or None (an ordinary request)."""
    if m := _DEFINE.match(str(text)):
        name, steps = name_of(m.group("name")), split_steps(m.group("steps"))
        return Command("define", name, steps) if name and steps else None
    t = normalize(text)
    if not t:
        return None
    if _STOP.match(t):
        return Command("stop")
    if _LIST.match(t):
        return Command("list")
    if _AGAIN.match(t):
        return Command("again")
    for rx, kind in ((_RECORD, "record"), (_DELETE, "delete"), (_RUN, "run")):
        if m := rx.match(t):
            name = name_of(m.group("name"))
            return Command(kind, name) if name else None
    return None


def clean(routines) -> dict[str, list[str]]:
    """Settings' routines, as loaded: only names and lists of short strings."""
    out: dict[str, list[str]] = {}
    if not isinstance(routines, dict):
        return out
    for k, v in list(routines.items())[:MAX_ROUTINES]:
        name = name_of(k) if isinstance(k, str) else ""
        steps = [s[:MAX_STEP_CHARS] for s in v if isinstance(s, str) and s.strip()][:MAX_STEPS] if isinstance(v, list) else []
        if name and steps:
            out[name] = steps
    return out
