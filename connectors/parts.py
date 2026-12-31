"""What relay's texts say in a line of its own or in a list, for an app that has a field or a link for it: a size, a sprint's days, what's in one,
what a ticket waits for.

A connector's class builds on Parts next to webapi.App. It says which lines and lists have a place of their own there (TOP, GOAL_OF, LISTS), and is
given each text in two: what goes there, and the rest (apart). When it reads one, it puts them together again (joined). So relay has one text, and
whoever looks in the app sees fields and links, and may change them there. Each thing is in one place: said in both, taking it away in one would
change nothing.
"""
import datetime
import re

import tickets
from tickets import FOOTER_RE, IN_IT_RE, LISTED_RE, NEED_RE, RANKED, SIZE_RE, Refused, Unreachable, listed, numbered, sections

SIZE, DATES, GOAL = "Size", "Dates", "Goal"  # what a connector's fields are called here, whatever their names are there
IN_IT, NEEDS = "What's in it", "Depends on"  # the headings whose tickets may be links
WORK = tuple(kind for kind in RANKED if kind != "rd")  # the kinds that one may have to wait for another of

TOP_RE = re.compile(r"\*\*([A-Z][\w ]*):\*\*[ \t]*(.*?)[ \t]*")
DAYS_RE = re.compile(r"(\d{4}-\d{2}-\d{2})(?:\s+to\s+(\d{4}-\d{2}-\d{2}))?")
GOAL_RE = re.compile(r"\A## Goal[ \t]*\n+((?!#)\S[^\n]*)(?:\n{2,}(?=## )|\n*\Z)")  # a goal in one line, as a text begins
HEADS = {name: re.compile(rf"^## {name}[ \t]*\n(?:(?!## ).*(?:\n|\Z))*", re.M) for name in (GOAL, NEEDS)} | {IN_IT: IN_IT_RE}
NOTHING_RE = re.compile(r"[\W_]*nothing[\W_]*", re.I)


def under(name, text, change):
    """A text with what's under a heading of its own as change() has it, given that: under the last one, where it has two of that name, as sections()."""
    text += "\n"
    m = list(HEADS[name].finditer(text))[-1]
    head, _, old = m.group().partition("\n")
    return f"{text[:m.start()]}{head}\n\n{change(old.strip(chr(10)))}\n\n{text[m.end():]}"


def unsigned(text):
    """(a text, relay's own last line with the rule above it, or ""), also of one that has nothing else in it."""
    text = "\n\n" + text.replace("\r\n", "\n")
    foot = FOOTER_RE.search(text)
    return (text[2:max(2, foot.start())], "\n\n" + foot.group().lstrip("\n")) if foot else (text[2:], "")


def in_order(*days):
    """Whether these are days of the calendar, none before the one it follows."""
    try:
        there = [datetime.date.fromisoformat(d) for d in days if d]
    except ValueError:
        return False
    return there == sorted(there)


