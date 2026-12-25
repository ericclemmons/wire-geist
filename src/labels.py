"""Regular expressions that say what every character of a line is.

A pattern is an ordinary regular expression with names in it: <D:commit ><H:[0-9a-f]+> says that the word commit is a D
and the digits after it are an H. The innermost name counts. Two passes over the line are enough to find them:

 1. to the right  The register after a character holds which places in the patterns one could be at. There's a limited
                  number of such sets, so this is a state machine.
 2. to the left   At the end of the line it's clear which pattern fits. From there every register picks the place that
                  leads to the place its right neighbour has picked. The first one in the patterns wins.
"""

import re
from collections import defaultdict
from re import _parser

from ascii import Machine, number_as_found


class Labels(Machine):
    def __init__(self, patterns, chars):
        self.many = 0
        self.names = {}
        self.chars, self.edges, self.free, self.labels, self.begin, self.ends = frozenset(chars), [], [], {}, [], []
        for i, p in enumerate(patterns):
            self.begin.append(self.new())
            self.ends.append((self.add(_parser.parse(self.expression(p)), self.begin[-1]), i))

    def expression(self, pattern):
        """Regular expressions want every name only once, so number them."""
        def name(found):
            self.many += 1
            self.names[f"n{self.many}"] = found[1]
            return f"(?P<n{self.many}>"
        out, depth, i = "", [], 0
        while i < len(pattern):
            found = re.compile(r"<([a-z]\w*):", re.I).match(pattern, i)
            if found and pattern[i - 1:i] != "\\":
                out += name(found)
                depth.append("<")
                i = found.end()
            elif pattern[i] == "\\":
                out += pattern[i:i + 2]
                i += 2
            elif pattern[i] == ">" and depth and depth[-1] == "<":
                out += ")"
                depth.pop()
                i += 1
            else:
                if pattern[i] in "([":
                    depth.append(pattern[i])
                elif pattern[i] in ")]" and depth and depth[-1] == {")": "(", "]": "["}[pattern[i]]:
                    depth.pop()
                out += pattern[i]
                i += 1
        return out

    def add(self, tree, at):
        """Like that of a Machine, but every edge also knows its label."""
        numbers = {number: self.names[name] for name, number in tree.state.groupdict.items()}
        inside = []
        plain_new, plain_group = self.new, self.group

        def walk(part, at):
            for op, arg in part:
                if str(op) == "SUBPATTERN" and arg[0] in numbers:
                    inside.append(numbers[arg[0]])
                    at = walk(arg[3], at)
                    inside.pop()
                elif str(op) == "SUBPATTERN":
                    at = walk(arg[3], at)
                elif str(op) == "BRANCH":
                    end = plain_new()
                    for way in arg[1]:
                        self.free[walk(way, at)].append(end)
                    at = end
                elif str(op) == "MAX_REPEAT":
                    least, most, body = arg
                    for _ in range(least):
                        at = walk(body, at)
                    end = plain_new()
                    self.free[at].append(end)
                    if str(most) == "MAXREPEAT":
                        loop = walk(body, end)
                        self.free[loop].append(end)
                    else:
                        for _ in range(most - least):
                            at = walk(body, at)
                            self.free[at].append(end)
                    at = end
                else:
                    end = plain_new()
                    self.labels[at, len(self.edges[at])] = inside[-1]
                    self.edges[at].append((plain_group(op, arg), end))
                    at = end
            return at
        return walk(tree, at)

    def build(self, kinds, starts):
        """starts: {name: numbers of the patterns that can begin there}."""
        # a place is an edge: the character has just been read
        self.places = [(at, n, group, to) for at, edges in enumerate(self.edges) for n, (group, to) in enumerate(edges)]
        self.label = [self.labels[at, n] for at, n, _, _ in self.places]
        from_ = defaultdict(list)
        for p, (at, *_) in enumerate(self.places):
            from_[at].append(p)
        after = [sorted({p for s in self.reach([to]) for p in from_[s]}) for *_, to in self.places]
        ends = {end: rule for rule, (end, _) in enumerate(self.ends)}
        self.last = [min((ends[s] for s in self.reach([to]) if s in ends), default=None) for *_, to in self.places]
        fits = [{k for k, chars in enumerate(kinds) if chars[0] in group} for _, _, group, _ in self.places]
        self.fits = fits
        number, self.steps, self.first = {}, [], {}
        for name, first in starts.items():
            row = []
            for kind in range(len(kinds)):
                here = frozenset(p for s in self.reach([self.begin[i] for i in first]) for p in from_[s] if kind in fits[p])
                row.append(number.setdefault(here, len(number)) if here else None)
            self.first[name] = row
        for state in number_as_found(number):
            ahead = {p for e in state for p in after[e]}
            self.steps.append([])
            for kind in range(len(kinds)):
                here = frozenset(p for p in ahead if kind in fits[p])
                self.steps[-1].append(number.setdefault(here, len(number)) if here else None)
        self.states = list(number)
        self.after = [set(a) for a in after]

    def final(self, state):
        """The place that counts if the line ends in this state."""
        return min((p for p in self.states[state] if self.last[p] is not None), key=lambda p: (self.last[p], p), default=None)

    def before(self, state, place):
        """The place in this state that leads to a place in the next one."""
        return min((p for p in self.states[state] if place in self.after[p]), default=None)
