"""fontvm: write small programs that run inside a font.

The text is a tape. Each lookup is one pass over it, left to right, and it sees what it has already
changed, so one lookup is a finite-state machine of any reach. Variables live on the tape too, as
registers: invisible, zero-width mark glyphs inserted next to letters. A pass can be told to see only
some of the registers, so two of them can be far apart in the text and still be neighbours.

    vm = VM("My Font", base="mono", palettes={"light": {"hot": "#f00"}, "dark": {"hot": "#f88"}})
    n = vm.reg("n", range(10))                        # n.u (unset), n.0 ... n.9
    vm.lookup("insert", f"sub {vm.g('a')} by {vm.g('a')} n.u;")
    vm.lookup("count", [f"sub n.{i} n.u' by n.{i+1};" for i in range(9)] + ["sub n.u' by n.0;"], see=n.all)
    vm.save("out/MyFont")
    print(vm.shape("banana"))

Rules are Adobe feature syntax. The program goes in `ccmp`, which browsers and editors never switch
off, so it keeps working with letter-spacing and with ligatures disabled. Movement goes in `curs`.
"""

import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fontTools import subset
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from compiler import Compiler, layout

BASE = Path(__file__).resolve().parent / "base"
TEXT = 0xFFFF  # paint with whatever colour the text has
ASCII = "".join(map(chr, range(0x20, 0x7F)))
# A character the font lacks is drawn by another font, which cuts the run in two and stops the
# program there. So take in the usual typographic suspects as well.
EXTRA = "\u00a0" + "".join(map(chr, range(0xA1, 0x100))) + "–—‘’“”•…→←↑↓×÷≤≥≠≈€™✓"
K = 0.5522847498


def c(glyphs):
    """A glyph class: [a b c]."""
    if isinstance(glyphs, str):
        return glyphs
    return "[" + " ".join(dict.fromkeys(glyphs)) + "]"


class Reg:
    """A register: one invisible mark glyph per state. reg[3] is a name, reg.u is unset."""

    def __init__(self, name, states):
        self.name = name
        self.states = list(states)
        self.u = f"{name}.u"
        self.set = [f"{name}.{s}" for s in self.states]
        self.all = [self.u, *self.set]

    def __getitem__(self, state):
        if state not in self.states:
            raise KeyError(f"{self.name} has no state {state}")
        return f"{self.name}.{state}"


