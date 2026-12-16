"""Builds freedive.run in three languages from src/: English at /, Spanish
at /es/, Portuguese at /pt/. English is always the default; nothing
redirects by the browser's language.

    python site/build.py      (writes site/public/index.html, es/, pt/, app.js)
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))
from i18n import T  # noqa: E402

LANGS = {"en": ("en", "/", "EN"), "es": ("es", "/es/", "ES"), "pt": ("pt-BR", "/pt/", "PT")}
SITE = "https://freedive.run"


def translate(html: str, lang: str) -> str:
    """The page's text and attributes in `lang`; styles and drawings untouched."""
    if lang == "pt":
        return html
    col = {"en": 1, "es": 2}[lang]
    pairs = sorted(((pt, row[col]) for row in T for pt in [row[0]]), key=lambda p: -len(p[0]))
    # Never inside <style>…</style> or the hidden <svg> of symbols.
    parts = re.split(r"(<style>.*?</style>|<svg width=\"0\".*?</svg>)", html, flags=re.S)
    for i in range(0, len(parts), 2):
        for pt, tr in pairs:
            parts[i] = parts[i].replace(pt, tr)
    return "".join(parts)


def switcher(lang: str) -> str:
    links = []
    for code, (_, path, label) in LANGS.items():
        cur = ' aria-current="page"' if code == lang else ""
        links.append(f'<a href="{path}" hreflang="{LANGS[code][0]}" lang="{LANGS[code][0]}"{cur}>{label}</a>')
    return '<div class="lang" role="navigation" aria-label="Language">' + "".join(links) + "</div>"


def page(src: str, lang: str) -> str:
    html_lang, path, _ = LANGS[lang]
    alternates = "\n".join(
        f'<link rel="alternate" hreflang="{LANGS[c][0]}" href="{SITE}{LANGS[c][1]}">' for c in LANGS
    ) + f'\n<link rel="alternate" hreflang="x-default" href="{SITE}/">'
    out = (src.replace("{{LANG}}", html_lang).replace("{{URL}}", SITE + path).replace("{{HREFLANG}}", alternates)
           .replace("{{LANGSWITCH}}", switcher(lang)).replace("{{L}}", lang))
    out = translate(out, lang)
    left = re.findall(r"\{\{\w+\}\}", out)
    if left:
        raise SystemExit(f"{lang}: markers left: {left}")
    return out


def check(html: str, lang: str) -> None:
    """No Portuguese left in an English or Spanish page's visible text."""
    if lang == "pt":
        return
    body = re.sub(r"<style>.*?</style>|<svg width=\"0\".*?</svg>|<script.*?</script>", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", body)
    for word in ("você", "Você", "não ", " é ", "também", "Tela toda", "Bloco de Notas", "assinatura"):
        if word in text:
            at = text.index(word)
            raise SystemExit(f"{lang}: Portuguese left: …{text[max(0, at - 60):at + 60]}…")


def main() -> None:
    src = (HERE / "src" / "index.html").read_text(encoding="utf-8")
    out = HERE / "public"
    for lang, (_, path, _) in LANGS.items():
        html = page(src, lang)
        check(html, lang)
        target = out / path.strip("/") / "index.html" if path != "/" else out / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
        print("ok", target.relative_to(HERE))
    shutil.copyfile(HERE / "src" / "app.js", out / "app.js")


if __name__ == "__main__":
    main()
