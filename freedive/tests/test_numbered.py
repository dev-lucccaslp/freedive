"""Numbers on the controls (app/numbered.py and the phrases in instant.py)."""

import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "app"))

import instant
import numbered as N


def ctl(name, x, y, w=40, h=20):
    return {"name": name, "role": "Button", "x": x, "y": y, "w": w, "h": h}


def test_numbered_top_to_bottom_left_to_right_without_overlaps():
    got = N.pick([ctl("b", 200, 10), ctl("a", 10, 12), ctl("c", 10, 100), ctl("dup", 10, 12), ctl("near", 15, 15),
                  ctl("tiny", 300, 300, 3, 3)])
    assert [(g["n"], g["name"]) for g in got] == [(1, "a"), (2, "b"), (3, "c")]
    assert len(N.pick([ctl(str(i), (i % 10) * 50, (i // 10) * 50) for i in range(100)])) == N.MAX


def test_never_by_number_what_sends_deletes_or_pays():
    for name in ("Enviar", "Send", "Excluir conversa", "Delete", "Pagar agora", "Finalizar compra", "Sair", "Publicar",
                 "Fechar", "Close", "Cerrar"):
        assert N.risky(name), name
    for name in ("Pesquisar", "Voltar", "Configurações", "Abrir menu", "Nova aba", ""):
        assert not N.risky(name), name


def test_the_phrases():
    assert instant.match("mostra os números").extra == {"do": "show"}
    assert instant.match("esconde os números").extra == {"do": "hide"}
    assert instant.match("clica no 2").extra == {"do": "click", "n": 2}
    assert instant.match("clica no número dois").extra["n"] == 2
    assert instant.match("click 12").extra["n"] == 12
    assert instant.match("clica no botão enviar") is None, "a name goes to the model"
