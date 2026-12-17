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


def test_tesseract_tsv_lines():
    tsv = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
           "4\t1\t1\t1\t1\t0\t60\t60\t300\t30\t-1\t\n"
           "5\t1\t1\t1\t1\t1\t60\t60\t40\t30\t95\tCPF:\n"
           "5\t1\t1\t1\t1\t2\t110\t60\t180\t30\t93\t529.982.247-25\n"
           "5\t1\t2\t1\t1\t1\t60\t120\t80\t30\t90\tSaldo\n"
           "5\t1\t2\t1\t1\t2\t150\t120\t10\t30\t10\t \n")
    lines = shield.parse_tsv(tsv)
    assert [[w.text for w in line] for line in lines] == [["CPF:", "529.982.247-25"], ["Saldo"]]
    assert lines[0][1].box == (110.0, 60.0, 180.0, 30.0)
    assert [k for k, _ in shield.find_private(lines)] == ["cpf"]


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shield.available(), reason="tesseract needed")
def test_covers_them_on_a_real_frame_on_linux():
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1280, 720), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("DejaVuSans.ttf", 24)
    for i, t in enumerate(["Saldo disponivel", "R$ 12.345,67", "CPF: 529.982.247-25",
                           "Numero do cartao: 5500 0000 0000 0004", "Preco do euro hoje: R$ 6,12"]):
        d.text((60, 60 + i * 60), t, fill="black", font=f)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    out, covered = asyncio.run(shield.redact(buf.getvalue()))
    assert sorted(covered) == ["balance", "card", "cpf"]
    assert out != buf.getvalue()


def test_private_text_on_plain_strings():
    assert shield.private_text("CPF 529.982.247-25") == ("CPF [oculto pelo FreeDive]", ["cpf"])
    assert shield.private_text("Cartão 5500 0000 0000 0004")[1] == ["card"]
    assert shield.private_text("Saldo: R$ 1.234,56")[0] == "Saldo: [oculto pelo FreeDive]"
    assert shield.private_text("Preço: R$ 6,12") == ("Preço: R$ 6,12", []), "a price is not a balance"
    assert shield.private_text("Pedido 12345678901")[1] == [], "11 digits that are not a valid CPF stay"