class VM:
    def __init__(self, family, base="mono", palettes=None, chars=ASCII + EXTRA, about="", weight="Regular", units=1000):
        """units: the finished font's units per em. You always draw in thousandths. Coordinates have to fit
        in 16 bits, so 1000 reaches 32 em from the pen and 500 reaches 65."""
        self.family, self.about, self.units = family, about, units
        self.base = {"mono": "GeistMono", "sans": "Geist"}[base]
        self.font = TTFont(BASE / f"{self.base}-{weight}.ttf")
        options = subset.Options()
        options.layout_features, options.glyph_names, options.hinting = [], True, False
        options.notdef_outline = True
        options.drop_tables += ["meta", "STAT", "DSIG", "GSUB", "GPOS", "GDEF", "kern", "gasp"]
        cutter = subset.Subsetter(options)
        cutter.populate(unicodes=[ord(ch) for ch in chars])
        cutter.subset(self.font)
        self.cmap = {chr(k): v for k, v in self.font.getBestCmap().items()}
        self.upem = self.font["head"].unitsPerEm
        self.order = list(self.font.getGlyphOrder())
        self.glyf, self.hmtx = self.font["glyf"], self.font["hmtx"]
        self.blanks = {self.cmap[ch] for ch in " \u00a0" if ch in self.cmap}
        self.space = self.hmtx[self.cmap[" "]][0]
        self.kind = {g: 1 for g in self.order}  # GDEF: 1 base, 3 mark
        self.palettes = palettes or {"light": {"ink": "#000000"}}
        self.colours = {n: i for i, n in enumerate(next(iter(self.palettes.values())))}
        for name, palette in self.palettes.items():
            missing = set(self.colours) ^ set(palette)
            if missing:
                raise ValueError(f"palette {name} disagrees about {missing}")
        self.layers, self.shapes, self.anchors = {}, {}, {}
        self.lookups, self.program = [], []
        self.chains = None  # see Compiler.chain
        self.fonts = {}
        self.widths = {}    # glyphs that are narrower than nothing: {name: width}

    # Letters

    def g(self, char):
        return self.cmap[char]

    def gs(self, chars):
        return [self.cmap[ch] for ch in chars]

    @property
    def letters(self):
        """Every glyph you can type, once each."""
        return list(dict.fromkeys(self.cmap.values()))

    def w(self, glyph):
        return self.hmtx[glyph][0]

    # Glyphs

    def glyph(self, name, draw=None, adv=0, mark=False, paint=None):
        """Add a glyph. draw(pen) gives its outline. paint is [(draw or glyph name, colour)], bottom up."""
        if name in self.hmtx.metrics:
            raise ValueError(f"glyph {name} exists")
        if len(name) > 63:
            raise ValueError(f"glyph name too long: {name}")
        pen = TTGlyphPen(self.hmtx.metrics)
        if draw:
            draw(Cu2QuPen(pen, max_err=0.8, reverse_direction=False))
        shape = pen.glyph()
        self.order.append(name)
        self.glyf.glyphs[name] = shape
        if shape.numberOfContours:
            shape.recalcBounds(self.glyf)
        self.hmtx[name] = (round(adv), getattr(shape, "xMin", 0) or 0)
        self.kind[name] = 3 if mark else 1
        if paint:
            self.paint(name, paint)
        return name

    def paint(self, name, layers):
        self.layers[name] = [
            (s if isinstance(s, str) else self.shape_glyph(s), TEXT if col == TEXT else self.colours[col])
            for s, col in layers
        ]
        # A colour glyph is clipped to, and culled by, its own outline box in some engines. If it has
        # no outline, give it one that covers its layers, so nothing disappears.
        if not self.glyf.glyphs[name].numberOfContours:
            boxes = [self.glyf.glyphs[g] for g, _ in self.layers[name]]
            boxes = [b for b in boxes if b.numberOfContours]
            if boxes:
                x0, y0 = min(b.xMin for b in boxes), min(b.yMin for b in boxes)
                x1, y1 = max(b.xMax for b in boxes), max(b.yMax for b in boxes)
                pen = TTGlyphPen(None)
                for x, y in ((x0, y0), (x1, y1)):  # two specks at the corners
                    pen.moveTo((x, y)); pen.lineTo((x, y)); pen.lineTo((x, y)); pen.closePath()
                shape = pen.glyph()
                shape.recalcBounds(self.glyf)
                self.glyf.glyphs[name] = shape
                self.hmtx[name] = (self.hmtx[name][0], shape.xMin)

    def shape_glyph(self, draw):
        """A layer used only by other glyphs. Pass the same function object to share it."""
        if draw not in self.shapes:
            self.shapes[draw] = self.glyph(f"_{len(self.shapes)}", draw)
        return self.shapes[draw]

    def outline(self, char, weight="Regular", family=None, scale=1, dx=0, dy=0):
        """draw(pen) for a letter, in any Geist: family "sans" or "mono", weight "Medium" and so on."""
        stem = {"mono": "GeistMono", "sans": "Geist", None: self.base}[family]
        source = self._source(stem, weight)
        cmap = source.getBestCmap()
        name = cmap.get(ord(char)) or cmap[ord("?")]
        record = DecomposingRecordingPen(source.getGlyphSet())
        source.getGlyphSet()[name].draw(record)
        return lambda pen: record.replay(TransformPen(pen, (scale, 0, 0, scale, dx, dy)))

    def outline_width(self, char, weight="Regular", family=None):
        stem = {"mono": "GeistMono", "sans": "Geist", None: self.base}[family]
        source = self._source(stem, weight)
        cmap = source.getBestCmap()
        return source["hmtx"][cmap.get(ord(char)) or cmap[ord("?")]][0]

    def _source(self, stem, weight):
        if (stem, weight) not in self.fonts:
            self.fonts[stem, weight] = TTFont(BASE / f"{stem}-{weight}.ttf")
        return self.fonts[stem, weight]

    def bounds(self, draw):
        pen = BoundsPen(None)
        draw(pen)
        return pen.bounds

    def reg(self, name, states):
        """A register. Its glyphs are blank marks, so they take no room and passes can skip them."""
        r = Reg(name, states)
        for glyph in r.all:
            self.glyph(glyph, mark=True)
        return r

    # Movement. A chain of glyphs with anchors is drawn end to end, each one starting where the last
    # one's exit is, in x and in y. So a mover shifts everything after it, up to the next glyph that
    # has no anchors.

    def mover(self, name, dx=0, dy=0):
        self.glyph(name)
        self.anchors[name] = (round(dx), round(dy))
        return name

    def follow(self, glyphs):
        """Let ordinary glyphs ride along behind a mover."""
        for glyph in glyphs:
            self.anchors.setdefault(glyph, (self.w(glyph), 0))

    # Program

    def lookup(self, name, rules, see=None, letters=False, run=True, flat=False, far=False):
        """One pass. see: the registers it may look at, all others are skipped. letters: see ordinary glyphs
        as well. With see=None it sees the whole tape. run=False: only for use from other rules, as in
        sub a' lookup name. compiler.py lists the kinds of rules there are, and what flat and far do."""
        if any(name == other[0] for other in self.lookups):
            raise ValueError(f"there's already a pass called {name}")
        self.lookups.append((name, [rules] if isinstance(rules, str) else list(rules), see, letters, flat, far))
        if run:
            self.program.append(name)
        return name

    def quiet_spaces(self, most=6):
        """Safari gives every glyph that comes from a space the width of the font's space, whatever the font says:
        the space itself, but also each register next to it and whatever it's turned into. That pushes
        everything after it to the right. So give the space no width, and let the letter before it bring the
        gap along (or the letter after it, at the start of a line). Call this last."""
        for blank in self.blanks:
            self.hmtx[blank] = (0, 0)
        gap = self.glyph("gap", adv=self.space)
        solid, blank, anything = c(x for x in self.letters if x not in self.blanks), c(self.blanks), c([*self.letters, gap])
        before, after = [], []
        for n in range(most, 0, -1):
            self.lookup(f"gap{n}", [f"sub {x} by {x} {' '.join([gap] * n)};" for x in self.letters if x not in self.blanks], run=False)
            self.lookup(f"lead{n}", [f"sub {x} by {' '.join([gap] * n)} {x};" for x in self.letters if x not in self.blanks], run=False)
            spaces = " ".join([blank] * n)
            before += [f"ignore sub {anything} {spaces} {solid}';", f"sub {spaces} {solid}' lookup lead{n};"]
            after.append(f"sub {solid}' lookup gap{n} {spaces};")
        self.lookup("lead", before, see=[], letters=True)
        self.lookup("gaps", after, see=[], letters=True)

    # Output

    def save(self, stem, woff2=True):
        stem = Path(stem)
        stem.parent.mkdir(parents=True, exist_ok=True)
        font = self.font
        font.setGlyphOrder(self.order)
        self.glyf.setGlyphOrder(self.order)
        font["maxp"].numGlyphs = len(self.order)
        for tag in ("GSUB", "GPOS", "GDEF", "kern"):
            if tag in font:
                del font[tag]
        maker = Compiler(font, self.kind)
        for name, rules, see, letters, flat, far in self.lookups:
            maker.add(name, rules, see, letters, flat, far)
        font["GSUB"] = maker.gsub(self.program)
        if self.anchors:
            font["GPOS"] = layout("GPOS", [maker.chain(self.anchors, self.chains)], {"curs": [0]})
        elif self.widths:
            font["GPOS"] = layout("GPOS", [maker.widths(self.widths)], {"curs": [0]})
        font["GDEF"] = maker.gdef()
        self.names = maker.names
        self.subtables = sum(len(look.SubTable) for look in font["GSUB"].table.LookupList.Lookup)
        if self.subtables >= 16384:  # browsers would throw all of them away
            raise ValueError(f"{self.subtables} subtables, and 16383 is the most a browser takes")
        notes = stem.parent.parent / "build" / f"{stem.name}.json"  # what the passes are called, for the tools
        notes.parent.mkdir(exist_ok=True)
        notes.write_text(json.dumps(self.names))
        ids = font.getReverseGlyphMap()
        if self.layers:
            font["COLR"] = buildCOLR(self.layers, version=0, glyphMap=ids)
            kinds = [{"light": 1, "dark": 2}.get(n.split()[-1], 0) for n in self.palettes]
            from fontTools.colorLib.builder import ColorPaletteType
            font["CPAL"] = buildCPAL([[rgba(p[n]) for n in self.colours] for p in self.palettes.values()],
                                     paletteTypes=[ColorPaletteType(k) for k in kinds])
        self._names()
        if self.units != self.upem:
            from fontTools.ttLib.scaleUpem import scale_upem
            scale_upem(font, self.units)
        font["post"].formatType = 2.0
        self.ttf = stem.with_suffix(".ttf")
        font.save(self.ttf)
        if woff2:
            web = TTFont(self.ttf, recalcTimestamp=False)
            web["post"].formatType = 3.0
            web.flavor = "woff2"
            web.save(stem.with_suffix(".woff2"))
        self._hb = None
        return self.ttf

    def _names(self):
        ps = re.sub(r"[^A-Za-z0-9]", "", self.family)
        table = self.font["name"]
        table.names = []
        names = {
            0: "Copyright 2024 The Geist Project Authors (https://github.com/vercel/geist-font). Smart rules 2026.",
            1: self.family, 2: "Regular", 3: f"1.000;{ps}-Regular", 4: self.family, 5: "Version 1.000",
            6: f"{ps}-Regular", 10: self.about,
            13: "This Font Software is licensed under the SIL Open Font License, Version 1.1.",
            14: "https://openfontlicense.org",
        }
        for number, text in names.items():
            if text:
                table.setName(text, number, 3, 1, 0x409)
                if number in (1, 2, 4, 6):
                    table.setName(text, number, 1, 0, 0)

    # Trying it out

    def _shaper(self):
        import uharfbuzz as hb
        if getattr(self, "_hb", None) is None:
            face = hb.Face(hb.Blob.from_file_path(str(self.ttf)))
            self._hb = hb.Font(face)
        return hb, self._hb

    def shape(self, text, features=None):
        """What the engine draws: [(glyph, cluster, x, y, advance)], x and y absolute."""
        hb, font = self._shaper()
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf, features or {})
        out, pen = [], 0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            out.append((font.glyph_to_string(info.codepoint), info.cluster, pen + pos.x_offset,
                        pos.y_offset, pos.x_advance))
            pen += pos.x_advance
        return out

    def seen(self, text):
        """The glyphs that leave a mark, without the registers and blanks."""
        return [s for s in self.shape(text)
                if s[0] in self.layers or self.glyf.glyphs[s[0]].numberOfContours]

    def trace(self, text, show=None, after=None):
        """Print the tape after each pass that changed it. show: glyph name prefixes to print.
        after: only passes whose name starts with one of these."""
        hb, font = self._shaper()
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        state = {"last": None}

        def message(msg):
            found = re.match(r"end lookup (\d+)", msg)
            if found:
                tape = [font.glyph_to_string(i.codepoint) for i in buf.glyph_infos]
                if show:
                    tape = [t for t in tape if any(t.startswith(p) for p in show)]
                name = self.names.get(int(found.group(1)), found.group(1))
                if tape != state["last"] and (not after or any(name.startswith(a) for a in after)):
                    print(f"{name:>16}: {' '.join(tape)}")
                state["last"] = tape
            return True

        buf.set_message_func(message)
        hb.shape(font, buf, {})


