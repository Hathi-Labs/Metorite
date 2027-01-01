"""Make the icons of the app from the mark of the workbench. Run it only when the mark changes: python icons.py"""

import re
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SVG = HERE.parent / "foreman" / "src" / "screen" / "web" / "icon.svg"
OUT = HERE / "icons"
# The status colours of the workbench (globals.css): the dot of each tray state.
DOTS = {"ready": None, "ask": "#f5a524", "problem": "#e5484d", "paused": "#8b8d98"}


def mark(size: int, colour: str) -> Image.Image:
    """The mark. Its path has only straight lines and curves that end near them, so its corners are enough at icon size."""
    big = 1024
    paths = re.findall(r' d="([^"]+)"', SVG.read_text(encoding="utf-8"))
    mask = Image.new("L", (big, big), 0)
    for path in paths:
        for part in re.split(r"[Zz]", path):
            nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", part)]
            pts = [((x + 8) * big / 933, y * big / 933) for x, y in zip(nums[::2], nums[1::2], strict=False)]
            if len(pts) > 2:
                one = Image.new("L", (big, big), 0)
                ImageDraw.Draw(one).polygon(pts, fill=255)
                from PIL import ImageChops

                mask = ImageChops.difference(mask, one)  # even-odd
    img = Image.new("RGBA", (big, big), colour)
    img.putalpha(mask)
    return img.resize((size, size), Image.LANCZOS)


def tile(size: int, faded: bool = False) -> Image.Image:
    """The mark on a dark tile, so that it reads on a light and on a dark taskbar."""
    big = 512
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((8, 8, big - 8, big - 8), 112, fill="#17181c")
    m = mark(372, "#8b8d98" if faded else "#ffffff")
    img.alpha_composite(m, (70, 70))
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    tile(512).save(OUT / "icon.png")
    tile(256).save(OUT / "icon.ico", sizes=[(s, s) for s in (16, 20, 24, 32, 48, 64, 256)])
    for name, dot in DOTS.items():
        img = tile(256, faded=name == "paused")
        if dot:
            d = ImageDraw.Draw(img)
            d.ellipse((136, 136, 256, 256), fill=(0, 0, 0, 0))
            d.ellipse((150, 150, 250, 250), fill=dot)
        img.resize((32, 32), Image.LANCZOS).save(OUT / f"tray-{name}.png")


if __name__ == "__main__":
    main()
