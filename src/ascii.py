"""Wire Mono: ASCII drawings and git log --graph as clean lines, in an ordinary code font.

Boxes made of + - |, arrows, trees like |-- and the graph of git log become lines that join up. The text stays where
it was, letter for letter. A line that isn't surely part of a drawing is left alone: a || b, x-- and Markdown tables
look the way they do in Geist Mono. A font sees one line at a time, so every line is judged by itself. How it goes:

 1. kinds     Every character gets a register that says what sort of character it is. A space becomes one.
 2. machines  Regular expressions say what the lines of a drawing look like (DRAWINGS below). They are turned into state
              machines, each of which is one pass: the register after a character holds the state after reading it.
 3. verdict   What the machine says at the end of the line goes back to every character. All of a line is a drawing, or
              nothing is. In a tree and in a git graph only the start of the line is.
 4. shapes    From here on it's about neighbours. A - next to a | is a line, one next to a letter is a hyphen.

Lines go through the middle of a character, like those of the Unicode box characters, and a | reaches to the middle of
the rows above and below it. So the font needs a line height of 1.3, which is its natural one.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path
from re import _constants as sre, _parser

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fontTools.pens.recordingPen import RecordingPen
from fontvm import *  # noqa
from names import MONO, stem

W, LINE = 600, 1300          # the width of a letter, and from one row to the next
MID, INK = 310, 84           # how high the lines are and how thick, both as in Geist Mono's own box characters
TOP, LOW = MID + LINE / 2, MID - LINE / 2   # the edges of a row
MORE = 20                    # browsers round heights to whole pixels, so lines go on a little into the next row
OVER = 25                    # and to whole quarters of a pixel sideways, so lines go on into the next letter, too
DOT = 195                    # half the size of a commit
TAIL = TOP - MID - DOT + 25  # a lane goes on into the next row until it touches the commit that may be there

NBSP = "\u00a0"
LANES = 5                    # colours of git's lanes. The first lane has the colour of all other lines
PALETTES = {
    "light": dict(line="#717a8a", lane1="#f6821f", lane2="#3b82f6", lane3="#1fa565", lane4="#8b5cf6", lane5="#e0479e"),
    "dark": dict(line="#8b94a5", lane1="#f6821f", lane2="#4f94ff", lane3="#2fb574", lane4="#9b74ff", lane5="#ea62ae"),
}

BOXES = "".join(map(chr, range(0x2500, 0x2580)))        # lines, in all the ways they can meet
BLOCKS = "".join(map(chr, range(0x2580, 0x25A0))) + "▲△▶▷▼▽◀◁◊○◌●↔↕↖↗↘↙√−∞"

# What the lines of a drawing look like. The first of a group that fits decides.

MARGIN = r" *(?:(?://[/!]?|#+|\*|;+|%|--) )? *"         # drawings live in comments too
CELL, LETTER = r"[^|]", r"[^ |]"
NOTE = r"[^|:\- ]"                                      # a cell with one of these isn't a rule below the head of a table
RAIL, SLOPE = r"[|*/\\ .\-]", r"[ /\\_\-]"              # git's lanes are two characters apart, with the slopes in between
ARROW = r"(?:<-+>?|-+>)"
GAP = rf"(?:   +| *{ARROW} *|[<>]?-{CELL}*-[<>]?|<{CELL}*->|--+)"       # what can be between two boxes
MIDDLE = rf"  +(?:{LETTER}(?:{CELL}*{LETTER})?)  +"               # a word in the middle of its cell
INSET = rf"  +(?:{LETTER}(?:{CELL}*{LETTER})?) *"                 # a word that is at least two spaces in
TIGHT = rf"(?:{LETTER}|{LETTER}{CELL}*{LETTER}| *{LETTER}(?:{CELL}*{LETTER})?|{LETTER}(?:{CELL}*{LETTER})? *)"
BEFORE, AFTER = r"(?:   |[-=+]|[-=][<>])", r"(?:   |[-=+]|[<>][-=])"      # room next to a |, or a line that goes there
RULE = r" *:?-+:? *"                                              # what is below the head of a Markdown table

DRAWINGS = [
    [   # Markdown, and git log --graph
        ("no", r".*<!--.*"),
        ("no", rf"{MARGIN}\|?{RULE}(?:\|{RULE})+\|? *"),
        ("no", rf"{MARGIN}\* (?:19|20)[0-9][0-9][0-9][0-9][0-9][0-9](?: .*)?"),       # a list of dates
        ("git", rf" *(?:{RAIL}{SLOPE})*\*{SLOPE}*(?:{SLOPE}{RAIL})* *(?:commit )?[0-9a-f]{{7}}[0-9a-f]*(?: .*)?"),
        ("git", rf" ?\|(?:{SLOPE}{RAIL})*[/\\_](?:{RAIL}{SLOPE})*{RAIL}?"),
        ("git", rf" ?\|(?:{SLOPE}{RAIL})*{SLOPE}[/\\](?:{SLOPE}{RAIL})*{SLOPE}?"),
        ("git", r"\|(?: \|)+ *"),
        ("git", r" /(?: /)* *"),
        ("git", r"[| ][ |/\\_]* (?:Author|Date|Merge|Commit|AuthorDate|CommitDate): .*"),
    ],
    [   # edges: a line between two corners, with a word in it perhaps, or a ruler
        ("line", rf"{MARGIN}(?:.*[ |+\-=<>/\\])?\+[-=][-=]+(?:[^+]*[-=])?\+(?:[ |+\-=<>/\\:].*)?"),
        ("line", rf"{MARGIN}(?:[^|+]* )?[|+]?(?:[-=]\+)+[-=]\+?[^\w]*"),
    ],
    [   # lines with one corner, and long arrows
        ("line", rf"{MARGIN}(?:.*[ |<])?---+\+(?: .*)?"),
        ("line", rf"{MARGIN}(?:.*[ |])\+---+(?:[> |].*)?"),
        ("line", rf"{MARGIN}(?:.* )?(?:<------+>?|------+>)(?:[ |].*)?"),
        ("line", rf"{MARGIN}.*(?:\|<[-=][-=][-=]|[-=][-=][-=][-=][-=]>\|).*"),
    ],
    [   # corners made of dots and quotes
        ("line", rf"{MARGIN}[ |]*[.,'`]--[-]+[.,'`][ |\-.,'`+<>v^]*"),
    ],
    [   # trees
        ("tree", rf"{MARGIN}(?:\|   *)*(?:\||\+|\\)--*>? [^ `].*"),
        ("tree", rf"{MARGIN}(?:\|   *)*[`']--+>? [^ `][^`]*"),
        ("tree", r" (?: |\|)*\\_ [^ ].*"),
        # and lines with nothing but connections
        ("lone", rf"{MARGIN}(?:[|vV^:] +)*[|vV^:] *"),
        ("lone", r" *(?:[|/\\] +)*(?:/(?: +[|/\\])+| /) *"),
        ("lone", rf"{MARGIN}(?:[|/\\] +)+\\(?: +[|/\\])*"),
        ("lone", rf"{MARGIN}(?:[|/\\] +)*\\(?: +[|/\\])+"),
    ],
    [   # the sides of one box, or of a few boxes with something between them
        ("box", rf"{MARGIN}\|{CELL}+\| *"),
        ("box", rf"{MARGIN}\| {CELL}* \|(?:   | <-){CELL}*"),
        ("box", rf"{MARGIN}\|{CELL}*{NOTE}{CELL}*\|{GAP}\|{CELL}*\| *"),
        ("box", rf"{MARGIN}\| *\|{GAP}\|{CELL}*{NOTE}{CELL}*\| *"),
        ("box", rf"{MARGIN}\|{CELL}*{NOTE}{CELL}*\|(?:{GAP}\|{CELL}*{LETTER}{CELL}*\|){{2,}} *"),
        ("box", rf"{MARGIN}\|{CELL}*{NOTE}{CELL}*\|(?:--+>?|<--+)(?:\|{CELL}*)?"),
    ],
    [   # the rows of RFCs, which look a lot like the rows of a table
        ("box", rf"{MARGIN}\|(?:{INSET}\|| +\|)*{MIDDLE}\|(?:{INSET}\|| +\|)* *"),
        ("box", rf"{MARGIN}\|(?:{CELL}+\|)*{TIGHT}\|(?:{CELL}+\|)*{MIDDLE}\|(?:{CELL}+\|)* *"),
        ("box", rf"{MARGIN}\|(?:{CELL}+\|)*{MIDDLE}\|(?:{CELL}+\|)*{TIGHT}\|(?:{CELL}+\|)* *"),
        ("box", rf"{MARGIN}\|(?:{CELL}+\|)*{LETTER}\|{LETTER}\|(?:{CELL}+\|)*   {CELL}*\|(?:{CELL}+\|)* *"),      # |S|F|    |
        ("box", rf"{MARGIN}\|(?:{CELL}+\|)*   {CELL}*\|(?:{CELL}+\|)*{LETTER}\|{LETTER}\|(?:{CELL}+\|)* *"),
    ],
    [   # two or more | with room around them
        ("line", rf"{MARGIN}(?:{CELL}*{BEFORE})?\|(?:(?:  +|{AFTER}{CELL}*{BEFORE}|<-+>)\|)+(?:{AFTER}{CELL}*)?"),
    ],
    [
        ("box", rf"{MARGIN}(?:/  .*  /|\\  .*  \\|\+   .*   \+|:   .*   [:|]|\|   .*   :) *"),
    ],
    [   # the message of a commit in git log --graph
        ("log", r"\|(?: \|)*     +[^ |][^|]*"),
    ],
]
VERDICTS = ("no", "git", "log", "tree", "lone", "box", "line")


# From regular expressions to state machines


class Machine:
    """One state machine for a few regular expressions. steps[state][kind] is the next state, says[state] the verdict
    if the line ends there. A state from which there's no way to a verdict doesn't exist."""

    def __init__(self, rules, chars):
        self.chars = frozenset(chars)
        self.edges, self.free = [], []
        start = self.new()
        self.ends = [(self.add(_parser.parse(pattern), start), says) for says, pattern in rules]
        self.start = start

    def new(self):
        self.edges.append([])
        self.free.append([])
        return len(self.edges) - 1

    def group(self, op, arg):
        """The characters that a part of an expression stands for. Every space may also be one that doesn't break, as VS Code
        writes all of them that way."""
        found = self.members(op, arg)
        return found | (self.chars & {NBSP}) if " " in found else found - {NBSP}

    def members(self, op, arg):
        if op is sre.LITERAL:
            return frozenset({chr(arg)} & self.chars)
        if op is sre.NOT_LITERAL:
            return self.chars - {chr(arg)}
        if op is sre.ANY:
            return self.chars
        found, negate = set(), False
        for kind, what in arg:
            if kind is sre.NEGATE:
                negate = True
            elif kind is sre.LITERAL:
                found.add(chr(what))
            elif kind is sre.RANGE:
                found |= {ch for ch in self.chars if what[0] <= ord(ch) <= what[1]}
            elif kind is sre.CATEGORY and what is sre.CATEGORY_WORD:
                found |= {ch for ch in self.chars if re.match(r"\w", ch)}
            else:
                raise ValueError(f"can't do {kind} {what}")
        return self.chars - found if negate else frozenset(found & self.chars)

    def add(self, tree, at):
        """Add a part of an expression, from a state. Returns the state where it ends."""
        for op, arg in tree:
            if op in (sre.LITERAL, sre.NOT_LITERAL, sre.IN, sre.ANY):
                end = self.new()
                self.edges[at].append((self.group(op, arg), end))
                at = end
            elif op is sre.SUBPATTERN:
                at = self.add(arg[3], at)
            elif op is sre.BRANCH:
                end = self.new()
                for way in arg[1]:
                    self.free[self.add(way, at)].append(end)
                at = end
            elif op is sre.MAX_REPEAT:
                least, most, body = arg
                for _ in range(least):
                    at = self.add(body, at)
                end = self.new()
                self.free[at].append(end)
                if most is sre.MAXREPEAT:
                    self.free[self.add(body, end)].append(end)
                else:
                    for _ in range(most - least):
                        at = self.add(body, at)
                        self.free[at].append(end)
                at = end
            else:
                raise ValueError(f"can't do {op}")
        return at

    def reach(self, states):
        """All states one can be in without reading anything more."""
        todo, seen = list(states), set(states)
        while todo:
            for to in self.free[todo.pop()]:
                if to not in seen:
                    seen.add(to)
                    todo.append(to)
        return frozenset(seen)

    def build(self, kinds):
        """Follow all of the ways at once, then join the states that make no difference."""
        first = self.reach([self.start])
        number, steps, says = {first: 0}, [], []
        for state in number_as_found(number):
            says.append(next((s for end, s in self.ends if end in state), None))
            row = []
            for kind in kinds:
                to = self.reach({t for s in state for group, t in self.edges[s] if kind[0] in group})
                row.append(number.setdefault(to, len(number)) if to else None)
            steps.append(row)
        part = [VERDICTS.index(s) if s else -1 for s in says]
        while True:
            keys = [(part[i], *(None if t is None else part[t] for t in steps[i])) for i in range(len(steps))]
            names = {key: i for i, key in enumerate(dict.fromkeys(keys))}
            if len(names) == len(set(part)):
                break
            part = [names[key] for key in keys]
        part = [names[key] for key in keys]  # so that the first state is number 0
        one = {p: i for i, p in reversed(list(enumerate(part)))}
        steps = [[None if t is None else part[t] for t in steps[one[p]]] for p in range(len(one))]
        says = [says[one[p]] for p in range(len(one))]
        live, size = {i for i, s in enumerate(says) if s}, 0
        while len(live) > size:
            size = len(live)
            live |= {i for i, row in enumerate(steps) if any(t in live for t in row)}
        self.steps = [[t if t in live else None for t in row] if i in live else [] for i, row in enumerate(steps)]
        self.says = says


def number_as_found(number):
    """The keys of a dictionary that grows while we're at it."""
    done = 0
    while done < len(number):
        yield list(number)[done]
        done += 1


