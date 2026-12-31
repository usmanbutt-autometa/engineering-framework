#!/usr/bin/env python3
"""What an app has a field or a link for goes out of a text and comes back into it (connectors/parts.py), whatever somebody has written."""
import os
import random
import re
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "hooks-handlers"), os.path.join(ROOT, "connectors")]
import tickets  # noqa: E402
from parts import IN_IT, NEEDS, TOP_RE, Parts  # noqa: E402

FOOT = "\n\n---\n_Product owner, with relay_"
DAYS = "2027-01-04 to 2027-01-15"


class Shelf(Parts):
    """The smallest app that has all of them: tickets SHOP-1 to SHOP-12, of which 9 is a card of the team's own, and an RD, SHOP-RD-1."""
    short = "SHOP"
    TOP = {"ticket": {"Covers": ("Covers", "words"), "Size": ("Size", "size")}, "sprint": {"Dates": ("Dates", "days")},
           "release": {"Commit": ("Commit", "words")}, "meeting": {"Date": ("Date", "day")}}
    GOAL_OF, LISTS = "sprint", {"sprint": IN_IT, "release": IN_IT, "ticket": NEEDS, "bug": NEEDS}

    def called(self, said):
        m = re.fullmatch(r"#?(?:shop-)?(rd-)?(\d+)", str(said), re.I)
        return m and f"SHOP-{(m.group(1) or '').upper()}{m.group(2)}"

    def is_work(self, said):
        return bool(re.fullmatch(r"SHOP-\d+", self.called(said) or ""))

    def is_ours(self, id):
        return id != 9

    def look(self, said):
        n = int(self.called(said)[5:])
        if n > 12:
            raise tickets.Refused("there's none")
        return n

    def known_by(self, id):
        return {"n": id, "title": f"Title {id}"}

    def id_of(self, entry):
        return f"SHOP-{entry['n']}"

    def holds(self, says):
        return "_" not in says  # an app whose fields know no italics


