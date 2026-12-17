"""Privacy shield: private data is covered on the screenshot before it goes
to the model.

Windows' own text recognition (Windows.Media.Ocr, about 20 ms a frame) or,
on Linux, Tesseract (the `tesseract` program from the distribution, under a
second a frame) reads the frame; CPF and CNPJ numbers, card numbers (checked with the
Luhn sum), security codes and account balances are covered with a solid box,
and the model is told that the boxes are FreeDive's. Nothing is sent
anywhere to do this.

Where the recognizer is missing (the `shield` extra on Windows, the
tesseract-ocr package on Linux) `available()` is False and frames go as they are; the app says so. A frame
the recognizer fails on also goes as it is, logged: the shield helps, it is
not a guarantee.

`find_private(lines)` is pure and tested on its own; `redact` does the OCR
and the drawing.
"""

from __future__ import annotations

import io
import re
import sys
from dataclasses import dataclass

# ---------------------------------------------------------------- what counts as private

_CPF = re.compile(r"(?<![\d.])\d{3}\.\d{3}\.\d{3}-\d{2}(?![\d])|(?<!\d)\d{11}(?!\d)")
_CNPJ = re.compile(r"(?<![\d.])\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)|(?<!\d)\d{14}(?!\d)")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_CVV = re.compile(r"(?i)\b(?:cvv|cvc|cvv2|c[oó]digo de seguran[cç]a|security code)\b\D{0,4}(\d{3,4})(?!\d)")
_MONEY = re.compile(r"(?:R\$|US\$|U\$|\$|€|£)\s?-?\d[\d.,]*")
_BALANCE = re.compile(r"(?i)\b(?:saldo|balance|limite dispon[ií]vel|available credit|available balance|disponível para saque"
                      r"|patrim[oô]nio|investimentos? total)\b")


def _cpf_ok(digits: str) -> bool:
    if len(digits) != 11 or digits == digits[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d) * (n + 1 - i) for i, d in enumerate(digits[:n]))
        if (s * 10 % 11) % 10 != int(digits[n]):
            return False
    return True


def _cnpj_ok(digits: str) -> bool:
    if len(digits) != 14 or digits == digits[0] * 14:
        return False
    for n, weights in ((12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]), (13, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])):
        s = sum(int(d) * w for d, w in zip(digits[:n], weights))
        r = s % 11
        if (0 if r < 2 else 11 - r) != int(digits[n]):
            return False
    return True


def _luhn_ok(digits: str) -> bool:
    if not 13 <= len(digits) <= 19 or digits == digits[0] * len(digits):
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


@dataclass(frozen=True)
class Word:
    text: str
    box: tuple[float, float, float, float]  # x, y, w, h in frame pixels


def find_private(lines: list[list[Word]]) -> list[tuple[str, tuple[float, float, float, float]]]:
    """(kind, box) for each private thing on the recognized lines. A line is
    its words in order; a match across words covers all of them."""
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    balance_next = False
    for words in lines:
        if not words:
            continue
        text, spans = "", []
        for w in words:
            if text:
                text += " "
            spans.append((len(text), len(text) + len(w.text), w))
            text += w.text

        def cover(kind: str, a: int, b: int) -> None:
            hit = [w.box for s, e, w in spans if s < b and e > a]
            if hit:
                x0 = min(h[0] for h in hit)
                y0 = min(h[1] for h in hit)
                x1 = max(h[0] + h[2] for h in hit)
                y1 = max(h[1] + h[3] for h in hit)
                out.append((kind, (x0, y0, x1 - x0, y1 - y0)))

        for m in _CNPJ.finditer(text):
            if _cnpj_ok(re.sub(r"\D", "", m.group())):
                cover("cnpj", m.start(), m.end())
        for m in _CPF.finditer(text):
            if _cpf_ok(re.sub(r"\D", "", m.group())):
                cover("cpf", m.start(), m.end())
        for m in _CARD.finditer(text):
            if _luhn_ok(re.sub(r"\D", "", m.group())):
                cover("card", m.start(), m.end())
        for m in _CVV.finditer(text):
            cover("cvv", m.start(1), m.end(1))
        has_balance = bool(_BALANCE.search(text))
        if has_balance or balance_next:
            for m in _MONEY.finditer(text):
                cover("balance", m.start(), m.end())
        # "Saldo" alone on its line: the amount is usually on the next one.
        balance_next = has_balance and not _MONEY.search(text)
    return out


def private_text(text: str) -> tuple[str, list[str]]:
    """The same rules on plain text (an accessibility element's name or value):
    each private thing replaced by a marker. (text, kinds found)."""
    words = [Word(w, (0.0, 0.0, 0.0, 0.0)) for w in text.split(" ")]
    found = find_private([words])
    if not found:
        return text, []
    kinds: list[str] = []
    out = text
    for kind, pattern, check in (("cnpj", _CNPJ, _cnpj_ok), ("cpf", _CPF, _cpf_ok), ("card", _CARD, _luhn_ok)):
        def sub(m, kind=kind, check=check):
            if check(re.sub(r"\D", "", m.group())):
                kinds.append(kind)
                return "[oculto pelo FreeDive]"
            return m.group()
        out = pattern.sub(sub, out)
    def cvv(m):
        kinds.append("cvv")
        return m.group().replace(m.group(1), "[oculto pelo FreeDive]")
    out = _CVV.sub(cvv, out)
    if _BALANCE.search(out):
        out, k = _MONEY.subn("[oculto pelo FreeDive]", out)
        kinds += ["balance"] * k
    return out, kinds


