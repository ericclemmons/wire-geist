"""Turns fontvm's rules into OpenType tables.

The rules are a small part of Adobe's feature syntax. Adobe's own compiler gives most of them a table each,
which is far too big for programs of thousands of rules. This one sorts the glyphs a lookup mentions into
classes, and writes all of its rules as one table of class numbers. It also shares the little lookups that do
the swapping between every rule in the font.

    sub a b by c;                      two glyphs become one
    sub a by b c;                      one becomes two
    sub [a b] by [c d];                a becomes c, b becomes d
    sub x a' y by b;                   a becomes b, between an x and a y
    sub x a' lookup one b' lookup two; other lookups say what happens
    ignore sub x a';                   leave that a alone, and don't try the rules below
    rsub [a b]' y by c;                like sub, from the end of the line backwards
    subtable;                          (does nothing here, it's worked out)

What a rule costs. Shapers only do a limited amount of work for a line of text, and new versions of HarfBuzz
(so new versions of Chrome) also count every glyph that a rule skips on its way to the one it's looking for.
The limit is 4096 steps for each character of the text. So where the registers are far apart, it's not the
number of rules that matters but how many of them look before one fits. Two ways to keep that down:

    flat  The glyphs before the marked one become part of what's replaced. The shaper then goes straight to
          the rules for the first of them, rather than trying them all. Not for passes that pass something on
          from one register to the next, as each match has to start after the last one. With a | in the rule
          it starts there, which helps if the glyph after it is a rare one.
    far   Never turn one rule into several, which is what a class of glyphs does when other rules want
          only a part of it.
"""

import itertools
import re

from fontTools.otlLib.builder import buildCoverage, buildSingleSubstSubtable, buildMultipleSubstSubtable, buildLigatureSubstSubtable
from fontTools.ttLib import newTable
from fontTools.ttLib.tables import otTables as ot

TOKEN = re.compile(r"\[[^\]]*\]|[A-Za-z0-9_.\-]+|'|;|\|")
CLASSES = {}


def glyphs(token):
    if token not in CLASSES:
        CLASSES[token] = tuple(token[1:-1].split()) if token[0] == "[" else (token,)
        if not CLASSES[token]:
            raise ValueError("empty glyph class in a rule")
    return CLASSES[token]


class Rule:
    __slots__ = ("kind", "back", "input", "ahead", "calls", "swap", "marked", "start")

    def __init__(self, text):
        tokens = TOKEN.findall(text)
        self.kind = tokens.pop(0)
        if self.kind == "ignore":
            tokens.pop(0)
        if tokens and tokens[-1] == ";":
            tokens.pop()
        out = None
        if "by" in tokens:
            at = tokens.index("by")
            tokens, out = tokens[:at], tokens[at + 1:]
        self.back, self.input, self.ahead, self.calls = [], [], [], []
        self.marked = "'" in tokens
        self.start = tokens.index("|") if "|" in tokens else 0
        tokens = [t for t in tokens if t != "|"]
        i = 0
        while i < len(tokens):
            token = tokens[i]
            i += 1
            if token == "lookup":
                self.calls.append((len(self.input) - 1, tokens[i]))
                i += 1
            elif i < len(tokens) and tokens[i] == "'":
                if self.ahead:
                    raise ValueError(f"the marked glyphs aren't next to each other: {text[:200]}")
                self.input.append(glyphs(token))
                i += 1
            elif self.marked:
                (self.ahead if self.input else self.back).append(glyphs(token))
            else:
                self.input.append(glyphs(token))
        self.swap = None
        if out is not None:
            out = [glyphs(t) for t in out if t != "NULL"]
            if len(self.input) > 1:  # a ligature
                self.swap = ("ligature", {combo: out[0][0] for combo in itertools.product(*self.input)})
            elif len(out) == 1:
                source, target = self.input[0], out[0]
                if len(target) == 1:
                    target = target * len(source)
                if len(target) != len(source):
                    raise ValueError(f"{len(source)} glyphs can't become {len(target)}: {text[:200]}")
                self.swap = ("single", dict(zip(source, target)))
            else:
                if any(len(o) > 1 and len(o) != len(self.input[0]) for o in out):
                    raise ValueError(f"the classes don't line up: {text[:200]}")
                self.swap = ("multiple", {g: [o[0] if len(o) == 1 else o[i] for o in out] for i, g in enumerate(self.input[0])})
        elif self.kind != "ignore" and not self.calls:
            raise ValueError(f"a rule that does nothing: {text[:200]}")


