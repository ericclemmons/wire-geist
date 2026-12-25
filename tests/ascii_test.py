"""Compares Wire Mono with an ordinary program that draws the same lines with strings and loops.

    python tests/ascii_test.py [how many random lines] [seed]
    python tests/ascii_test.py file...        reads real texts instead: the lines of these files, or of the texts in a .json

The regular expressions that say which lines are drawings come from src/ascii.py. In the font they are state machines,
here Python's own re reads them. What becomes of each character is worked out separately. All of them have to look right
and be exactly where they would be in an ordinary code font.
"""

import json
import random
import re
import sys
from pathlib import Path

import uharfbuzz as hb

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "src"))
from ascii import BOXES, DRAWINGS  # noqa

font = hb.Font(hb.Face(hb.Blob.from_file_path(str(HERE / "fonts" / "WireMono.ttf"))))
names = [font.glyph_to_string(i) for i in range(font.face.glyph_count)]
typed = {ch: font.get_nominal_glyph(ord(ch)) for ch in map(chr, range(32, 0x2600)) if font.get_nominal_glyph(ord(ch))}
RULES = [[(says, re.compile(pattern)) for says, pattern in group] for group in DRAWINGS]
BLANK = " \u00a0"


def verdict(line):
    """What kind of drawing this line is a part of. None if it's just text."""
    line = line.replace("\u00a0", " ")
    for group in RULES:
        for says, pattern in group:
            if pattern.fullmatch(line):
                return None if says == "no" else says
    return None


# What should be drawn. A character that stays what it is stands for itself.


def expected(line):
    says = verdict(line)
    look = {None: list, "git": git, "log": git, "tree": tree}.get(says, boxes)
    plain = line.replace("\u00a0", " ")
    out = look(plain) if look is list else look(plain, says)
    out = [ch if a == " " else a for a, ch in zip(out, line)]
    for i, ch in enumerate(line):       # this goes for any line: an ASCII arrow head at the end of a Unicode line
        if out[i] == ">" and i and line[i - 1] in "─┄┈╌├└╰┴┬┼":
            out[i] = "right"
        if out[i] == "<" and i + 1 < len(line) and line[i + 1] in "─┄┈╌┤┘╯┴┬┼":
            out[i] = "left"
    return out


def tree(line, _):
    """Everything up to the name is part of the drawing."""
    out, at = list(line), 0
    while line[at] in " /!#*;%-":
        at += 1
    while at < len(line) and line[at] in " |->_`+'\\" and not (line[at] == " " and line[at - 1] in "->_"):
        out[at] = {"|": "I", "+": "T", "-": "H", "_": "H", ">": "tree right", " ": " "}.get(line[at], "L")
        if at and out[at] == "H" and out[at - 1] == "I":
            out[at - 1] = "T"
        at += 1
    return out


def lane(n):
    return (n - 1) % 5 + 1 if n else 0


def git(line, says):
    """Git's lanes are at the even columns, what goes from one to another is in between."""
    out, start = list(line), len(line) - len(line.lstrip(" "))
    first = start - 1 if start % 2 and line[start] in "/\\_" else start      # a slope, so there's a lane to the left of it
    end = start
    while end < len(line) and line[end] in (" |*/\\_-." if says == "git" else " |") and not (says == "log" and line[end] == " " == line[end - 1]):
        end += 1
    for i in range(start, end):
        column = i - first
        if column % 2 == 0:
            shape = {"|": "rail", "/": "rail", "\\": "rail", "*": "dot", ".": "end", "-": "drop"}.get(line[i])
            out[i] = f"{shape} {lane(column // 2)}" if shape else line[i]
        else:
            shape = {"\\": "out", "/": "in", "_": "under", "-": "over"}.get(line[i])
            out[i] = f"{shape} {lane(column // 2 + 1)}" if shape else line[i]
    for i in range(end - 1, start + 1, -1):     # from the right: a line that goes under other lanes keeps its colour
        if out[i - 1].startswith("rail") and out[i - 2].startswith("under"):
            what, colour = out[i].split(" ")[0], out[i].split(" ")[-1]
            if what == "in":
                out[i] = f"land {colour}"
            if what in ("in", "under"):
                out[i - 1] = f"cross {out[i - 1].split()[1]} {colour}"
                out[i - 2] = f"under {colour}"
    for i in range(start, end):
        if out[i].startswith("under") and not (i and out[i - 1].startswith("cross")):
            out[i] = out[i].replace("under", "foot")
        if out[i].startswith("dot") and i + 1 < end and out[i + 1].startswith("over"):
            out[i] = out[i].replace("dot", "fan")
    return out


