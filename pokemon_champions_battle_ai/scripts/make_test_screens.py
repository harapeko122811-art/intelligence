"""Generate synthetic battle screenshots for OCR tests (not real game captures)."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"


def screen(path, lines, size=(1280, 720), blur=0):
    img = Image.new("RGB", size, (235, 240, 245))
    d = ImageDraw.Draw(img)
    for (x, y, text, pt) in lines:
        d.text((x, y), text, fill=(20, 20, 20), font=ImageFont.truetype(FONT, pt))
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    img.save(path)


def main(out="tests/fixtures/images"):
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    hud = [(820, 60, "ガブリアス Lv.50", 36), (820, 110, "72%", 36),
           (80, 470, "ドドゲザン Lv.50", 36), (80, 520, "150/187", 36), (80, 570, "まひ", 32),
           (120, 640, "相手の ガブリアスの じしん！", 36)]
    screen(o / "synthetic_battle.png", hud)
    screen(o / "synthetic_blurry.png", hud, blur=6)
    screen(o / "synthetic_weather.png", [(100, 600, "日差しが 強くなった！", 40), (820, 60, "Garchomp Lv.50", 36),
                                         (820, 110, "45%", 36)])


if __name__ == "__main__":
    main(*sys.argv[1:])
