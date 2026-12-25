"""Compares Wire Geist with an ordinary program that formats the same lines with strings and loops.

    python tests/geist_test.py [how many random lines] [seed]
    python tests/geist_test.py --repo path...       the lines of git log --graph --oneline --all --decorate of these repositories
    python tests/geist_test.py --file path...       the lines of these files

All of them have to agree. The drawings themselves are worked out by ascii_test.py. What's here is written without a look at the patterns in geist.py, so
that a mistake would have to be made twice. For every character it says which glyphs come from it, in order, and where the
text begins after the lanes.
"""

import random
import re
import subprocess
import sys
from pathlib import Path

import uharfbuzz as hb

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE / "src"), str(HERE / "tests")]
import ascii_test as wires  # noqa
from names import SANS, stem  # noqa

font = hb.Font(hb.Face(hb.Blob.from_file_path(str(HERE / "fonts" / f"{stem(SANS)}.ttf"))))
names = [font.glyph_to_string(i) for i in range(font.face.glyph_count)]
known = set(names)
typed = {ch: names[g] for ch in map(chr, range(32, 0x2800)) if (g := font.get_nominal_glyph(ord(ch)))}
SPACE = typed[" "]


# What a letter looks like. All of these return the names of glyphs


def letter(face, ch):
    name = f"{face}_{typed[ch]}"
    return name if name in known else typed[ch]


