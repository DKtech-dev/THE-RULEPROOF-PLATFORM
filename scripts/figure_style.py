"""Shared look of RuleProof's figures: the website's palette and type, and text outlined to paths.

GitHub shows README images under a content security policy that blocks web fonts, so a figure
that names Schibsted Grotesk or JetBrains Mono would fall back to whatever the reader's system has. Every
figure is therefore drawn with ordinary <text> elements and then passed through outline(), which
replaces each one with a path built from the font files the website serves (site/src/assets/fonts).
The figure keeps its accessible name in aria-label.
"""
from __future__ import annotations

import html
import os
import re
from functools import lru_cache

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FONTS = os.path.join(ROOT, "site", "src", "assets", "fonts")

# The website's tokens (site/src/assets/theme.css), as hex for SVG.
PAPER = "#f8fbfc"
RAISED = "#fcfeff"
PAPER_2 = "#f0f5f7"
RULE = "#d8e0e4"
RULE_STRONG = "#bec7ce"
INK = "#0f1f35"
INK_2 = "#3d4a5c"
MUTED = "#586677"
FAINT = "#7b8ba0"
ACCENT = "#0f766e"
ACCENT_INK = "#0b5d56"
ACCENT_WASH = "#dff5f2"
SET_OLD = "#e5eaf0"
SET_NEW = "#c8eee8"
LOST_FILL = "#f6c88f"
GLOW = "#52d7c1"
EQ, BROAD, NARROW, CHANGED, UND = "#2457c5", "#0a8f80", "#c27a12", "#c92038", "#a3afbd"
T_NARROW, T_BROAD = "#9a5b0a", "#0b6f64"
ERR = "#b42318"
VERDICT = {"EQUIVALENT": EQ, "BROADENED": BROAD, "NARROWED": NARROW, "CHANGED": CHANGED, "UNDETERMINED": UND}

SANS = "Schibsted Grotesk"
SLAB = "Schibsted Grotesk Display"   # headings: the same face as the site's display type, at most weight 500
MONO = "JetBrains Mono"

_FILES = {SANS: "SchibstedGrotesk-var.woff2", SLAB: "SchibstedGrotesk-var.woff2", MONO: "JetBrainsMono-var.woff2",
          "math": "STIXTwoMath-subset.woff2"}


def esc(value):
    return html.escape(str(value), quote=True)


def text(x, y, value, size=13, fill=INK, anchor="start", weight=400, family=SANS, spacing=None):
    attrs = f'x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" font-family="{family}"'
    if anchor != "start":
        attrs += f' text-anchor="{anchor}"'
    if spacing:
        attrs += f' letter-spacing="{spacing}"'
    return f'<text {attrs} xml:space="preserve">{esc(value)}</text>'


def svg(width, height, body, label, background=PAPER, radius=14, border=True):
    frame = (f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="{radius}" fill="{background}"'
             + (f' stroke="{RULE}"/>' if border else '/>'))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
            f'role="img" aria-label="{esc(label)}">{frame}{body}</svg>\n')


# ---- outlining ---------------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _font(family, weight):
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    if family == SLAB:
        weight = min(weight, 500)
    if family == "math":
        return TTFont(os.path.join(FONTS, _FILES["math"]))
    font = TTFont(os.path.join(FONTS, _FILES[family]))
    if "fvar" in font:
        axis = {a.axisTag: (a.minValue, a.maxValue) for a in font["fvar"].axes}["wght"]
        font = instancer.instantiateVariableFont(font, {"wght": max(axis[0], min(axis[1], weight))})
    return font


def _family(attr):
    attr = attr or SANS
    if "Mono" in attr or "mono" in attr:
        return MONO
    if "Display" in attr:
        return SLAB
    return SANS


def _glyphs(value, family, weight):
    """(font, glyph name, advance in font units) for each character, falling back to the math subset."""
    out = []
    for ch in value:
        for fam in (family, "math", SANS):
            font = _font(fam, weight if fam != "math" else 400)
            name = font.getBestCmap().get(ord(ch))
            if name:
                out.append((font, name, font["hmtx"][name][0]))
                break
        else:
            font = _font(family, weight)
            out.append((font, None, font["hmtx"][font.getBestCmap()[32]][0]))
    return out


def _glyph_path(font, name):
    """A glyph's outline in font units (y up), decomposed, as compact path data."""
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.svgPathPen import SVGPathPen
    glyph_set = font.getGlyphSet()
    rec = DecomposingRecordingPen(glyph_set)
    glyph_set[name].draw(rec)
    pen = SVGPathPen(None, ntos=lambda v: f"{v:.0f}")
    rec.replay(pen)
    return pen.getCommands()


_TEXT = re.compile(r"<text\b([^>]*)>(.*?)</text>", re.S)
_ATTR = re.compile(r'([\w:-]+)="([^"]*)"')


def outline(svg_source):
    """Replace every <text> element with outlined glyphs. Each glyph is defined once in <defs> and
    placed with <use>, which keeps a figure with a lot of text small."""
    defs, ids = [], {}

    def glyph_id(font, name):
        key = (id(font), name)
        if key not in ids:
            d = _glyph_path(font, name)
            ids[key] = f"g{len(ids)}" if d else None
            if d:
                defs.append(f'<path id="{ids[key]}" d="{d}"/>')
        return ids[key]

    def replace(m):
        attrs = dict(_ATTR.findall(m.group(1)))
        value = html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))
        if "xml:space" not in attrs:
            value = re.sub(r"\s+", " ", value).strip()
        weight = int(float(attrs.get("font-weight", 400)))
        family = _family(attrs.get("font-family"))
        x, y = float(attrs.get("x", 0)), float(attrs.get("y", 0))
        size = float(attrs.get("font-size", 13))
        spacing = float(attrs.get("letter-spacing", 0) or 0)
        anchor = attrs.get("text-anchor", "start")
        glyphs = _glyphs(value, family, weight)
        widths = [adv * size / font["head"].unitsPerEm for font, _, adv in glyphs]
        total = sum(widths) + spacing * max(len(glyphs) - 1, 0)
        cursor = x - (total / 2 if anchor == "middle" else total if anchor == "end" else 0)
        uses = []
        for (font, name, _), w in zip(glyphs, widths):
            gid = glyph_id(font, name) if name else None
            if gid:
                k = size / font["head"].unitsPerEm
                uses.append(f'<use href="#{gid}" transform="matrix({k:.5f} 0 0 {-k:.5f} {cursor:.2f} {y:.2f})"/>')
            cursor += w + spacing
        extra = f' opacity="{attrs["opacity"]}"' if "opacity" in attrs else ""
        return f'<g fill="{attrs.get("fill", INK)}"{extra}>' + "".join(uses) + "</g>" if uses else ""

    body = _TEXT.sub(replace, svg_source)
    if defs:
        body = re.sub(r"(<svg\b[^>]*>)", lambda m: m.group(1) + "<defs>" + "".join(defs) + "</defs>", body, count=1)
    return body


def write(path, svg_source):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(outline(svg_source))


def measure(value, size=13, family=SANS, weight=400):
    """Advance width of a string in pixels, from the same font files outline() uses."""
    return sum(adv * size / font["head"].unitsPerEm for font, _, adv in _glyphs(str(value), _family(family), weight))
