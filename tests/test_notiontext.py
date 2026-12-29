#!/usr/bin/env python3
"""relay's texts in Notion (connectors/notiontext.py): what's sent, what comes back, and what a change leaves as it is. notion_gave.json has
what Notion itself gave back in December 2026 for each of some texts of relay's. For any other there's fake_notion.py, which is held against
the same ones, and refuses whatever would read as something else there."""
import glob
import json
import os
import random
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "connectors"), os.path.join(ROOT, "hooks-handlers"), HERE]
import fake_notion  # noqa: E402
import notiontext  # noqa: E402
import richtext  # noqa: E402


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


def there(given):
    """What Notion makes of a page's content."""
    return fake_notion.shown(fake_notion.content(given))


def there_and_back(text):
    """A text as relay reads it once Notion has had it."""
    return notiontext.to_text(there(notiontext.to_notion(text)))


SAMPLES = {os.path.basename(p): read("templates", os.path.basename(p)) for p in glob.glob(os.path.join(ROOT, "templates", "*.md"))}
GAVE = json.loads(read("tests", "notion_gave.json"))


class ThereAndBack(unittest.TestCase):
    def test_what_notion_itself_gave(self):
        """A text comes back as relay said it would, and goes back as it stands there when nothing of it has changed."""
        self.assertGreater(len(GAVE), 30)
        for one in GAVE:
            with self.subTest(one["name"]):
                gave = one["gave"].strip("\n")
                self.assertEqual(notiontext.to_text(gave), notiontext.kept(one["text"]))
                self.assertEqual(there(notiontext.to_notion(one["text"])), gave)
                self.assertEqual(there(gave), gave)
                self.assertEqual(there(notiontext.merged(gave, notiontext.to_text(gave))), gave)

    def test_every_template(self):
        """A text is the same in Notion as in any other app."""
        self.assertGreater(len(SAMPLES), 9)
        for name, text in SAMPLES.items():
            plain = richtext.to_text(richtext.to_html(text))
            self.assertEqual(there_and_back(text), plain, name)
            self.assertEqual(notiontext.kept(text), plain, name)

    def test_what_would_be_something_else_there(self):
        for text in ("It costs $5 and $10.", "Set ${KEY} and $PATH", "A :smile: here, at 10:30:45", "a * b * c and 2*3*4", "snake_case_name and _x_",
                     "~~gone~~ but ~5", "Press <b> or <enter>", "&lt;b&gt; & more", "C:\\new", "a [b](c) and [d]", "An `$x` and `<b>` and ``a`b`` and `</code>`",
                     "1. One", "2) two", "# no\nheading", "+ plus", "> said", "https://example.test/a_b_c?x=1&y=$2", "| a | b |", "- [ ] box with *stars*",
                     "x^2^ and H~2~O", "\\*as it is\\*", "Done! [ask](https://example.test/a)", "<!-- relay: -->", "**Covers:** R1\n**Size:** small",
                     "[a](https://example.test/a_(b))", "- a\n  -\n  - b", "- -\n- - -", "| a |\n|---|\n| - b<br>`+ c` * d |", "---\n\n\\---", "-5% and #14"):
            back = there_and_back(text)
            self.assertEqual(back, notiontext.kept(text), text)
            self.assertEqual(notiontext.kept(back), back, text)

    def test_random_texts(self):
        """Whatever is in it, a text comes back as relay said it would, and once more the same."""
        rand = random.Random(20261229)
        for n in range(400):
            text = a_text(rand)
            back = there_and_back(text)
            self.assertEqual(back, notiontext.kept(text), (n, text))
            self.assertEqual(there_and_back(back), back, (n, text))

    def test_random_changes(self):
        """One text in place of another, and the same once more, on a page that has things of Notion's own too."""
        rand, cut = random.Random(20261230), 0
        for n in range(250):
            parts = notiontext.pieces(a_text(rand))
            for _ in range(rand.randint(0, 3)):
                parts.insert(rand.randint(0, len(parts)), rand.choice(OWN))
            given = there("\n\n".join(parts))
            text = notiontext.to_text(given)
            self.assertEqual(there(notiontext.merged(given, text)), given, n)
            lines = text.split("\n\n")
            lines[rand.randrange(len(lines))] = a_text(rand)
            try:
                sent = notiontext.merged(given, "\n\n".join(lines))
            except ValueError as e:  # the end of a block of Notion's own went with it: that can't be meant
                cut += 1
                self.assertTrue(any(x.startswith(str(e)) for x in lines), (n, str(e)))
                continue
            self.assertEqual(notiontext.to_text(there(sent)), notiontext.to_text(sent), (n, given, lines))
            for one in notiontext.blocks(given) if not any(x.count("```") % 2 for x in lines) else ():  # a piece of code that was cut takes in the rest
                if one.startswith("<") and notiontext.to_text(one) in lines:
                    self.assertIn(one, notiontext.blocks(there(sent)), n)
        self.assertLess(cut, 25)


# Things that relay's texts don't have, or don't say, as Notion gives them.
OWN = ['<callout icon="💡">\nMind the \\*stars\\* in \\$PATH\n\n- [ ] ask\n</callout>', '<span color="red">a\\*b</span> and x\\_y, 5 \\< 6', "<toggle>\nMore\n\n- a <i>b</i> c\n</toggle>",
       '<ul>\n<li color="red">\nin red\n</li>\n<li>\nnot in red\n\n- under it\n</li>\n</ul>', '<h2 color="blue">\nIn blue\n</h2>', '<p color="gray_bg">\ngrey\n</p>',
       '<todo checked="false" color="green">\nin green\n</todo>', "$$\nx^2\n$$", "<p>\non the page\n\nset in\n</p>", "<p />",
       '<columns>\n<column>\nleft\n</column>\n<column>\nright\n</column>\n</columns>']
WORDS = ["plan", "R1", "**bold**", "_slanted_", "`code <b>`", "~~gone~~", "[ask](https://example.test/a?b=1)", "https://example.test/x_y", "$5", "<tag>", "a*b",
         "snake_case", ":x:", "&amp;", "10:30", "\\*", "é", "“so”", "(#14)", "!", "**a _b_**", "`a|b`", "x|y", "$HOME/`x`", "<br>", "2 < 3", "- ", "#1"]