# Drawing helpers. Ink runs clockwise, holes the other way.


def rgba(colour):
    raw = bytes.fromhex(colour.lstrip("#"))
    raw += b"\xff" if len(raw) == 3 else b""
    return tuple(v / 255 for v in raw)


def rect(x0, y0, x1, y1, r=0, corners=(1, 1, 1, 1), hole=False):
    """A box. corners: which are round, as bottom left, top left, top right, bottom right."""
    r = min(r, abs(x1 - x0) / 2, abs(y1 - y0) / 2)
    bl, tl, tr, br = (r * k for k in corners)

    def draw(pen):
        q = 1 - K
        path = [
            ("m", (x0, y0 + bl)), ("l", (x0, y1 - tl)),
            ("c", (x0, y1 - tl * q), (x0 + tl * q, y1), (x0 + tl, y1)), ("l", (x1 - tr, y1)),
            ("c", (x1 - tr * q, y1), (x1, y1 - tr * q), (x1, y1 - tr)), ("l", (x1, y0 + br)),
            ("c", (x1, y0 + br * q), (x1 - br * q, y0), (x1 - br, y0)), ("l", (x0 + bl, y0)),
            ("c", (x0 + bl * q, y0), (x0, y0 + bl * q), (x0, y0 + bl)),
        ]
        run(pen, backwards(path) if hole else path)

    return draw


