"""Builds vidae-doe-plate.ttf, the app's font, from the original vidae-doe.ttf.

The original puts its whole line box above the baseline (no descent), so
text set in it sits low in buttons and labels. This copy keeps every glyph
as-is and only changes the line box to 7 font pixels above the baseline and
none below (centred on the capitals, which sit 1-6 above it), with a
family name of its own so it can't clash with an installed Vidae Doe.
It also redraws ")" as the mirror image of "(" - the original's ")" is a
copy of "(". Allowed by the font's license (OFL.txt, no reserved font name).

Needs fontTools (`pip install fonttools`), which the app itself doesn't:
    python assets/fonts/adjust_vidae.py path/to/vidae-doe.ttf
"""
import sys
from pathlib import Path

from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

FAMILY = "Vidae Doe Plate"
NATIVE_SIZE = 6  # font pixels per em
ASCENT, DESCENT = 7, 0  # font pixels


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
    mirrorParenthesis(font)
    font.save(destination)


def mirrorParenthesis(font):
    cmap = font.getBestCmap()
    left, right = cmap[ord("(")], cmap[ord(")")]
    glyphs = font.getGlyphSet()
    source = font["glyf"][left]
    source.recalcBounds(font["glyf"])
    pen = TTGlyphPen(glyphs)
    # Mirrored in place (across its own left-right extent); reversed so the
    # outline still winds the right way.
    glyphs[left].draw(TransformPen(ReverseContourPen(pen), (-1, 0, 0, 1, source.xMin + source.xMax, 0)))
    mirrored = pen.glyph()
    mirrored.recalcBounds(font["glyf"])
    font["glyf"][right] = mirrored
    font["hmtx"][right] = (font["hmtx"][left][0], mirrored.xMin)


if __name__ == "__main__":
    adjust(sys.argv[1], Path(__file__).with_name("vidae-doe-plate.ttf"))