def a_text(rand):
    """Any text at all, of the things a text may have."""
    def line():
        return " ".join(rand.choice(WORDS) for _ in range(rand.randint(1, 7))).strip()

    def block(deep=0):
        kind = rand.randrange(9 if deep < 2 else 4)
        if kind < 3:
            return "\n".join(line() for _ in range(rand.choice((1, 1, 2))))
        if kind == 3:
            return f"{'#' * rand.randint(1, 4)} {line()}"
        if kind in (4, 5):
            mark = rand.choice(("- ", "- [ ] ", "- [x] ", "1. "))
            out = []
            for _ in range(rand.randint(1, 3)):
                out.append(mark + line())
                if rand.random() < 0.3:
                    out += ["   " + x for x in block(2).split("\n")] if rand.random() < 0.3 else ["   - " + line()]
            return "\n".join(out)
        if kind == 6:
            return "```js\n" + "\n".join(rand.choice(("let a = 1;", "", "  <x> $y *z*")) for _ in range(3)) + "\n```"
        if kind == 7:
            rows = ["| " + " | ".join(line().replace("|", "\\|") for _ in range(2)) + " |" for _ in range(3)]
            return "\n".join([rows[0], "|---|---|", *rows[1:]])
        return "\n".join(f"> {x}" for x in block(2).split("\n"))
    return "\n\n".join(block() for _ in range(rand.randint(1, 6)))


class WhatNotionGives(unittest.TestCase):
    """The forms it has for what people do to a text there."""

    def test_what_only_styles_a_text(self):
        for given, text in (
                ('<p color="gray_bg">\nRead <span color="red">this</span>.\n</p>', "Read this."), ('<h2 color="blue">\nThe problem\n</h2>', "## The problem"),
                ('<span discussion-urls="discussion://x/y/z">An hour</span> is enough.', "An hour is enough."),
                ('<ul>\n<li color="blue">\nFirst\n</li>\n<li>\nSecond\n\n- nested\n</li>\n</ul>', "- First\n- Second\n  - nested"),
                ('<ol start="4">\n<li>\nFirst\n</li>\n<li color="red">\nSecond\n</li>\n</ol>', "4. First\n5. Second"),
                ("<ul>\n<li>\n<p />\n\n- under one that's empty\n</li>\n<li>\nb\n</li>\n</ul>", "- - under one that's empty\n- b"),
                ('<todo checked="true" color="green">\nSam: ask\n</todo>', "- [x] Sam: ask"), ("<b>Covers:</b> R1<br /><b>Size:</b> small", "**Covers:** R1\n**Size:** small"),
                ("<i><b>both</b></i> and <u>under</u>", "**_both_** and <u>under</u>"), ("5 \\< 6, a \\* b, x\\_y\\_z, \\:x\\:", "5 < 6, a * b, x_y_z, :x:"),
                ("<code>a \\< b</code> <code><\\\\/code></code>", "`a \\< b` `</code>`"), ("```py\nx = 1\n```", "```py\nx = 1\n```"), ("```txt\nplain\n```", "```\nplain\n```"),
                ("<p />", ""), ("<p>\n  set apart\n</p>", "set apart"), ("[a](<https://example.test/a (1)>)", "[a](https://example.test/a%20(1))"),
                ('<table header-row="true">\n<tr>\n<td>\nWhat\n</td>\n<td></td>\n</tr>\n<tr color="red">\n<td>\n<b>Plan</b>\n</td>\n<td>\n  • Sam<br />  • Nina \\| <code></td>|</code>  • x\n</td>\n</tr>\n</table>',
                 "| What |  |\n|---|---|\n| **Plan** | \\- Sam<br>\\- Nina \\| `</td>\\|` - x |"),
                ('<image source="https://example.test/a.png" color="gray">\nA page\n</image>', "![A page](https://example.test/a.png)"),
                ("> quoted", "> quoted"), ("<quote>\n<p />\n\n- in a list\n</quote>", "> - in a list"), ("- a\n  <p>\n  b\n  </p>\n\n  - c", "- a\n\n  b\n  - c")):
            self.assertEqual(notiontext.to_text(given), text, given)

    def test_who_when_and_where(self):
        for given, text in (
                ('Ask <mention url="user://ab-1/ab@example.test">Nina Shah</mention>.', 'Ask <notion-mention url="user://ab-1"></notion-mention>.'),
                ('See <mention url="https://app.notion.com/p/x1">The design</mention>.', "See [The design](https://app.notion.com/p/x1)."),
                ('<b>Date:</b> <date start="2027-01-04" />', "**Date:** 2027-01-04"),
                ('<b>Dates:</b> <date start="2027-01-04" end="2027-01-15" />', "**Dates:** 2027-01-04 to 2027-01-15"),
                ('at <date start="2027-01-04" start-time="09:30" time-zone="Asia/Karachi" />', "at 2027-01-04 09:30"),
                ('by <mention url="group://g1">Engineering</mention>', "by @Engineering")):
            self.assertEqual(notiontext.to_text(given), text, given)
        self.assertEqual(notiontext.PERSON_RE.findall('<mention url="user://ab-1/ab@example.test">Nina Shah</mention> <mention url="user://ab-2" />'), [("ab-1", "Nina Shah")])

    def test_which_words_somebody_has_commented_on(self):
        ids = [f"{n:08x}-0000-4000-8000-000000000001" for n in range(4)]
        given = f'The <span discussion-urls="discussion://{ids[0]}/{ids[1]}/{ids[2]},discussion://{ids[0]}/{ids[1]}/{ids[3]}">link <b>lasts</b></span> an hour.'
        self.assertEqual(notiontext.talks(given), {(ids[0], ids[1], ids[2]): "link **lasts**", (ids[0], ids[1], ids[3]): "link **lasts**"})
        self.assertEqual(notiontext.talks("The link."), {})
        on = f'<span discussion-urls="discussion://{ids[0]}/{ids[1]}/{ids[2]}">'  # in two pieces, one for each way its words look
        self.assertEqual(notiontext.talks(f"Send <b>the </b><b>{on}first</span></b>{on} link</span> to them."), {(ids[0], ids[1], ids[2]): "first link"})

    def test_what_relays_texts_dont_have_stays_as_it_is(self):
        callout = '<callout icon="💡" color="yellow_bg">\nBe careful.\n\n- [ ] Sam: ask\n</callout>'
        page = '<page url="https://app.notion.com/p/abc">\nNotes\n</page>'
        given = f"First.\n\n{callout}\n\n## Next\n\n{page}\n\n<toggle>\nMore\n\n```js\n</toggle>\n```\n</toggle>\n\n$$\nx^2\n$$\n\nLast."
        text = given.replace(' color="yellow_bg"', "")  # how it looks is no part of the text
        self.assertEqual(notiontext.to_text(given), text)
        self.assertEqual(notiontext.merged(given, text), given)
        self.assertEqual(notiontext.merged(given, text.replace("Be careful", "Mind")), given.replace("Be careful", "Mind"))
        self.assertEqual(notiontext.to_text('- a point\n\n  <callout icon="💡">\n  Be careful.\n  </callout>'), '- a point\n\n  <callout icon="💡">\n  Be careful.\n  </callout>')

    def test_what_notion_says_in_a_block_of_its_own(self):
        """That somebody has commented on some words in it is no part of the text, nor is what anybody is called now, or their email address."""
        for given, text in (('<callout icon="💡">\nThe <span discussion-urls="discussion://a/b/c">link <b>lasts</b></span> an hour\n</callout>', '<callout icon="💡">\nThe link **lasts** an hour\n</callout>'),
                            ('<toggle discussion-urls="discussion://a">\n<span color="red" discussion-urls="discussion://b">a <span discussion-urls="discussion://c">b</span></span> c\n</toggle>',
                             '<toggle>\na b c\n</toggle>'), ('<bookmark source="https://example.test/a">\n<span color="red" discussion-urls="discussion://b">a <span discussion-urls="discussion://c">b</span></span> c\n</bookmark>',
                             '<bookmark source="https://example.test/a">\na b c\n</bookmark>'),
                            ('<toggle>\n<code><span discussion-urls="x"></code> Ask <mention url="user://ab-1/ab@example.test">Nina Shah</mention>\n</toggle>',
                             '<toggle>\n`<span discussion-urls="x">` Ask <notion-mention url="user://ab-1"></notion-mention>\n</toggle>'),
                            ('<image>\n<mention url="user://ab-1/ab@example.test">Nina Shah</mention>\n</image>', '<image>\n<mention url="user://ab-1" />\n</image>')):
            self.assertEqual(notiontext.to_text(given), text)
            self.assertEqual(notiontext.merged(f"Before.\n\n{given}", f"After.\n\n{text}"), f"After.\n\n{given}")

    def test_a_file_has_another_address_each_time(self):
        url = fake_notion.SIGNED + "f1/shot.png"
        for key in ("aa", "bb"):
            self.assertEqual(notiontext.to_text(f"![A shot]({url}?X-Amz-Signature={key}&x-id=GetObject)\n\n<file source=\"{url}?X-Amz-Signature={key}\">\nspec\n</file>"),
                             f"![A shot]({url})\n\n<file source=\"{url}\">\nspec\n</file>")

    def test_the_language_of_a_piece_of_code(self):
        """It takes one it doesn't know for JavaScript."""
        for language, sent in (("", "txt"), ("py", "py"), ("Python", "py"), ("typescript", "ts"), ("sh", "bash"), ("yml", "yaml"), ("nginx", "txt"), ("text", "txt"), ("mermaid", "mermaid")):
            self.assertEqual(notiontext.to_notion(f"```{language}\nx\n```"), f"```{sent}\nx\n```")