def boxes(line, says):
    size = len(line)
    out = list(line)

    def at(i):
        return line[i] if 0 <= i < size else None

    def text(i):        # a letter or a sign that a line can't touch
        ch = at(i)
        return ch is not None and ch not in BLANK and ch not in BOXES and (ch not in "|+-=<>^.,'`/\\*" or i in ors)

    # In a line that isn't closed, a | between two words means: or.
    ors = set()
    if says == "line":
        for i in range(2, size - 2):
            around = line[i - 2], line[i + 2]
            if line[i] == "|" and at(i - 1) in BLANK and at(i + 1) in BLANK and not any(ch in BLANK or ch in "|+-=<>^/\\" for ch in around):
                ors.add(i)

    def end(i):         # where a line can end
        return at(i) is not None and line[i] in "|+" and i not in ors

    # Rows of - and = are drawn or not, all of a row at once.
    kind = [0] * size
    for row in re.finditer(r"-+|=+", line):
        i, j, many = row.start(), row.end(), row.end() - row.start()
        before, after, double = at(i - 1), at(j), line[i] == "="
        if end(i - 1) and many == 1 and text(j):
            drawn = False
        elif end(i - 1) or end(j):
            drawn = True
        elif before is not None and before in "<>" and end(i - 2) or after is not None and after in "<>" and end(j + 1):
            drawn = True
        elif many > 1 and (before == "<" or after == ">"):
            drawn = True
        elif before == ")" and not double and (many > 1 or after is not None and after in BLANK + ">"):
            drawn = True
        elif many >= 3 and not text(i - 1) and not (before is not None and before in "-=" and not kind[i - 1]):
            drawn = not text(j) or after == "v" and not text(j + 1)
        else:
            drawn = False
        if drawn:
            kind[i:j] = [2 if double else 1] * many
            out[i:j] = ["D" if double else "H"] * many

    def line_at(i):
        return kind[i] if 0 <= i < size else 0

    # Arrow heads. One that is next to a box touches it.
    for i, ch in enumerate(line):
        left, right = line_at(i - 1), line_at(i + 1)
        if ch == ">":
            if left:
                out[i] = "right" + "2" * (left == 2) + (" on" if end(i + 1) else "")
            elif end(i - 1) and right:
                out[i] = "right" + "2" * (right == 2) + " off"
        if ch == "<":
            if end(i + 1) and left == 1 and not right:
                out[i] = "left off"
            elif right:
                out[i] = "left" + "2" * (right == 2) + (" on" if end(i - 1) else "")
            elif left and end(i + 1):
                out[i] = "left" + "2" * (left == 2) + " off"

    # What lines meet in.
    for i, ch in enumerate(line):
        left, right = line_at(i - 1), line_at(i + 1)
        if ch == "|" and i not in ors:
            out[i] = f"bar {left}{right}"
        elif ch == "+":
            if left == right == 1 and end(i - 2) and end(i + 2):
                out[i] = "plus tick"
            elif left or right or i and out[i - 1] in ("right on", "right2 on") or i + 1 < size and out[i + 1] in ("left on", "left2 on"):
                out[i] = f"plus {left}{right}"
        elif ch in "v^*.,'`/\\" and (left or right):
            name = {"v": "v", "^": "hat", "*": "star"}.get(ch, "plus")
            if name != "plus":
                left, right = left == 1, right == 1
            word = text(i - 1) and not out[i - 1].startswith("v ")      # an arrow by now
            if left and not right and text(i + 1) or right and not left and word or not (left or right):
                continue
            out[i] = f"{name} {int(left)}{int(right)}"

    # And what stands on its own.
    for i, ch in enumerate(line):
        if out[i] == ch and (ch in "v^/\\:+" or ch == "V" and says != "box"):
            def room(near, far):
                if at(near) is None or out[near].startswith("bar"):
                    return True
                if at(near) not in BLANK:
                    return False
                beyond = at(far)
                lonely = beyond is not None and (beyond in "v^/\\:+" or beyond == "V" and says != "box")
                return beyond is None or beyond in BLANK or out[far].startswith("bar") or out[far].endswith(" 00") or (far > i and lonely and out[far] == beyond)
            if room(i - 1, i - 2) and room(i + 1, i + 2):
                out[i] = {"v": "v", "V": "v", "^": "hat", "/": "slash", "\\": "back", ":": "colon", "+": "plus"}[ch] + " 00"
    return out


# What the font does


def shown(line):
    """What the font draws for every character. Complains if anything has moved."""
    buf = hb.Buffer()
    buf.add_str(line)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    out = []
    for at, (info, pos) in enumerate(zip(buf.glyph_infos, buf.glyph_positions or [])):
        name = names[info.codepoint]
        if (info.cluster, pos.x_advance, pos.x_offset, pos.y_offset) != (at, 600, 0, 0):
            raise AssertionError(f"{name} isn't in its place in {line!r}")
        if name[:2] in ("b.", "g.", "t."):
            out.append(f"tree {name[2:]}" if name == "t.right" else name[2:].replace(".", " "))
        elif info.codepoint == typed.get(line[at]) or line[at] in BLANK and name == "space":
            out.append(line[at])
        else:
            raise AssertionError(f"{name} stands for {line[at]!r} in {line!r}")
    if len(out) != len(line):
        raise AssertionError(f"{len(line)} characters became {len(out)} glyphs: {line!r}")
    return out