class Texts(unittest.TestCase):
    def setUp(self):
        self.tool = Shelf()

    def there_and_back(self, kind, text, has, ids, rest, back=None):
        """See what of a text goes where, and what it says once it's together again: the same, or `back`."""
        got, found, left = self.tool.apart(kind, text)
        self.assertEqual(({k: v for k, v in got.items() if v}, found, left), (has, ids, rest))
        self.assertEqual(self.tool.joined(kind, got, found, left), text if back is None else back)

    def test_what_goes_in_a_field(self):
        for kind, text, has, rest in (("ticket", "**Covers:** R1, R2\n**Size:** small", {"Covers": "R1, R2", "Size": "small"}, "## Depends on\n\n- [ ] a key"),
                                      ("meeting", "**Date:** 2027-01-04", {"Date": "2027-01-04"}, "x" + FOOT),
                                      ("sprint", f"**Dates:** {DAYS}\n\n## Goal\n\nOne thing.", {"Dates": DAYS, "Goal": "One thing."}, "## Why\n\nx")):
            self.there_and_back(kind, f"{text}\n\n{rest}", has, [], rest)
        self.there_and_back("bug", "**Size:** small\n\n## How\n\nx", {}, [], "**Size:** small\n\n## How\n\nx")  # that kind has none

    def test_what_says_more_stays(self):
        needs = "\n\n## Depends on\n\n- [ ] a key"
        for kind, text, has in (("ticket", "**Size:** large, since it's three" + needs, {"Size": "large"}), ("ticket", "**Covers:** _R1_" + needs, {}),
                                ("sprint", "**Dates:** 2027-01-04\n\nx", {}), ("sprint", f"**Dates:** {DAYS}, but not on the 8th\n\nx", {}),
                                ("sprint", "**Dates:** 2027-01-04 to 2027-02-30\n\nx", {}), ("sprint", "**Dates:** 2027-01-04 to 2027-01-01\n\nx", {}),
                                ("meeting", "**Date:** 2027-01-04 to 2027-01-05\n\nx", {}), ("sprint", "## Goal\n\nOne.\n\nAnd two.\n\n## Why\n\nx", {}),
                                ("sprint", "## Goal\n\n_One_.\n\n## Why\n\nx", {}), ("sprint", "## Goal\n\nOne.\n\n## Why\n\nx\n\n## Goal\n\nTwo.", {})):
            with self.subTest(text):
                self.there_and_back(kind, text, has, [], text)

    def test_two_that_say_it(self):
        """The first one counts, as wherever relay reads it."""
        soon = "**Date:** soon\n**Date:** 2027-01-04\n\nx"
        self.there_and_back("meeting", soon, {"Date": "2027-01-04"}, [], "**Date:** soon\n\nx", "**Date:** 2027-01-04\n**Date:** soon\n\nx")
        self.assertEqual(self.tool.apart("ticket", "**Size:** small\n**Size:** large\n\nx"), ({"Covers": "", "Size": "small"}, [], "**Size:** large\n\nx"))
        joined = self.tool.joined("ticket", {"Size": "small"}, [], "**Size:** large, since it's three\n\nx")  # somebody has changed the field
        self.assertEqual(tickets.size(joined), "small")
        self.assertTrue(joined.startswith("**Size:** small\n**Size:** large, since it's three\n\nx"), joined)
        for has, text in (({"Dates": DAYS}, f"**Dates:** {DAYS}\n\nx"), ({"Goal": "One."}, "## Goal\n\nOne.\n\n## Why\n\nx")):
            self.assertEqual(self.tool.joined("sprint", has, [], text), text)  # the same, twice: it was cut short between the two
        self.assertEqual(self.tool.joined("sprint", {"Goal": "Another."}, [], "## Goal\n\nOne.\n\nAnd two.\n\n## Why\n\nx"),
                         "## Goal\n\nAnother.\n\nOne.\n\nAnd two.\n\n## Why\n\nx")

    def test_whats_in_it(self):
        whole, why = "**Commit:** abc\n\n## What's in it\n\n- SHOP-3: Title 3\n- SHOP-4: Title 4\n\n## Why\n\nx", "## Why\n\nx"
        self.there_and_back("release", whole.replace("- SHOP-3: Title 3", "- #4: b").replace("- SHOP-4: Title 4", "- 3: a"), {"Commit": "abc"}, [4, 3], why, whole)
        self.there_and_back("release", f"## What's in it\n\n- 3: a{FOOT}", {}, [3], FOOT, f"## What's in it\n\n- SHOP-3: Title 3{FOOT}")
        left = "## What’s in it\n\n- SHOP-RD-1: its design\n- SHOP-99: b\n- SHOP-9: theirs"  # no ticket, none that's there, and none of relay's
        self.there_and_back("sprint", f"{left}\n- 3: a\n\n{why}", {}, [3], f"{left}\n\n{why}", f"{left}\n- SHOP-3: Title 3\n\n{why}")
        self.there_and_back("sprint", f"In short.\n\n## What's in it\n\n- 3: a\n\n{why}", {}, [3], f"In short.\n\n{why}",
                            f"In short.\n\n## What's in it\n\n- SHOP-3: Title 3\n\n{why}")
        self.assertIn("- SHOP-3:\n", self.tool.joined("release", {}, [3], why, exactly=True))
        self.assertEqual(self.tool.apart("sprint", "## What's in it\n\n- 3: a\n- 4: b", stay={4})[1:], ([3], "## What's in it\n\n- 4: b"))
        self.assertIn("- SHOP-4: b\n- SHOP-3: Title 3", self.tool.joined("sprint", {}, [3, 4], "## What's in it\n\n- 4: b"))  # said in one place alone

    def test_a_card_of_the_teams_own(self):
        """relay doesn't know how far it is. It leaves it where it is, and says it twice nowhere."""
        self.assertNotIn("SHOP-9", self.tool.joined("sprint", {}, [3, 9], "## Why\n\nx"))
        self.assertIn("- SHOP-9: Title 9", self.tool.joined("release", {}, [3, 9], "## Why\n\nx"))
        self.assertIn("## Depends on\n\n- SHOP-3\n- SHOP-9", self.tool.joined("bug", {}, [3, 9], "## Why\n\nx"))
        waits = "## Depends on\n\n- SHOP-3\n- SHOP-9"
        self.assertEqual((self.tool.apart("bug", waits)[1:], self.tool.apart("bug", waits, there=[9])[1:]), (([3], "## Depends on\n\n- SHOP-9"), ([3, 9], "")))
        self.assertEqual(self.tool.theirs([3, 9]), [9])

    def test_more_under_a_line(self):
        """Nothing somebody wrote goes without a word: such a line stays, and is a link as well."""
        for kind, text, ids in (("sprint", "## What's in it\n\n- SHOP-3: a\n  - once the logo is there\n\n## Why\n\nx", [3]),
                                ("bug", "## Depends on\n\n- SHOP-3\n  since that has the table\n\n## Why\n\nx", [3])):
            self.there_and_back(kind, text, {}, ids, text)

    def test_what_comes_first(self):
        for given, ids, rest, back in (
                ("- 2 and 3\n- [ ] a key, by the 4th", [2, 3], "- [ ] a key, by the 4th", "- [ ] a key, by the 4th\n- SHOP-2\n- SHOP-3"),
                ("- [ ] #3, for its table\n- [x] #4", [3], "- [x] #4", "- [x] #4\n- SHOP-3"), ("- ticket 2", [2], "", "- SHOP-2"), ("Nothing.", [], "", "Nothing"),
                ("- The table of #3", [], "- The table of #3", None), ("- SHOP-99", [], "- SHOP-99", None), ("- 2 and 99", [], "- 2 and 99", None),
                ("- RD-1, for its answer", [], "- RD-1, for its answer", None), ("- TAD 1 approved", [], "- TAD 1 approved", None), ("- #9", [], "- #9", None)):
            with self.subTest(given):
                got, found, left = self.tool.apart("ticket", f"## How\n\nx\n\n## Depends on\n\n{given}")
                self.assertEqual((found, left), (ids, "## How\n\nx" + (f"\n\n## Depends on\n\n{rest}" if rest else "")))
                self.assertEqual(self.tool.joined("ticket", got, found, left), f"## How\n\nx\n\n## Depends on\n\n{given if back is None else back}")
        self.assertEqual(self.tool.joined("bug", {}, [], "## How\n\nx"), "## How\n\nx")  # a bug isn't asked for it
        self.assertEqual(self.tool.joined("bug", {}, [2], "## How\n\nx" + FOOT), "## How\n\nx\n\n## Depends on\n\n- SHOP-2" + FOOT)
        self.assertEqual(self.tool.joined("bug", {}, [2], "## Depends on\n\nNothing\n\n## How\n\nx"), "## Depends on\n\n- SHOP-2\n\n## How\n\nx")
        twice = "## Depends on\n\n- [ ] a key\n\n## How\n\nx\n\n## Depends on\n\n"  # relay reads the last of two
        self.assertEqual(self.tool.joined("bug", {}, [2], twice + "Nothing"), twice + "- SHOP-2")
        self.assertEqual(self.tool.joined("ticket", {}, [], "## How\n\nx"), "## How\n\nx\n\n## Depends on\n\nNothing")
        self.assertEqual(self.tool.joined("ticket", {}, [], "## How\n\nx", known=False), "## How\n\nx")  # nobody has asked the app yet

    def test_where_it_goes(self):
        """What relay adds goes before the first heading, and never into a block of code."""
        text = "```\n## no heading\n```\n\n## Why\n\nx"
        self.assertEqual(self.tool.joined("sprint", {"Goal": "One."}, [], text), "```\n## no heading\n```\n\n## Goal\n\nOne.\n\n## Why\n\nx")

    def test_any_text(self):
        """Taken apart and put together again it says the same, and the next time nothing changes."""
        rand = random.Random(7)

        def words():
            some = ("it", "stops", "SHOP-3", "14", "**so**", "_so_", "`x`", "2027-01-04", "Size:", "#7", "- 3: x", "RD 1")
            return " ".join(rand.choice(some) for _ in range(rand.randint(1, 5)))

        def text(kind):
            says = ("small", "large, since", "R1", "2027-01-04", DAYS, "", words())
            tops = [f"**{rand.choice(('Covers', 'Size', 'Dates', 'Commit', 'Date', 'Other'))}:** {rand.choice(says)}" for _ in range(rand.randint(0, 3))]
            items = rand.choices(("- 3: a", "- SHOP-4", "- #5: b\n  more", "* **6**: c", "- 99: d", "- RD-1: e", "x", "", "- 7: a\n\n  b", "- 9: f"), k=rand.randint(0, 4))
            needs = rand.choices(("- 3", "Nothing", "- [ ] a key", "- [ ] #4, for it", "- [x] 5", "- RD 1", "- 6 and 7\n  so", words()), k=rand.randint(0, 3))
            parts = (("Goal", words()), ("Goal", words() + "\n\n" + words()), ("What's in it", "\n".join(items)), ("Depends on", "\n".join(needs)), ("Why", words()))
            some = [f"## {name}\n\n{said}" for name, said in rand.sample(parts, rand.randint(0, 4))]
            return "\n\n".join((["\n".join(tops)] if tops else []) + some) + rand.choice(("", FOOT))

        def waits(body):
            """What a text says has to come first."""
            named, numbers = tickets.first(body, "SHOP-0")
            return {n for n in range(1, 100) if tickets.is_named(f"SHOP-{n}", named, numbers)}, tickets.outside(types.SimpleNamespace(body=body, id="SHOP-0"))
        for _ in range(4000):
            kind = rand.choice(("ticket", "sprint", "release", "meeting", "bug"))
            given = text(kind)
            has, ids, rest = self.tool.apart(kind, given)
            whole = self.tool.joined(kind, has, ids, rest)
            again = self.tool.apart(kind, whole)
            self.assertEqual(self.tool.joined(kind, again[0], again[1], again[2]), whole, given)
            self.assertEqual(again[2], self.tool.apart(kind, self.tool.joined(kind, *again))[2], given)
            for what in (tickets.size, tickets.day, tickets.dates):
                self.assertEqual(what(given), what(whole), given)
            self.assertEqual(waits(given), waits(whole), given)
            if kind in ("sprint", "release"):
                numbers = [{self.tool.called(x) or x for x in tickets.listed(y)} for y in (given, whole)]
                self.assertEqual(*numbers, given)
            for name in ("Why", "Goal"):  # which is nobody's but the text's, or in one place
                self.assertEqual(tickets.sections(given).get(name), tickets.sections(whole).get(name), given)
            kept = [{y.strip().lower() for y in x.split("\n") if TOP_RE.fullmatch(y)} for x in (given, whole)]  # the same twice is said once
            self.assertEqual(*kept, given)


if __name__ == "__main__":
    unittest.main()
