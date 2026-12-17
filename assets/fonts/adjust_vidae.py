"""Builds vidae-plate.ttf, the app's font, from the original vidae.ttf.

The original puts its whole line box above the baseline (no descent), so
text set in it sits low in buttons and labels. This copy keeps every glyph
as-is and only changes the line box to 9 font pixels above the baseline and
1 below, with a family name of its own so it can't clash with an installed
Vidae. Allowed by the font's license (OFL.txt, no reserved font name).

Needs fontTools (`pip install fonttools`), which the app itself doesn't:
    python assets/fonts/adjust_vidae.py path/to/vidae.ttf
"""
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

FAMILY = "Vidae Plate"
NATIVE_SIZE = 10  # font pixels per em
ASCENT, DESCENT = 9, 1  # font pixels


def adjust(source, destination):
    font = TTFont(source)
    pixel = font["head"].unitsPerEm / NATIVE_SIZE
    ascent, descent = round(ASCENT * pixel), round(DESCENT * pixel)
    hhea, os2 = font["hhea"], font["OS/2"]
    hhea.ascent = os2.sTypoAscender = os2.usWinAscent = ascent
    hhea.descent = os2.sTypoDescender = -descent
    os2.usWinDescent = descent
    hhea.lineGap = os2.sTypoLineGap = 0
    for record in font["name"].names:
        if record.nameID in (1, 16):
            record.string = FAMILY
        elif record.nameID == 4:
            record.string = f"{FAMILY} Regular"
        elif record.nameID == 6:
            record.string = FAMILY.replace(" ", "")
    font.save(destination)


if __name__ == "__main__":
    adjust(sys.argv[1], Path(__file__).with_name("vidae-plate.ttf"))