def sorts(groups, chars):
    """The coarsest kinds of characters that all of the groups can be made of."""
    kinds = defaultdict(list)
    for ch in chars:
        kinds[tuple(ch in g for g in groups)].append(ch)
    return list(kinds.values())


# Shapes. Every one of them is as wide as a letter, and most reach further than that.


def longer(draw):
    """The same shape, but where it reaches the edge of the row it goes on a little further."""
    def out(pen):
        record = RecordingPen()
        draw(record)
        for step, points in record.value:
            getattr(pen, step)(*((x, y + MORE if y > TOP else y - MORE if y < LOW + 1 else y) for x, y in points))
    return out


def apart(draw):
    """The outlines of a shape one by one. Each has to be a layer of its own, as Safari may leave a hole where two overlap."""
    record = RecordingPen()
    draw(record)
    out, start = [], 0
    for i, (step, _) in enumerate(record.value):
        if step == "closePath":
            piece = RecordingPen()
            piece.value = record.value[start:i + 1]
            out.append(piece.replay)
            start = i + 1
    return out


def across(x0, x1, kind=1, y=MID):
    """A line to the right, or two of them for a row of ="""
    return union(*(rect(x0, y + d - INK / 2, x1, y + d + INK / 2) for d in ((0,) if kind == 1 else (-INK, INK))))