class Parts:
    """What a connector says: TOP, {a kind: {the name of a line at the top of its text: (the field it's for, what that holds: "words", "size", "days"
    or "day")}}; GOAL_OF, the kind whose text begins with a goal, where that has a field; LISTS, {a kind: the heading in its text whose tickets are
    links}. And what it does: look(id), an item's own ID there; known_by(ID), what's kept of one, {"n", "title", …}, or None when it isn't there any
    more; id_of(what's kept of it), its number; is_work(a number), whether that's a ticket's or the like; is_ours(ID), whether one is of a kind of
    relay's."""
    TOP, GOAL_OF, LISTS = {}, None, {}

    def holds(self, says):
        """Whether a field for words gives these back as they are."""
        return True

    def has_size(self, size):
        """Whether a field for sizes can have this one now: small, medium or large."""
        return True

    def tops(self, kind, text):
        """The lines a text of this kind begins with that say something in a word or two, and the rest of its lines: ([(the line, the field it's for
        or None, what that can hold of it, whether that's all it says)], [a line])."""
        out, lines = [], text.split("\n")
        while lines and TOP_RE.fullmatch(lines[0]):
            name, says = TOP_RE.fullmatch(lines[0]).groups()
            where, what = self.TOP.get(kind, {}).get(name, (None, None))
            size, days = SIZE_RE.match(lines[0]), DAYS_RE.fullmatch(says)
            if what == "size":
                holds = size.group(1).lower() if size and self.has_size(size.group(1).lower()) else ""
            elif what == "words":
                holds = says if self.holds(says) else ""
            else:
                holds = " to ".join(filter(None, days.groups())) if days and bool(days.group(2)) == (what == "days") and in_order(*days.groups()) else ""
            out.append((lines.pop(0), where, holds, what != "size" or holds == says.lower()))
        return out, lines

    def apart(self, kind, body, stay=(), there=()):
        """({a field: what a text says that belongs there}, the IDs of the tickets that are links there, the rest of the text). What says more than a
        field can hold stays in the text, and so do the fields and the tickets in `stay`. there: the IDs of what's linked now. A card of the team's own may be among
        them, which relay neither links nor takes off: only then a line that names it is the same thing twice."""
        body, foot = unsigned(body)
        (tops, lines), left, ids = self.tops(kind, body), [], []
        has = dict.fromkeys([where for where, _ in self.TOP.get(kind, {}).values()] + [GOAL] * (kind == self.GOAL_OF), "")
        for line, where, holds, whole in tops:
            has.update({where: holds} if where and holds and not has[where] else {})  # the first that says it counts
            left += [] if where and holds and whole and holds == has[where] and where not in stay else [line]
        text = "\n".join(left + lines).strip("\n")
        goal = GOAL_RE.match(text) if kind == self.GOAL_OF else None
        if goal and self.holds(goal.group(1)) and GOAL not in sections(text[goal.end():]):
            has[GOAL], text = goal.group(1), text[goal.end():]
        name = self.LISTS.get(kind)
        if name and name in sections(text):
            def one(m):
                (head, *rest), keep = m.group().split("\n"), []
                for entry in self.entries(name, rest):
                    those = self.those(name, entry[0], there)
                    ids.extend(those)
                    # One with more under it stays as it is, and is a link as well: nothing somebody wrote goes without a word.
                    keep += entry if not those or set(those) & set(stay) or any(x.strip() for x in entry[1:]) else [x for x in entry[1:]]
                said = "\n".join(keep).strip()  # no link says that it waits for nothing, too
                none = name == NEEDS and NOTHING_RE.fullmatch(said) and (ids or name in tickets.headings(kind))
                return "\n".join([head, *keep]) if said and not none else ""
            text = HEADS[name].sub(one, text).strip("\n")
        return has, [x for x in dict.fromkeys(ids) if x not in stay], text + foot

    @staticmethod
    def entries(name, lines):
        """The lines under a heading, those that go together together: a line of a list and what's set in under it."""
        out = []
        for line in lines:
            new = LISTED_RE.match(line) if name == IN_IT else NEED_RE.match(line)
            if not out or new or line.strip() and not line[:1].isspace():
                out.append([])
            out[-1].append(line)
        return out

    def those(self, name, line, there=()):
        """The IDs of the tickets that a line names and says nothing else of but words about them, or () where it names another thing too."""
        if name == IN_IT:
            said = LISTED_RE.match(line)
            found = [self.ticket(said.group(1), there)] if said else []
        else:
            box, says = NEED_RE.match(line), re.sub(r"^\s*[-*+]\s+", "", line)
            says = box.group(2) if box else says
            if box and box.group(1) != " " or not tickets.names_item(says, f"{self.short}-0"):
                return ()
            words, numbers = tickets.names(says)
            some = {x for x in words if "-" in x and self.called(x)} | {f"{counts}-{n}" if counts else n for counts, n in numbers}
            found = [self.ticket(x, there) for x in sorted(some)]
        return found if found and all(found) else ()

    def ticket(self, said, there=()):
        """A ticket's ID, by the number a text has for it, or None: also for a card of no kind of relay's, unless that's linked already (there)."""
        try:
            id = self.look(said) if self.is_work(said) else None
        except Unreachable:
            raise
        except Refused:
            return None
        return id if id and (self.is_ours(id) or id in there) else None

    def theirs(self, ids):
        """Those of these IDs that are cards of the team's own, of no kind of relay's: it leaves them where somebody has put them."""
        return [id for id in ids if self.known_by(id) and not self.is_ours(id)]

    def joined(self, kind, has, ids, text, exactly=False, known=True):
        """The text that relay reads: an item's own (text) with what its fields say (has), and the tickets that are links there (ids). exactly: without
        their titles, which an approval isn't for. known: whether the app has said what's linked, or nobody has asked it yet. A card of the team's own
        is named in a release, which holds all that goes out, and where a ticket waits for it; a sprint is of relay's alone."""
        text, foot = unsigned(text)
        text = numbered(text, self.called) if kind in ("sprint", "release") else text  # somebody may have written "- 14: …" there by hand
        there, tops, says, name = sections(text), self.tops(kind, text)[0], {}, self.LISTS.get(kind)
        for _, where, holds, _ in tops:
            says.update({} if where in says or not holds else {where: holds})
        # A line that says the same, or more than its field can hold, is in the text itself.
        top = "\n".join(f"**{line}:** {has[where]}" for line, (where, _) in self.TOP.get(kind, {}).items() if has.get(where) and says.get(where) != has[where])
        more, goal = [], has.get(GOAL) if kind == self.GOAL_OF else None
        if goal and GOAL in there and goal in there[GOAL].split("\n"):
            pass
        elif goal and GOAL in there:  # somebody has put another there, beside a longer one
            text = under(GOAL, text, lambda old: f"{goal}\n\n{old}".strip("\n"))
        elif goal:
            more.append(f"## {GOAL}\n\n{goal}")
        said = set(map(self.called, listed(text))) if name == IN_IT else tickets.first(text, f"{self.short}-0")
        own = self.theirs(ids) if kind == "sprint" else ()
        found = sorted((e for e in map(self.known_by, [x for x in ids if x not in own] if name else ()) if e), key=lambda e: e["n"])
        if name == IN_IT:
            lines = [f"- {self.id_of(e)}:" + ("" if exactly else f" {e['title']}") for e in found if self.id_of(e) not in said]
        else:
            lines = [f"- {self.id_of(e)}" for e in found if not tickets.is_named(self.id_of(e), *said)]
        if lines and name in there:
            text = under(name, text, lambda old: "\n".join([*([old] if old and not NOTHING_RE.fullmatch(old) else []), *lines]))
        elif lines and name == IN_IT:
            more.append(f"## {name}\n\n" + "\n".join(lines))
        elif lines or known and name == NEEDS and name not in there and name in tickets.headings(kind):
            text = "\n\n".join(filter(None, [text.strip("\n"), f"## {name}\n\n" + ("\n".join(lines) or "Nothing")]))
        text, at, fenced = text.strip("\n"), None, False
        for m in re.finditer(r"^(?:\s*(```)|## )", text, re.M):  # its first heading: those that relay adds go before that
            fenced ^= bool(m.group(1))
            if not fenced and not m.group(1):
                at = m.start()
                break
        intro, rest = text[:at].strip("\n"), text[at:] if at is not None else ""
        intro = "\n".join([top, intro]) if top and tops else "\n\n".join(filter(None, [top, intro]))
        return "\n\n".join(filter(None, [intro, *more, rest])) + foot
