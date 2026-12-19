"""Build freedive.ico from icon.png (the app icon, rendered from icon.svg next to it).

    python make_icon.py OUT.ico
Pillow only (a dependency of the brain already).
"""

import sys
from pathlib import Path

from PIL import Image

SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)]


def main() -> None:
    src = Image.open(Path(__file__).with_name("icon.png")).convert("RGBA")
    src.save(sys.argv[1], sizes=SIZES)


if __name__ == "__main__":
    main()