class Compiler:
    def __init__(self, font, kinds):
        self.font, self.kinds = font, kinds
        self.ids = font.getReverseGlyphMap()
        self.lookups, self.index, self.names = [], {}, {}
        self.pool = {"single": [], "multiple": []}  # [(lookup number, {glyph: what it becomes})]
        self.sets, self.waiting = {}, []

    def check(self, names):
        for name in names:
            if name not in self.ids:
                raise ValueError(f"no glyph called {name}")

    # Lookups

    def flag(self, see, letters):
        if see is None:
            return 0, None
        if not see:  # no registers at all, so only letters
            return 0x08, None
        key = tuple(sorted(set(see), key=self.ids.__getitem__))
        return (0x10 if letters else 0x12), self.sets.setdefault(key, len(self.sets))

    def new(self, name, kind, tables, see=None, letters=False):
        lookup = ot.Lookup()
        lookup.LookupFlag, group = self.flag(see, letters)
        if group is not None:
            lookup.MarkFilteringSet = group
        lookup.LookupType = 7
        lookup.SubTable = []
        for table in tables:
            wrap = ot.ExtensionSubst()
            wrap.Format, wrap.ExtSubTable = 1, table
            lookup.SubTable.append(wrap)
        lookup.SubTableCount = len(lookup.SubTable)
        self.lookups.append(lookup)
        number = len(self.lookups) - 1
        self.names[number] = name
        return number

    def add(self, name, texts, see, letters, flat=False, far=False):
        """One of the program's lookups. Contexts are filled in at the end, once every lookup has a number."""
        rules = [Rule(t) for t in texts if t.strip() not in ("", "subtable;")]
        for r in rules:
            for group in (*r.back, *r.input, *r.ahead):
                self.check(group)
            if r.swap and r.swap[0] == "single":
                self.check(r.swap[1].values())
            if r.swap and r.swap[0] == "multiple":
                self.check(x for v in r.swap[1].values() for x in v)
        if not rules:
            tables = []
        elif any(r.kind == "rsub" for r in rules):
            tables = [self.reverse(r) for r in rules]
        elif not any(r.marked for r in rules):
            kinds = {r.swap[0] for r in rules}
            if kinds == {"single", "multiple"}:  # one glyph for one is just a short row
                kinds = {"multiple"}
            if len(kinds) > 1:
                raise ValueError(f"{name}: one lookup can't mix {kinds}")
            whole = {}
            for r in rules:
                for a, b in r.swap[1].items():
                    whole.setdefault(a, [b] if "multiple" in kinds and r.swap[0] == "single" else b)
            make = {"single": buildSingleSubstSubtable, "multiple": buildMultipleSubstSubtable, "ligature": buildLigatureSubstSubtable}
            tables = [make[kinds.pop()](part) for part in pieces(whole, 8000)]
        else:
            tables = None
        self.index[name] = number = self.new(name, None, tables or [], see, letters)
        if tables is None:
            self.waiting.append((number, name, rules, flat, far))
        return number

    def reverse(self, r):
        table = ot.ReverseChainSingleSubst()
        table.Format = 1
        order = sorted(set(r.input[0]), key=self.ids.__getitem__)
        table.Coverage = buildCoverage(order, self.ids)
        table.BacktrackCoverage = [buildCoverage(set(g), self.ids) for g in reversed(r.back)]
        table.LookAheadCoverage = [buildCoverage(set(g), self.ids) for g in r.ahead]
        table.BacktrackGlyphCount, table.LookAheadGlyphCount = len(r.back), len(r.ahead)
        table.Substitute = [r.swap[1][g] for g in order]
        table.GlyphCount = len(order)
        return table

    def swapper(self, kind, swap):
        """The number of a small lookup that does this swap, shared with any other that doesn't disagree."""
        for number, known in self.pool[kind]:
            if all(known.get(a, b) == b for a, b in swap.items()):
                known.update(swap)
                return number
        number = self.new(f"{kind} {len(self.pool[kind])}", None, [])
        self.pool[kind].append((number, dict(swap)))
        return number

    def finish(self):
        for number, name, rules, flat, far in self.waiting:
            ready = []
            for r in rules:
                calls = []
                if r.swap:
                    calls = [(0, self.swapper(*r.swap))]
                for at, called in r.calls:
                    if called not in self.index:
                        raise ValueError(f"{name} uses a lookup that doesn't exist: {called}")
                    calls.append((at, self.index[called]))
                if flat and r.back:
                    before, start = r.back[:r.start], r.back[r.start:]
                    calls = [(at + len(start), n) for at, n in calls]
                    ready.append((tuple(reversed(before)), (*start, *r.input), tuple(r.ahead), tuple(calls)))
                else:
                    ready.append((tuple(reversed(r.back)), tuple(r.input), tuple(r.ahead), tuple(calls)))
            self.fill(number, self.contexts(ready, far))
        for kind, make in (("single", buildSingleSubstSubtable), ("multiple", buildMultipleSubstSubtable)):
            for number, swap in self.pool[kind]:
                self.fill(number, [make(part) for part in pieces(swap, 8000)])

    def fill(self, number, tables):
        lookup = self.lookups[number]
        for table in tables:
            wrap = ot.ExtensionSubst()
            wrap.Format, wrap.ExtSubTable = 1, table
            lookup.SubTable.append(wrap)
        lookup.SubTableCount = len(lookup.SubTable)

    # Contexts

    def contexts(self, rules, far=False):
        """As few tables as possible, with the rules still tried in the same order."""
        tables, start = [], 0
        while start < len(rules):
            size, best = len(rules) - start, None
            while size > 1:
                best = self.by_class(rules[start:start + size], far)
                if best:
                    break
                size = (size + 1) // 2 if size > 2 else 1
            if best and far:  # see if it could have been bigger
                while start + size < len(rules):
                    more = self.by_class(rules[start:start + size + 1], far)
                    if not more:
                        break
                    best, size = more, size + 1
            if not best:
                best, size = self.by_coverage(rules[start]), 1
            tables.append(best)
            start += size
        return tables

    def by_class(self, rules, far=False):
        roles = [split({s for r in rules for s in r[role]}) for role in (0, 1, 2)]
        total = 0
        for r in rules:
            count = 1
            for role in (0, 1, 2):
                for at, s in enumerate(r[role]):
                    several = len(roles[role][1][s])
                    if far and several > 1 and (role, at) != (1, 0):
                        return None
                    count *= several
            total += count
            if total > 2600 or total > 12 * len(rules) + 40:
                return None
        table = ot.ChainContextSubst()
        table.Format = 2
        table.Coverage = buildCoverage({g for r in rules for g in r[1][0]}, self.ids)
        for name, (classes, _) in zip(("BacktrackClassDef", "InputClassDef", "LookAheadClassDef"), roles):
            group = ot.ClassDef()
            group.classDefs = dict(classes)
            setattr(table, name, group)
        found = [[] for _ in range(1 + max(roles[1][0].values(), default=0))]
        seen = set()
        for r in rules:
            choices = [roles[role][1][s] for role in (0, 1, 2) for s in r[role]]
            nb, ni = len(r[0]), len(r[1])
            for combo in itertools.product(*choices):
                if combo + (nb, ni) in seen:  # an earlier rule always wins
                    continue
                seen.add(combo + (nb, ni))
                rule = ot.ChainSubClassRule()
                rule.Backtrack, rule.BacktrackGlyphCount = list(combo[:nb]), nb
                rule.Input, rule.InputGlyphCount = list(combo[nb + 1:nb + ni]), ni
                rule.LookAhead, rule.LookAheadGlyphCount = list(combo[nb + ni:]), len(r[2])
                rule.SubstLookupRecord = [record(*call) for call in r[3]]
                rule.SubstCount = len(r[3])
                found[combo[nb]].append(rule)
        table.ChainSubClassSet = []
        for group in found:
            if group:
                holder = ot.ChainSubClassSet()
                holder.ChainSubClassRule, holder.ChainSubClassRuleCount = group, len(group)
                table.ChainSubClassSet.append(holder)
            else:
                table.ChainSubClassSet.append(None)
        table.ChainSubClassSetCount = len(table.ChainSubClassSet)
        return table

    def by_coverage(self, r):
        table = ot.ChainContextSubst()
        table.Format = 3
        table.BacktrackCoverage = [buildCoverage(set(s), self.ids) for s in r[0]]
        table.InputCoverage = [buildCoverage(set(s), self.ids) for s in r[1]]
        table.LookAheadCoverage = [buildCoverage(set(s), self.ids) for s in r[2]]
        table.BacktrackGlyphCount, table.InputGlyphCount, table.LookAheadGlyphCount = (len(r[i]) for i in range(3))
        table.SubstLookupRecord = [record(*call) for call in r[3]]
        table.SubstCount = len(r[3])
        return table

    # Whole tables

    def gsub(self, program, feature="ccmp"):
        self.finish()
        return layout("GSUB", self.lookups, {feature: [self.index[n] for n in program]} if program else {})

    def gdef(self):
        table = newTable("GDEF")
        body = table.table = ot.GDEF()
        body.Version = 0x00010002
        body.GlyphClassDef = ot.GlyphClassDef()
        body.GlyphClassDef.classDefs = {g: k for g, k in self.kinds.items() if g != ".notdef" and not g.startswith("_")}
        body.AttachList = body.LigCaretList = body.MarkAttachClassDef = None
        body.MarkGlyphSetsDef = None
        if self.sets:
            sets = body.MarkGlyphSetsDef = ot.MarkGlyphSetsDef()
            sets.MarkSetTableFormat = 1
            sets.Coverage = [buildCoverage(key, self.ids) for key in self.sets]
            sets.MarkSetCount = len(sets.Coverage)
        return table

    def widths(self, widths):
        """Glyphs with a width of their own, which may be less than nothing."""
        lookup = ot.Lookup()
        lookup.LookupFlag, lookup.LookupType, lookup.SubTable = 0, 1, []
        for name, width in widths.items():
            table = ot.SinglePos()
            table.Format, table.Coverage, table.ValueFormat = 1, buildCoverage([name], self.ids), 4
            table.Value = ot.ValueRecord()
            table.Value.XAdvance = width
            lookup.SubTable.append(table)
        lookup.SubTableCount = len(lookup.SubTable)
        return lookup

    def chain(self, anchors, chains=None):
        """The movement: every glyph starts where the one before it ends. A table has room for about 10,000 of them.
        chains: sets of glyphs that are never next to a glyph of another set, each of which gets a table of its own."""
        lookup = ot.Lookup()
        lookup.LookupFlag, lookup.LookupType, lookup.SubTable = 8, 3, []
        for members in chains or [anchors]:
            table = ot.CursivePos()
            table.Format = 1
            order = sorted(members, key=self.ids.__getitem__)
            table.Coverage = buildCoverage(order, self.ids)
            table.EntryExitRecord = []
            for name in order:
                row = ot.EntryExitRecord()
                row.EntryAnchor = anchor(0, 0)
                row.ExitAnchor = anchor(*anchors[name]) if anchors[name] is not None else None
                table.EntryExitRecord.append(row)
            table.EntryExitCount = len(order)
            lookup.SubTable.append(table)
        lookup.SubTableCount = len(lookup.SubTable)
        return lookup


