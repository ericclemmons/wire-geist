"""Wire Geist: Wire Mono's lines in a proportional font that also knows a little Markdown.

The lanes of git log --graph, boxes, RFC tables and file trees are drawn by ascii.py. Everything else is set in Geist, and so
are the words in a box: what comes after one is moved to where it would be if all of the letters had one width. A font sees one line at a time, so every line is judged by itself:

 1. drawings   ascii.py says whether the line is a drawing, and draws its lines.
 2. labels     LINES and COMMIT below say what every character of the other lines is, and of what follows the lanes of a
               git graph: a hash, a branch, the # of a heading, or text. labels.py turns them into two passes.
 3. boxes      Adds up how much narrower the letters of a label are, and makes up for it behind the last one.
 4. inline     In text come `code`, [links](url), #123 and then **bold**, *italic* and ~~strike~~. Each kind takes a pass to
               the right that looks for a pair and one to the left that marks what's in it. Without a pair nothing happens.
 5. faces      Now every letter knows its style and becomes a glyph of that face. Marks that aren't needed get no width.
 6. spaces     Safari makes everything that comes from a space as wide as the font's space. So that is a third of a letter
               of code, and a space between columns becomes three of them. In a sentence the letter before brings the rest.
"""

import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ascii import *  # noqa
from ascii import PALETTES as WIRES
from fontvm import *  # noqa
from labels import Labels
from names import SANS, stem

CAP = 110               # how far a badge goes on beside its name
S = 200                 # a space, see above
AIR = {"t": 45, "h1": 140, "h2": 100, "h3": 65}        # what the letter before a space adds to it
SIZE = {"h1": 1.4, "h2": 1.22, "h3": 1.09}      # headings, as large as they can be without touching the lines around them
CODE, SMALL, BADGE = 0.9, 0.86, 0.88
STEP, FULL = 20, W // 20                # the width of a letter in a box is a number of steps, and a cell of the grid is so many
BETWEEN = 40                            # what the letter before a space in a label adds to it
BELOW, CELLS = 4, 32                    # a label may get so many cells wider than on the grid in between, and so many narrower

COLOURS = {     # light, dark. The boxes behind letters aren't see-through, as they overlap: browsers round where a letter goes
    "dim": ("#667085", "#8d96a6"), "hash": ("#7c8493", "#7d8797"), "link": ("#1d5fd6", "#6cabff"),
    "tint": ("#ebedf1", "#252b35"), "rule": ("#cdd2da", "#3b4350"), "done": ("#15803d", "#3fbf72"), "tick": ("#ffffff", "#06210f"),
    "head": ("#0b6b83", "#3cc7e6"), "headtext": ("#ffffff", "#04222b"),
    "br": ("#136c34", "#5bd68a"), "brtint": ("#daf2e1", "#12331f"),
    "rm": ("#a8264a", "#ff8ba4"), "rmtint": ("#fce3e8", "#401a24"),
    "tg": ("#7d5006", "#f0bd4f"), "tgtint": ("#faedc8", "#38290c"),
    "nm": ("#566072", "#a7b0bf"), "nmtint": ("#ebedf1", "#252b35"),
    "cf": ("#136c34", "#5bd68a"), "cx": ("#b4450b", "#ff9d5c"), "co": ("#6d3fd1", "#b79bff"), "cb": ("#d01c1c", "#ff7b7b"),
}
PALETTE = {name: WIRES[name] | {k: v[i] for k, v in COLOURS.items()} for i, name in enumerate(("light", "dark"))}

# What the characters of a line are. Of the patterns that fit the first one counts, and of the names in <name:...> the innermost.
#   X a letter of a drawing or of code    N a name    T text with formatting, H1 to H4 headings    D dim    H a hash
#   U the same as X, in a box made of Unicode's lines
#   sp a space    in an indent    hid not shown, hia the same with more room after it    bk not shown, and takes back the space after it

REF = r"[^ ,()'~:?*\[\\^]"
REMOTE = rf"(?:<rm1:o><rm:rigin/{REF}{REF}*>|<rm1:u><rm:pstream/{REF}{REF}*>|<rm1:f><rm:ork/{REF}{REF}*>|<rm1:r><rm:emotes/{REF}{REF}*>)"
TAG = rf"<tg0:t><hid:ag:><tg: {REF}{REF}*>"
BRANCH = rf"<br1:{REF}><br:{REF}*>"
HEAD = r"<hd:H><hid:EA><hia:D>"
ONE = rf"(?:{REMOTE}|{TAG}|{HEAD}(?:<sp: ><hid:-><ar:\>><sp: >{BRANCH})?|{BRANCH})"
REFS = rf"<hid:\(>{ONE}(?:<hia:,><sp: >{ONE})*<hia:\)>"

MORE_KINDS = "docs|doc|style|refactor|perf|test|tests|build|ci|chore|revert|release|deps|wip|security"
KIND = rf"(?:<cf:feat|feature>|<cx:fix|bugfix|hotfix>|<co:{MORE_KINDS}>)(?:<D:\([^()]+\)>)?(?:<cb:!>)?<D::>"
NAME = r"<nm1:[^ ']><nm:[^ ']*>"
MERGED = (rf"(?:<D:Merge (?:remote-tracking )?(?:branch|branches|tag|commit) ><hid:'>{NAME}<hia:'>(?:<D:(?:, | and )><hid:'>{NAME}<hia:'>)*"
          rf"|<D:Merge pull request ><nu:#[0-9]+>(?:<D: from >{NAME})?)(?:<D: into >{NAME})?(?:<D: .*>)?")
MESSAGE = rf"(?:{KIND}(?:<T: .*>)?|{MERGED}|<T:.*>)"