def label(line):
    """What's between the lines of a box. The words are in Geist, and take as much room as in Geist Mono."""
    out = [fixed(ch) for ch in line]
    for found in re.finditer(r"\S+(?: \S+)*", line.replace("\u00a0", " ")):
        a, b = found.span()
        words = found[0]
        if not re.search(r"[^\W\d_]", re.sub(r"(?<=[0-9])[^\W\d_]{1,2}", "", words)):
            continue
        glyphs = [f"w_{typed[ch]}" if ch != " " else "" for ch in words]
        glyphs = [g if g in known or not g else "m" + g[1:] for g in glyphs]
        wide = [font.get_glyph_h_advance(names.index(g)) if g else 200 for g in glyphs]
        wide = [w + 40 * (words[i + 1:i + 2] == " ") for i, w in enumerate(wide)]
        rest, least = 600 * len(words) - sum(wide), 0
        for n in range(len(words)):
            now = 600 * (n + 1) - sum(wide[:n + 1]) + 40 * (words[n + 1:n + 2] == " ")      # that comes with the space
            least = min(least, now // 600)
            if now // 600 >= 28:
                least = -99
        ahead = len(line[b:]) - len(line[b:].lstrip(" \u00a0")) if b < len(line) else 0
        if least < -4 or rest < -600 * min(2, ahead):
            continue
        for i, g in enumerate(glyphs):
            out[a + i] = [g] + ["air.box"] * (words[i + 1:i + 2] == " ") if g else ["space.1"]
        out[b - 1] += [f"pad.{rest % 600 // 20}", f"cells.{rest // 600 + 4}"]
    return out


def labels(line, drawn):
    """A line of a drawing, where drawn has something for every character that isn't a letter or a space."""
    out, a = [], 0
    drawn = [x or (None if ch in " \u00a0" or ch != "|" and f"m_{typed[ch]}" in known else fixed(ch)) for x, ch in zip(drawn, line)]
    for i in range(len(line) + 1):
        if i == len(line) or drawn[i]:
            out += label(line[a:i]) + ([drawn[i]] if i < len(line) else [])
            a = i + 1
    return out


def fixed(ch):
    return ["space.X"] * 3 if ch in " \u00a0" else [letter("m", ch)]


FACES = {"": "", "b": "b", "i": "i", "bi": "bi", "l": "l", "bl": "lb", "il": "li", "bil": "lbi", "n": "nu", "c": "c"}


def text(line, base=""):
    """Markdown within a line. base is b for bold and 1 to 3 for headings."""
    size = len(line)
    seen = list(line.replace("\u00a0", " "))        # what the next step looks at: \1 is code, \2 a mark that has been used
    flags = [set(base) if base == "b" else set() for _ in line]
    hidden, caps = set(), {}
    # `code`
    single = [i for i, ch in enumerate(seen) if ch == "`" and "`" not in seen[max(0, i - 1):i] + seen[i + 1:i + 2]]
    for a, b in zip(single[::2], single[1::2]):
        for i in range(a + 1, b):
            seen[i], flags[i] = "\1", {"c"}
        seen[a] = seen[b] = "\2"
        caps[a], caps[b] = "l", "r"
    # [links](url)
    for found in re.finditer(r"\[([^\[\]]+)\]\([^ ()\[\]\1\2]+\)", "".join(seen)):
        for i in range(*found.span(1)):
            if "c" not in flags[i]:
                flags[i].add("l")
        for i in (found.start(), *range(found.end(1), found.end())):
            hidden.add(i)
            seen[i] = "\2"
    # #123
    if base not in ("1", "2", "3"):
        for found in re.finditer(r"(?<![\w#&/])#[0-9]+(?!\w)", "".join(seen)):
            if "l" not in flags[found.start()]:
                for i in range(*found.span()):
                    flags[i] = {"n"}
    # * and its relatives
    kinds = {"*": {1: "i", 2: "b", 3: "bi"}, "_": {1: "i", 2: "b"}, "~": {2: "s"}}
    runs, marks = [], "*_~\1\2"
    for found in re.finditer(r"\*+|_+|~+", "".join(seen)):
        a, b = found.span()
        style = kinds[seen[a]].get(b - a)
        if not style:
            continue
        before, after = seen[a - 1] if a else " ", seen[b] if b < size else " "
        opens = (before in marks or before in " ([{\"'—–-“‘") and after not in " .,;:!?)]}/=%"
        closes = not opens and before != " " and (after in marks or after in " .,;:!?)]}\"'—–-…’”")
        if opens or closes:
            runs.append((seen[a] + str(b - a), a, b, opens))
    done = []
    for kind in {run[0] for run in runs}:
        last = None
        for _, a, b, opens in (run for run in runs if run[0] == kind):
            if opens:
                last = a, b
            elif last:
                done.append((kind, last, (a, b)))
                last = None
    for kind, (a, b), (d, e) in done:
        hidden |= {*range(a, b), *range(d, e)}
        for i in range(b, d):
            if not flags[i] & {"c", "n"}:
                flags[i] |= set(kinds[kind[0]][int(kind[1])])
    # and draw it
    out, heading = [], base if base in ("1", "2", "3") else ""
    air = f"h{heading}" if heading else "t"
    for i, ch in enumerate(line):
        f = flags[i]
        lines = "".join(x for x in "sl" if x in f)
        if ch in " \u00a0":
            out.append(["space.c"] * 2 if "c" in f else [f"space.{air}.{lines}"] if lines else [SPACE])
            continue
        if i in caps:
            glyphs = [f"cap.c{f'h{heading}' if heading else ''}.{caps[i]}"]
        elif i in hidden:
            glyphs = ["hid"]
        elif heading:
            glyphs = [letter(f"h{heading}c" if "c" in f else f"h{heading}", ch)]
        else:
            glyphs = [letter(FACES["".join(x for x in "bilnc" if x in f)], ch)]
        if lines and glyphs[0] != "hid" and i not in caps:
            glyphs.append(f"under.{air}.{lines}")
        if i + 1 < size and line[i + 1] in " \u00a0" and not ("c" in f and i not in caps):
            glyphs.append(f"air.{air}")
        out.append(glyphs)
    return out


# Pieces of a line with one look


def plain(face, line, after=""):
    """A few letters with nothing in them to format. after: what comes next in the line."""
    out = []
    for i, ch in enumerate(line):
        if ch in " \u00a0":
            out.append([SPACE])
        else:
            out.append([letter(face, ch) if face else typed[ch]] + ["air.t"] * ((line[i + 1:] + after)[:1] in (" ", "\u00a0")))
    return out


def badge(face, name):
    out = [[letter(face, ch)] for ch in name]
    out[0].insert(0, f"cap.{face}.l")
    out[-1].append(f"cap.{face}.r")
    return out


def gone(after=""):
    return [["hid"] + ["air.t"] * (after == " ")]


def one_ref(name):
    if re.match(r"(origin|upstream|fork|remotes)/.", name):
        return badge("rm", name)
    return badge("br", name)


def refs(inside):
    out = gone()
    items = inside.split(", ")
    for n, item in enumerate(items):
        if item == "HEAD" or item.startswith("HEAD -> "):
            out += [["sign.hd"], ["hid"], ["hid"], ["hid"] + ["air.t"] * (item != "HEAD")]
            if item != "HEAD":
                out += [[SPACE], ["hid"], ["sign.ar"], [SPACE], *badge("br", item[8:])]
        elif item.startswith("tag: "):
            out += [["sign.tg0"], ["hid"], ["hid"], ["hid"], ["space.tg"], *badge("tg", item[5:])[:]]
            out[-len(item[5:])].remove("cap.tg.l")
        else:
            out += one_ref(item)
        if n + 1 < len(items):
            out += gone(" ") + [[SPACE]]
    return out


def message(line, after_is=""):
    """What someone wrote about a commit."""
    kinds = {"cf": "feat feature", "cx": "fix bugfix hotfix",
             "co": "docs doc style refactor perf test tests build ci chore revert release deps wip security"}
    found = re.fullmatch(r"([a-z]+)(\([^()]+\))?(!?):( .*)?", line)
    if found:
        for face, words in kinds.items():
            if found[1] in words.split():
                rest = found[4] or ""
                out = plain(face, found[1]) + plain("D", found[2] or "") + [[letter("cb", "!")]] * len(found[3]) + plain("D", ":", rest)
                return out + text(rest)
    if line.startswith("Merge "):
        name = r"[^ ']+"
        found = re.fullmatch(rf"(Merge (?:remote-tracking )?(?:branch|branches|tag|commit) )('{name}'(?:(?:, | and )'{name}')*)(?: into ({name}))?( .*)?", line)
        if found:
            out, rest = plain("D", found[1]), (found[3] and " into " or "") + (found[4] or "")
            parts = re.split(rf"('{name}')", found[2])
            for n, part in enumerate(parts):
                if n % 2:
                    follows = (parts[n + 1] or rest)[:1] if n + 2 >= len(parts) else parts[n + 1][:1]
                    out += gone() + badge("nm", part[1:-1]) + gone(follows)
                else:
                    out += plain("D", part)
            return out + into(found[3], found[4])
        found = re.fullmatch(rf"(Merge pull request )(#[0-9]+)(?:( from )({name}))?(?: into ({name}))?( .*)?", line)
        if found:
            out = plain("D", found[1]) + plain("nu", found[2], line[found.end(2):])
            if found[3]:
                out += plain("D", found[3]) + badge("nm", found[4])
            return out + into(found[5], found[6])
    return text(line)


def into(name, rest):
    out = plain("D", " into ") + badge("nm", name) if name else []
    return out + plain("D", rest or "")


REF = r"[^ ,()'~:?*\[\\^]+"


def commit(line):
    """A line of git log --graph, without its lanes."""
    if re.match(r"(Author|Date|Merge|Commit|AuthorDate|CommitDate): ", line):
        return plain("D", line)
    if line.startswith(" "):
        start = len(line) - len(line.lstrip(" "))
        if start == len(line):
            start -= 1
            return [fixed(" ")] * start + [[SPACE]]
        return [fixed(" ")] * start + message(line[start:])
    found = re.fullmatch(r"(commit )?([0-9a-f]{7,})( .*)?", line)
    if not found:
        return text(line)
    rest = found[3] or ""
    out = plain("D", found[1] or "") + plain("H", found[2], rest)
    item = rf"(?:tag: {REF}|HEAD -> {REF}|{REF})"
    has = re.fullmatch(rf" \(({item}(?:, {item})*)\)( .*)?", rest)
    if has:
        out += [[SPACE], *refs(has[1]), *gone((has[2] or "")[:1])]
        rest = has[2] or ""
    return out + ([[SPACE], *message(rest[1:])] if rest else [])


def markdown(line):
    """A line without a drawing in it."""
    flat = line.replace("\u00a0", " ")
    here = flat.lstrip(" ")
    indent = len(flat) - len(here)
    into_ = [[SPACE] * 2 for _ in range(indent)]
    code = [fixed(ch) for ch in line]
    if any("─" <= ch <= "╿" for ch in line) and not any("▀" <= ch <= "▟" for ch in line):
        heads = [fixed(ch) if "─" <= ch <= "▟" else None for ch in line]
        for i in range(1, len(line)):
            if line[i] == ">" and line[i - 1] in "─┄┈╌├└╰┴┬┼":
                heads[i] = ["drawn", "right"]
            if line[i - 1] == "<" and line[i] in "─┄┈╌┤┘╯┴┬┼":
                heads[i - 1] = ["drawn", "left"]
        code = labels(line, heads)
    for i in range(1, len(line)):       # an ASCII arrow head at the end of a Unicode line
        if line[i] == ">" and line[i - 1] in "─┄┈╌├└╰┴┬┼":
            code[i] = ["drawn", "right"]
        if line[i - 1] == "<" and line[i] in "─┄┈╌┤┘╯┴┬┼":
            code[i - 1] = ["drawn", "left"]
    found = re.match(r"((?:[│|]   |    )*[├└╰]─+) (.+)", flat)
    if found:
        return [fixed(ch) for ch in line[:found.end(1)]] + [[SPACE]] + plain("", line[found.end(1) + 1:])
    if any("─" <= ch <= "▟" for ch in flat) or here[:3] in ("```", "~~~"):
        return code
    bare = flat.rstrip(" ").lstrip(" ")
    if indent <= 3 and len(bare) >= 3 and (set(bare) in ({"-"}, {"*"}, {"_"})):
        return into_ + [["sign.hr"]] + [["hid"]] * (len(bare) - 1) + [[SPACE]] * (len(flat) - indent - len(bare))
    if len(bare) >= 2 and bare[0] == bare[-1] == "|":
        return code
    if is_delimiter(flat):
        return code
    if indent > 3 or not here and indent == 4:
        return code
    level = len(here) - len(here.lstrip("#"))
    words = here[level:].lstrip(" ")
    if 1 <= level <= 6 and here[level:level + 1] == " " and words:
        spaces = len(here) - level - len(words)
        base = {1: "1", 2: "2", 3: "3"}.get(level, "b")
        first = [["sign.bk"]] + [["hid"]] * (level - 1)
        rest = text(line[indent + level + spaces - 1:], base)
        return into_ + first + [[SPACE]] * (spaces - 1) + rest
    if re.match(r"[-*+] \[[ xX]\]( |$)", here):
        box = [["sign.ck0"], [SPACE]] if here[3] == " " else [["sign.ck1"], ["hid"]]
        rest = text(line[indent + 5:])
        return into_ + [["hid"], [SPACE], *box, ["hid"]] + rest
    if re.match(r"[-*+] .", here):
        return into_ + [["sign.bu"], [SPACE]] + text(line[indent + 2:])
    found = re.match(r"([0-9]+[.)]) .", here)
    if found:
        return into_ + plain("D", found[1], " ") + text(line[indent + found.end(1):])
    found = re.match(r"(?:> )+", flat)
    if found or flat == ">":
        end = found.end() if found else 1
        return [["sign.qb"] if ch == ">" else [SPACE] for ch in flat[:end]] + text(line[end:])
    return text(line)


def is_delimiter(flat):
    """|---|:-:|, with or without the outer |. At least one | between two cells."""
    if flat.endswith("|") or flat.rstrip(" ").endswith("|"):
        flat = flat.rstrip(" ")[:-1]
        if "|" not in flat:
            return False
    cells = flat.split("|")
    return len(cells) >= 2 and all(re.fullmatch(r" *:?-+:? *", cell) for cell in cells)


def expected(line):
    says = wires.verdict(line)
    if says is None:
        return markdown(line)
    drawn = [["drawn", x] if x != ch and ch not in " \u00a0" else None for x, ch in zip(wires.expected(line), line)]
    if says == "tree":
        end = next(i for i, ch in enumerate(line) if ch not in " \u00a0/!#*;%-") if line[0] in " \u00a0/!#*;%-" else 0
        while end < len(line) and line[end] in " \u00a0|->_`+'\\" and not (line[end] in " \u00a0" and line[end - 1] in "->_"):
            end += 1
        return [x or fixed(ch) for x, ch in zip(drawn[:end], line)] + plain("", line[end:])
    if says in ("git", "log"):
        flat = line.replace("\u00a0", " ")
        end = len(flat) - len(flat.lstrip(" "))
        while end < len(flat) and flat[end] in (" |*/\\_-." if says == "git" else " |") and not (says == "log" and flat[end] == flat[end - 1] == " "):
            end += 1
        return [x or fixed(ch) for x, ch in zip(drawn[:end], line)] + commit(flat[end:])
    return labels(line, drawn)


# What the font does


def shown(line):
    buf = hb.Buffer()
    buf.add_str(line)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    out, wide = [[] for _ in line], [0] * len(line)
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions or []):
        out[info.cluster].append(names[info.codepoint])
        wide[info.cluster] += pos.x_advance
    return out, wide


