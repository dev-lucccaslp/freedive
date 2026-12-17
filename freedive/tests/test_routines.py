"""Routines (app/routines.py): which requests are routine commands."""

import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "app"))

import routines as R


def test_record_stop_run_list_delete_again():
    assert R.parse("Grava a rotina bom dia") == R.Command("record", "bom dia")
    assert R.parse("para de gravar") == R.Command("stop")
    assert R.parse("roda a rotina Bom Dia") == R.Command("run", "bom dia")
    assert R.parse("rotina bom dia") == R.Command("run", "bom dia")
    assert R.parse("run routine morning") == R.Command("run", "morning")
    assert R.parse("lista as rotinas") == R.Command("list")
    assert R.parse("minhas rotinas") == R.Command("list")
    assert R.parse("apaga a rotina bom dia") == R.Command("delete", "bom dia")
    assert R.parse("faz de novo") == R.Command("again")
    assert R.parse("Repete") == R.Command("again")


def test_define_in_one_go():
    c = R.parse("cria a rotina bom dia: abre o Chrome; nova aba; abre a pasta Downloads")
    assert c.kind == "define" and c.name == "bom dia"
    assert c.steps == ("abre o Chrome", "nova aba", "abre a pasta Downloads")
    c = R.parse("salva a rotina relatório: abre o Excel e depois rola pra baixo")
    assert c.name == "relatorio" and c.steps == ("abre o Excel", "rola pra baixo")


def test_ordinary_requests_are_not_routine_commands():
    for t in ("abre o Chrome", "rola pra baixo", "manda mensagem pro Natan", "grava um áudio", "para", ""):
        assert R.parse(t) is None, t


def test_clean_keeps_only_sane_routines():
    got = R.clean({"Bom Dia": ["abre o Chrome", 3, ""], "": ["x"], "vazia": [], 7: ["x"], "ok": "não é lista"})
    assert got == {"bom dia": ["abre o Chrome"]}


def test_schedules():
    c = R.parse("roda a rotina relatório todo dia às 9h")
    assert (c.kind, c.name, c.at, c.days) == ("schedule", "relatorio", "09:00", (0, 1, 2, 3, 4, 5, 6))
    c = R.parse("agenda a rotina bom dia de segunda a sexta às 8h30")
    assert (c.at, c.days) == ("08:30", (0, 1, 2, 3, 4))
    assert R.parse("roda a rotina x toda segunda às 6 da tarde").at == "18:00"
    assert R.parse("schedule routine morning every day at 9").at == "09:00"
    assert R.parse("tira o horário da rotina relatório") == R.Command("unschedule", "relatorio")
    assert R.parse("roda a rotina bom dia") == R.Command("run", "bom dia")


def test_due_once_a_minute_on_its_days():
    import datetime

    sch = {"a": {"at": "09:00", "days": [0, 1, 2, 3, 4]}, "b": {"at": "09:01", "days": [0]}}
    monday9 = datetime.datetime(2026, 12, 21, 9, 0, 30)
    last = {}
    assert R.due(sch, monday9, last) == ["a"]
    last["a"] = monday9.strftime("%Y-%m-%d %H:%M")
    assert R.due(sch, monday9, last) == [], "not twice in the same minute"
    assert R.due(sch, datetime.datetime(2026, 12, 26, 9, 0), {}) == [], "Saturday is not one of its days"