def post(y0, y1, x=W / 2):
    return rect(x - INK / 2, y0, x + INK / 2, y1)


def head(x, y, dx, dy, long=330, wide=175):
    """The head of an arrow with its tip at x, y."""
    return poly((x, y), (x - dx * long - dy * wide, y - dy * long + dx * wide), (x - dx * long + dy * wide, y - dy * long - dx * wide))


def slope(x0, x1):
    """From one lane of a git graph to the next: straight down until a commit would end, then over to the other side."""
    turn = TOP - TAIL
    way = [(x0, TOP), *bezier((x0, turn), (x0, turn - 300), (x1, LOW + 300), (x1, LOW), 40), (x1, LOW - TAIL)]
    return stroke(way, INK)


TWINS = {"|": "bar", "+": "plus", "-": "dash", "=": "eq", "<": "lt", ">": "gt", "v": "v", "^": "hat", ".": "dot", ",": "comma",
         "'": "quote", "`": "tick", ":": "colon", "/": "slash", "\\": "back", "*": "star"}
TURNS = ["b.dot", "b.comma", "b.quote", "b.tick", "b.slash", "b.back"]      # can be a corner


def lane_colour(lane):
    return f"lane{(lane - 1) % LANES + 1}" if lane else "line"


class Wire:
    def __init__(self, family="Wire Mono", vm=None):
        """vm: a font to put the drawings in, if it isn't an ordinary Geist Mono. It has to know the same characters."""
        vm = self.vm = vm or VM(family, base="mono", palettes=PALETTES, chars=ASCII + EXTRA + BOXES + BLOCKS, about="ASCII drawings as clean lines.")
        for like, char in ((0x25BA, "▶"), (0x25C4, "◀")):       # Geist Mono has only one kind of arrow head
            for table in vm.font["cmap"].tables:
                table.cmap[like] = vm.g(char)
            vm.cmap[chr(like)] = vm.g(char)
        for char in BOXES:
            vm.glyf[vm.g(char)]     # unpacks it
            vm.paint(vm.g(char), [(part, "line") for part in apart(longer(vm.outline(char, family="mono")))])
        self.machines = [Machine(group, vm.cmap) for group in DRAWINGS]
        self.kinds = sorts([group for m in self.machines for edges in m.edges for group, _ in edges], vm.cmap)
        for m in self.machines:
            m.build(self.kinds)
        kinds, states = range(len(self.kinds)), range(max(len(m.steps) for m in self.machines))
        self.lanes = range(2 * LANES + 2)
        self.states = ["u", *(f"k{i}" for i in kinds), *(f"s{i}" for i in states), *VERDICTS, "stem", "before", "odd", *(f"c{i}" for i in self.lanes)]
        vm.reg("q", self.states[1:])
        for state in self.states:
            vm.glyph(f"sp.{state}", adv=W)
        self.box_glyphs()
        self.tree_glyphs()
        self.git_glyphs()

    def shape(self, name, line=None, colour="line", text=None, over=None):
        """A glyph with a line in it, perhaps with something in the text's colour on top, or in another one."""
        layers = [(part, colour) for part in apart(line)] if line else []
        layers += [(text, TEXT)] if text else []
        layers += [over] if over else []
        return self.vm.glyph(name, union(*(draw for draw, _ in layers)), adv=W, paint=layers)

    def box_glyphs(self):
        """What's in a drawing. Twins of the typed characters come first, they say: this might be a part of it.
        A number stands for what is on the left and one for what is on the right: nothing, a line or a double line."""
        vm, middle = self.vm, W / 2
        for name in [*TWINS.values(), "V", "maybe", "maybe2"]:
            vm.glyph(f"b.{name}", adv=W)
        self.shape("b.H", across(-OVER, W + OVER))
        self.shape("b.D", across(-OVER, W + OVER, 2))
        far = LINE + INK / 4        # to the middle of the line that may be in the next row
        for left in range(3):
            for right in range(3):
                arms = [across(-OVER, middle + INK / 2, left)] if left else []
                arms += [across(middle - INK / 2, W + OVER, right)] if right else []
                wide = INK if 2 in (left, right) else 0
                self.shape(f"b.bar.{left}{right}", union(post(MID - far, MID + far), *arms))
                self.shape(f"b.plus.{left}{right}", union(post(MID - wide - INK / 2, MID + wide + INK / 2), *arms))
                if arms and 2 not in (left, right):     # an arrow that ends in a line, and a node
                    self.shape(f"b.v.{left}{right}", union(post(MID, MID + far), *arms), text=head(middle, MID + INK / 2, 0, -1))
                    self.shape(f"b.hat.{left}{right}", union(post(MID - far, MID), *arms), text=head(middle, MID - INK / 2, 0, 1))
                    self.shape(f"b.star.{left}{right}", union(*arms), text=disc(middle, MID, DOT))
        self.shape("b.v.00", post(-300, MID + far), text=head(middle, -600, 0, -1))
        self.shape("b.hat.00", post(MID - far, 850), text=head(middle, 1150, 0, 1))
        self.shape("b.plus.tick", union(across(-OVER, W + OVER), post(MID - 120, MID + 120)))
        for kind, name in ((1, ""), (2, "2")):
            self.shape(f"b.right{name}", across(-OVER, 300, kind), text=head(W - 30, MID, 1, 0))
            self.shape(f"b.left{name}", across(300, W + OVER, kind), text=head(30, MID, -1, 0))
            self.shape(f"b.right{name}.off", across(-OVER, W + OVER, kind), text=head(W - 80, MID, 1, 0))         # leaves the box
            self.shape(f"b.left{name}.off", across(-OVER, W + OVER, kind), text=head(80, MID, -1, 0))
            self.shape(f"b.right{name}.on", across(-OVER, W, kind), text=head(W * 1.5 - INK / 2, MID, 1, 0))     # touches the box
            self.shape(f"b.left{name}.on", across(0, W + OVER, kind), text=head(-W / 2 + INK / 2, MID, -1, 0))
        self.shape("b.slash.00", stroke([(0, LOW), (W, TOP)], INK))
        self.shape("b.back.00", stroke([(0, TOP), (W, LOW)], INK))
        self.shape("b.colon.00", union(*(disc(middle, MID + LINE / 3 * i, INK * 0.6) for i in (-1, 0, 1))))

    def tree_glyphs(self):
        """These stay in their row, like the ones of Unicode: the first branch is right below a name."""
        middle = W / 2
        self.shape("t.I", post(LOW - MORE, TOP + MORE))
        self.shape("t.H", across(-OVER, W + OVER))
        self.shape("t.T", union(post(LOW - MORE, TOP + MORE), across(middle, W + OVER)))
        self.shape("t.L", union(post(MID - INK / 2, TOP + MORE), across(middle, W + OVER)))
        self.shape("t.right", across(-OVER, 300), text=head(W - 30, MID, 1, 0))

    def git_glyphs(self):
        """A lane goes from the top of its row to where the next commit would begin, and a commit only draws the way down.
        So the first commit of a branch has nothing above it."""
        middle, end = W / 2, LOW - TAIL
        for lane in range(LANES + 1):
            colour = lane_colour(lane)
            after = lane_colour(lane + 1)
            self.shape(f"g.rail.{lane}", post(end, TOP), colour)
            for name, arm in ((f"g.dot.{lane}", None), (f"g.fan.{lane}", (across(middle + DOT, W + OVER), after))):
                rail, dot = post(end, MID), disc(middle, MID, DOT)
                self.vm.glyph(name, union(rail, dot, *([arm[0]] if arm else [])), adv=W,
                              paint=[(rail, colour), *([arm] if arm else []), (dot, colour if lane else TEXT)])
            corner = [(-OVER, MID), *bezier((middle - 200, MID), (middle, MID), (middle, MID), (middle, MID - 200), 12), (middle, end)]
            self.shape(f"g.end.{lane}", stroke(corner, INK), colour)                         # the . in *-.
            self.shape(f"g.drop.{lane}", union(across(-OVER, W + OVER), post(end, MID)), colour)  # a - above a lane
            if not lane:
                continue
            self.shape(f"g.over.{lane}", across(-OVER, W + OVER), colour)
            self.shape(f"g.out.{lane}", slope(-middle, W + middle), colour)
            self.shape(f"g.in.{lane}", slope(W + middle, -middle), colour)
            under = across(-OVER, W + OVER, y=LOW)
            self.shape(f"g.under.{lane}", under, colour)
            foot = [(W + OVER, LOW), (0, LOW), *bezier((0, LOW), (-middle, LOW), (-middle, LOW), (-middle, LOW - 300), 16), (-middle, end)]
            self.shape(f"g.foot.{lane}", stroke(foot, INK), colour)
            land = [(W + middle, TOP), *bezier((W + middle, TOP - TAIL), (W + middle, LOW + 150), (W - 100, LOW), (0, LOW), 40), (-OVER, LOW)]
            self.shape(f"g.land.{lane}", stroke(land, INK), colour)
            for other in range(LANES + 1):
                self.shape(f"g.cross.{other}.{lane}", under, colour, over=(post(end, TOP), lane_colour(other)))

    # Reading

    def held(self, states):
        """The registers with one of these states. A space has no register next to it, it is one: Safari makes everything
        that comes from a space as wide as a space, so nothing may be added to it, not even something without a width."""
        return c(f"{kind}.{state}" for state in states for kind in ("q", "sp"))

    def step(self, before, chars, now, to):
        """Rules for the register of any of these characters: from one state to another, if the character before it is
        in one of the states in before."""
        before, letters = self.held(before.split()) if before else "", self.vm.gs(chars.replace(" ", "").replace(NBSP, ""))
        return [f"sub {before} {c(letters)} q.{now}' by q.{to};"] * bool(letters) + [f"sub {before} sp.{now}' by sp.{to};"] * (" " in chars)

    def read(self):
        """Give every character a register, and let the machines go through the line one after the other. A register
        that has a verdict keeps it."""
        vm, solid = self.vm, [x for x in self.vm.letters if x not in self.vm.blanks]
        letters, every = c(solid), self.states
        open_ = [state for state in every if state not in VERDICTS]
        vm.lookup("registers", [f"sub {x} by {x} q.u;" for x in solid])
        vm.lookup("spaces", f"sub {c(vm.blanks)} by sp.u;")
        for n, m in enumerate(self.machines):
            blank = next(i for i, chars in enumerate(self.kinds) if " " in chars)
            vm.lookup(f"kinds {n}", [f"sub {c(vm.gs(chars))} {c(f'q.{state}' for state in open_)}' by q.k{i};" for i, chars in enumerate(self.kinds) if i != blank]
                      + [f"sub {c(f'sp.{state}' for state in open_)}' by sp.k{blank};"])
            ways = defaultdict(list)
            for state, row in enumerate(m.steps):
                for kind, to in enumerate(row):
                    if to is not None:
                        ways[kind, to].append(f"s{state}")
            kinds = {i: f"{letters} q.k{i}'" if i != blank else f"sp.k{i}'" for i in range(len(self.kinds))}
            kept = {i: "q" if i != blank else "sp" for i in kinds}
            vm.lookup(f"machine {n}", [
                *(f"sub {self.held(states)} {kinds[i]} by {kept[i]}.s{to};" for (i, to), states in ways.items()),
                *(f"ignore sub {self.held(every)} {kind};" for kind in kinds.values()),
                *(f"sub {kind} by {kept[i]}.s{to};" for i, kind in kinds.items() if (to := m.steps[0][i]) is not None)])
            says = {v: [f"s{i}" for i, s in enumerate(m.says) if s == v and m.steps[i]] for v in VERDICTS}
            says = {v: states for v, states in says.items() if states}
            rules = []
            for kind in ("q", "sp"):
                undecided = c(f"{kind}.{state}" for state in open_)
                for follows, at in ((f"{letters} q", "q"), ("sp", "sp")):
                    rules += [f"rsub {undecided}' {follows}.{v} by {kind}.{v};" for v in says]
                    rules.append(f"rsub {undecided}' {letters if at == 'q' else ''} {c(f'{at}.{state}' for state in every)} by {undecided};")  # not the end
                rules += [f"rsub {c(f'{kind}.{state}' for state in states)}' by {kind}.{v};" for v, states in says.items()]
            vm.lookup(f"verdict {n}", rules)

    def starts(self):
        """In a tree and in a git graph only the start of the line is a drawing. Find it, and count git's columns, so
        that every lane gets its colour. The first lane is where the first | or * is, but a / can come before it."""
        vm, step = self.vm, self.step
        rail = " |*/\\_-."
        after = {i: i + 1 if i + 1 < len(self.lanes) else 2 for i in self.lanes}      # after the last colour, the first again
        vm.lookup("starts", [
            f"ignore sub {c(vm.gs('->_'))} q.stem sp.tree';",
            *step("stem", " |->_`+'\\", "tree", "stem"),
            *step("before", "|+`'\\", "tree", "stem"),
            *step("before", " /!#*;%-", "tree", "before"),
            f"ignore sub {c(f'sp.{state}' for state in self.states)} sp.log';",      # the message comes after two spaces
            *(rule for i, to in after.items() for rule in step(f"c{i}", rail, "git", f"c{to}") + step(f"c{i}", " |", "log", f"c{to}")),
            *step("before", " ", "git", "odd"), *step("odd", " ", "git", "before"),
            *step("odd", "/_\\", "git", "c1"),
            *step("before odd", rail[1:], "git", "c0"),
            f"ignore sub {self.held(self.states)} {c(vm.letters)} [q.tree q.git q.log]';", f"ignore sub {self.held(self.states)} [sp.tree sp.git sp.log]';",
            *step("", "|+`'\\", "tree", "stem"), *step("", " /!#*;%-", "tree", "before"),
            *step("", " ", "git", "odd"), *step("", rail[1:], "git", "c0"), *step("", "|", "log", "c0")])

    def twins(self):
        """Everything that may be a part of a drawing takes its register along, the other registers go."""
        vm, g = self.vm, self.vm.g
        word = c(set(vm.letters) - set(vm.blanks) - set(vm.gs("|+-=<>^/\\")))
        vm.lookup("or", f"sub {word} q.line sp.line {g('|')} q.line' sp.line {word} by q.no;")    # one | the other
        rules = [f"sub {g(ch)} q.{v} by b.{name};" for ch, name in TWINS.items() for v in ("box", "line", "lone")]
        rules += [f"sub {g('V')} q.{v} by b.V;" for v in ("line", "lone")]
        rules += [f"sub {g(ch)} q.stem by t.{name};" for ch, name in {"|": "I", "+": "T", "`": "L", "'": "L", "\\": "L", "-": "H", "_": "H", ">": "right"}.items()]
        for i in self.lanes:
            lane = i // 2
            if i % 2 == 0:
                shapes = {"|": "rail", "/": "rail", "\\": "rail", "*": "dot", ".": "end", "-": "drop"}
            else:
                lane = (lane + 1 - 1) % LANES + 1
                shapes = {"\\": "out", "/": "in", "_": "under", "-": "over"}
            rules += [f"sub {g(ch)} q.c{i} by g.{name}.{lane};" for ch, name in shapes.items()]
        vm.lookup("twins", rules)

    def clear(self):
        vm = self.vm
        vm.lookup("clear", f"sub {c(f'q.{state}' for state in self.states)} by NULL;")
        vm.lookup("blanks", f"sub {c(f'sp.{state}' for state in self.states)} by {vm.g(' ')};")

    # Shapes

    def git(self):
        """Lines that go under other lanes. They have the colour of the lane they come from, which is on the right."""
        vm = self.vm
        some = range(1, LANES + 1)
        every = range(LANES + 1)
        unders, rails = c(f"g.under.{i}" for i in some), c(f"g.rail.{i}" for i in every)
        vm.lookup("landing", [
            f"rsub {unders} {rails} {c(f'g.in.{i}' for i in some)}' by {c(f'g.land.{i}' for i in some)};",
            *(f"rsub {unders} {rails}' [g.land.{i} g.under.{i}] by {c(f'g.cross.{k}.{i}' for k in every)};" for i in some),
            *(f"rsub {unders}' {c(f'g.cross.{k}.{i}' for k in every)} by g.under.{i};" for i in some)])
        crossings = c(f"g.cross.{k}.{i}" for k in every for i in some)
        vm.lookup("feet", [f"ignore sub {crossings} {unders}';", f"sub {unders}' by {c(f'g.foot.{i}' for i in some)};"])
        vm.lookup("fans", f"sub {c(f'g.dot.{i}' for i in every)}' {c(f'g.over.{i}' for i in some)} by {c(f'g.fan.{i}' for i in every)};")

    def trees(self):
        self.vm.lookup("branches", "sub t.I' t.H by t.T;")

    def words(self):
        """What a line can't touch: letters, digits and most signs."""
        spaces = {*self.vm.blanks, *self.vm.gs(BOXES)}
        return [x for x in self.vm.letters if x not in spaces] + ["b.v", "b.V", "b.colon"]

    def dashes(self):
        """A - is a line next to a | or a +, before a > if there are two, and in a row of three. The first pass goes to
        the right, the second one back to the left."""
        vm, word = self.vm, c(self.words())
        ends, dash, line, blank = "[b.bar b.plus]", "[b.dash b.eq]", "[b.H b.D]", c(vm.blanks)
        no_v = c(x for x in self.words() if x != "b.v")
        vm.lookup("dashes", [
            "sub b.H b.dash' by b.H;", "sub b.D b.eq' by b.D;",
            f"ignore sub {ends} {dash}' {word};",                    # +-5 is a number
            f"sub {ends} {dash}' by {line};",
            "sub b.dash b.dash' b.gt by b.H;", "sub b.eq b.eq' b.gt by b.D;",
            "sub b.lt b.dash' b.dash by b.H;", "sub b.lt b.eq' b.eq by b.D;",
            f"sub {ends} [b.lt b.gt] {dash}' by {line};",
            f"sub {dash}' [b.lt b.gt] {ends} by {line};",
            f"sub {vm.g(')')} b.dash' {c(['b.gt', 'b.dash', *vm.blanks])} by b.H;",   # --(A)->
            "sub b.maybe b.dash' by b.maybe;", "sub b.maybe2 b.eq' by b.maybe2;",
            f"ignore sub {c([*self.words(), 'b.dash', 'b.eq'])} {dash}';",
            "sub b.dash' b.dash b.dash by b.maybe;", "sub b.eq' b.eq b.eq by b.maybe2;"])
        vm.lookup("dashes back", [
            f"rsub b.dash' [b.H b.bar b.plus] by b.H;", f"rsub b.eq' [b.D b.bar b.plus] by b.D;",
            f"rsub [b.maybe b.maybe2]' {no_v} by {dash};", f"rsub [b.maybe b.maybe2]' b.v {word} by {dash};",
            f"rsub b.maybe' b.dash by b.dash;", f"rsub b.maybe2' b.eq by b.eq;",
            f"rsub [b.maybe b.maybe2]' by {line};"])

    def meetings(self):
        """Arrow heads, and the arms of everything that lines can meet in."""
        vm = self.vm
        word, ends = c(self.words()), "[b.bar b.plus]"
        lines = {1: "b.H", 2: "b.D"}
        heads = []
        for kind, line in lines.items():
            name = "2" if kind == 2 else ""
            heads += [f"sub {line} b.gt' {ends} by b.right{name}.on;", f"sub {line} b.gt' by b.right{name};",
                      f"sub {ends} b.lt' {line} by b.left{name}.on;", f"sub b.lt' {line} by b.left{name};",
                      f"sub {ends} b.gt' {line} by b.right{name}.off;", f"sub {line} b.lt' {ends} by b.left{name}.off;"]
        vm.lookup("heads", heads)
        done = c([*(f"b.plus.{a}{b}" for a in range(3) for b in range(3)), "b.plus.tick", *(f"b.bar.{a}{b}" for a in range(3) for b in range(3))])
        rules = [f"sub {done} b.H b.plus' b.H {ends} by b.plus.tick;"]
        both = [(a, b) for a in (1, 2) for b in (1, 2)]
        for name in ("bar", "plus"):
            rules += [f"sub {lines[a]} b.{name}' {lines[b]} by b.{name}.{a}{b};" for a, b in both]
            rules += [f"sub {lines[a]} b.{name}' by b.{name}.{a}0;" for a in (1, 2)] + [f"sub b.{name}' {lines[a]} by b.{name}.0{a};" for a in (1, 2)]
        arrows = c(["b.right.on", "b.right2.on"]), c(["b.left.on", "b.left2.on"])
        rules += ["sub b.bar' by b.bar.00;", f"sub {arrows[0]} b.plus' by b.plus.00;", f"sub b.plus' {arrows[1]} by b.plus.00;"]
        vm.lookup("posts", rules)
        # a v in a line is an arrow that ends there, and so on
        rules = []
        for name in ("v", "hat", "star"):
            rules += [f"sub b.H b.{name}' b.H by b.{name}.11;",
                      f"ignore sub b.H b.{name}' {word};", f"sub b.H b.{name}' by b.{name}.10;",
                      f"ignore sub {word} b.{name}' b.H;", f"sub b.{name}' b.H by b.{name}.01;"]
        turns = c(TURNS)
        for a, b in both:
            rules.append(f"sub {lines[a]} {turns}' {lines[b]} by b.plus.{a}{b};")
        for a in (1, 2):
            rules += [f"ignore sub {lines[a]} {turns}' {word};", f"sub {lines[a]} {turns}' by b.plus.{a}0;",
                      f"ignore sub {word} {turns}' {lines[a]};", f"sub {turns}' {lines[a]} by b.plus.0{a};"]
        vm.lookup("turns", rules)

    def alone(self):
        """A v, a ^ and so on with room around it is an arrow, unless it's a word."""
        vm = self.vm
        names = {"b.v": "v", "b.V": "V", "b.hat": "^", "b.slash": "/", "b.back": "\\", "b.colon": ":", "b.plus": "+"}
        turned = ["b.v.00" if name == "b.V" else f"{name}.00" for name in names]
        fine = {*vm.blanks, *(f"b.bar.{a}{b}" for a in range(3) for b in range(3))}
        used = [x for x in [*vm.letters, *(g for g in vm.order if g.startswith("b."))] if x not in fine]
        near, far = c(used), c(x for x in used if x not in names and x not in turned)
        these, typed, blank = c(names), c_all(map(vm.g, names.values())), c(vm.blanks)
        vm.lookup("alone", [
            f"sub {near} {these}' by {typed};", f"sub {these}' {near} by {typed};",
            f"sub {far} {blank} {these}' by {typed};", f"sub {these}' {blank} {far} by {typed};",
            f"sub {these}' by {c_all(turned)};"])

    def finish(self):
        """What's still undecided was a character after all. And a > can follow a Unicode line, too."""
        vm = self.vm
        back = {f"b.{name}": vm.g(ch) for ch, name in TWINS.items()} | {"b.V": vm.g("V")}
        vm.lookup("undo", f"sub {c_all(back)} by {c_all(back.values())};")
        vm.lookup("unicode", [f"sub {c(vm.gs('─┄┈╌├└╰┴┬┼'))} {vm.g('>')}' by b.right;", f"sub {vm.g('<')}' {c(vm.gs('─┄┈╌┤┘╯┴┬┼'))} by b.left;"])

    def build(self, stem):
        self.read()
        self.starts()
        self.twins()
        self.clear()
        self.shapes()
        self.vm.save(stem)

    def shapes(self):
        self.git()
        self.trees()
        self.dashes()
        self.meetings()
        self.alone()
        self.finish()


def c_all(glyphs):
    """A class that keeps its order and its repetitions, for swapping one list for another."""
    return "[" + " ".join(glyphs) + "]"


if __name__ == "__main__":
    font = Wire(MONO)
    out = Path(__file__).resolve().parent.parent / "fonts" / stem(MONO)
    font.build(out)
    vm = font.vm
    print(f"{out.with_suffix('.ttf')}: {len(vm.order):,} glyphs, {len(vm.program)} passes, {vm.subtables:,} subtables, "
          f"{out.with_suffix('.ttf').stat().st_size / 1024:.0f} KB, {out.with_suffix('.woff2').stat().st_size / 1024:.0f} KB as woff2")