def redact_elements(elements: list, keys: tuple[str, ...]) -> list[str]:
    """Covers private text in an element table's text fields, in place.
    Returns the kinds covered (for the log)."""
    kinds: list[str] = []
    for e in elements:
        if not isinstance(e, dict):
            continue
        for k in keys:
            v = e.get(k)
            if isinstance(v, str) and v:
                e[k], found = private_text(v)
                kinds += found
    return kinds


# ---------------------------------------------------------------- recognizing and covering

TESSERACT_TIMEOUT_S = 6.0


def _tesseract() -> str | None:
    import shutil

    return shutil.which("tesseract")


def _tesseract_langs(exe: str) -> str:
    """por+eng+spa, as far as they are installed (eng at least)."""
    import subprocess

    try:
        have = set(subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=5).stdout.split())
    except (OSError, subprocess.SubprocessError):
        have = set()
    return "+".join([lang for lang in ("por", "eng", "spa") if lang in have] or ["eng"])


def parse_tsv(tsv: str) -> list[list[Word]]:
    """Tesseract's TSV output as lines of words (level 5 rows, grouped by
    block, paragraph and line)."""
    lines: dict[tuple[str, str, str], list[Word]] = {}
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5" or not cols[11].strip():
            continue
        try:
            x, y, w, h = (float(c) for c in cols[6:10])
        except ValueError:
            continue
        lines.setdefault((cols[2], cols[3], cols[4]), []).append(Word(cols[11].strip(), (x, y, w, h)))
    return list(lines.values())


async def _recognize_tesseract(jpeg: bytes) -> list[list[Word]]:
    import asyncio
    import subprocess

    exe = _tesseract()
    if exe is None:
        return []

    def run() -> str:
        out = subprocess.run([exe, "stdin", "stdout", "-l", _tesseract_langs(exe), "--psm", "11", "tsv"],
                             input=jpeg, capture_output=True, timeout=TESSERACT_TIMEOUT_S)
        if out.returncode != 0:
            raise RuntimeError("tesseract failed")
        return out.stdout.decode("utf-8", "replace")

    return parse_tsv(await asyncio.to_thread(run))


def available() -> bool:
    """A text recognizer is here: Windows' own (with a language), or Tesseract on Linux."""
    if sys.platform.startswith("linux"):
        return _tesseract() is not None
    if sys.platform != "win32":
        return False
    try:
        from winrt.windows.media.ocr import OcrEngine  # noqa: F401
    except Exception:  # noqa: BLE001 - the shield extra is not installed
        return False
    try:
        from winrt.windows.media.ocr import OcrEngine

        return OcrEngine.try_create_from_user_profile_languages() is not None
    except Exception:  # noqa: BLE001
        return False


async def _recognize(jpeg: bytes) -> list[list[Word]]:
    if sys.platform != "win32":
        return await _recognize_tesseract(jpeg)
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(jpeg)
    await writer.store_async()
    writer.detach_stream()
    stream.seek(0)
    bitmap = await (await BitmapDecoder.create_async(stream)).get_software_bitmap_async()
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        return []
    result = await engine.recognize_async(bitmap)
    return [[Word(w.text, (w.bounding_rect.x, w.bounding_rect.y, w.bounding_rect.width, w.bounding_rect.height))
             for w in line.words] for line in result.lines]


def cover(jpeg: bytes, boxes: list[tuple[float, float, float, float]], pad: int = 4) -> bytes:
    """The frame with each box filled (a little larger, for antialiased edges)."""
    from PIL import Image, ImageDraw

    with Image.open(io.BytesIO(jpeg)) as im:
        img = im.convert("RGB")
    d = ImageDraw.Draw(img)
    for x, y, w, h in boxes:
        d.rounded_rectangle((x - pad, y - pad, x + w + pad, y + h + pad), radius=4, fill=(58, 63, 72))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


async def redact(jpeg: bytes) -> tuple[bytes, list[str]]:
    """(the frame to send, the kinds covered). Unchanged when nothing private
    is seen. Raises when the recognizer fails (the caller decides)."""
    found = find_private(await _recognize(jpeg))
    if not found:
        return jpeg, []
    return cover(jpeg, [b for _, b in found]), [k for k, _ in found]


NOTE = ("Some areas of the screenshot are covered by dark boxes: FreeDive hid private data there "
        "(ID or card numbers, balances) before sending it. Do not try to read them or ask the user for them; "
        "work around them, and if the task needs that value, say so with say.")