COMMIT = [      # what follows the lanes of a git graph
    rf"(?:<D:commit >)?<H:[0-9a-f]{{7}}[0-9a-f]*>(?:<sp: >{REFS})?(?:<sp: >{MESSAGE})?",
    r"<D:(?:Author|Date|Merge|Commit|AuthorDate|CommitDate): .*>",
    rf"<X:  *>{MESSAGE}",
    r"<T:.*>",
]
INDENT = r"<in: {0,3}>"
LINES = [       # what a line is that has no drawing in it
    r"<X:(?:[│|]   |    )*[├└╰][─]+><sp: ><N:.+>",                                           # what tree prints
    r"<X:.*[▀-▟].*>", r"<U:.*[─-╿].*>",                                                 # other drawings
    r"<X: *(?:```|~~~).*>",                                                              # a fence
    rf"{INDENT}(?:<hr:-><hid:---*>|<hr:\*><hid:\*\*\**>|<hr:_><hid:___*>)<sp: *>",       # ---
    r"<X: *\|.*\| *>", rf"<X:{RULE}(?:\|{RULE})+\|? *>",                               # rows of a table
    r"<X:    .*>",                                                                       # code
    rf"{INDENT}(?:<bk:#><sp: *><H1: [^ ].*>|<bk:#><hid:#><sp: *><H2: [^ ].*>|<bk:#><hid:##><sp: *><H3: [^ ].*>|<bk:#><hid:####?#?><sp: *><H4: [^ ].*>)",
    rf"{INDENT}<hid:[-*+]><sp: >(?:<ck0:\[><sp: ><hid:\]>|<ck1:\[><hid:[xX]><hid:\]>)(?:<T: .*>)?",
    rf"{INDENT}<bu:[-*+]><sp: ><T:.+>",
    rf"{INDENT}<D:[0-9]+[.)]><T: .+>",
    r"(?:<qb:\>><sp: >)+(?:<T:.+>)?", r"<qb:\>>",
    r"<T:.*>",
]

# The styles of text. b, i, s and l are bold, italic, struck out and a link, n is a number of an issue and c is code
FLAGS = "bisl"
TEXTS = ["t" + "".join(f for n, f in enumerate(FLAGS) if bits >> n & 1) for bits in range(16)] + ["tn", "tc"]
STYLES = TEXTS + [f"h{n}{f}" for n in (1, 2, 3) for f in ("", "s", "l", "sl", "c")]
STARTS = {"T": "t", "H1": "h1", "H2": "h2", "H3": "h3", "H4": "tb"}
BADGES = ["br", "rm", "tg", "nm"]
PLAIN = ["N", "X", "U", "D", "H", "sp", "in", "hid", "hia", "bk", "bu", "hr", "qb", "ck0", "ck1", "hd", "ar", "nu", "tg0", "cf", "cx", "co", "cb",
         *BADGES, "br1", "rm1", "nm1"]

MARKS = [("*", 1, "i"), ("*", 2, "b"), ("*", 3, "bi"), ("_", 1, "i"), ("_", 2, "b"), ("~", 2, "s")]
MOST = {"*": 3, "_": 2, "~": 2}
NOT_FIRST = ".,;:!?)]}/=%"          # after a * that opens there can't be one of these
BEFORE_OPEN = "([{\"'—–-“‘"       # it comes at the start of a word, or after one of these
AFTER_CLOSE = ".,;:!?)]}\"'—–-…’”"  # and one that closes at the end of a word, or before one of these


def styled(style, flags):
    """A style with some more flags."""
    if style[-1] == "c":
        return style
    if style[0] == "h":
        have = set(style[2:]) | set(flags) & set("sl")
        return style[:2] + "".join(f for f in FLAGS if f in have)
    have = set(style[1:]) | set(flags)
    return "tn" if "n" in have else "t" + "".join(f for f in FLAGS if f in have)


def coded(style):
    return style[:2] + "c" if style[0] == "h" else "tc"


def specks(x0, y0, x1, y1):
    """Two dots without a size, in the corners of a box."""
    def draw(pen):
        for at in ((x0, y0), (x1, y1)):
            pen.moveTo(at)
            pen.lineTo(at)
            pen.lineTo(at)
            pen.closePath()
    return draw


def geist(family):
    """Geist with all of the characters that Wire Mono has, some of them borrowed from Geist Mono."""
    chars = ASCII + EXTRA + BOXES + BLOCKS
    vm = VM(family, base="sans", palettes=PALETTE, chars=chars, about="ASCII drawings, git graphs and a little Markdown, in Geist.")
    has = vm._source("GeistMono", "Regular").getBestCmap()
    for ch in dict.fromkeys(chars):
        if ch not in vm.cmap and ord(ch) in has:
            name = vm.glyph(f"uni{ord(ch):04X}", vm.outline(ch, family="mono"), adv=vm.outline_width(ch, family="mono"))
            vm.cmap[ch] = name
            for table in vm.font["cmap"].tables:
                table.cmap[ord(ch)] = name
    for blank in vm.blanks:
        vm.hmtx[blank] = (S, 0)
    vm.space = S
    return vm