def same(got, want):
    """ascii_test has its own names for drawings, and the width of a line below a letter isn't interesting."""
    if want[0] == "drawn":
        name = "tree right" if got == ["t.right"] else got[0][2:].replace(".", " ")
        return len(got) == 1 and got[0][:2] in ("b.", "g.", "t.") and name == want[1]
    return [re.sub(r"^(under\.\w+\.\w+)\..*", r"\1", x) for x in got] == want


def check(line):
    want, (got, wide) = expected(line), shown(line)
    if len(want) != len(line):
        return f"the test itself is wrong about {line!r}: {len(want)} instead of {len(line)}"
    for i, (a, b) in enumerate(zip(got, want)):
        if not same(a, b):
            return f"{line!r}: {line[max(0, i - 12):i]}>{line[i:i + 12]}< is {a}, should be {b}"
        if i and line[i] not in " \u00a0" and line[i - 1] in " \u00a0|" and wires.verdict(line) in ("box", "line") and sum(wide[:i]) != 600 * i and got[i - 1] != ["space.1"]:
            return f"{line!r}: {line[i]!r} isn't where it should be"
        if (b[0] == "drawn" or b[0][:2] == "m_" or b[0] == "space.X") and wide[i] != 600:
            return f"{line!r}: {line[i]!r} is {wide[i]} wide"
    return None


