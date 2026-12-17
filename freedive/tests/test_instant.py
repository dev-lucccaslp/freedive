"""Instant commands (app/instant.py): the whole request must be one of the
phrases; anything longer, or anything that types, sends or deletes, goes to
the model."""

import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "app"))

import instant as I


def label(text):
    a = I.match(text)
    return a and a.label


def test_scrolls_in_three_languages():
    for t in ("Rola pra baixo", "rola para baixo por favor", "desce a página", "scroll down", "baja la página"):
        a = I.match(t)
        assert a and a.kind == "scroll" and a.notches == I.SCROLL_NOTCHES, t
    assert I.match("sobe").notches == -I.SCROLL_NOTCHES
    assert I.match("FreeDive, rola um pouco pra baixo").notches == I.SCROLL_SMALL
    assert I.match("scroll up a bit").notches == -I.SCROLL_SMALL
    assert I.match("mais um pouco").kind == "again"


def test_browser_and_text_keys():
    assert I.match("nova aba").keys == ("ctrl", "t")
    assert I.match("Open a new tab").keys == ("ctrl", "t")
    assert I.match("vai pra aba 3").keys == ("ctrl", "3")
    assert I.match("aba três").keys == ("ctrl", "3")
    assert I.match("volta").keys == ("alt", "left")
    assert I.match("atualiza a página").keys == ("f5",)
    assert I.match("aumenta o zoom").keys == ("ctrl", "+")
    assert I.match("seleciona tudo").keys == ("ctrl", "a")
    assert I.match("copia isso").keys == ("ctrl", "c")
    assert I.match("vai pro topo").keys == ("ctrl", "home")


def test_apps_and_folders():
    assert I.match("abre o Chrome").target == "app:chrome"
    assert I.match("Abre o Google Chrome pra mim").target == "app:chrome"
    assert I.match("abre a calculadora").target == "app:calc"
    assert I.match("abre el bloc de notas").target == "app:notepad"
    assert I.match("Abre a pasta de downloads").target == "folder:downloads"
    assert I.match("abre meus documentos").target == "folder:documents"


def test_everything_else_goes_to_the_model():
    for t in ("Abre o Google, vai no Google, olha.", "Pesquisa pra mim quando começa o Brasileirão",
              "manda mensagem pro Natan", "rola pra baixo e clica no primeiro link", "abre o chrome e entra no gmail",
              "o que você acha?", "digita oi", "aperta enter", "apaga isso", "envia", "volta pro whatsapp", "mais",
              "continua", "", "abre o arquivo relatorio.pdf"):
        assert I.match(t) is None, t


def test_nothing_that_types_sends_or_deletes():
    risky = {"enter", "return", "delete", "backspace", "v"}
    for t in ("nova aba", "copia", "seleciona tudo", "desfaz", "volta", "avança", "atualiza", "troca de janela"):
        assert not risky & set(I.match(t).keys), t