def run(pen, path):
    for kind, *points in path:
        if kind == "m":
            pen.moveTo(*points)
        elif kind == "l":
            pen.lineTo(*points)
        elif points[0] != points[-1]:
            pen.curveTo(*points)
    pen.closePath()


def backwards(path):
    ends = [step[-1] for step in path]
    out = [("m", ends[-1])]
    for i in range(len(path) - 1, 0, -1):
        kind, *points = path[i]
        out.append(("l", ends[i - 1]) if kind == "l" else ("c", points[1], points[0], ends[i - 1]))
    return out


def poly(*points, hole=False):
    """A polygon through the points, turned the right way round whichever way you list them."""
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
    points = list(points)
    if (area > 0) != hole:  # positive area is anticlockwise
        points.reverse()

    def draw(pen):
        pen.moveTo(points[0])
        for p in points[1:]:
            pen.lineTo(p)
        pen.closePath()

    return draw


def ring(x0, y0, x1, y1, r, stroke):
    """The outline of a box, drawn inside its edges."""
    outer = rect(x0, y0, x1, y1, r)
    inner = rect(x0 + stroke, y0 + stroke, x1 - stroke, y1 - stroke, max(0, r - stroke), hole=True)
    return union(outer, inner)


def disc(x, y, r, hole=False):
    return rect(x - r, y - r, x + r, y + r, r, hole=hole)