# What to try


PLAIN = """snake_case and __dunder and a_b_c
trailing__ and _x
2 * 3 * 4 = 24
2*3*4
src/*.ts lib/*.js **/*.md
*.ts and *.js
a ** b ** c
**not closed
not opened**
`not closed
[not a link] (x)
[no](
[](x)
#fff and #12a and a#12 and &#39; and issue/#5
#NoHeading
####### seven
-not a list
1.not a list
>not a quote
~one~
char *a, *b;
f(*args, **kwargs)
x = a[i](b c)
A --> B
a | b | c
foo || bar
~/.config
5' 10"
it's <b>html</b>
50% off & more
--flag --other
C++ i++ ++i""".split("\n")

SAMPLES = r"""* e2f9c1a (HEAD -> main, origin/main, tag: v1.2) feat(api)!: add **x** #12
*   e2f9c1a (HEAD) Merge branch 'queues' into main
| * 7d31b0e Merge pull request #12 from ada/fix-it
| * 7d31b0e Merge branches 'a', 'b' and 'c' of host
* 9a02d17 (not a ref) fix: x
* 9a02d17 (wip, upstream/x/y) `code` and [a](b)
* 9a02d17 fix(a b): **b** _c_ ~~d~~ #1, #2.
|\ \
| * commit 0fd4e6b8a7c25d1e9f3b6a4c8d2e7f1a5b9c3d6e (tag: v1)
| | Author: Ada <a@example.com>
| |     feat!: **message**
# Heading **b** `c` [l](u) ~~s~~
### Three #12
#### Four *i* #12
- a **list** `of` *things*
  * nested ~~x~~
- [ ] to do **x**
- [x] done
12. number
> quote *it*
> > twice
---
****
| a | **b** |
|---|:-:|
a | b
--|--
    code **not bold**
```js
├── a_b_c.ts # x
│   └── b
┌──┐ x
|-- src/*a*
|   `-- b c
+--+   +--+
| a |-->| b |
***both*** **bold *it* bold** *it **b** it*
**a `b*c` d** (**x**) "*y*" _z_. a—*b*—c
[**bold**](u) and **[bold](u)** and [`c`](u) [a #1](u)
[a[b](c)](d) [x](a(b)) [x](a_b_c) _a_b_
`a``b` ``x`` `*a*` *`a`*
#12 #13#14 (#15) **#16** #17a
caf\u00e9 \u2192 *na\u00efve* \u201cquote\u201d""".replace("\\u00e9", "é").replace("\\u2192", "→").replace("\\u00ef", "ï").replace("\\u2713", "✓").replace("\\u201c", "“").replace("\\u201d", "”").split("\n")