def check(line):
    """None if the font is right, or else what's wrong."""
    try:
        got = shown(line)
    except AssertionError as wrong:
        return str(wrong)
    for i, (a, b) in enumerate(zip(got, expected(line))):
        if a != b:
            return f"{line!r}: {line[max(0, i - 12):i]}>{line[i:i + 12]}< is {a!r}, should be {b!r}"
    return None


# What to try


CODE = r"""if (a || b) { x--; } else { y = x-->0 ? a - b : +c; }
cat access.log | grep -v 404 | sort | uniq -c | wc -l
    | grep error | wc -l
$ ps aux | awk '{ print $2 }' | xargs kill -9 --
| name | age |
|------|-----|
| :--- | ---: |
| Ada  | 36  |
|a|b|c|
A --> B
A-->|yes| B
A -- text --> B
a --> b; b ---> c
<!-- a comment -->
<!------- a comment ------->
<!--- | a | --->
type Shape = Circle | Square | Triangle
  | Circle(f64)
  | Square { side: f64 }
f x | x > 0 = 1 | otherwise = -1
let add = |a, b| a + b;
items.each { |k, v| puts k }
x |> f |> g
a |= b; c ^= d; e ||= f
--flag --no-color -v
git log --graph --oneline -n 10
-----BEGIN PUBLIC KEY-----
---
===
***
+ added a line
- removed a line
+--flag
* a point in a list
* 20240101 a date in a list
i++ + ++j
"foo" -> "bar"
for (;;) --i;
#ifdef FOO // | bar
SELECT a || b FROM t; -- c | d
foo | bar  |  baz
Home  |  About  |  Contact
v = 1
^C
https://example.com/a--b/c_d
O_RDONLY | O_CREAT | O_TRUNC
echo a | tee b |
|| foo ||
-> int
=> { a: 1 }
<- ch""".split("\n")

DRAWN = r"""+--------+       +------------+       +----------+
| client |------>|   worker   |<=====>|    D1    |
+--------+       +------------+       +----------+
     ^                 |                    |
     |                 v                    |
     |           +------------+             |
     +-----------|  response  |<------------+
                 +-----+------+
                       |      :     \   /
 // +------+     .-----'      V      |  |
 // | heap | <- grows down
 # +======+==+  '--------'
   |U|A|P|R|S|F|          Window              |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
     |        |--(A)- Authorization Request ->|   Resource    |
     |        |<-(B)-- Authorization Grant ---|     Owner     |
     | Client |>---(D)-- Authorization Code --'      ^     |
     |        |                               +--v---*----+
rcv SYN      |     |       SEND       |     |
      ClientHello  -------->      <-------- ServerHello
worker
|-- src
|   |-- index.ts
|   `-- router.ts
+-- test
|   \-- index.spec.ts
 \_ /usr/sbin/sshd -D
     \_ sshd: ada | pts/0
`--> wrangler.jsonc
*   e2f9c1a (HEAD -> main) Merge branch 'queues'
|\
| * 7d31b0e Retry with | backoff
* | 9a02d17 Fix the cache key
|/
*-.   5be7710 Merge branches 'a' and 'b'
|\ \
| | * c3f1a92 (wip) Try Durable Objects
| * | 41c88fa Add a dead letter queue
| |/
|/|
| | * | 1234567 one
| |_|/
|/| |
* | | commit 0fd4e6b8a7c25d1e9f3b6a4c8d2e7f1a5b9c3d6e
|\ \ \  Merge: 1 2
| |/ /  Author: Ada - Lovelace
 / /  Date: now
 /
  * 1234567 indented
| | | | Author: Ada - Lovelace
| | |
|     A message - with | bars""".split("\n")