class Geist(Wire):
    def __init__(self, family=SANS):
        super().__init__(vm=geist(family))
        vm = self.vm
        self.char = {}
        for ch, name in vm.cmap.items():
            self.char.setdefault(name, ch)
        self.solid = [x for x in vm.letters if x not in vm.blanks]
        self.text = [x for x in self.solid if self.char[x] not in BOXES + BLOCKS]
        labels = self.labels = Labels(COMMIT + LINES, vm.cmap)
        self.sorts = sorts([group for edges in labels.edges for group, _ in edges], vm.cmap)
        labels.build(self.sorts, {"git": range(len(COMMIT)), "text": range(len(COMMIT), len(COMMIT + LINES))})
        # registers: r and rs while the labels are worked out, y and ys for what a character is. The s is for a space
        states = [f"k{i}" for i in range(len(self.sorts))] + [f"n{i}" for i in range(len(labels.states))] + [f"p{i}" for i in range(len(labels.places))]
        scans = range(6)
        self.kinds_of_style = [f"{style}.{n}" for style in STYLES for n in scans] + PLAIN
        for state in states:
            vm.glyph(f"r.{state}", mark=True)
            vm.glyph(f"rs.{state}", adv=S)
        for state in self.kinds_of_style:
            vm.glyph(f"y.{state}", mark=True)
            vm.glyph(f"ys.{state}", adv=S)
        for ch, many, _ in MARKS:
            for way in "oc":
                vm.glyph(f"k.{self.mark(ch)}{many}{way}", vm.outline(ch), adv=vm.w(vm.g(ch)))
        for name in ("hid", "tick.o", "tick.c", "tick.1"):
            vm.glyph(name)
        self.signs = [g for g in vm.order if g.startswith("k.")] + ["hid", "tick.o", "tick.c", "tick.1"]
        self.all = [*self.solid, *self.signs]
        for d in range(-FULL, FULL + 1):
            for a in (0, 1):
                vm.glyph(f"in.{d}.{a}", mark=True)
        for s in range(FULL):
            vm.glyph(f"m.{s}", mark=True)
            vm.glyph(f"pad.{s}", adv=s * STEP)
            for k in (-1, 0, 1):
                for a in (0, 1):
                    vm.glyph(f"m.{s}.{k}.{a}", mark=True)
                    if not s:
                        vm.glyph(f"k.{k}.{a}", mark=True)
        for n in range(CELLS):
            for name in (f"n.{n}.0", f"n.{n}.1", f"e.{n}"):
                vm.glyph(name, mark=True)
            vm.glyph(f"cells.{n}", adv=max(0, n - BELOW) * W)
        for name in ("n.over", "go", "mono"):
            vm.glyph(name, mark=True)
        vm.glyph("space.1", adv=S)
        vm.glyph("air.box", adv=BETWEEN)
        self.faces()

    def mark(self, ch):
        return {"*": "s", "_": "u", "~": "t"}[ch]

    # Faces

    def layer(self, ch, weight="Regular", family="sans", scale=1):
        """The outline of a letter for other glyphs to use, one for all of them."""
        key = f"_{family}.{weight}.{scale}.{ord(ch):x}"
        if key not in self.vm.hmtx.metrics:
            self.vm.glyph(key, self.vm.outline(ch, weight, family, scale), adv=self.vm.outline_width(ch, weight, family) * scale)
        return key

    def face(self, name, weight="Regular", family="sans", scale=1, colour=None, under=None, chars=None):
        """A glyph for every letter. under: the colour of a box behind it."""
        vm, out = self.vm, {}
        source = vm._source({"sans": "Geist", "mono": "GeistMono"}[family], weight).getBestCmap()
        for x in self.text:
            ch = self.char[x]
            if ord(ch) not in source or chars and ch not in chars:
                continue
            wide = vm.outline_width(ch, weight, family) * scale
            glyph = f"{name}_{x}"
            if not colour and not under:
                vm.glyph(glyph, vm.outline(ch, weight, family, scale), adv=wide)
            else:
                part = self.layer(ch, weight, family, scale)
                empty = not vm.glyf.glyphs[part].numberOfContours
                paint = [(self.back(round(wide)), under)] if under else []
                paint += [] if empty else [(part, colour or TEXT)]
                parts = [] if empty else [part]
                if under:           # some browsers cut a glyph off at its outline, so that has to be as large as the box
                    if f"_box.{round(wide)}" not in vm.hmtx.metrics:
                        vm.glyph(f"_box.{round(wide)}", specks(0, -215, wide + OVER, 800))
                    parts.append(f"_box.{round(wide)}")
                vm.glyph(glyph, lambda pen: [pen.addComponent(p, (1, 0, 0, 1, 0, 0)) for p in parts], adv=wide, paint=paint)
            out[x] = glyph
        self.has[name] = out

    def back(self, wide, low=-215, high=800):
        """The box behind a letter. It goes on below the next one, so that no seam shows."""
        key = wide, low, high
        if key not in self.backs:
            self.backs[key] = rect(0, low, wide + OVER, high)
        return self.backs[key]

    def cap(self, name, left, colour, wide=CAP, r=150):
        r = min(r, wide)
        wide += OVER * left
        return self.vm.glyph(name, adv=wide - OVER * left, paint=[(rect(0, -215, wide, 800, r, (1, 1, 0, 0) if left else (0, 0, 1, 1)), colour)])

    def faces(self):
        vm = self.vm
        self.has, self.backs = {}, {}
        # code of one width
        self.fixed = {}
        for x in self.solid:
            ch = self.char[x]
            if ch in BOXES or vm.w(x) == W and x.startswith("uni"):
                continue
            has = ord(ch) in vm._source("GeistMono", "Regular").getBestCmap()
            draw = vm.outline(ch, family="mono") if has else shift(vm.outline(ch, family="sans"), (W - vm.outline_width(ch, family="sans") * 0.75) / 2, 0, 0.75)
            self.fixed[x] = vm.glyph(f"m_{x}", draw, adv=W)
        # the same letters in Geist, with a width in steps, and how many of them they are narrower than on the grid
        self.label, self.slack = {}, {}
        for x in self.fixed:
            ch = self.char[x]
            self.label[x], self.slack[x] = self.fixed[x], 0
            if ord(ch) in vm._source("Geist", "Regular").getBestCmap():
                wide = vm.outline_width(ch, family="sans")
                steps = round(wide / STEP)
                self.slack[x] = FULL - steps
                self.label[x] = vm.glyph(f"w_{x}", vm.outline(ch, family="sans", dx=(steps * STEP - wide) / 2), adv=steps * STEP)
        self.face("b", "Bold")
        self.face("i", "Italic")
        lean = 0.176        # there's no bold italic among the sources, so slant the bold one as much as the italic
        self.has["bi"] = {}
        for x in self.has["b"]:
            draw = vm.outline(self.char[x], "Bold")
            self.has["bi"][x] = vm.glyph(f"bi_{x}", lambda pen: draw(TransformPen(pen, (1, 0, lean, 1, -lean * 265, 0))), adv=vm.w(f"b_{x}"))
        for name, weight in (("", "Regular"), ("b", "Bold"), ("i", "Italic")):
            self.face(f"l{name}", weight, colour="link")
        self.has["lbi"] = {}
        for x, other in self.has["bi"].items():
            self.has["lbi"][x] = vm.glyph(f"lbi_{x}", lambda pen: pen.addComponent(other, (1, 0, 0, 1, 0, 0)), adv=vm.w(other), paint=[(other, "link")])
        self.face("c", family="mono", scale=CODE, under="tint")
        for h, size in SIZE.items():
            self.face(h, "Bold", scale=size)
            self.face(f"{h}c", "Medium", "mono", size * CODE, under="tint")
        self.face("nu", "Medium", colour="link", chars="#0123456789")
        self.face("D", colour="dim")
        self.face("H", family="mono", scale=SMALL, colour="hash", chars="0123456789abcdef")
        letters = "abcdefghijklmnopqrstuvwxyz"
        for name in ("cf", "cx", "co"):
            self.face(name, "SemiBold", colour=name, chars=letters)
        self.face("cb", "Bold", colour="cb", chars="!")
        for name in BADGES:
            self.face(name, "Medium", scale=BADGE, colour=name, under=f"{name}tint")
            self.cap(f"cap.{name}.l", True, f"{name}tint")
            self.cap(f"cap.{name}.r", False, f"{name}tint")
        for size in ("", *SIZE):
            self.cap(f"cap.c{size}.l", True, "tint")
            self.cap(f"cap.c{size}.r", False, "tint")
        self.signs_()

    def signs_(self):
        """Everything that isn't a letter: HEAD, bullets, boxes to tick, bars, and spaces with something in them."""
        vm = self.vm
        pen, parts = 110, []
        for ch in "HEAD":
            parts.append(vm.outline(ch, "SemiBold", "sans", 0.8, dx=pen, dy=25))
            pen += vm.outline_width(ch, "SemiBold", "sans") * 0.8
        vm.glyph("sign.hd", union(*parts, specks(0, -215, pen + 110, 800)), adv=pen + 110, paint=[(rect(0, -215, pen + 110, 800, 150), "head"), *((p, "headtext") for p in parts)])
        arrow = stroke([(20, 290), (400, 290)], 70), poly((470, 290), (290, 440), (290, 140))
        vm.glyph("sign.ar", union(*arrow), adv=490, paint=[(a, "dim") for a in arrow])
        vm.glyph("sign.tg0")        # takes back some of the space after "tag:", which draws the start of the badge
        vm.glyph("sign.bk")         # its width is minus one space, see build
        dot = disc(170, 290, 95)
        vm.glyph("sign.bu", dot, adv=340, paint=[(dot, "dim")])
        long = rect(0, MID - 25, 24000, MID + 25)
        vm.glyph("sign.hr", long, adv=0, paint=[(long, "rule")])
        bar = rect(40, LOW - MORE, 130, TOP + MORE)
        vm.glyph("sign.qb", bar, adv=280, paint=[(bar, "rule")])
        x0, y0, x1, y1 = 20, -30, 720, 670
        box = ring(x0, y0, x1, y1, 150, 65)
        vm.glyph("sign.ck0", box, adv=560, paint=[(box, "dim")])
        full, tick = rect(x0, y0, x1, y1, 150), stroke([(185, 325), (320, 185), (565, 465)], 90)
        vm.glyph("sign.ck1", full, adv=560 + S, paint=[(full, "done"), (tick, "tick")])
        vm.glyph("space.X", adv=S)
        vm.glyph("space.c", adv=S, paint=[(self.back(S), "tint")])
        vm.glyph("space.tg", adv=S, paint=[(rect(S - CAP, -215, S + OVER, 800, 150, (1, 1, 0, 0)), "tgtint")])
        self.lines = {}
        for size, scale in (("t", 1), *SIZE.items()):
            for flags in ("s", "l", "sl"):
                self.line(f"space.{size}.{flags}", size, flags, "l" in flags and size == "t", -AIR[size] - OVER, S + OVER, adv=S)
            vm.glyph(f"air.{size}", adv=AIR[size])

    def line(self, name, size, flags, link, x0, x1, adv=0, mark=False):
        """The line through or below a letter, or both of them."""
        k = SIZE.get(size, 1)
        paint = []
        if "l" in flags:
            paint.append((rect(x0, -130 * k, x1, -130 * k + 55 * k), "link" if link else TEXT))
        if "s" in flags:
            paint.append((rect(x0, 235 * k, x1, 235 * k + 65 * k), TEXT))
        return self.vm.glyph(name, adv=adv, mark=mark, paint=paint)

    # From ascii.py's registers to the ones of this file

    def clear(self):
        """A letter of a drawing loses its register, so a letter without one belongs to a drawing. The others get what they are."""
        vm = self.vm
        inside = ["box", "line", "lone"]            # the rest of what's left are the starts of lines, on the grid
        others = c(f"q.{s}" for s in self.states if s not in self.open and s != "tree" and s not in inside)
        code = self.code = {x: y for x, y in self.fixed.items() if x != vm.g("|")}         # a | is still needed, see boxes
        vm.lookup("grid", f"sub {c_all(code)}' {others} by {c_all(code.values())};")
        vm.lookup("clear", [f"sub q.tree by y.N;", f"sub {c(f'q.{s}' for s in self.states if s not in self.open and s != 'tree')} by NULL;"])
        fixed = [s for s in self.states if s not in self.open and s != "tree"]
        vm.lookup("blanks", [f"sub {c(f'sp.{s}' for s in fixed)} by {vm.g(' ')};", "sub sp.tree by ys.sp;"])

    def twins(self):
        """ascii.py's verdict no means that a line is no drawing, but it also uses that for a single sign in one."""
        self.open = ["u", *(s for s in self.states if s[0] in "ks" and s[1:].isdigit()), "git", "log"]
        self.vm.lookup("not a drawing", "sub [q.no sp.no] by [q.u sp.u];")
        super().twins()

    def name_all(self):
        """Give every character of a line its label, see labels.py."""
        vm, m, letters = self.vm, self.labels, c(self.solid)
        blank = next(i for i, chars in enumerate(self.sorts) if " " in chars)
        open_ = c(f"q.{s}" for s in self.open)
        vm.lookup("sorts", [f"sub {c(vm.gs(chars))} {open_}' by r.k{i};" for i, chars in enumerate(self.sorts) if i != blank]
                  + [f"sub {c(f'sp.{s}' for s in self.open)}' by rs.k{blank};"])
        ways = defaultdict(list)
        for state, row in enumerate(m.steps):
            for kind, to in enumerate(row):
                if to is not None:
                    ways[kind, to].append(state)
        held = lambda states: c(f"{kind}.n{s}" for s in states for kind in ("r", "rs"))
        here = lambda i: f"rs.k{i}'" if i == blank else f"{letters} r.k{i}'"
        new = lambda i, to: f"rs.n{to}" if i == blank else f"r.n{to}"
        lanes = c([*vm.letters, *self.fixed.values(), *(g for g in vm.order if g.startswith("g."))])
        rules = [f"sub {held(states)} {here(i)} by {new(i, to)};" for (i, to), states in sorted(ways.items(), key=lambda way: -len(way[1]))]
        for start, before in (("git", lanes), ("text", "")):
            rules += [f"sub {before} {here(i)} by {new(i, to)};" for i, to in enumerate(m.first[start]) if to is not None]
        vm.lookup("places", rules)
        # and back
        rules = []
        for place, fits in enumerate(m.fits):
            swap = [(s, p) for s in range(len(m.states)) if (p := m.before(s, place)) is not None]
            if not swap:
                continue
            olds, news = (c_all([f"{kind}.{x}{pair[at]}" for kind in ("r", "rs") for pair in swap]) for at, x in ((0, "n"), (1, "p")))
            if blank in fits:
                rules.append(f"rsub {olds}' rs.p{place} by {news};")
            if fits - {blank}:
                rules.append(f"rsub {olds}' {letters} r.p{place} by {news};")
        ends = [(s, p) for s in range(len(m.states)) if (p := m.final(s)) is not None]
        rules.append(f"rsub {c_all([f'{k}.n{s}' for k in ('r', 'rs') for s, _ in ends])}' by {c_all([f'{k}.p{p}' for k in ('r', 'rs') for _, p in ends])};")
        vm.lookup("places back", rules)
        rules = []
        for p, label in enumerate(m.label):
            state = f"{STARTS[label]}.0" if label in STARTS else label
            rules += [f"sub r.p{p} by y.{state};", f"sub rs.p{p} by ys.{state};"]
        vm.lookup("labels", rules)

    # Inline

    def y(self, scans, styles=STYLES, kinds=("y", "ys")):
        """The registers of text in these styles, and with these states of the pass that is going on."""
        return [f"{kind}.{style}.{n}" for kind in kinds for style in styles for n in ([scans] if isinstance(scans, int) else scans)]

    def move(self, before, now, to, after="", styles=STYLES, kind="y", word="sub"):
        """A rule for the register after a letter (y) or for a space (ys): from one state to another, whatever the style is."""
        return f"{word} {before} {c_all(self.y(now, styles, [kind]))}' {after} by {c_all(self.y(to, styles, [kind]))};"

    def settle(self, name, hide, inside, flags):
        """What was found becomes part of the style. hide: (letters or None, states) to leave out."""
        vm = self.vm
        if hide:
            vm.lookup(f"{name} hide", [f"sub {c(letters)}' {c(self.y(states, kinds=['y']))} by hid;" for letters, states in hide])
        swap = [(f"{k}.{style}.{n}", f"{k}.{(coded(style) if flags == 'c' else styled(style, flags)) if n == inside else style}.0")
                for k in ("y", "ys") for style in STYLES for n in range(1, 6)]
        vm.lookup(f"{name} done", f"sub {c_all([a for a, _ in swap])} by {c_all([b for _, b in swap])};")

    def inline(self):
        vm, every = self.vm, c(self.all)
        free = [s for s in STYLES if s[-1] != "c"]
        y = lambda scans, styles=STYLES, kinds=("y", "ys"): c(self.y(scans, styles, kinds))
        # `code`: between two single `
        tick = vm.g("`")
        vm.lookup("ticks", [f"ignore sub {tick} {y(0)} {tick}';", f"ignore sub {tick}' {y(0)} {tick};", f"sub {tick}' {y(0)} by tick.1;"])
        others = c(x for x in self.all if x != "tick.1")
        vm.lookup("code", [
            self.move(f"{y(1)} tick.1", 0, 2), self.move("tick.1", 0, 1),
            self.move(f"{y(1)} {others}", 0, 1), self.move(y(1), 0, 1, kind="ys")])
        rules = []
        for ahead in (f"{others} {c(self.y(3, kinds=['y']))}", f"tick.1 {y(2, kinds=['y'])}", y(3, kinds=["ys"])):
            rules += [self.move(every, 1, 3, ahead, word="rsub"), self.move("", 1, 3, ahead, kind="ys", word="rsub")]
        vm.lookup("code back", rules)
        vm.lookup("code ends", [f"sub tick.1' {y(3, kinds=['y'])} by tick.o;", f"sub tick.1' {y(2, kinds=['y'])} by tick.c;", f"sub tick.1' by {tick};"])
        self.settle("code", [], 3, "c")
        # the ` themselves are code now, too, but only the first one. So the rest looks at the glyph and not at the style
        # [text](url)
        lb, rb, lp, rp = vm.gs("[]()")
        url = c(x for x in self.solid if x not in (lb, rb, lp, rp))
        inner = c(x for x in self.all if x not in (lb, rb))
        nolb = c(x for x in self.all if x != lb)
        f = lambda *a, **k: self.move(*a, styles=free, **k)
        vm.lookup("links", [
            f(lb, 0, 1),
            f"ignore sub {lb} {y(1)} {rb} {y(0)}';",
            f(f"{y(1)} {rb}", 0, 2, f"{lp} {y(0, free)}"),
            f(f"{rb} {y(2)} {lp}", 0, 2), f(f"{y(2)} {url}", 0, 2), f(f"{url} {y(2)} {rp}", 0, 3),
            self.move(f"{y(1)} {inner}", 0, 1), self.move(y(1), 0, 1, kind="ys"),
            self.move(f"{y(1)} {c([lb, rb])}", 0, 1, styles=[s for s in STYLES if s[-1] == "c"])])      # a bracket in code is a letter
        rules = [self.move("", 2, 4, f"{nolb} {y((3, 4), kinds=['y'])}", word="rsub")]
        for ahead in (f"{rb} {y(4, kinds=['y'])}", f"{every} {y(5, kinds=['y'])}", y(5, kinds=["ys"])):
            rules += [f(lb, 1, 4, ahead, word="rsub"), self.move(every, 1, 5, ahead, word="rsub"), self.move("", 1, 5, ahead, kind="ys", word="rsub")]
        vm.lookup("links back", rules)
        self.settle("links", [(self.solid, (3, 4))], 5, "l")
        # #123
        hash_, digits = vm.g("#"), c(vm.gs("0123456789"))
        words = [x for x in self.solid if self.char[x].isalnum() or self.char[x] in "_"]
        loose = [s for s in free if "l" not in s and s[0] == "t"]
        n = lambda *a, **k: self.move(*a, styles=loose, **k)
        vm.lookup("numbers", [
            f"ignore sub {c([*words, hash_, *vm.gs('&/')])} {y((0, 1, 2))} {hash_} {y(0)}';",
            n(hash_, 0, 1, digits), n(f"{y((1, 2))} {digits}", 0, 2)])
        vm.lookup("numbers back", [
            n("", (1, 2), (3, 3), f"{digits} {y(3)}", word="rsub"), f"rsub {y((1, 2), loose)}' {c(words)} by {y((1, 2), loose)};", n("", 2, 3, word="rsub")])
        self.settle("numbers", [], 3, "n")
        self.pairs(free)

    def pairs(self, free):
        """**bold** and its relatives. First which of the marks could open or close something, then who belongs to whom."""
        vm = self.vm
        any_, noncode = c(self.y(0, kinds=["y"])), c(self.y(0, free, ["y"]))
        stars = {ch: vm.g(ch) for ch in MOST}
        opens = {*vm.gs(BEFORE_OPEN), *stars.values(), *self.signs}
        closes = {*vm.gs(AFTER_CLOSE), *stars.values(), *self.signs}
        not_open = [x for x in self.all if x not in opens]
        not_close = [x for x in self.all if x not in closes]
        first = [x for x in self.all if x not in vm.gs(NOT_FIRST)]
        signs = [g for g in vm.order if g.startswith("k.")]
        for name in signs:
            vm.lookup(f"to_{name}", [f"sub {stars[ch]} by {name};" for ch in MOST if name[2] == self.mark(ch)], run=False)
        opening, closing = [], []
        for ch, star in stars.items():
            sizes = [many for mark, many, _ in MARKS if mark == ch]
            run = lambda many, way: f" {noncode}' ".join(f"{star}' lookup to_k.{self.mark(ch)}{many}{way}" for _ in range(many))
            bare = lambda many: f" {noncode}' ".join([f"{star}'"] * many)
            mid = f"ignore sub {star} {any_} {star}';"
            long = f"ignore sub {bare(1)} {any_} " + f" {any_} ".join([star] * MOST[ch]) + ";"
            opening += [mid, long, f"ignore sub {c(not_open)} {any_} {star}';"]
            for many in sorted(sizes, reverse=True):
                opening.append(f"sub {run(many, 'o')} {noncode}' {c(x for x in first if x != star)};")
            closing += [mid, long]
            for many in sorted(sizes, reverse=True):
                closing.append(f"ignore sub {bare(many)} {any_} {c(not_close)};")
                closing.append(f"sub {c(x for x in self.all if x != star)} {any_} {run(many, 'c')} {noncode}';")
                closing.append(f"ignore sub {bare(many)};")         # a shorter one isn't alone
        vm.lookup("opening", opening)
        vm.lookup("closing", closing)
        for ch, many, flags in MARKS:
            o, shut = (f"k.{self.mark(ch)}{many}{way}" for way in "oc")
            y = lambda scans, kinds=("y", "ys"): c(self.y(scans, kinds=kinds))
            rest, not_o = c(x for x in self.all if x != shut), c(x for x in self.all if x != o)
            name = f"{flags} {o[2:-1]}"
            vm.lookup(name, [
                self.move(f"{y((1, 2))} {shut}", 0, 2), self.move(o, 0, 1), self.move(f"{y(1)} {rest}", 0, 1), self.move(y(1), 0, 1, kind="ys")])
            rules = []
            for ahead in (f"{not_o} {y((2, 3), ['y'])}", y(3, ["ys"])):
                rules += [self.move(o, 1, 3, ahead, word="rsub"), self.move(not_o, 1, 3, ahead, word="rsub"), self.move("", 1, 3, ahead, kind="ys", word="rsub")]
            rules.append(self.move(o, 1, 3, f"{o} {y(3, ['y'])}", word="rsub"))
            vm.lookup(f"{name} back", rules)
            self.settle(name, [([o], (3,)), ([shut], (2,))], 3, flags)
        vm.lookup("marks undo", [f"sub {name} by {star};" for ch, star in stars.items() for name in signs if name[2] == self.mark(ch)])

    # Looks

    def look(self):
        vm = self.vm
        wide = lambda style: "y." + style + ".0"
        face = {"t": None, "tb": "b", "ti": "i", "tbi": "bi", "tl": "l", "tbl": "lb", "til": "li", "tbil": "lbi", "tn": "nu", "tc": "c"}
        use = defaultdict(list)
        for style in STYLES:
            name = style.replace("s", "") if style[0] == "t" else style[:2] + "c" * (style[-1] == "c")
            use[face[name] if style[0] == "t" else name].append(wide(style))
        for name in ("D", "H", "nu", "cf", "cx", "co", "cb", *BADGES):
            use[name].append(f"y.{name}")
        rules = []
        # the letters that get something in front of them come first
        for name in BADGES:
            if name != "tg":
                has = self.has[name]
                rules.append(f"sub {c_all(has)}' y.{name}1 by cap.{name}.l {c_all(has.values())};")
        for style in ("tc", "h1c", "h2c", "h3c"):
            size = style[:2] if style[0] == "h" else ""
            rules += [f"sub tick.o' y.{style}.0 by cap.c{size}.l;"]
            rules += [f"sub tick.c' {c(self.y(0, [s for s in STYLES if s[:2] == size or not size and s[0] == 't'], ['y']))} by cap.c{size}.r;"]
        for label in ("hid", "hia", "bk", "bu", "hr", "qb", "ck0", "ck1", "hd", "ar", "tg0"):
            rules.append(f"sub {c(self.solid)}' y.{label} by {'hid' if label in ('hid', 'hia') else f'sign.{label}'};")
        for name, regs in use.items():
            if name:
                has = self.has[name]
                rules.append(f"sub {c_all(has)}' {c(regs)} by {c_all(has.values())};")
        vm.lookup("faces", rules)
        # lines below and through letters. Each has the width of its letter and is drawn backwards, as it takes no room
        by_width = defaultdict(list)
        for name in ("t", "b", "i", "bi", "l", "lb", "li", "lbi", *SIZE):
            for x in (self.has[name].values() if name != "t" else self.text):
                if vm.w(x):
                    by_width[name if name in SIZE else "t", vm.w(x)].append(x)
        rules = []
        for (size, w), glyphs in by_width.items():
            for flags in ("s", "l", "sl"):
                regs = [wide(s) for s in STYLES if s[0] == size[0] and (size == "t" or s[:2] == size) and s[-1] not in "cn" and set(flags) == set(s[1:]) & set("sl")]
                name = self.line(f"under.{size}.{flags}.{w}", size, flags, size == "t", -w - OVER, 0, mark=True)
                rules.append(f"sub {c(glyphs)} {c(regs)}' by {c_all([name])} {c_all(regs)};")
        vm.lookup("lines", rules)
        gaps = []
        for name in BADGES:
            regs = [f"y.{name}", f"y.{name}1"] if name != "tg" else ["y.tg"]
            gaps += [f"ignore sub {c(regs)}' {c([*self.has[name].values()])} {c(regs)};", f"sub {c(regs)}' by cap.{name}.r;"]
        spaces = c(f"ys.{state}" for state in self.kinds_of_style if state != "X")
        text = lambda size, kind: [f"{kind}.{s}.0" for s in STYLES if s[0] == size[0] and (size == "t" or s[:2] == size)]
        for size in ("t", *SIZE):
            regs = text(size, "y") + (["y.N", "y.D", "y.H", "y.hia", "y.nu"] if size == "t" else [])
            gaps.append(f"ignore sub {c(self.has['c' if size == 't' else size + 'c'].values())} {c(regs)}' {spaces};")
            gaps.append(f"sub {c(regs)}' {spaces} by air.{size};")
        vm.lookup("gaps", gaps)
        vm.lookup("no registers", f"sub {c(f'y.{s}' for s in self.kinds_of_style if s != 'X')} by NULL;")

    def build(self, stem):
        self.read()
        self.starts()
        self.twins()
        self.clear()
        self.name_all()
        vm = self.vm
        vm.lookup("letters of code", f"sub {c_all(self.code)}' y.X by {c_all(self.code.values())};")
        vm.lookup("code lines", ["sub [y.X y.U] by NULL;", f"sub ys.U by {vm.g(' ')};"])
        self.shapes()
        self.boxes()
        self.inline()
        self.look()
        self.spaces()
        vm.widths["sign.bk"] = -S
        vm.widths["sign.tg0"] = CAP - S
        vm.save(stem)

    def boxes(self):
        """Labels in Geist. Letters without a register are in a drawing. Words with one space between them are one label, and
        how much narrower that is than on the grid goes behind it. A label stays as it was if there's no word in it, like
        numbers and rulers, or if it gets too wide for where it is."""
        vm, blank, bar = self.vm, self.vm.g(" "), self.vm.g("|")
        letters = [x for x in self.fixed if x != bar]
        grid, label, solid = c_all(self.fixed[x] for x in letters), c_all(self.label[x] for x in letters), c(letters)
        text = c(f"y.{s}" for s in self.kinds_of_style)
        vm.lookup("bars", [f"ignore sub {bar}' {text};", f"sub {bar}' by {self.fixed[bar]};"])
        vm.lookup("between words", f"sub {solid} {blank}' {solid} by space.1;")
        groups = defaultdict(list)
        for x in letters:
            groups[f"in.{self.slack[x]}.{int(self.char[x].isalpha())}"].append(x)
        more = f"in.{(W - S - BETWEEN) // STEP}.0"
        # the first two letters behind a digit don't count, so that 100k and 10ms stay below 250
        digits, words = c(x for x in letters if self.char[x] in "0123456789"), c(x for x in letters if self.char[x].isalpha())
        some = c(f"in.{d}.{a}" for d in range(-FULL, FULL + 1) for a in (0, 1))
        unit = [(reg[:-1] + "0", xs) for reg, xs in groups.items() if reg[-1] == "1"]
        vm.lookup("slack", [f"ignore sub {solid}' {text};"]
                  + [f"sub {before} {c_all(xs)}' {after} by {c_all(xs)} {reg} {end};" for before in (f"{digits} {some}", f"{digits} {some} {words} {some}")
                     for after, end in (("space.1", more), ("", "")) for reg, xs in unit]
                  + [f"sub {c_all(xs)}' space.1 by {c_all(xs)} {reg} {more};" for reg, xs in groups.items()]
                  + [f"sub {c_all(xs)}' by {c_all(xs)} {reg};" for reg, xs in groups.items()])
        # add it up: the steps, and then the full cells
        ins = [(d, a) for d in range(-FULL, FULL) for a in (0, 1)]
        olds = c_all(f"in.{d}.{a}" for d, a in ins)
        news = lambda s: c_all(f"m.{(s + d) % FULL}.{(s + d) // FULL}.{a}" for d, a in ins)
        steps = [[f"m.{s}.{k}.{a}" for k in (-1, 0, 1) for a in (0, 1)] for s in range(FULL)]
        way = ("", f"{solid} ", f"space.1 {solid} ")
        vm.lookup("steps", [f"sub {c(steps[s])} {gap}{olds}' by {news(s)};" for s in range(FULL) for gap in way] + [f"sub {olds}' by {news(0)};"])
        vm.lookup("two parts", [f"sub m.{s}.{k}.{a} by m.{s} k.{k}.{a};" for s in range(FULL) for k in (-1, 0, 1) for a in (0, 1)])
        m = c(f"m.{s}" for s in range(FULL))
        cells = lambda n, k, a: f"n.{n + k}.{a}" if 0 <= n + k < CELLS else "n.over"
        rules = []
        for gap in way:
            for n in range(CELLS):
                for a in (0, 1):
                    ks = [(k, b) for k in (-1, 0, 1) for b in (0, 1)]
                    rules.append(f"sub n.{n}.{a} {gap}{m} {c_all(f'k.{k}.{b}' for k, b in ks)}' by {c_all(cells(n, k, a | b) for k, b in ks)};")
            rules.append(f"sub n.over {gap}{m} {c(f'k.{k}.{b}' for k in (-1, 0, 1) for b in (0, 1))}' by n.over;")
        rules += [f"sub k.{k}.{b}' by {cells(BELOW, k, b)};" for k in (-1, 0, 1) for b in (0, 1)]
        vm.lookup("cells", rules)
        # the last one decides
        every = c([*(f"n.{n}.{a}" for n in range(CELLS) for a in (0, 1)), "n.over"])
        rules = []
        for gap in (f"{solid} ", f"space.1 {solid} ", ""):
            rules += [f"rsub {every}' {gap}{m} mono by mono;", f"rsub {every}' {gap}{m} {c(['go', *(f'e.{n}' for n in range(CELLS))])} by go;"]
        fits = range(BELOW, CELLS)
        rules += [f"rsub {c_all(f'n.{n}.1' for n in fits)}' by {c_all(f'e.{n}' for n in fits)};"]
        rules += [f"rsub n.{BELOW - n}.1' {' '.join([blank] * n)} by e.{BELOW - n};" for n in (1, 2)]       # there's room for more
        vm.lookup("fits", [*rules, f"rsub {every}' by mono;"])
        vm.lookup("labels in boxes", [
            f"sub {c_all(letters)}' {m} mono by {grid};", f"sub {c_all(letters)}' {m} by {label};",
            "sub mono space.1' by space.X space.X space.X;", f"sub go {m}' by air.box;",
            *(f"sub m.{s}' {c(f'e.{n}' for n in range(CELLS))} by pad.{s};" for s in range(FULL))])
        vm.lookup("room", [f"sub e.{n} by cells.{n};" for n in range(CELLS)] + [f"sub {c([*(f'm.{s}' for s in range(FULL)), 'go', 'mono'])} by NULL;"])
        for n in range(BELOW):
            vm.widths[f"cells.{n}"] = (n - BELOW) * W

    def spaces(self):
        vm = self.vm
        three = lambda x: f"{x} {x} {x}"
        rules = [f"sub {blank} by {three('space.X')};" for blank in vm.blanks] + [f"sub ys.X by {three('space.X')};", "sub ys.tg by space.tg;", f"sub ys.in by {vm.g(' ')} {vm.g(' ')};"]
        for state in self.kinds_of_style:
            style, _, scan = state.partition(".")
            if state in ("X", "tg", "in"):
                continue
            size = style[:2] if style[0] == "h" and scan else "t"
            flags = "".join(f for f in "sl" if f in style[1:]) if scan else ""
            if scan and style[-1] == "c":
                rules.append(f"sub ys.{state} by space.c space.c;")
            elif flags:
                rules.append(f"sub ys.{state} by space.{size}.{flags};")
            else:
                rules.append(f"sub ys.{state} by {vm.g(' ')};")
        vm.lookup("spaces done", rules)


if __name__ == "__main__":
    font = Geist()
    out = Path(__file__).resolve().parent.parent / "fonts" / stem(SANS)
    font.build(out)
    vm = font.vm
    print(f"{out.with_suffix('.ttf')}: {len(vm.order):,} glyphs, {len(vm.program)} passes, {vm.subtables:,} subtables, "
          f"{out.with_suffix('.ttf').stat().st_size / 1024:.0f} KB, {out.with_suffix('.woff2').stat().st_size / 1024:.0f} KB as woff2")
