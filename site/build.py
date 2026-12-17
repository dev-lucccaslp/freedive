"""Builds freedive.run in three languages from src/: English at /, Spanish
at /es/, Portuguese at /pt/. English is always the default; nothing
redirects by the browser's language.

    python site/build.py      (writes site/public/index.html, es/, pt/, app.js)

src/index.html is the page with {{t.key}} (text) and {{a.key}} (attribute)
where the words go; src/i18n.py has the words. The icons are Phosphor's
(MIT, src/icons/LICENSE), inlined because the site loads nothing from
elsewhere.
"""

from __future__ import annotations

import hashlib
import html
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
sys.path.insert(0, str(SRC))
from i18n import T  # noqa: E402

LANGS = {"en": ("en", "/", "EN", 1), "es": ("es", "/es/", "ES", 2), "pt": ("pt-BR", "/pt/", "PT", 0)}
SITE = "https://freedive.run"


def icons() -> str:
    out = []
    for f in sorted((SRC / "icons").glob("*.svg")):
        body = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", f.read_text(encoding="utf-8").strip())
        out.append(f'<symbol id="i-{f.stem}" viewBox="0 0 256 256" fill="currentColor">{body}</symbol>')
    return "\n".join(out)


def drop(d: str) -> str:
    """FreeDive's pointer (the companion), ready to change state: side, body, water, shading, shine, check."""
    return ('<svg class="drop" viewBox="0 0 28 28" aria-hidden="true">'
            f'<path class="d-body" d="{d}" transform="translate(1.35 1.6)"/>'  # the pointer's short 3D side
            f'<path d="{d}" transform="translate(1.35 1.6)" fill="#0b2747" opacity=".35"/>'
            f'<path class="d-body" d="{d}"/>'
            '<g clip-path="url(#dclip)"><rect class="d-water" x="0" y="0" width="28" height="28"/></g>'
            f'<path d="{d}" fill="url(#dshade)"/>'
            '<ellipse cx="6.6" cy="7.6" rx="3.6" ry="1.1" transform="rotate(76.2 6.6 7.6)" fill="#fff" opacity=".42"/>'
            '<path class="d-check" d="M7.4 12.9l2.4 2.4 4.6-5.2" fill="none" stroke="#fff" stroke-width="2.1" '
            'stroke-linecap="round" stroke-linejoin="round" pathLength="1"/></svg>')


FLAGS = {"en": ("us", "English"), "es": ("es", "Español"), "pt": ("br", "Português")}


def switcher(lang: str) -> str:
    """The language menu: the current flag and code; open, the three. A
    <details>, so it works without JavaScript (app.js only closes it on a
    click outside)."""
    def flag(code: str) -> str:
        return f'<img src="/flags/{FLAGS[code][0]}.svg" alt="" width="20" height="15">'

    items = []
    for code, (hl, path, label, _) in LANGS.items():
        cur = ' aria-current="page"' if code == lang else ""
        items.append(f'<li><a href="{path}" hreflang="{hl}" lang="{hl}"{cur}>{flag(code)}{FLAGS[code][1]}</a></li>')
    return ('<details class="lang"><summary aria-label="Language: ' + FLAGS[lang][1] + '">' + flag(lang)
            + LANGS[lang][2] + '<svg aria-hidden="true"><use href="#i-caret-down"/></svg></summary><ul>'
            + "".join(items) + "</ul></details>")


def page(src: str, lang: str) -> str:
    hl, path, _, col = LANGS[lang]
    alternates = "\n".join(f'<link rel="alternate" hreflang="{LANGS[c][0]}" href="{SITE}{LANGS[c][1]}">' for c in LANGS)
    alternates += f'\n<link rel="alternate" hreflang="x-default" href="{SITE}/">'
    out = (src.replace("{{LANG}}", hl).replace("{{URL}}", SITE + path).replace("{{HREFLANG}}", alternates)
           .replace("{{LANGSWITCH}}", switcher(lang)))

    def word(m: re.Match) -> str:
        kind, key = m.group(1), m.group(2)
        if key not in T:
            raise SystemExit(f"{lang}: no words for {{{{{kind}.{key}}}}}")
        return html.escape(T[key][col], quote=(kind == "a"))

    out = re.sub(r"\{\{(t|a)\.(\w+)\}\}", word, out)
    left = re.findall(r"\{\{[\w.:]+\}\}", out)
    if left:
        raise SystemExit(f"{lang}: markers left: {left}")
    return out


def check(out: str, lang: str) -> None:
    body = re.sub(r"<style>.*?</style>|<svg width=\"0\".*?</svg>|<script.*?</script>", "", out, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    for dash in ("—", "–"):
        if dash in out:
            raise SystemExit(f"{lang}: a long dash is on the page")
    if lang != "pt":
        for word in ("você", "Você", " não ", "assinatura", "Tela toda", "Bloco de Notas"):
            if word in text:
                at = text.index(word)
                raise SystemExit(f"{lang}: Portuguese left: …{text[max(0, at - 60):at + 60]}…")


def main() -> None:
    src = (SRC / "index.html").read_text(encoding="utf-8")
    brand = (SRC / "brand.svg").read_text(encoding="utf-8")
    m = re.search(r'<symbol id="drop"[^>]*>\s*<path d="([^"]+)"', brand)
    if not m:
        raise SystemExit("brand.svg: no drop")
    src = (src.replace("{{BRAND}}", brand.strip()).replace("{{ICONS}}", icons())
           .replace("{{DROP_D}}", m.group(1)).replace("{{DROP}}", drop(m.group(1))))
    # Browsers keep a favicon by its address: the address changes with the picture.
    iconv = hashlib.sha256((HERE / "public" / "logo.svg").read_bytes()
                           + (HERE / "public" / "apple-touch-icon.png").read_bytes()).hexdigest()[:8]
    src = src.replace("{{ICONV}}", iconv)
    out = HERE / "public"
    for lang, (_, path, _, _) in LANGS.items():
        html_ = page(src, lang)
        check(html_, lang)
        target = out / path.strip("/") / "index.html" if path != "/" else out / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_, encoding="utf-8")
        print("ok", target.relative_to(HERE), f"{len(html_) // 1024} KB")
    shutil.copyfile(SRC / "app.js", out / "app.js")
    # curl -fsSL https://freedive.run/linux.sh | bash: the one-line Linux install.
    shutil.copyfile(HERE.parent / "freedive" / "packaging" / "linux" / "get.sh", out / "linux.sh")


if __name__ == "__main__":
    main()