def random_line(rng):
    def pick(*all_):
        return rng.choice(all_)

    def word():
        return pick("a", "the", "fix", "snake_case", "Merge", "HEAD", "x", "v1.2", "#12", "#", "2", "don't", "é", "url.com/a_b", "(a)", "b!", "\"q\"", "—", "*.ts", "a/b", ":", "→")

    def words():
        return " ".join(piece() for _ in range(rng.randint(1, 5)))

    def piece():
        mark = pick("", "", "", "*", "**", "***", "_", "__", "~~", "`", "`", "``", "~", "****")
        inside = word() if rng.random() < 0.7 else " ".join(word() for _ in range(rng.randint(1, 3)))
        if rng.random() < 0.15:
            inside = pick("*", "**", "_", "`") + word() + pick("*", "**", "_", "`") + pick("", " ") + inside
        other = mark if rng.random() < 0.9 else pick("", "*", "**", "_")
        whole = pick("", "", "", "(", "\"", "-", "/", "[") + mark + inside + other + pick("", "", "", "", ",", ".", ")", "s", "/", "]", "\"")
        return f"[{whole}]({pick('u', 'http://x.y/a_b', 'a b', '#1', '', 'a(b)')})" if rng.random() < 0.15 else whole

    def ref():
        return pick("main", "origin/main", "upstream/a/b", "feature/x", "tag: v1", "HEAD", "HEAD -> main", "a b", "origin/", "origin", "fork/x", "remotes/o/m", "HEAD -> origin/x", "tag:", "x'y")

    def said():
        start = pick("", "", "feat: ", "fix(x): ", "docs!: ", "ci(a b)!: ", "foo: ", "feat:", "fix (x): ", "Merge branch 'a' into b", "Merge branch 'a b'", "Merge tag 'v1' of x ",
                     "Merge pull request #1 from a/b", "Merge branches 'a' and 'b'", "Merge remote-tracking branch 'origin/x' into y z", "Merge pull request #1 into x", "chore: ")
        return start + pick(words(), words(), words(), "")

    def graph():
        lanes = pick("* ", "| * ", "* | ", "*   ", "| | * ", "* | | ", "*-.  ", "|\\| ", " ")
        what = pick("1234abc", "commit deadbeef01", "deadbeef", "Author:", "Date: ", "    ", "123")
        has = f" ({', '.join(ref() for _ in range(rng.randint(1, 3)))})" if rng.random() < 0.5 else ""
        return lanes + what + has + pick(" ", " ", " ", "") + said()

    def block():
        return pick("# ", "## ", "###  ", "#### ", "###### ", "####### ", "- ", "* ", "+ ", "- [ ] ", "- [x] ", "* [X]", "-  ", "1. ", "23) ", "> ", ">> ", "> > ", ">", "", "", "    ", "```", "---", "| ", "|-- ", "├── ", "│   ├── ", "`-- ") + words()

    line = pick(graph, graph, block, block, words, words)()
    line = pick("", "", "", "", " ", "  ", "   ", "    ") + line + pick("", "", "", " ", " |", "  ")
    if rng.random() < 0.3:
        for _ in range(rng.randint(1, 3)):
            at = rng.randrange(len(line) + 1)
            line = line[:at] + pick(*" *_`~#[]()'|->:,") + line[at + rng.randint(0, 1):]
    if rng.random() < 0.05:
        line = line.replace(" ", "\u00a0")
    return line[:200]


