#!/usr/bin/env python3
"""relay's texts for an app that keeps them as HTML (connectors/richtext.py): what's written there is read back the same, also once
somebody has opened it in the app's editor and saved it, since an approval is for exactly one text."""
import glob
import os
import random
import re
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "connectors"), os.path.join(ROOT, "hooks-handlers")]
import richtext  # noqa: E402
from richtext import merged, to_html, to_text  # noqa: E402

KEEP = {"image-component": (richtext.BLOCK, "src"), "mention-component": (richtext.INLINE, "entity_identifier")}


def sample(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read().strip()


class RoundTrip(unittest.TestCase):
    def stays(self, text):
        self.assertEqual(to_text(to_html(text, KEEP), KEEP), text)

    def test_every_template(self):
        found = glob.glob(os.path.join(ROOT, "templates", "*.md"))
        self.assertGreater(len(found), 5)
        for path in found:
            with open(path, encoding="utf-8") as f:
                self.stays(f.read().strip())

    def test_everything_through_a_real_editor(self):
        """tests/editor_sample.md, written to a real Plane, opened in its editor, changed and changed back: what it saved."""
        text = sample("editor_sample.md")
        self.stays(text)
        saved = re.sub(r">\n<", "><", sample("editor_sample.html"))
        self.assertIn("editor-paragraph-block", saved)
        self.assertEqual(to_text(saved, KEEP), text)

    def test_what_relay_reads_in_a_text(self):
        for text in (
                "**Covers:** R1, R2\n**Size:** small\n\n## What and why\n\nx",
                "- [ ] Product owner: ask, by 2027-01-08\n- [x] done (done 2027-01-04)",
                "- SHOP-14: people can log in again",
                "### R1. Ask\n\n- Given <a>, when b, then c.",
                "x\n\n---\n_Product owner, with relay_",
                "**Engineering owner to Product owner:** see SHOP-14\n\n<!-- relay:returned -->",
                "**Engineering owner:** coding plan approved 2027-01-04\n\n1. The page.\n\n```\na\n\n  b\n```",
                "1. one\n2. two",
                "- one\n  - two\n    - [ ] three\n\n    four",
                "| a | b |\n|---|---|\n| 1 \\| 2 | `x` |",
                "> a\n>\n> b",
                "snake_case, 2 * 3 * 4, <b> & 5 < 6, a~b, C:\\new",
                "https://example.test/a_b?c=1&d=2, and [there](https://example.test/x_y)",
                "Line one\nline two"):
            self.stays(text)

    def test_other_ways_to_say_the_same(self):
        for text, same in (
                ("* a\n* b", "- a\n- b"),
                ("+ a", "- a"),
                ("*a* __b__", "_a_ __b__"),
                ("- a\n\n- b", "- a\n- b"),
                ("# a #", "# a"),
                ("***", "---"),
                ("~~~\nx\n~~~", "```\nx\n```"),
                ("a  \nb", "a\nb"),
                ("a<br>b", "a\nb"),
                ("- [X] a", "- [x] a"),
                ("- [] a", "- [ ] a"),
                ("1) a\n2) b", "1. a\n2. b"),
                ("a\n- b", "a\n\n- b"),
                ("<https://a.test>", "https://a.test"),
                ("**a**\r\nb", "**a**\nb"),
                ("a\n\n\n\nb", "a\n\nb"),
                ("- a\n b", "- a\n  b"),
                ("Run:\n\n    npm i\n      x\n\nThen", "Run:\n\n```\nnpm i\n  x\n```\n\nThen"),
                ("| a |\n|:-:|\n| b |", "| a |\n|---|\n| b |"),
                ("| a |\n|---|\n| b | c |", "| a |  |\n|---|---|\n| b | c |"),  # a row with more than its heading loses nothing
                ("| a | b |\n|---|---|\n| `x | y` | `z \\| w` |", "| a | b |\n|---|---|\n| `x \\| y` | `z \\| w` |"),
                ("Like so:\n| a |\n|---|\n| b |", "Like so:\n\n| a |\n|---|\n| b |"),
                ("| a |\n|---|\n- b | c", "| a |\n|---|\n\n- b | c")):
            self.assertEqual(to_text(to_html(text)), same, text)
            self.stays(same)

    def test_an_editor_would_put_it_right_by_itself(self):
        """What such editors don't allow isn't written there, since they change it as soon as somebody opens it: another mark on
        code, a picture in a paragraph or a heading, and a point that starts with anything but a paragraph."""
        for text, html, back in (
                ("**Use `x` now**", None, "**Use** `x` **now**"),
                ("_see `x`_", None, "_see_ `x`"),
                ("- **`a.py`**: b", None, "- `a.py`: b"),
                ("In [`a.py`](https://a.test).", '<p>In <a href="https://a.test">a.py</a>.</p>', "In [a.py](https://a.test)."),
                ("![a](https://a.test/1)\n![b](https://a.test/2)",
                 '<img src="https://a.test/1" alt="a"><img src="https://a.test/2" alt="b">',
                 "![a](https://a.test/1)\n\n![b](https://a.test/2)"),
                ("Look: ![a](https://a.test/1) there", None, "Look:\n\n![a](https://a.test/1)\n\nthere"),
                ("**![a](https://a.test/1)**", '<img src="https://a.test/1" alt="a">', "![a](https://a.test/1)"),
                ("[![CI](https://a.test/b.svg)](https://a.test/ci)", None, "![CI](https://a.test/b.svg)\n\n[CI](https://a.test/ci)"),
                ("## A ![b](https://a.test/1)", '<h2>A</h2><img src="https://a.test/1" alt="b">', "## A\n\n![b](https://a.test/1)"),
                ("- ![b](https://a.test/1)", '<ul><li><p></p><img src="https://a.test/1" alt="b"></li></ul>', "- ![b](https://a.test/1)"),
                ("- ## A", "<ul><li><p></p><h2>A</h2></li></ul>", "- ## A"),
                ("1. ```\n   x\n   ```", "<ol><li><p></p><pre><code>x</code></pre></li></ol>", "1. ```\n   x\n   ```")):
            if html:
                self.assertEqual(to_html(text), html)
            self.assertEqual(to_text(to_html(text)), back)
            self.stays(back)

    def test_what_an_editor_makes_of_it(self):
        """However an app writes one content, it's one text."""
        task = '<ul data-type="taskList"><li data-checked="true"><label><input checked></label><div><p>a</p><ul><li>b</li></ul></div></li></ul>'
        for html, text in (
                ("<p><em><strong>x</strong></em></p>", "**_x_**"),
                ("<p><strong><em>x</em></strong></p>", "**_x_**"),
                ("<p><b>a </b>b</p>", "**a** b"),
                ("<p>a<strong> </strong>b</p>", "a b"),
                ("<p>a&nbsp; b</p>", "a b"),
                ("<p><strong>Use </strong><code>x</code><strong> now</strong></p>", "**Use** `x` **now**"),
                ("<p><strong>Use <code>x</code> now</strong></p>", "**Use** `x` **now**"),
                ("<p></p><p>a</p><p> </p><p></p>", "a"),
                ("a", "a"),
                (None, ""),
                ("<p></p>", ""),
                ("<div><p>a</p></div>", "a"),
                ("<ul><li>a</li></ul>", "- a"),
                ("<ul><li><p>a</p></li><li><p></p></li><li><p>b</p></li></ul>", "- a\n- b"),
                ("<ol><li><p>a</p></li><li><p></p></li><li><p>b</p></li></ol>", "1. a\n2. b"),
                ("<p>a <u>b</u> <mark style='x'>c</mark></p>", "a <u>b</u> c"),
                ("<p>un<em>believ</em>able 这是<em>斜体</em>字</p>", "un<em>believ</em>able 这是<em>斜体</em>字"),  # no sign can say that
                ("<p>\u26a0\ufe0f a</p>", "\u26a0 a"),  # which an editor makes of it as somebody types
                ("<p>Look: <img src='https://a.test/1' alt='b'></p>", "Look:\n\n![b](https://a.test/1)"),
                ('<p><a href="https://a.test">https://a.test</a></p>', "https://a.test"),
                ("<p>https://a.test</p>", "https://a.test"),
                ("<p><strong>see https://a.test/b_c</strong></p>", "**see https://a.test/b_c**"),
                ('<div data-type="horizontalRule"><div></div></div>', "---"),
                ("<p>see <code>relay:returned</code></p>", "see `relay:returned`"),
                (task, "- [x] a\n  - b")):
            self.assertEqual(to_text(html), text, html)
            self.stays(text)

    def test_what_a_table_holds(self):
        def cell(html):
            return to_text(f"<table><tbody><tr><th><p>A</p></th></tr><tr><td>{html}</td></tr></tbody></table>").split("\n")[-1]
        for html, text in (
                ("<p>- 5%</p>", "| - 5% |"),
                ("<p>-</p>", "| - |"),
                ("<p>a</p><p>b</p>", "| a<br>b |"),
                ("<ul><li><p>a</p></li></ul>", "| <br>- a |"),
                ("<ul><li><p>a</p></li><li><p>b</p></li></ul>", "| - a<br>- b |"),
                ('<ul data-type="taskList"><li data-checked="true"><div><p>a</p></div></li></ul>', "| <br>- [x] a |"),
                ("<pre><code>a\n\n| b</code></pre>", "| ```<br>a<br><br>\\| b<br>``` |"),
                ("<p>- a<br>- b</p>", "| \\- a<br>\\- b |")):
            self.assertEqual(cell(html), text)
            self.stays(f"| A |\n|---|\n{text}")
        self.assertEqual(to_text("<table><tr><td><p>a</p></td><td></td></tr></table>"), "| a |  |\n|---|---|")
        merged = ('<table><tr><th colspan="2"><p>Prices</p></th></tr><tr><td rowspan="2"><p>S</p></td><td><p>10</p></td></tr>'
                  "<tr><td><p>20</p></td></tr></table>")
        self.assertEqual(to_text(merged), "| Prices |  |\n|---|---|\n| S | 10 |\n|  | 20 |")  # each stays in its own column
        self.assertEqual(to_text("<table><tr><th><p>A</p></th><th><p>B</p></th><th><p>C</p></th></tr>"
                                 '<tr><td colspan="2"><p>S</p></td><td><p>10</p></td></tr></table>'),
                         "| A | B | C |\n|---|---|---|\n| S |  | 10 |")

    def test_where_a_cell_ends(self):
        def cells(row, head="| A | B |"):
            return to_text(to_html(f"{head}\n{re.sub('[^|]+', '---', head)}\n{row}")).split("\n")[2]
        self.assertEqual(cells("| Ctrl+` | runs `toggleTerminal` |"), "| Ctrl+` | runs `toggleTerminal` |")  # a sign, and no code
        self.assertEqual(cells("| name | `string | null` |"), "| name | `string \\| null` |")
        self.assertEqual(cells("| name | `string \\| null` |"), "| name | `string \\| null` |")
        self.assertEqual(cells("| name | `string | null` | the name people see |", "| A | B | C |"), "| name | `string \\| null` | the name people see |")
        self.assertIn("four", cells("| one | two | three | four |"))  # one too many is still there

    def test_a_link_after_an_exclamation_mark(self):
        for text in ("Done!", "\\!", "Done! "):
            html = f'<p>{text}<a href="https://a.test/x">the page</a></p>'
            self.stays(to_text(html))
            self.assertNotIn("<img", to_html(to_text(html)))

    def test_code_in_a_quote_ends_with_it(self):
        text = "> ```\n> a\n> ```\n\n```make\nall:\n\tnpm i\n```"
        self.stays(text)
        self.assertIn("\tnpm i", to_html(text))
        self.assertIn("\tnpm i", to_html("> ```\n> a\n\n```make\nall:\n\tnpm i\n```"))  # nobody closed the first
        self.assertIn("a\tb", to_html("> ```\n> a\tb\n> ```"))
        self.assertIn("<li><p>b</p></li>", to_html("> ```\n> a\n> ```\n> -\tb"))  # and what follows it in the quote is a list

    def test_code_is_as_it_was(self):
        for text in ("```make\nall:\n\tnpm i\n\t\tx\n```", "- a\n\n  ```\n  x:\n  \ty\n  ```", "```\n    a\n  b\n```", "````\n```\nx\n```\n````"):
            self.stays(text)
        self.assertIn("all:<br>\tnpm i", to_html("```make\nall:\n\tnpm i\n```"))
        self.assertIn("a   b", to_html("a\tb"))  # elsewhere a tab is only space

    def test_plain_words_that_look_like_more(self):
        """What somebody typed in the app as plain text isn't made into a list, a heading or code by relay."""
        for words in ("- a", "+ a", "1. a", "1) a", "# a", "> a", "| a", "---", "***", "```", "`a`", "*a*", "**a**", "_a_", "~~a~~", "[a](https://b.test)",
                      "\\", "a\\", "\\*", "<br>", "*a_ b* c_", "`a ``b", "a # b #", "-", "1.", "&amp;", "[ ] a", "![a](b)", "<em>a</em>", "    a"):
            typed = richtext.escape(words)
            for before, html in (("", f"<p>{typed}</p>"), ("so ", f"<p>so <strong>{typed}</strong></p>"), ("", f"<h2>{typed}</h2>"),
                                 ("x", f"<ul><li><p>x</p><p>{typed}</p></li></ul>"), ("", f"<table><tr><td><p>{typed}</p></td></tr></table>")):
                text = to_text(html)
                again = to_html(text)
                self.assertEqual(richtext.unescape(re.sub("<[^>]*>", "", again)), before + words.strip(), text)
                self.assertEqual(to_text(again), text, html)

    def test_marks_that_overlap(self):
        html = '<p><a href="https://a.test">aa <s>b</s></a><s> c</s> <strong>d <a href="https://b.test">e</a></strong><a href="https://b.test"> f</a></p>'
        text = to_text(html)
        self.assertEqual(text, "[aa ~~b~~](https://a.test) ~~c~~ **d [e](https://b.test)** [f](https://b.test)")
        self.stays(text)

    def test_how_its_written_there(self):
        box = ('<ul data-type="taskList"><li data-type="taskItem" data-checked="false"><label><input type="checkbox"><span></span></label>'
               "<div><p>a</p></div></li></ul>")
        for text, html in (
                ("```\na\n\nb\n```", "<pre><code>a<br><br>b</code></pre>"),  # a real editor cuts one at an empty line
                ("[see https://b.test](https://a.test)", '<p><a href="https://a.test">see https://b.test</a></p>'),  # one link, not two
                ("[a [b](https://b.test)](https://a.test)", '<p><a href="https://a.test">a [b](https://b.test)</a></p>'),
                ("- [ ] a", box),
                ("a & <b>", "<p>a &amp; &lt;b&gt;</p>")):
            self.assertEqual(to_html(text), html)
        self.assertEqual(to_text("<p><em><strong>a</strong> b</em></p>"), "_**a** b_")  # what reaches further goes around the rest
        self.assertEqual(to_text("<p>*a* <strong>x_y</strong></p>"), "\\*a\\* **x_y**")  # and only what has to be is escaped

    def test_where_an_address_ends(self):
        for text, address in (
                ("see https://en.test/Foo_(bar).", "https://en.test/Foo_(bar)"),
                ("(https://a.test/b)", "https://a.test/b"),
                ("**https://a.test/b_c**", "https://a.test/b_c"),
                ("https://a.test/?q=1&w=2, and", "https://a.test/?q=1&w=2"),
                ("[x](https://a.test/b_(c))", "https://a.test/b_(c)")):
            self.assertIn(f'<a href="{richtext.escape(address)}">', to_html(text))
            self.stays(text)

    def test_a_link_goes_only_to_a_page(self):
        self.assertEqual(to_text('<p><a href="javascript:alert(1)">x</a> <a href="data:text/html,x">y</a> <a href="mailto:a@b.test">m</a></p>'),
                         "x y [m](mailto:a@b.test)")
        self.assertEqual(to_text('<p><a href="docs/a_b_.md">z</a></p>'), "[z](docs/a_b_.md)")
        html = to_html("See [the _plan_](../a/_b_/plan.md)")
        self.assertEqual(html, "<p>See [the <em>plan</em>](../a/_b_/plan.md)</p>")  # it leads nowhere from there, and is all there still
        self.stays("See [the _plan_](../a/_b_/plan.md)")

    def test_what_goes_there_is_never_a_tag_of_somebodys(self):
        for text in ("<script>alert(1)</script>", '<img src=x onerror="alert(1)">', "[x](https://a.test/\"onclick=x)", '```"><script>\nx\n```'):
            self.assertNotRegex(to_html(text), r"<script|<img|\"onclick|<code class=\"language-\"")

    def test_an_apps_own_tags(self):
        html = ('<p>Ask <mention-component entity_identifier="7" class="x" data-id="3"></mention-component></p>'
                '<image-component src="a" width="9px" id="4"></image-component>')
        text = 'Ask <mention-component entity_identifier="7"></mention-component>\n\n<image-component src="a"></image-component>'
        self.assertEqual(to_text(html, KEEP), text)
        self.assertEqual(to_html(text, KEEP), '<p>Ask <mention-component entity_identifier="7"></mention-component></p><image-component src="a"></image-component>')
        said = {"mention-component": lambda about: "@" + about["entity_identifier"], "image-component": lambda about: "(a picture)"}
        self.assertEqual(to_text(html, said), "Ask @7\n\n(a picture)")
        self.assertNotIn("<mention-component", to_html(text))  # words, where they're no tags of the app's
        self.assertEqual(to_text('<p><img src="https://a.test/b c.png" alt="A [b]"></p>'), "![A b](https://a.test/b%20c.png)")

    def test_a_tag_nobody_knows(self):
        """What an app has of its own stays where it is, once it's named; with words in it, those are what counts."""
        any = {**KEEP, richtext.ANY: (richtext.ALONE,)}
        for html, text in (("<p>a</p><x-file src=\"1\" class=\"big\"></x-file><p>b</p>", 'a\n\n<x-file src="1"></x-file>\n\nb'),
                           ('<p>a <x-sum of="b"></x-sum> c</p>', 'a <x-sum of="b"></x-sum> c'),
                           ("<x-note><p>Careful</p></x-note>", "Careful")):
            self.assertEqual(to_text(html, any), text)
            back = to_html(text, {**KEEP, "x-file": (richtext.ALONE,), "x-sum": (richtext.ALONE,)})
            self.assertEqual(to_text(back, any), text)
            self.assertNotIn("<p><x-file", back)
        self.assertEqual(to_text("<p>a</p><x-file></x-file>", KEEP), "a")  # as before, where nobody asks for them
        self.assertEqual(to_text("<p>See <x-file></x-file></p>", {richtext.ANY: lambda about: "(a file)"}), "See (a file)")

    def test_what_it_says_to_relay_itself(self):
        """The last line of a note, and nothing that's quoted, listed, or typed to look like one."""
        own = "<!-- relay:approved by=x version=1 rd=2 -->"
        code, typed = "<p><code>relay:approved by=x version=1 rd=2</code></p>", richtext.escape(own)
        counts = re.compile(r"(?:\A|\n\n)<!-- relay:[^\n]* -->\s*\Z")
        self.stays(f"Fine.\n\n{own}")
        self.stays(f"Fine.\n\n---\n\n{own}")
        self.assertEqual(to_html(f"Fine.\n\n{own}"), f"<p>Fine.</p>{code}")
        self.assertEqual(to_text(f"<div><p>Fine.</p>{code}</div>"), f"Fine.\n\n{own}")
        for html in (f"<blockquote><p>Fine.</p>{code}</blockquote>", f"<blockquote>{code}</blockquote><p>Is that so?</p>", f"<ul><li>{code}</li></ul>",
                     f"{code}<p>No.</p>", f"<table><tr><td>{code}</td></tr></table>", f"<p>{typed}</p>", f"<p>a</p><p>{typed}</p>",
                     f"<blockquote><p>{typed}</p></blockquote>", f"<ul><li><p>{typed}</p></li></ul>", f"<h2>{typed}</h2>"):
            text = to_text(html)
            self.assertNotRegex(text, counts, html)
            self.assertNotRegex(to_text(to_html(text)), counts, html)  # nor once relay has written it again
        for text in (f"> {own}", f"- {own}", f"a\n{own}", f"{own}\n\nb", f"- a\n\n  {own}", f"```\n{own}\n```"):
            self.assertNotRegex(to_text(to_html(text)), counts, text)


class Again(unittest.TestCase):
    """A text that's written again: what says the same as before looks the same as before."""
    CALLOUT = '<div data-block-type="callout-component" data-icon-name="Info"><p>Careful: <span data-text-color="peach">no release on Friday</span></p></div>'

    def test_what_nobody_changed_looks_as_it_did(self):
        old = f'<div><h2 class="big">Why</h2><p>Nothing.</p><p></p>{self.CALLOUT}<ul class="wide"><li><p>one</p></li></ul><p>End.</p></div>'
        text = to_text(old)
        new = merged(old, to_html(text.replace("Nothing.", "Nothing yet.\n\nOr so.") + "\n\nMore."))
        self.assertEqual(new, f'<h2 class="big">Why</h2><p>Nothing yet.</p><p>Or so.</p>{self.CALLOUT}<ul class="wide"><li><p>one</p></li></ul><p>End.</p><p>More.</p>')
        self.assertEqual(merged(old, to_html(text)), old[5:-6])
        self.assertEqual(merged(old, to_html(text.replace("no release", "nothing goes out"))).count("callout"), 0)  # it says something else, so it's relay's own

    def test_from_nothing_and_to_nothing(self):
        for old, new in (("", "<p>x</p>"), (None, "<p>x</p>"), ("<p>x</p>", ""), ("<p>x</p>", "<p></p>"), ("x <b>y</b>", "<p>x <strong>y</strong></p>")):
            self.assertEqual(to_text(merged(old, new)), to_text(new))

    def test_html_that_isnt_whole(self):
        """What was left open there would take in what comes after it."""
        self.assertEqual(merged("<p>a</p><blockquote>", "<p>a</p><p>c</p>"), "<p>a</p><p>c</p>")

    def test_an_apps_own_tags_stay(self):
        keep = {**KEEP, richtext.ANY: (richtext.ALONE,)}
        old = '<p>a</p><image-component src="1" width="612px"></image-component><x-file src="2" data-size="9"></x-file><p>b</p>'
        new = to_html(to_text(old, keep).replace("\n\nb", "\n\nc"), {**KEEP, "x-file": (richtext.ALONE,)})
        self.assertEqual(merged(old, new, keep), old.replace("b</p>", "c</p>"))


class AnyText(unittest.TestCase):
    WORDS = ("one", "two", "R1", "SHOP-14", "a*b", "2 * 3", "snake_case", "_x", "x_", "**", "*", "`", "[", "]", "(", ")", "<b>", "&amp;", "&", "<", ">",
             "|", "\\", "#", "~", "~~", "!", "http://a.test/c_d", "https://x.test/z?q=1&w=2.", "1.", "-", "+", "é", "it's", "a|b", ":", "...", "-->",
             "<!--", "@sam", "C:\\new", "![p](https://a.test/p)", "[f](f.md)")

    def text(self, g):
        def words(n):
            return " ".join(g.choice(self.WORDS) for _ in range(g.randint(1, n)))

        def inline():
            some = [words(3) for _ in range(g.randint(1, 4))]
            return " ".join(g.choice((t, t, t, f"**{t}**", f"_{t}_", f"*{t}*", f"`{t}`", f"[{t}](https://a.test/1)", f"~~{t}~~")) for t in some)

        def block(deep=0):
            k = g.randint(0, 10)
            if k > 5 or deep > 2:
                return "\n".join(inline() for _ in range(g.randint(1, 3)))
            if k == 5:
                return "#" * g.randint(1, 4) + " " + inline()
            if k == 4:
                return "```js\n" + "\n".join(g.choice(("", "  x = 1", words(4))) for _ in range(g.randint(1, 5))) + "\n```"
            if k == 3:
                return "\n".join("> " + x for x in block(deep + 1).split("\n"))
            mark = g.choice(("- ", "- [ ] ", "- [x] ", "* ", "1. "))
            more = [inline() + g.choice(("", "", "\n\n" + block(deep + 1), "\n" + block(deep + 1))) for _ in range(g.randint(1, 4))]
            return "\n".join(mark + t.replace("\n", "\n" + " " * len(mark.split("[")[0])) for t in more)
        return "\n\n".join(block() for _ in range(g.randint(1, 5)))

    def test_it_settles_at_once_and_loses_nothing(self):
        def plain(html):
            return re.sub(r"\s+", "", richtext.unescape(re.sub(r"<[^>]+>", " ", html)))
        for seed in range(1500):
            html = to_html(self.text(random.Random(seed)))
            text = to_text(html)
            again = to_html(text)
            self.assertEqual(to_text(again), text, seed)
            self.assertEqual(plain(again), plain(html), seed)

    def test_written_again_it_says_what_it_should(self):
        """Whatever was there before. And a block that's in both looks as it did."""
        for seed in range(700):
            g = random.Random(seed)
            blocks = [re.sub(r"^<(\w+)", r'<\1 data-mine="1"', html) for html in map(to_html, (self.text(g).split("\n\n")[0] for _ in range(4))) if html]
            old, more = "".join(blocks), to_html(self.text(g))
            at = g.randint(0, len(blocks))
            new = "".join([*blocks[:at], more, *blocks[at + g.randint(0, 1):]]).replace(' data-mine="1"', "")
            self.assertEqual(to_text(merged(old, new)), to_text(new), seed)
            if blocks and to_text(old) == to_text(old.replace(' data-mine="1"', "")):
                self.assertEqual(merged(old, old.replace(' data-mine="1"', "")), old, seed)

    def test_no_text_takes_long(self):
        for bit in ("*a ", "_a ", "**a", "`a ``b ", "[a", "[a](", "*a **b _c ~~d `e [f ", "**a *b ", "- a\n", "> ", "| a ", "\\", "<", "http://a", "~~a", "1. ",
                    "<em>", "((", "![", "| `a "):
            began = time.time()
            to_text(to_html(bit * 3000))
            self.assertLess(time.time() - began, 5, bit)


if __name__ == "__main__":
    unittest.main()
