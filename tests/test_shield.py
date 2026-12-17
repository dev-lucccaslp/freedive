"""The privacy shield: what is private (pure), and covering it on a real frame
with Windows' text recognizer where it is installed."""

import asyncio
import io
import sys

import pytest

from freedive import shield
from freedive.shield import Word, find_private


def line(*words, y=10):
    out, x = [], 10
    for w in words:
        out.append(Word(w, (x, y, 10 * len(w), 20)))
        x += 10 * len(w) + 8
    return out


def kinds(lines):
    return [k for k, _ in find_private(lines)]


def test_valid_cpf_and_cnpj_only():
    assert kinds([line("CPF:", "529.982.247-25")]) == ["cpf"]
    assert kinds([line("CPF:", "123.456.789-00")]) == [], "wrong check digits: not a CPF"
    assert kinds([line("CNPJ", "11.222.333/0001-81")]) == ["cnpj"]
    assert kinds([line("11222333000181")]) == ["cnpj"]


def test_cards_pass_the_luhn_check_and_cover_all_their_words():
    found = find_private([line("Cartão", "5500", "0000", "0000", "0004", "validade", "12/29")])
    assert [k for k, _ in found] == ["card"]
    x, _, w, _ = found[0][1]
    assert x > 10 and w > 4 * 40, "the four groups, not the word Cartão"
    assert kinds([line("Pedido", "1234", "5678", "9012", "3456")]) == [], "not a card number"
    assert kinds([line("CVV", "123")]) == ["cvv"]


def test_balances_but_not_any_price():
    assert kinds([line("Saldo", "disponível"), line("R$", "12.345,67", y=40)]) == ["balance"]
    assert kinds([line("Saldo:", "R$", "980,00")]) == ["balance"]
    assert kinds([line("Preço", "do", "euro", "hoje:", "R$", "6,12")]) == [], "a price is not private"


@pytest.mark.skipif(sys.platform != "win32" or not shield.available(), reason="Windows text recognizer needed")
def test_covers_them_on_a_real_frame():
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1280, 720), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 22)
    for i, t in enumerate(["Saldo disponível", "R$ 12.345,67", "CPF: 529.982.247-25",
                           "Número do cartão: 5500 0000 0000 0004", "Preço do euro hoje: R$ 6,12"]):
        d.text((60, 60 + i * 60), t, fill="black", font=f)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    out, covered = asyncio.run(shield.redact(buf.getvalue()))
    assert sorted(covered) == ["balance", "card", "cpf"]
    assert out != buf.getvalue()