def split(groups):
    """Number the smallest classes that all of these groups can be built from. ({glyph: class}, {group: classes})"""
    groups = sorted(groups, key=lambda g: (len(g), g))
    member = {}
    for i, group in enumerate(groups):
        for g in set(group):
            member.setdefault(g, []).append(i)
    numbers, classes, made = {}, {}, {}
    for g, where in member.items():
        key = tuple(where)
        if key not in numbers:
            numbers[key] = len(numbers) + 1
        classes[g] = numbers[key]
    for i, group in enumerate(groups):
        made[group] = tuple(sorted({classes[g] for g in group}))
    return classes, made


def pieces(mapping, size):
    items = list(mapping.items())
    return [dict(items[i:i + size]) for i in range(0, len(items), size)]


def record(at, number):
    r = ot.SubstLookupRecord()
    r.SequenceIndex, r.LookupListIndex = at, number
    return r


def anchor(x, y):
    a = ot.Anchor()
    a.Format, a.XCoordinate, a.YCoordinate = 1, x, y
    return a


def layout(tag, lookups, features):
    table = newTable(tag)
    body = table.table = getattr(ot, tag)()
    body.Version = 0x00010000
    body.LookupList = ot.LookupList()
    body.LookupList.Lookup, body.LookupList.LookupCount = lookups, len(lookups)
    body.FeatureList = ot.FeatureList()
    body.FeatureList.FeatureRecord = []
    for name in sorted(features):
        row = ot.FeatureRecord()
        row.FeatureTag = name
        row.Feature = ot.Feature()
        row.Feature.FeatureParams = None
        row.Feature.LookupListIndex = sorted(features[name])
        row.Feature.LookupCount = len(features[name])
        body.FeatureList.FeatureRecord.append(row)
    body.FeatureList.FeatureCount = len(body.FeatureList.FeatureRecord)
    body.ScriptList = ot.ScriptList()
    body.ScriptList.ScriptRecord = []
    for script in ("DFLT", "latn"):
        row = ot.ScriptRecord()
        row.ScriptTag = script
        row.Script = ot.Script()
        lang = row.Script.DefaultLangSys = ot.DefaultLangSys()
        lang.ReqFeatureIndex, lang.LookupOrder = 0xFFFF, None
        lang.FeatureIndex = list(range(len(features)))
        lang.FeatureCount = len(features)
        row.Script.LangSysRecord, row.Script.LangSysCount = [], 0
        body.ScriptList.ScriptRecord.append(row)
    body.ScriptList.ScriptCount = 2
    return table