def random_box(rng):
    """Rows of boxes with all sorts of labels."""
    def word():
        return rng.choice(["server", "SQL", "MMU", "WWW", "OK", "100k", "10ms", "3rd", "2FA", "$5", "0", "42", "add()", "Rate", "limiter", "illicit", "é", "a", "I", "→", "x=1", "50%", "(custom)", "WWWWWWWWWWWWWWWWW", "iiiiiiii", "v1.2", "...", "?"])
    line, bar = rng.choice(["", "", " ", "  "]), rng.choice("||│║")
    for _ in range(rng.randint(1, 4)):
        said = rng.choice([" ", " ", " ", "  "]).join(word() for _ in range(rng.choice([0, 1, 1, 2, 3, 8])))
        line += bar + " " * rng.randint(0, 4) + said + " " * rng.randint(0, 4) + bar + rng.choice(["", " ", "   ", "-->", "---->", "<---", "──>", "───"])
    return line


def usable(line):
    return line and len(line) <= 300 and all(ch in typed for ch in line)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--repo"]:
        lines = set()
        for path in args[1:]:
            log = subprocess.run(["git", "-C", path, "log", "--graph", "--oneline", "--all", "--decorate", "--color=never", "-n", "3000"], capture_output=True, text=True, errors="replace")
            lines |= set(log.stdout.split("\n"))
        all_ = len(lines)
        lines = sorted(filter(usable, lines))
        what = f"{len(lines)} different lines of git log from {len(args) - 1} repositories ({all_ - len(lines)} left out: too long, or with characters the font doesn't have)"
    elif args[:1] == ["--file"]:
        lines = sorted(filter(usable, {line.expandtabs(4) for path in args[1:] for line in Path(path).read_text(errors="replace").split("\n")}))
        what = f"{len(lines)} different lines of files"
    else:
        many, seed = int(args[0]) if args else 20000, int(args[1]) if len(args) > 1 else 1
        rng = random.Random(seed)
        real = SAMPLES + PLAIN + wires.DRAWN + wires.CODE
        prefixes = [line[:n] for line in real for n in range(1, len(line) + 1)]
        lines = [line for line in (random_line(rng) for _ in range(many)) if line] + [wires.random_line(rng) for _ in range(many // 4)] + [random_box(rng) for _ in range(many // 4)] + prefixes
        lines = [line for line in lines if line]
        what = f"{many} random lines, {many // 4} random drawings and as many boxes, {len(real)} samples and all their beginnings"
    wrong = [w for w in map(check, lines) if w]
    # and what isn't Markdown stays as typed
    changed = [] if args and not args[0].isdigit() else [line for line in PLAIN if any(x[0] not in (typed[ch], "nu_" + typed[ch]) for x, ch in zip(shown(line)[0], line))]
    print(f"{SANS}: {what}, {len(wrong)} wrong, {len(changed)} plain lines changed")
    for w in wrong[:8]:
        print("  ", w)
    for line in changed[:8]:
        print("   this is plain:", line)
    sys.exit(bool(wrong or changed))