def random_line(rng):
    """Lines that are drawings, or nearly, put together from parts of them. Many get a few wrong letters on top."""
    def word():
        return rng.choice(["a", "v", "V", "x", "client", "D1", "a b", "non-empty", "--flag", "C++", "x - y", "(A)", "save", "0", "->", "a:b", "e.g.", "", "a | b", "v 2", "^"])

    def cell():
        return " " * rng.choice([0, 1, 1, 1, 2, 2, 3, 6]) + word() + " " * rng.choice([0, 1, 1, 1, 2, 2, 3, 6])

    def join():
        many = rng.choice([1, 1, 2, 3, 4, 8])
        body = rng.choice(["-", "-", "-", "-", "=", " ", " ", " "]) * many
        if rng.random() < 0.2:
            body += rng.choice(["(A)", "+", "v", "*", " text ", "|", ".", "o"]) + "-" * rng.randint(1, 4)
        return rng.choice(["", "", "<", ">", " ", "<"]) + body + rng.choice(["", ">", ">", "<", " ", "v"])

    def corner():
        return rng.choice("++++++|.'`,/\\*")

    def edge():
        return "".join(corner() + rng.choice("---=") * rng.choice([1, 1, 2, 3, 7]) + rng.choice(["", "", "v", "^", " len ", "+"]) for _ in range(rng.randint(1, 4))) + rng.choice(["", "-", "+", "+", "+", "|", "'"])

    def ruler():
        return "+" + "-+" * rng.randint(1, 9)

    def rail():
        return "".join(rng.choice(["| ", "| ", "|/", "|\\", " /", " \\", "/ ", "\\ ", "|_", "  ", "/", "\\", "_"]) for _ in range(rng.randint(0, 7)))

    def graph():
        dot = rng.choice(["* ", "* ", "*   ", "*-.  ", "*---.   ", "* | ", "* \\ ", ""])
        what = rng.choice(["1234abc", "deadbeef fix", "commit 0123456789abcdef", "Author: Ada", " Date: now", "  Merge: 1 2", "    text - x", "7654321 a | b", "", ""])
        return rail() + dot + what

    def branch():
        return "|   " * rng.randint(0, 3) + rng.choice(["|", "`", "+", "\\", "'"]) + "-" * rng.randint(0, 4) + rng.choice(["", " ", ">", "> "]) + rng.choice(["a.ts", "b", "c | d", "-- e", ""])

    def lonely():
        return "".join(rng.choice(["|", "|", "|", "v", "V", "^", ":", "/", "\\", "+"]) + " " * rng.choice([1, 1, 2, 3, 5]) for _ in range(rng.randint(1, 5)))

    def box():
        return "|" + "|".join(cell() for _ in range(rng.choice([1, 1, 1, 2, 3]))) + "|"

    def mixed():
        return "".join(rng.choice([box, box, join, join, edge, cell, corner, lonely])() for _ in range(rng.randint(1, 6)))

    def boxes_():
        return join().join([box(), box()]) if rng.random() < 0.7 else box() + join() + edge()

    line = rng.choice([edge, edge, ruler, graph, graph, graph, branch, branch, lonely, box, boxes_, boxes_, boxes_, mixed, mixed, mixed])()
    line = rng.choice(["", "", "", " ", "   ", "      ", "// ", " * ", "# ", "    // ", "-- "]) + line + rng.choice(["", "", "", " ", "   ", " text", "  <- text", " " + line])
    if rng.random() < 0.3:
        for _ in range(rng.randint(1, 3)):
            at = rng.randrange(len(line) + 1)
            line = line[:at] + rng.choice(" |+-=<>v^.,'`/\\*_:ab─│") + line[at + rng.randint(0, 1):]
    if rng.random() < 0.1:
        line = line.replace("-", "─").replace("|", "│")
    if rng.random() < 0.1:
        line = line.replace(" ", "\u00a0")
    return line[:150]


def texts(path):
    """The lines of a file. A .json has to be a list of things that have a text."""
    raw = Path(path).read_text(errors="replace")
    if path.endswith(".json"):
        found = json.loads(raw)
        raw = "\n".join(x["text"] for x in (found["examples"] if isinstance(found, dict) else found))
    return {line.expandtabs(4) for line in raw.split("\n")}


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and not args[0].isdigit():
        lines = sorted(line for path in args for line in texts(path))
        lines = [line for line in lines if line and len(line) <= 200 and all(ch in typed for ch in line)]
        what = f"{len(lines)} different real lines"
    else:
        many, seed = int(args[0]) if args else 20000, int(args[1]) if len(args) > 1 else 1
        rng = random.Random(seed)
        lines = [random_line(rng) for _ in range(many)]
        examples = HERE / "gallery" / "ascii.json"
        real = DRAWN + CODE + (sorted(texts(str(examples))) if examples.exists() else [])
        prefixes = [line[:n] for line in real for n in range(1, len(line) + 1)]
        what = f"{many} random lines, {len(real)} real ones and all their {len(prefixes)} beginnings"
        lines += prefixes
    wrong = [w for w in map(check, lines) if w]
    changed = [] if args and not args[0].isdigit() else [line for line in CODE if shown(line) != list(line)]
    drawn = sum(verdict(line) is not None for line in lines)
    print(f"Wire Mono: {what}, {drawn} of them drawings, {len(wrong)} wrong, {len(changed)} lines of code changed")
    for w in wrong[:8]:
        print("  ", w)
    for line in changed[:8]:
        print("   this is code:", line)
    sys.exit(bool(wrong or changed))