def union(*draws):
    def draw(pen):
        for d in draws:
            d(pen)
    return draw


def shift(draw, dx=0, dy=0, sx=1, sy=None):
    return lambda pen: draw(TransformPen(pen, (sx, 0, 0, sx if sy is None else sy, dx, dy)))


def bezier(p0, p1, p2, p3, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append(tuple(u**3 * a + 3 * u * u * t * b + 3 * u * t * t * cc + t**3 * d
                         for a, b, cc, d in zip(p0, p1, p2, p3)))
    return pts


def curve(p0, p1, p2, p3, width, n=4):
    """A Bézier curve of even thickness."""
    def side(sign):
        steps = []
        for i in range(n + 1):
            t = i / n
            at, d, dd = [], [], []
            for a, b, cc, e in zip(p0, p1, p2, p3):
                at.append((1 - t)**3 * a + 3 * (1 - t)**2 * t * b + 3 * (1 - t) * t * t * cc + t**3 * e)
                d.append(3 * ((1 - t)**2 * (b - a) + 2 * (1 - t) * t * (cc - b) + t * t * (e - cc)))
                dd.append(6 * ((1 - t) * (cc - 2 * b + a) + t * (e - 2 * cc + b)))
            length = math.hypot(*d) or 1
            tx, ty = d[0] / length, d[1] / length
            along = tx * dd[0] + ty * dd[1]
            ux, uy = (dd[0] - tx * along) / length, (dd[1] - ty * along) / length  # how the direction changes
            h = sign * width / 2
            steps.append(((at[0] - ty * h, at[1] + tx * h), (d[0] - uy * h, d[1] + ux * h)))
        return steps

    def draw(pen):
        left, right = side(1), side(-1)
        pen.moveTo(left[0][0])
        for (a, da), (b, db) in zip(left, left[1:]):
            pen.curveTo((a[0] + da[0] / 3 / n, a[1] + da[1] / 3 / n), (b[0] - db[0] / 3 / n, b[1] - db[1] / 3 / n), b)
        pen.lineTo(right[-1][0])
        for (a, da), (b, db) in zip(right[::-1], right[-2::-1]):
            pen.curveTo((a[0] - da[0] / 3 / n, a[1] - da[1] / 3 / n), (b[0] + db[0] / 3 / n, b[1] + db[1] / 3 / n), b)
        pen.closePath()

    return draw


def stroke(points, width, dash=None):
    """A line of even thickness through the points, optionally dashed: dash=(on, off)."""
    clean = [points[0]]
    for p in points[1:]:
        if math.dist(p, clean[-1]) > 1e-6:
            clean.append(p)
    pieces = [clean]
    if dash:
        pieces, (on, off) = [], dash
        ink, left, piece = True, on, [clean[0]]
        for a, b in zip(clean, clean[1:]):
            gone, length = 0, math.dist(a, b)
            while length - gone > left:
                gone += left
                p = tuple(a[i] + (b[i] - a[i]) * gone / length for i in (0, 1))
                if ink:
                    pieces.append([*piece, p])
                ink, left, piece = not ink, (off if ink else on), [p]
            left -= length - gone
            if ink:
                piece.append(b)
        if ink and len(piece) > 1:
            pieces.append(piece)

    def draw(pen):
        h = width / 2
        for line in pieces:
            left_side, right_side = [], []
            for i, (x, y) in enumerate(line):
                before, after = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
                dx, dy = after[0] - before[0], after[1] - before[1]
                d = math.hypot(dx, dy) or 1
                nx, ny = -dy / d * h, dx / d * h
                left_side.append((round(x + nx), round(y + ny)))
                right_side.append((round(x - nx), round(y - ny)))
            outline = left_side + right_side[::-1]
            pen.moveTo(outline[0])
            for p in outline[1:]:
                pen.lineTo(p)
            pen.closePath()

    return draw