class Changing(unittest.TestCase):
    """A new text in place of another touches only what's new in it."""
    THERE = ('<b>Size:</b> small\n\n<h2 color="blue">\nHow\n</h2>\n\nIn the <span discussion-urls="discussion://a">form</span>.\n\n- first\n- <span color="red">second</span>\n- third\n\n'
             '<callout icon="💡">\nBe careful\n</callout>\n\nThe end.')

    def merged(self, old, new):
        return notiontext.merged(self.THERE, notiontext.to_text(self.THERE).replace(old, new))

    def test_only_what_changed(self):
        self.assertEqual(self.merged("The end.", "The end of it."), self.THERE.replace("The end.", "The end of it."))
        self.assertEqual(self.merged("- first", "- the first"), self.THERE.replace("- first", "- the first"))
        self.assertEqual(self.merged("- third\n", "- third\n- fourth\n"), self.THERE.replace("- third\n", "- third\n- fourth\n"))
        self.assertEqual(self.merged("- first\n", ""), self.THERE.replace("- first\n", ""))
        self.assertEqual(self.merged("In the form.", "On $5 plans."), self.THERE.replace('In the <span discussion-urls="discussion://a">form</span>.', '<span discussion-urls="discussion://a">On \\$5 plans</span>.'))

    def test_the_numbers_go_on(self):
        here = '1. <span color="red">one</span>\n2. two\n   - under it\n\n```js\nx\n```\n\n9. nine\n   - under it'
        self.assertEqual(notiontext.merged(here, notiontext.to_text(here).replace("1. one", "1. none\n2. one")),
                         '1. none\n2. <span color="red">one</span>\n3. two\n   - under it\n\n```js\nx\n```\n\n9. nine\n   - under it')
        self.assertEqual(notiontext.merged(here, notiontext.to_text(here).replace("9. nine", "9. eight\n10. nine")),
                         here.replace("9. nine\n   - under it", "9. eight\n10. nine\n    - under it"))
        self.assertEqual(notiontext.merged("9. a\n10. nine\n    - under it", "9. nine\n   - under it"), "9. nine\n   - under it")

    def test_a_list_with_colours(self):
        """It's one tag there, and its points are each its own: what's new goes between them."""
        here = '<ol>\n<li color="red">\none\n</li>\n<li>\ntwo\n\n- under it\n</li>\n</ol>\n\nThe end.'
        self.assertEqual(there(here), here)
        for old, new, then in (("The end.", "The end of it.", here.replace("The end.", "The end of it.")),
                               ("1. one", "1. none\n2. one", here.replace('<li color="red">', '<li>\nnone\n</li>\n<li color="red">')),
                               ("- under it", "- under it all", here.replace("under it", "under it all"))):
            self.assertEqual(there(notiontext.merged(here, notiontext.to_text(here).replace(old, new))), then, new)

    def test_a_paragraph_with_others_set_in_under_it(self):
        here = "Before.\n\n<p>\non the page\n\nset in\n</p>\n\nThe end."
        self.assertEqual(notiontext.to_text(here), "Before.\n\non the page\n\nset in\n\nThe end.")
        self.assertEqual(notiontext.merged(here, "Before it.\n\non the page\n\nset in\n\nThe end."), here.replace("Before.", "Before it."))
        self.assertEqual(notiontext.merged(here, "Before.\n\non the page\n\nThe end."), "Before.\n\non the page\n\nThe end.")

    def test_two_lists_right_under_each_other(self):
        """Which they are there, and nothing in relay's text says so."""
        here = '<ol type="a">\n<li>\none\n</li>\n<li>\ntwo\n</li>\n</ol>\n\n1. a\n2. b\n\n<p />\n\n1. c\n2. d\n\nThe end.'
        for old, new in (("The end.", "The end of it."), ("2. d", "2. e")):
            sent = notiontext.merged(here, notiontext.to_text(here).replace(old, new))
            self.assertIn('<ol type="a" start="2">\n<li>\ntwo\n</li>\n</ol>', sent)
            self.assertIn("\n\n<p />\n\n1. c\n2. ", sent)
            self.assertIn(new, sent)
        here = '1. a\n\n<ol start="1">\n<li color="red">\nb\n</li>\n</ol>'
        self.assertEqual(notiontext.merged(here, notiontext.to_text(here) + "\n\nThe end."), here + "\n\nThe end.")

    def test_a_list_that_begins_with_another_point(self):
        """The first one is taken out, or another goes before it: its numbers begin as in the new text, not where that point stood."""
        for here, new in (("1. a\n2. b\n3. c", "1. b\n2. c"), ("1. a\n2. b\n3. c", "1. c\n2. a\n3. b"), ("First.\n\n1. a\n2. b", "First.\n\n1. b"), ("1. a\n2. b\n\nThen:\n\n1. c\n2. d", "1. b\n\nThen:\n\n1. d"),
                          ("First.\n\n3. a\n4. b", "First.\n\n1. a\n2. b"), ("1. a\n2. b", "2. a\n3. b"), ("1. a\n   1. b\n   2. c\n2. d", "1. a\n   1. c\n2. d"), ("- a\n- b", "1. b\n2. a")):
            self.assertEqual(notiontext.merged(here, new), new)
        here = '1. a\n\n<ol start="2">\n<li color="red">\nb\n</li>\n</ol>'
        self.assertEqual(notiontext.merged(here, "1. b"), '<ol start="1">\n<li color="red">\nb\n</li>\n</ol>')

    def test_a_box_that_was_ticked(self):
        """Nothing else changes: not a date, a group, a colour, nor what stands around it or under it."""
        for here in ('- [ ] <mention url="group://g1">Everybody</mention>: ask, by <date start="2027-01-04" />, <span color="red">all</span> of it\n- [x] done',
                     '<callout icon="💡" color="yellow_bg">\nBe *careful*\n\n- [ ] Sam: ask\n- [x] done\n</callout>', '- [ ] Sam: ask\n  <file source="https://example.test/a.pdf">\n  spec\n  </file>\n- [x] done',
                     '<todo checked="false" color="green">\nSam: ask\n\n- [x] done\n</todo>', "- [ ] ask\n  - [x] done\n    - [x] and this", "- a point\n  - [ ] ask\n  - [x] done",
                     "<quote>\n<p />\n\n<bookmark source=\"https://example.test/a\" />\n\n- [ ] ask\n- [x] done\n</quote>"):
            text, off, on = notiontext.to_text(here), "- [ ] " if "- [ ] " in here else 'checked="false"', "- [x] " if "- [ ] " in here else 'checked="true"'
            self.assertEqual(notiontext.merged(here, text.replace("- [ ] ", "- [x] ", 1)), here.replace(off, on, 1))
            self.assertEqual(notiontext.merged(here, text.replace("- [x] done", "- [ ] done")), here.replace("- [x] done", "- [ ] done"))

    def test_what_changes_in_a_block_of_notions_own(self):
        """It stays that block, wherever it is and whatever is said in it now."""
        callout = '<callout icon="💡">\nBe careful\n\n- [ ] Sam: ask\n</callout>'
        nested = "\n".join("  " + x if x else "" for x in callout.split("\n"))
        for here in (callout, f"One.\n\n{callout}\n\nTwo.", f"- a point\n{nested}\n- another", f"1. a point\n{nested.replace(chr(10) + '  ', chr(10) + '   ').replace('  <callout', '   <callout', 1)}"):
            text = notiontext.to_text(here)
            self.assertEqual(there(notiontext.merged(here, text)), here)
            self.assertEqual(there(notiontext.merged(here, text.replace("Sam: ask", "Nina: ask twice"))), here.replace("Sam: ask", "Nina: ask twice"))
            self.assertEqual(there(notiontext.merged(here, text.replace("💡", "🔥"))), here.replace("💡", "🔥"))
            with self.assertRaisesRegex(ValueError, '^<callout icon="💡">$'):
                notiontext.merged(here, text.replace("</callout>", ""))
        here = "- a *point\n  $$\n  x\n\n  y\n  $$\n\n$$\nz\n\nz\n$$"
        self.assertEqual(there(notiontext.merged(here, notiontext.to_text(here).replace("point", "line"))), here.replace("a *point", "a \\*line"))

    def test_a_remark_on_some_words(self):
        """Notion drops one that's on no words any more, so it stays on them, or on those that are there now instead."""
        on = '<span discussion-urls="discussion://a/b/c">'
        for here, new, sent in (
                (f"The link lasts {on}an hour</span>.", "The link lasts two hours.", f"The link lasts {on}two hours</span>."),
                (f"The link lasts {on}an hour</span>.", "The link lasts.", f"The link {on}lasts</span>."),
                (f"The {on}link</span> lasts an hour.", "The link lasts two hours.", f"The {on}link</span> lasts two hours."),
                (f"It {on}fails</span>.", "Nothing of the sort.", f"{on}Nothing of the sort</span>."),
                (f"The {on}link lasts</span> an hour.", "The link always lasts an hour.", f"The {on}link always lasts</span> an hour."),
                (f"<b>The </b><b>{on}link</span></b><b> lasts</b> an hour", "**The link lasts** for an hour", f"<b>The {on}link</span> lasts</b> for an hour"),
                (f"<b>The {on}link</span> lasts</b> an hour", "**The links last** an hour", f"<b>The {on}links last</span></b> an hour"),
                (f"<b>The </b><b>{on}link</span></b>{on} lasts</span> an hour", "**The link** lasts two hours", f"<b>The {on}link</span></b>{on} lasts</span> two hours"),
                (f"A [{on}short</span> page](https://example.test/a) of it", "A [short page](https://example.test/b) of it all", f"A [{on}short</span> page](https://example.test/b) of it all"),
                (f"- a {on}b</span>\n  - c", "- a b\n  - c d", f"- a {on}b</span>\n  - c d"),
                (f"| a | {on}b</span> |\n| --- | --- |\n| c | d |", "| a | bb |\n|---|---|\n| c | e |", f"| a | {on}bb</span> |\n| --- | --- |\n| c | e |"),
                (f'<table header-row="true">\n<tr>\n<td>\n  •{on} a</span> b\n</td>\n</tr>\n<tr>\n<td>\nc\n</td>\n</tr>\n</table>', "| - a b |\n|---|\n| d |", f"|   • {on}a</span> b |\n| --- |\n| d |"),
                (f'<h2 color="blue">\nThe {on}way</span>\n</h2>', "## The way out", f"## The {on}way</span> out"),
                (f'The <span color="red">red {on}one</span> here</span> x', "The red one here y", f'The <span color="red">red {on}one</span> here</span> y')):
            self.assertEqual(notiontext.merged(here, new), sent)
            self.assertEqual(notiontext.merged(f"First.\n\n{here}\n\nLast.", f"First.\n\n{new}\n\nMore.\n\nLast."), f"First.\n\n{sent}\n\nMore.\n\nLast.")
        here = f"One {on}thing</span> to do.\n\nAnother thing to do.\n\nThe end."
        self.assertEqual(notiontext.merged(here, "Another thing to do now.\n\nThe end.\n\nOne thing to do later."), f"Another thing to do now.\n\nThe end.\n\nOne {on}thing</span> to do later.")

    def test_a_remark_stays_on_its_own_words(self):
        """Whichever others change, and wherever its own are then: a line may be put in a callout, or two paragraphs become one."""
        def on(x, words):
            return f'<span discussion-urls="discussion://p/b/{x}">{words}</span>'
        a, b = on("a", "link"), on("b", "the client")
        here = f"The shop sends the {a} to an address nobody reads, and {b} waits for the link in the mail."
        plain = notiontext.to_text(here)
        for n, word in enumerate(plain.split(" ")):
            if word not in ("link", "client"):
                new = plain.split(" ")
                new[n] = "another"
                sent = notiontext.merged(here, " ".join(new))
                self.assertTrue(f"{a} " in sent and (b in sent or on("b", "another client") in sent), (word, sent))
        hour, once = on("a", "an hour"), on("b", "once")
        gap, one, two = on("c", "the gap"), on("a", "a mail"), on("b", "a log")
        for here, new, sent in (
                (f"The link lasts {hour}.\n\nIt works {once}.", "The link lasts an hour. It works once.", f"The link lasts {hour}. It works {once}."),
                (f"The link lasts {hour}, and it works {once}.", "The link lasts an hour.\n\nIt works once.", f"The link lasts {hour}.\n\nIt works {once}."),
                (f"- Send {one}\n- Write {two}", "- Once it's paid:\n  - Send a mail\n  - Write a log", f"- Once it's paid:\n  - Send {one}\n  - Write {two}"),
                (f"- Once it's paid:\n  - Send {one}\n  - Write {two}", "- Send a mail\n- Write a log", f"- Send {one}\n- Write {two}"),
                (f"- Sam: {one}\n- Nina: {two}", "| Who | What |\n|---|---|\n| Sam | a mail |\n| Nina | a log |", f"| Who | What |\n| --- | --- |\n| Sam | {one} |\n| Nina | {two} |"),
                (f'<callout icon="x">\nMind {gap}\n\n- one\n</callout>\n\nThe end.', '<callout icon="x">\n- one\n</callout>\n\nMind the gap\n\nThe end.', f'<callout icon="x">\n- one\n</callout>\n\nMind {gap}\n\nThe end.'),
                (f'<callout icon="x">\nWords\n</callout>\n\nMind {gap}\n\nThe end.', '<callout icon="x">\nWords\n\nMind the gap\n</callout>\n\nThe end.', f'<callout icon="x">\nWords\n\nMind {gap}\n</callout>\n\nThe end.')):
            self.assertEqual(notiontext.merged(here, new), sent)
            self.assertEqual(notiontext.unsaid(here, sent), [])
        here = f"The link lasts {hour}.\n\nMind {gap}."
        self.assertEqual(notiontext.unsaid(here, notiontext.merged(here, "Mind the gap.")), ["discussion://p/b/a"])

    def test_lines_that_say_nearly_the_same(self):
        """As a list of checks has them, or a table. What somebody says of one is never put on another, or the next one to read it changes that too:
        it stays in its line, on what stands there now, and it's gone once its line is."""
        def on(words):
            return f'<span discussion-urls="discussion://p/b/a">{words}</span>'
        head, wide = "| Who | Sees |\n| --- | --- |\n", "| Who | Sees | How |\n| --- | --- | --- |\n"
        for here, new, sent in (
                (f"- Ask Sam for the {on('link')}\n- Ask Nina for the link", "- Ask Sam for the address\n- Ask Nina for the link", f"- Ask Sam for the {on('address')}\n- Ask Nina for the link"),
                (f"- Ask Sam for the {on('link')}", "- Ask Nina for the link\n- Ask Sam for the address", f"- Ask Nina for the link\n- Ask Sam for the {on('address')}"),
                (f"{head}| Admin | orders for {on('30 days')} |\n| Client | orders for 30 days |", f"{head}| Admin | orders for 90 days |\n| Client | orders for 30 days |",
                 f"{head}| Admin | orders for {on('90 days')} |\n| Client | orders for 30 days |"),
                (f'- <mention url="user://a1/n@example.test">Nina</mention>: ask for {on("the link")}\n- <mention url="user://b2/s@example.test">Sam</mention>: ask for the link',
                 '- <notion-mention url="user://b2"></notion-mention>: ask for the link\n- <notion-mention url="user://a1"></notion-mention>: ask for a list',
                 f'- <mention url="user://b2/s@example.test">Sam</mention>: ask for the link\n- <mention url="user://a1/n@example.test">Nina</mention>: ask for {on("a list")}'),
                (f"<table header-row=\"true\">\n<tr>\n<td>\nWho\n</td>\n<td>\nWhat\n</td>\n</tr>\n<tr>\n<td>\nAdmin\n</td>\n<td>\n  • {on('30 days')}\n</td>\n</tr>\n<tr>\n<td>\nClient\n</td>\n<td>\n30 days\n</td>\n</tr>\n</table>",
                 "| Who | What |\n| --- | --- |\n| Client | 30 days |\n| Admin | - an hour |", f"| Who | What |\n| --- | --- |\n| Client | 30 days |\n| Admin |   • {on('an hour')} |"),
                (f"{wide}| Admin | {on('30 days')} | by mail |", f"{wide}| Admin | two hours and a half | by mail |", f"{wide}| Admin | {on('two hours and a half')} | by mail |"),
                (f"{head}| Admin | {on('30 days')} |\n| Client | an hour |", f"{head}| Guest | 30 days |\n| Client | 30 days |\n| Admin | two hours |", f"{head}| Guest | 30 days |\n| Client | 30 days |\n| Admin | {on('two hours')} |"),
                (f"1. Write a log\n2. Send {on('a mail')} to Sam", "1. Send two mails to Sam", f"1. Send {on('two mails')} to Sam"),
                (f"1. Write a log\n2. {on('Send')} a mail to Sam", "1. Write a mail to Sam", f"1. {on('Write')} a mail to Sam"),
                (f"The admin can delete an {on('order')} for a week.\n\nThe client can delete an order for a day.", "The client can delete an order for a day.\n\nThe admin can delete an invoice for a week.",
                 f"The client can delete an order for a day.\n\nThe admin can delete an {on('invoice')} for a week."),
                (f"Send the invoice to the client.\n\nSend {on('the invoice')} to the owner.", "Send the invoice to the client. Send the invoice to the owner.", f"Send the invoice to the client. Send {on('the invoice')} to the owner."),
                (f"The user picks a size. {on('The price changes')}.", "The price changes when the user picks a size.", f"{on('The price changes')} when the user picks a size."),
                (f"The report lists each order with its price, {on('its date')} and the shop it came from.", "Each order is in the report with its date, the shop it came from and its price.",
                 f"Each order is in the report with its {on('date')}, the shop it came from and its price."),
                (f"- Ask the tester for {on('an hour')}\n- Ask the editor for an hour", "- Ask the buyer for an hour\n- Ask the editor for an hour", f"- Ask the buyer for {on('an hour')}\n- Ask the editor for an hour"),
                (f"The link lasts {on('an hour')}.", "The link lasts two hours!", f"The link lasts {on('two hours')}!"),
                (f"It {on('fails')}.", "It shows a page that says it isn't there any more.", f"It {on('shows a page that')} says it isn't there any more."),
                (f"We keep the table until the release is out, and drop it in the next {on('release')}.", "We keep the table until the release is out.\n\nWe drop it in the next release.",
                 f"We keep the table until the release is out.\n\nWe drop it in the next {on('release')}.")):
            self.assertEqual(notiontext.merged(here, new), sent)
        for here, new in ((f"- Send the {on('mail')} to Sam\n- Send the mail to Nina", "- Send the mail to Nina"), (f"{head}| Admin | {on('30 days')} |\n| Client | an hour |", f"{head}| Client | 30 days |"),
                          (f"{wide}| Admin | {on('30 days')} | by mail |", f"{wide}| Admin |  | by mail |"), (f"- Send {on('the first mail')} today\n- Send the second mail today", "- Send the second mail today or tomorrow"), (f"- Ask the client to pay by {on('card')}\n- The end", "- Write a mail to the owner\n- The end"),
                          (f"The user {on('opens')} the page, picks a price, and the shop keeps it.", "Picks a price, and the shop keeps it."),
                          (f"1. The buyer sees orders for {on('an hour')}\n2. The admin sees orders for 30 days\n3. The nurse sees orders for an hour",
                           "1. The admin sees orders for 30 days\n2. The nurse sees orders for an hour\n3. The guest sees orders for an hour"),
                          (f"{head}| Admin | a key |\n| Seller | {on('an hour')} |", f"{head}| Admin | a key |\n| Guest | a key |")):
            sent = notiontext.merged(here, new)
            self.assertEqual((notiontext.to_text(sent), notiontext.unsaid(here, sent)), (notiontext.kept(new), ["discussion://p/b/a"]))

    def test_a_long_page_takes_no_time(self):
        rows = [f"| {n} | the price of the order, in the list of the shop, by <date start=\"2027-01-04\" /> | {n * 7} |" for n in range(200)]
        here = "\n".join(["| a | b | c |", "| --- | --- | --- |", *rows]).replace("price", '<span discussion-urls="discussion://p/b/d">price</span>', 1)
        began = time.process_time()
        self.assertIn("another", notiontext.merged(here, notiontext.to_text(here).replace("| 777 |", "| another |")))
        self.assertLess(time.process_time() - began, 20)

    def test_a_name_that_goes_on_after_a_dash(self):
        """<synced-block-reference> isn't <synced-block>, nor does the one end where the other does."""
        here = ('<synced-block-reference url="https://app.notion.com/p/x#1" notice="n">\nDefinition of done.\n</synced-block-reference>\n\n## Next\n\n<meeting-notes view-url="x">\nCall\n'
                '<meeting-notes-section-notes>\nWe *spoke*\n</meeting-notes-section-notes>\n</meeting-notes>\n\n- [ ] ask')
        self.assertEqual(notiontext.to_text(here), here)
        self.assertEqual(notiontext.merged(here, here.replace("- [ ] ask", "- [x] ask").replace("of done", "of *done*")), here.replace("- [ ] ask", "- [x] ask").replace("of done", "of <i>done</i>"))

    def test_two_blocks_that_say_the_same(self):
        """Each keeps its own looks, whatever changes between them."""
        red, blue = (f'<callout icon="x" color="{colour}">\nMind the gap\n</callout>' for colour in ("red", "blue"))
        here = f"First.\n\n{red}\n\nSecond.\n\n{blue}\n\nThird."
        for old, new in (("Second.", "And then."), ("Third.", "The end."), ("First.\n\n", "")):
            self.assertEqual(notiontext.merged(here, notiontext.to_text(here).replace(old, new)), here.replace(old, new))
        here = "\n".join(f"- {word} one\n  " + block.replace("\n", "\n  ") for word, block in (("the first", red), ("the second", blue)))
        self.assertEqual(notiontext.merged(here, notiontext.to_text(here).replace(" one", "")).replace("\n\n", "\n"), here.replace(" one", ""))
        here = '<todo checked="false" color="red">\nask\n</todo>\n\n<todo checked="true" color="blue">\nask\n</todo>'
        self.assertEqual(notiontext.merged(here, "- [x] ask\n- [ ] ask"), "\n\n".join(reversed(here.split("\n\n"))))

    def test_an_empty_line_stays(self):
        here = "a b c\n\n<p />\n\nd e f\n\n<p />\n\n<p />\n\n- g"
        for old, new in (("a b c", "a b"), ("a b c", "x y"), ("d e f", "d e"), ("- g", "- h")):
            self.assertEqual(notiontext.merged(here, notiontext.to_text(here).replace(old, new)), here.replace(old, new))

    def test_a_colour_goes_along(self):
        """Also when its paragraph changes and stands somewhere else then."""
        red = 'Mind the <span color="red">red one</span> here.'
        self.assertEqual(notiontext.merged(f"{red}\n\nOne two three.\n\nThe end.", "One two three.\n\nThe end.\n\nAlways mind the red one here."), f"One two three.\n\nThe end.\n\nAlways mind {red[5:]}")

    def test_a_colour_or_a_date_among_words_with_a_mark(self):
        """Notion gives those in pieces, one for each way they look."""
        a, b, day = '<span color="red">first</span>', '<span color="blue">third</span>', '<date start="2027-01-04" />'
        for here, old, new, sent in (
                (f"Send <b>the </b><b>{a}</b><b> link</b> to them.", "to them", "to all", f"Send <b>the {a} link</b> to all."),
                (f"Send <b>the </b><b>{a}</b><b> link</b> to them.", "link", "page", f"Send <b>the {a} page</b> to them."),
                (f"See [the ](https://example.test/a)[{b}](https://example.test/a)[ page](https://example.test/a) there.", "there", "here", f"See [the {b} page](https://example.test/a) here."),
                (f"See [the ](https://example.test/a)[{b}](https://example.test/a)[ page](https://example.test/a) there.", "page", "one", f"See [the {b} one](https://example.test/a) there."),
                (f"| Sam | <b>by </b><b>{day}</b> |\n| --- | --- |\n| Nina | an hour |", "Nina", "Omar", f"| Sam | <b>by {day}</b> |\n| --- | --- |\n| Omar | an hour |"),
                ("See [one](https://example.test/a)[two](https://example.test/b) there.", "there", "here", "See [one](https://example.test/a)[two](https://example.test/b) here.")):
            text = notiontext.to_text(here)
            self.assertEqual(text.count(old), 1, text)
            self.assertEqual(notiontext.merged(here, text.replace(old, new)), sent)

    def test_a_tag_that_is_only_said(self):
        """In a piece of code it begins no block, and ends none."""
        here = "<callout icon=\"x\">\nEnd it with\n\n<code></callout></code>\n\nand no other\n</callout>\n\nThe end."
        self.assertEqual(notiontext.to_text(here), "<callout icon=\"x\">\nEnd it with\n\n`</callout>`\n\nand no other\n</callout>\n\nThe end.")
        self.assertEqual(notiontext.merged(here, notiontext.to_text(here).replace("The end", "An end")), here.replace("The end", "An end"))
        for here in ('<callout icon="x">\nEnd it with \\</callout>\n\nand no other\n</callout>\n\nThe end.', '<callout icon="x">\n\\<callout icon="y"> begins one, and no other does\n</callout>\n\nThe end.',
                     '\\<callout icon="y"> begins no other,\n\n<callout icon="x">\n- \\</callout>\n- ends it\n</callout>\n\nand \\</callout>\n\nThe end.', '<toggle>\nLike this\n\n```html\n<toggle>\nno other\n</toggle>\n```\n</toggle>\n\nThe end.'):
            self.assertEqual(notiontext.to_text(here), here)
            for old, new in (("The end", "An end"), ("no other", "none")):
                self.assertEqual(notiontext.merged(here, here.replace(old, new)), here.replace(old, new))
        self.assertEqual(notiontext.to_text("\\<callout> begins one, and it ends with \\</callout>"), "<callout> begins one, and it ends with </callout>")

    def test_a_quote_with_a_block_of_notions_own(self):
        """It's all Notion's then, and stays a quote."""
        here = "<quote>\nHe said\n\n<callout icon=\"x\">\nMind the *gap*\n</callout>\n</quote>"
        self.assertEqual(notiontext.to_text(here), here.replace("*gap*", "\\*gap\\*"))

    def test_how_a_block_looks_is_no_part_of_it(self):
        for here in ('<callout icon="💡" color="red">\na\n</callout>', '<columns>\n<column ratio="50">\na\n</column>\n</columns>', '<file source="https://example.test/a.pdf" color="red">\na\n</file>'):
            text = notiontext.to_text(here)
            self.assertNotRegex(text, "color|ratio")
            self.assertEqual(there(notiontext.merged(here, text)), here)
            self.assertEqual(there(notiontext.merged(here, text.replace("\na\n", "\nb\n"))), here.replace("\na\n", "\nb\n"))

    def test_what_a_line_says_that_was_ticked_off(self):
        """The date stays one, and the rest what it was."""
        here = '- [ ] <mention url="group://g1">Everybody</mention>: say <span color="red">thanks</span>, by <date start="2026-12-02" />'
        text = notiontext.to_text(here)
        self.assertEqual(notiontext.merged(here, text.replace("[ ]", "[x]") + " (done 2026-12-03)"), here.replace("[ ]", "[x]") + " (done 2026-12-03)")

    def test_a_tag_in_a_piece_of_code(self):
        here = '<toggle>\nMore\n</toggle>\n\nBefore.'
        text = notiontext.to_text(here).replace("Before.", "```html\n<toggle>\n```\n\nA `<toggle>` and\n\n<toggle> is a tag")
        self.assertEqual(notiontext.merged(here, text), here.replace("Before.", "```html\n<toggle>\n```\n\nA <code><toggle></code> and\n\n\\<toggle> is a tag"))

    def test_whats_in_a_callout_is_relays_own_text(self):
        """What costs $5 is no formula there either, and what was said of some words stays on them."""
        on = '<span discussion-urls="discussion://a/b/c">'
        here = f'Before.\n\n<callout icon="💡">\n<p />\n\n- It costs {on}\\$5</span> \\<b\n- <b>two</b>\n\n<toggle>\nMore\n\n1. one\n</toggle>\n</callout>'
        text = 'Before.\n\n<callout icon="💡">\n<p />\n\n- It costs $5 <b\n- **two**\n\n<toggle>\nMore\n\n1. one\n</toggle>\n</callout>'
        self.assertEqual((there(here), notiontext.to_text(here)), (here, text))
        self.assertEqual(notiontext.merged(here, text.replace("- **two**", "- **two** or $7, $8\n- [ ] three").replace("1. one", "1. one\n2. **two**")),
                         here.replace("- <b>two</b>", "- <b>two</b> or \\$7, \\$8\n\n- [ ] three").replace("1. one", "1. one\n2. <b>two</b>"))
        self.assertEqual(notiontext.merged(here, text.replace("costs $5", "costs $6")), here.replace("\\$5</span>", "\\$6</span>"))
        out = notiontext.merged(here, 'Before.\n\n<toggle>\nMore\n\n1. one\n</toggle>\n\n<callout icon="💡">\nIn it: $5\n\n<callout icon="🔥">\nNew, _too_\n</callout>\n</callout>')
        self.assertEqual(there(out), f'Before.\n\n<toggle>\nMore\n\n1. one\n</toggle>\n\n<callout icon="💡">\nIn it: {on}\\$5</span>\n\n<callout icon="🔥">\nNew, <i>too</i>\n</callout>\n</callout>')

    def test_an_equation_with_an_empty_line(self):
        here = "$$\nx\n\ny\n$$\n\nThe end."
        self.assertEqual(notiontext.to_text(here), here)
        self.assertEqual(notiontext.merged(here, here.replace("The end.", "The end of it.")), here.replace("The end.", "The end of it."))

    def test_a_sign_of_a_regex(self):
        here = "The day is `^\\d{4}$` <span color=\"red\">in red</span>\n\n- `\\1. x`\n\nThe end."
        self.assertEqual(notiontext.merged(here, notiontext.to_text(here).replace("The end.", "`\\g<0>`")), here.replace("The end.", "<code>\\g<0></code>"))

    def test_one_that_moved(self):
        blocks = notiontext.to_text(self.THERE).split("\n\n")
        new = notiontext.merged(self.THERE, "\n\n".join([blocks[-2], *blocks[:-2], blocks[-1]]))
        self.assertTrue(new.startswith('<callout icon="💡">\nBe careful\n</callout>\n\n'), new)
        self.assertEqual(new.count("callout icon"), 1)
        self.assertIn('<h2 color="blue">', new)
        new = self.merged("- first\n- second\n- third", "- third\n- second\n- first")
        self.assertIn('- third\n- <span color="red">second</span>\n- first\n', new)

    def test_two_that_say_the_same(self):
        here = '- same\n- <span color="red">same</span>\n- other\n- same'
        self.assertEqual(notiontext.merged(here, "- same\n- same\n- other\n- same\n- same"), here + "\n- same")

    def test_one_that_relay_would_write_otherwise(self):
        """It's the same one all the same, and stays as it is."""
        here = "```cl\n(+ 1 2)\n```\n\nBefore.\n\n<b>a</b><b>b</b> and <i>_</i>"
        self.assertEqual(notiontext.kept("```cl\n(+ 1 2)\n```"), "```\n(+ 1 2)\n```")
        self.assertEqual(notiontext.merged(here, notiontext.to_text(here).replace("Before", "After")), here.replace("Before", "After"))

    def test_a_file_goes_back_with_its_key(self):
        url = fake_notion.SIGNED + "f1/shot.png"
        here = f"Before.\n\n![A shot]({url}?X-Amz-Signature=aa&x-id=GetObject)"
        self.assertEqual(notiontext.merged(here, f"After.\n\n![A shot]({url})"), here.replace("Before", "After"))
        self.assertEqual(notiontext.merged(here, f"Before.\n\n![The form]({url})"), here.replace("A shot", "The form"))

    def test_a_tag_that_was_only_typed(self):
        """What isn't on the page already is words."""
        self.assertEqual(notiontext.merged("One.", "One.\n\n<callout>\nx\n</callout>"), "One.\n\n\\<callout><br />x<br />\\</callout>")

    def test_what_it_will_say_then(self):
        text = notiontext.to_text(self.THERE).replace("The end.", "| a | b |\n|:--|---|\n| 1 | *x* |")
        self.assertEqual(notiontext.to_text(notiontext.merged(self.THERE, text)), text.replace("|:--|---|", "|---|---|").replace("*x*", "_x_"))


if __name__ == "__main__":
    unittest.main()
