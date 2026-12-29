"""relay's texts as the Markdown that Notion's API takes and gives (its version v2), and back.

Notion keeps a page as blocks, and gives them back in one way of writing it: marks as tags (<b>), a line break as <br />, a backslash
before any sign that would say something, and a blank line between blocks that aren't points of one list. relay sends the same, so what it
sends comes back as it was. Both ways go through richtext.py, so a text has the same form here as in every other app: an approval is for
what to_text gives.

What people put on a page that relay's texts don't have (a callout, a toggle, a file, a page under it) stays in the text as Notion writes
it, with what's in it as relay does, and goes back as that, also when something in it has changed. `merged` leaves every block that hasn't
changed as it stands there, and in one that has, every word that hasn't: with its colour, and with what somebody has said of it.
"""
import collections
import difflib
import itertools
import re
from html import escape, unescape

import richtext

TAGS = ("p|h[1-4]|quote|toggle|ul|ol|li|columns?|tabs?|mail|meeting-notes|callout|todo|table-of-contents|table|image|file|pdf|audio|"
        "video|bookmark|embed|external_object_instance|page|folder|database|synced-block|synced-block-reference|custom-block|breadcrumb|unknown")
BLOCK_RE = re.compile(rf"<({TAGS})(?![\w-])[^<>]*?(/?)>")  # a tag that begins a block
HOLDERS = ("callout", "toggle", "quote", "columns", "column", "tabs", "tab", "synced-block", "synced-block-reference")  # that have others in them
FENCE_RE = re.compile(r"( *)(`{3,})[^`]*$")
POINT_RE = re.compile(r"( *)(-|\d{1,9}\.)( +|$)")  # the only signs Notion gives a point
NUMBER_RE = re.compile(r'(\d{1,9})\.(?: |$)|<ol\b[^<>]*\bstart="(\d+)"')
# What there is among some words: a sign that's only itself, a line break, code, a mark, one of Notion's own tags, or a link.
WORDS_RE = re.compile(r"\\([!-/:-@\[-`{-~])|<br\s*/?>|<code>(.*?)</code>|</?(b|i|s|u|span)\b[^<>]*>|"
                      r"<(mention|date|link-preview)\b([^<>]*?)(?:/>|>(.*?)</\4>)|\[((?:[^\[\]\\]|\\.)+)\]\((?:<([^<>\n]*)>|([^\s()<>]+))\)", re.S)
# A table's cell has no lists there: Notion makes a dot of a dash that begins a line in one, or some words with other marks than those before.
DASH_RE = re.compile(r"(\A|\n) *[-+*•](?= )")
DOT_RE = re.compile(r"(\A|<br\s*/?>|<(?:b|i|s|u|code|span)\b[^<>]*>|\[|  )\s*•(?=(?:<[^<>]*>)* )")
# What stands for a block of Notion's own while richtext reads the rest, with what's before it on its line; and what may be before one.
SIGN, SIGN_RE = "\ue000{}\ue001", re.compile("(?m)^(.*)\ue000(\\d+)\ue001$")
LEAD_RE = re.compile(r" *(?:(?:[-*+]|\d{1,9}[.)]) +)*(?:\[[ xX]\] +)?")
TAG_RE = re.compile(rf"\A({LEAD_RE.pattern})(?=<(?:{TAGS})(?![\w-]))|(?<!\\)(?=</(?:{TAGS})>\s*\Z)")  # where a line begins or ends as one of Notion's would
BOX_RE = re.compile(r'(?m)(^ *(?:(?:[-*+>]|\d{1,9}[.)]) +)*\[)([ x])(?=\](?: |$))|(<todo\b[^<>]*\bchecked=")(true|false)(?=")')
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
SIGNED_RE = re.compile(r"(https://[^\s\"'()<>?]+\.amazonaws\.com/[^\s\"'()<>?]+|https://file\.notion\.so/[^\s\"'()<>?]+)\?[^\s\"'()<>]*")
# Signs that say something there, as do the name of a picture (:smile:) and that of a character (&amp;), and what begins a block of another sort.
SIGNS_RE = re.compile(r":(?!\d+:)([\w+-]+):|[\\`*_~$\[\]<{}^|]|&(?=#?\w+;)")
START_RE = re.compile(r"\A(?:(>|(?:[-+]|#{1,6})(?= |\Z)|---+\Z)|(\d{1,9})(?=[.)](?: |\Z)))")
KEEP = {"notion-mention": (richtext.INLINE, "url")}  # how one is kept in a text until somebody's name is put in its place (MENTION_RE)
MENTION_RE = re.compile(r'<notion-mention url="([^"]*)"></notion-mention>')
TALK_RE = re.compile(r'<span\b[^<>]*\bdiscussion-urls="([^"]*)"[^<>]*>(.*?)</span>', re.S)
# A part of some words as `_atoms` takes them: a fence with its code, where a span begins or ends, a mark with all that's in it, a link, code, a
# tag, a word, a sign.
ATOM_RE = re.compile(r"(?P<fence>^ *(?P<ticks>`{3,})[^`\n]*\n(?:.*\n)*? *(?P=ticks)`* *$)|(?P<span></?span\b[^<>]*>)|<(?P<mark>[bisu])>|"
                     r"\[(?:[^\[\]\\]|\\.)+\]\((?:<[^<>\n]*>|[^\s()<>]+)\)|<code>.*?</code>|"
                     r"<(?P<own>mention|date|link-preview)\b[^<>]*(?:/>|>.*?</(?P=own)>)|(?P<tag><[^<>]*>)|@?(?:[\w-]|\\_)+|\s+|\\?(?s:.)", re.M)
INNER_RE = re.compile(r"(<(?P<mark>[bisu])>|\[)(.*)(</(?P=mark)>|\]\((?:<[^<>\n]*>|[^\s()<>]+)\))", re.S)  # a mark or a link, and what's in it
WORD_RE = re.compile(r"\w+|[^\w\s]")
ADDED_RE = re.compile(r'<code>.*?</code>|(</?)(\w[\w-]*)([^<>]*)>', re.S)  # a tag, in which Notion may say what's no part of the text (bare)
ID_RE = re.compile(r"[0-9a-f]{8}(?:-?[0-9a-f]{4}){3}-?[0-9a-f]{12}", re.I)
PERSON_RE = re.compile(r'<mention url="user://([\w-]+)[^"<>]*"[^<>]*>([^<>]*)</mention>')  # somebody's ID and name, as Notion writes a mention
OWN_MENTION_RE = re.compile(r'<mention url="(user://[\w-]+)" />')  # and as it's kept in a block of Notion's own (bare)
LISTS = ("ul", "ol")
SMALL = set("a an and are as at be by for from has have in is it its of on or that the their then they this to was when with you".split())
CELL = "\0"  # what stands between two cells among the words of a row
# The languages of a piece of code that Notion knows by the name it gives them, and those it has another name for. It takes any other for
# JavaScript, so those go as plain text.
KNOWN = set("abap agda arduino bash basic bnf c c++ clojure coq css dart dhall diff docker ebnf elixir elm erlang flow glsl go graphql groovy haskell hcl "
            "html java javascript json kotlin latex less livescript llvm lua markdown markup mathematica matlab mermaid mk nix notion pascal perl php powershell "
            "proto purescript r racket sass scala scheme scss shell smalltalk solidity sql swift toml verilog vhdl visual-basic wasm xml yaml".split())
CALLED = dict(x.split(":") for x in (
    "js:javascript jsx:javascript mjs:javascript cjs:javascript ts:ts tsx:ts typescript:ts py:py python:py sh:bash zsh:shell bat:shell cmd:shell yml:yaml golang:go "
    "rs:rs rust:rs kt:kotlin cpp:c++ cs:cs csharp:cs c#:cs rb:rb ruby:rb md:markdown dockerfile:docker makefile:mk make:mk jsonc:json json5:json ps1:powershell "
    "asm:asm assembly:asm coffee:coffee coffeescript:coffee fs:fs f#:fs fsharp:fs feature:feature gherkin:feature hs:haskell jl:jl julia:jl ocaml:mli mli:mli "
    "prolog:pro pro:pro protobuf:proto webassembly:wasm svg:xml vue:html").split())


# ---------- what Notion gives ----------

def to_text(given, inside=False):
    """relay's text for a page's content as Notion gives it, or for what's inside a block of Notion's own."""
    own = []
    text = richtext.to_text(_joined([_html(b, own) for b in blocks(given)]), KEEP)
    return _put_back(_only_words(text) if own or inside else text, [bare(x) for x in own])


def _only_words(text):
    """A text in which a tag that's only words gets a backslash where it would begin or end a block: there are real ones on the page."""
    lines, out, i = text.split("\n"), [], 0
    while i < len(lines):
        fence = FENCE_RE.match(lines[i])
        end = _after_fence(lines, i, fence.group(2)) if fence else i + 1
        out += lines[i:end] if fence else [TAG_RE.sub(r"\g<0>\\", lines[i])]
        i = end
    return "\n".join(out)


def _put_back(text, own):
    """A text with Notion's own blocks where the signs for them are, each set in as far as its sign."""
    def block(m):
        if int(m.group(2)) >= len(own):
            return m.group()
        first, *rest = own[int(m.group(2))].split("\n")
        deep = " " * len(re.sub(r"\[[ xX]\] +\Z", "", m.group(1)))
        return "\n".join([m.group(1) + first, *(x and deep + x for x in rest)])
    return SIGN_RE.sub(block, text)


def unsigned(text):
    """An address of a file in Notion has a key in it, which is another one each time."""
    return SIGNED_RE.sub(r"\1", text)


def bare(block):
    """A block of Notion's own as it is in relay's text: with what's in it as relay writes it, and without what's no part of it. That's how it
    looks, a remark on some words, what somebody who's mentioned is called just now, with their email address, and the key in a file's address."""
    first, empty, inside, end = _opened(block)
    said = to_text(inside, inside=True)
    if said:
        return f"{bare(first)}\n{empty}{said}\n{end}"
    spans = []

    def tag(m):
        end, name, about = m.groups()
        if not name:
            return m.group()
        about, shown = re.sub(r' (?:discussion-urls|color|ratio|fit-page-width)="[^"]*"', "", about), True
        if name == "span" and end == "<":  # one that said nothing else goes, and so does the end of it
            shown = bool(about.strip())
            spans.append(shown)
        elif name == "span" and spans:
            shown = spans.pop()
        return f"{end}{name}{about}>" if shown else ""
    return PERSON_RE.sub(r'<mention url="user://\1" />', ADDED_RE.sub(tag, unsigned(block)))


def _opened(block):
    """(the line that begins a block of Notion's own, the sign that its title is empty, what's in it, the line that ends it); there's only the
    first for one that holds no others."""
    first, _, rest = block.partition("\n")
    tag, end = BLOCK_RE.fullmatch(first.rstrip()), f"</{_name(first)}>"
    if not tag or tag.group(1) not in HOLDERS or not rest.rstrip().endswith(end):
        return block, "", "", ""
    inside = _inside(tag.group(1), rest)
    empty = "<p />\n\n" if inside.startswith("<p />\n") else ""
    return first, empty, inside[len(empty):], end


def talks(given):
    """The words in a page's text that somebody has commented on: {the IDs in the address of what was said: the words}. Notion gives them in
    more than one piece where some of them have a mark."""
    said = {}
    for urls, words in TALK_RE.findall(given or ""):
        for url in urls.split(","):
            said[url] = said.get(url, "") + words
    return {tuple(ID_RE.findall(url)): richtext.to_text(f"<p>{inline(words)}</p>") for url, words in said.items()}


def blocks(given):
    """A page's content in its outermost blocks, each as it stands there, a list's points one by one."""
    lines, out, i = (given or "").replace("\r\n", "\n").split("\n"), [], 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        end, tag = _end(lines, i), BLOCK_RE.match(lines[i].lstrip())
        block = "\n".join(lines[i:end]).rstrip("\n")
        out += _points(tag, block) if tag and tag.group(1) in LISTS else [block]
        i = end
    return out


def _points(tag, block):
    """A list that Notion wrote as tags, each of its points as a list of its own."""
    out, lines, i, about = [], _inside(tag.group(1), block.lstrip()[tag.end():]).split("\n"), 0, dict(ATTR_RE.findall(tag.group()))
    first = int(about.pop("start", None) or 1)
    while i < len(lines):
        end = _after_tag(lines, i, "li")
        if lines[i].lstrip().startswith("<li"):
            more = "".join(f' {k}="{v}"' for k, v in ({**about, "start": first + len(out)} if tag.group(1) == "ol" else about).items())
            out.append("\n".join([f"<{tag.group(1)}{more}>", *lines[i:end], f"</{tag.group(1)}>"]))
        i = end
    return out


def _end(lines, i):
    """The line after the block that begins at line i."""
    line, fence, tag = lines[i], FENCE_RE.match(lines[i]), BLOCK_RE.match(lines[i].lstrip())
    if fence:
        return _after_fence(lines, i, fence.group(2))
    if line.strip() == "$$":  # an equation
        return next((k + 1 for k in range(i + 1, len(lines)) if lines[k].strip() == "$$"), len(lines))
    if tag:
        return i + 1 if tag.group(2) else _after_tag(lines, i, tag.group(1))
    point, j = POINT_RE.match(line), i + 1
    if point:  # with what's set in under it
        while j < len(lines):
            ahead = next((x for x in lines[j:] if x.strip()), "")
            if len(ahead) - len(ahead.lstrip(" ")) < len(point.group(1)) + 2:
                break
            fence = FENCE_RE.match(lines[j])
            j = _after_fence(lines, j, fence.group(2)) if fence else j + 1
        return j
    if line.startswith("|"):
        while j < len(lines) and lines[j].startswith("|"):
            j += 1
        return j
    while j < len(lines) and lines[j].strip() and not re.match(r"#{1,4} |---$", line):
        if FENCE_RE.match(lines[j]) or BLOCK_RE.match(lines[j]) or POINT_RE.match(lines[j]) or lines[j].startswith("|"):
            break
        j += 1
    return j


def _after_fence(lines, i, ticks):
    j = i + 1
    while j < len(lines) and not re.fullmatch(rf"\s*`{{{len(ticks)},}}\s*", lines[j]):
        j += 1
    return min(j + 1, len(lines))


def _after_tag(lines, i, name):
    """The line after the one that closes a tag, those inside it that have the same name counted: each begins a line, and ends one."""
    open, j, begins = 0, i, re.compile(rf"<{re.escape(name)}(?![\w-])[^<>]*?(/?)>")
    while j < len(lines):
        fence = FENCE_RE.match(lines[j]) if j > i else None
        if fence:
            j = _after_fence(lines, j, fence.group(2))
            continue
        line = re.sub(r"\\.|<code>.*?</code>|`[^`]*`", "", lines[j]).strip()
        tag = begins.match(line)
        open += (1 if tag and not tag.group(1) else 0) - (1 if line.endswith(f"</{name}>") else 0)
        j += 1
        if open <= 0:
            return j
    return j


def _html(block, own):
    """A block as HTML for richtext. One that relay's texts don't have goes to `own`, and a sign stands for it."""
    html = _known(block, own)
    if html is None:
        own.append(block.strip("\n"))
        html = f"<p>{SIGN.format(len(own) - 1)}</p>"
    return html


def _known(block, own):
    """A block that relay's texts have too, as HTML; None for any other."""
    lines = block.split("\n")
    line, tag, point = lines[0], BLOCK_RE.match(lines[0].lstrip()), POINT_RE.match(lines[0])
    if FENCE_RE.match(line):
        deep, language = len(line) - len(line.lstrip(" ")), line.strip().lstrip("`").strip()
        code = [x[deep:] if not x[:deep].strip() else x for x in lines[1:]]
        code = escape("\n".join(code[:-1] if code and re.fullmatch(r"\s*`{3,}\s*", code[-1]) else code), quote=False)
        return f"<pre><code{f' class={chr(34)}language-{escape(language)}{chr(34)}' if language not in ('', 'txt') else ''}>{code}</code></pre>"
    if tag:
        return _tagged(tag, block, own)
    if line.startswith("|"):
        rows = [[c.strip() for c in re.split(r"(?<!\\)\|", re.sub(r"^\||(?<!\\)\|\s*$", "", x.strip()))] for x in lines]
        rows = [rows[0], *rows[2:]] if len(rows) > 1 and richtext.ROW_RE.fullmatch(lines[1]) else rows
        return _rows([[c.replace("\\|", "|") for c in row] for row in rows])
    if point:
        return _point(point, lines, own)
    if re.fullmatch(r"---\s*", line):
        return "<hr>"
    if line.strip() == "$$":
        return None
    head, picture = re.match(r"(#{1,4}) +(.*)", line), re.fullmatch(r"!\[((?:[^\[\]\\]|\\.)*)\]\((?:<([^<>\n]*)>|(\S*))\)", block.strip(), re.S)
    if head:
        return f"<h{len(head.group(1))}>{inline(head.group(2))}</h{len(head.group(1))}>"
    if line.startswith(">"):
        return _quote("\n".join(re.sub(r"^> ?", "", x) for x in lines))
    if picture:
        return _picture(picture.group(2) or picture.group(3), picture.group(1))
    return f"<p>{inline(' '.join(lines))}</p>"


def _rows(rows):
    def cell(c):
        return inline(DOT_RE.sub(lambda m: " -" if m.group(1) == "  " else f"{m.group(1)}-", c))
    return "<table><tbody>" + "".join("<tr>" + "".join(f"<td><p>{cell(c)}</p></td>" for c in row) + "</tr>" for row in rows) + "</tbody></table>"


def _tagged_rows(inside):
    """The cells of a table that Notion wrote as tags: it does when its first cell begins with a dot, say."""
    rows, at = [], 0
    for m in re.finditer(r"<code>.*?</code>|\\.|<(/?)(t[rdh])\b[^<>]*>", inside, re.S):
        if m.group(2) == "tr" and not m.group(1):
            rows.append([])
        elif m.group(2) in ("td", "th") and not m.group(1):
            at = m.end()
        elif m.group(2) in ("td", "th") and rows:
            rows[-1].append(" ".join(inside[at:m.start()].split("\n")).strip())
    return rows


def _picture(address, says):
    return f'<img src="{escape(unsigned(address))}" alt="{escape(unescape(re.sub(r"<[^<>]*>", "", inline(says))))}">'


def _quote(content):
    """A quote, or None when there's something of Notion's own in it: then it's all Notion's."""
    own = []
    inner = _joined([_html(b, own) for b in blocks(content)])
    return None if own else f"<blockquote>{inner or '<p></p>'}</blockquote>"


def _joined(html):
    """Blocks as one HTML: points that follow each other are one list, until one begins at 1 again."""
    out, last = "", None
    for one in html:
        m = re.match(r'<(ul|ol)( data-type="taskList")?(?: start="(\d+)")?>', one)
        kind = m and (m.group(1), m.group(2))
        if m and kind == last and (m.group(1) == "ul" or int(m.group(3)) > 1):
            out = out[:-len("</ul>")] + one[m.end():]
        else:
            out += one
        last = kind
    return out


def _point(point, lines, own):
    """One point of a list, as a list of its own (_joined)."""
    ordered, body = point.group(2) != "-", lines[0][point.end():]
    box = None if ordered else richtext.BOX_RE.match(body + " ")
    deep = min((len(x) - len(x.lstrip(" ")) for x in lines[1:] if x.strip()), default=0)
    return _item(int(point.group(2)[:-1]) if ordered else None, box and box.group(1).strip().lower() == "x", (body + " ")[box.end():].rstrip() if box else body,
                 "\n".join(x[deep:] for x in lines[1:]), own)


def _item(number, done, words, rest, own):
    """A point: its number when it has one, whether its box is ticked when it has one (None: it has none), its words, and what's under it."""
    text = f"<p>{inline(words)}</p>{_joined([_html(b, own) for b in blocks(rest)])}"
    if number is not None:
        return f'<ol start="{number}"><li>{text}</li></ol>'
    return f"<ul><li>{text}</li></ul>" if done is None else \
        f'<ul data-type="taskList"><li data-type="taskItem" data-checked="{"true" if done else "false"}"><div>{text}</div></li></ul>'


def _tagged(tag, block, own):
    """A block that Notion wrote as a tag because of a colour, or of what's under it; None for one that's only Notion's."""
    name, attrs = tag.group(1), dict(ATTR_RE.findall(tag.group()))
    inside = "" if tag.group(2) else _inside(name, block.lstrip()[tag.end():])
    words, _, rest = inside.partition("\n\n")
    if name == "p":
        return (f"<p>{inline(words)}</p>" if words.strip() else "") + _joined([_html(b, own) for b in blocks(rest)])
    if re.fullmatch("h[1-4]", name):
        return f"<{name}>{inline(inside)}</{name}>"
    if name == "quote":
        return _quote(inside)
    if name == "todo":
        return _item(None, attrs.get("checked") == "true", words, rest, own)
    if name in LISTS and BLOCK_RE.match(inside):  # of one point (_points)
        words, _, rest = _inside("li", inside[BLOCK_RE.match(inside).end():]).partition("\n\n")
        return _item(int(attrs["start"]) if name == "ol" else None, None, "" if words == "<p />" else words, rest, own)
    if name == "image" and attrs.get("source"):
        return _picture(attrs["source"], inside)
    return _rows(_tagged_rows(inside)) if name == "table" else None


def _inside(name, text):
    """What's in a tag, given what follows its beginning. It's set in when the tag is."""
    lines = re.sub(rf"\n*[ ]*</{re.escape(name)}>\s*\Z", "", text).strip("\n").split("\n")
    deep = min((len(x) - len(x.lstrip(" ")) for x in lines if x.strip()), default=0)
    return "\n".join(x[deep:] for x in lines)


def inline(text):
    """Some words as Notion gives them, as HTML."""
    out, at = [], 0
    for m in WORDS_RE.finditer(text):
        out.append(escape(text[at:m.start()], quote=False))
        at, (sign, code, mark, own, about, label, link, long, short) = m.end(), m.groups()
        if sign:
            out.append(escape(sign, quote=False))
        elif code is not None:
            out.append(f"<code>{escape(code.replace(CODE_END, '</code>'), quote=False)}</code>")
        elif mark:
            out.append("" if mark == "span" else m.group())  # a colour, or that somebody has commented on the words: no part of the text
        elif own:
            out.append(_named(own, dict(ATTR_RE.findall(about)), label or ""))
        elif link:
            out.append(f'<a href="{escape(unescape(long or short))}">{inline(link)}</a>')
        else:
            out.append("<br>")
    return "".join(out) + escape(text[at:], quote=False)


CODE_END = "<\\\\/code>"  # how </code> stands in a piece of code


def _named(tag, about, label):
    """What one of Notion's own tags in a text says."""
    url = about.get("url", "")
    if tag == "date":
        ends = [" ".join(x for x in (about.get(k), about.get(f"{k}-time")) if x) for k in ("start", "end")]
        return " to ".join(x for x in ends if x)
    if url.startswith("user://"):
        return f'<notion-mention url="{escape("/".join(url.split("/")[:3]))}"></notion-mention>'  # their email address follows
    if url.startswith("http"):
        return f'<a href="{escape(url)}">{escape(label or url, quote=False)}</a>'
    return escape(f"@{label}" if label else "(something only Notion shows)", quote=False)


# ---------- what Notion is given ----------

def to_notion(text):
    """relay's text as Notion's Markdown."""
    return _under(pieces(text))


def kept(text):
    """A text as it would come back from Notion, once it's on a page."""
    return to_text(to_notion(text))


def pieces(text, own=None):
    """A text's blocks as Notion takes them, a list's points one by one. own: Notion's own blocks on the page (_Own). Those in the text go as
    Notion's, also when something in them has changed."""
    text, own = _apart((text or "").replace("\r\n", "\n"), own) if own and own.all else (text or "", [])
    out = []
    for n in richtext._read(richtext.to_html(text, KEEP)):
        if isinstance(n, richtext._Node) and n.tag in LISTS:
            for k, li in enumerate(x for x in n.kids if isinstance(x, richtext._Node)):
                alone = richtext._Node(n.tag, {**n.attrs, "start": str(int(n.attrs.get("start") or 1) + k)})
                alone.kids = [li]
                out.append("\n".join(_list(alone)))
        else:
            out.append("\n".join(_lines([n])))
    return [_put_back(x, own) for x in out if x.strip()]


def _apart(text, there):
    """(a text with a sign in place of each block of Notion's own in it, those blocks as Notion takes them). A tag that no block on the page has
    is only words."""
    known = [x.split("\n") for x in there.all]
    names, firsts = {_name(x[0]) for x in known}, {x[0] for x in known}
    lines, out, own, i = text.split("\n"), [], [], 0
    while i < len(lines):
        lead = LEAD_RE.match(lines[i]).group()
        first, name = lines[i][len(lead):], _name(lines[i][len(lead):])
        if name in names:
            deep = len(re.sub(r"\[[ xX]\] +\Z", "", lead))
            under = [first, *(x[deep:] if not x[:deep].strip() else x for x in lines[i + 1:])]
            end = next((len(x) for x in known if under[:len(x)] == x), None) or _closed(under, name)
            if end:
                own.append("\n".join(under[:end]))
                out += [*([] if lead.strip() else [""]), lead + SIGN.format(len(own) - 1), ""]
                i += end
                continue
            if first in firsts:
                raise ValueError(first)
        fence = FENCE_RE.match(first)
        end = _after_fence(lines, i, fence.group(2)) if fence else i + 1
        out += lines[i:end]
        i = end
    return "\n".join(out), there.again(own)


class _Own:
    """Notion's own blocks on a page, or in a part of it. here: [(as it is in relay's text, as it stands there)], in their order. all: {the one:
    the other}, with those in others, and more: those on the rest of the page."""

    def __init__(self, given, more=None):
        found = []
        for block in blocks(given):
            _html(block, found)
        self.here = [(bare(x), x) for x in found]
        self.all = dict(more.all if more else {})
        for _, x in self.here:
            self.all.update(_Own(_opened(x)[2]).all)
        self.all.update(self.here)

    def again(self, some):
        """These blocks of a text as Notion takes them: one that's still the same as it stands there, any other with what has changed in it."""
        out, left = [None] * len(some), []
        for what, i, i_end, k, k_end in difflib.SequenceMatcher(None, [x for x, _ in self.here], some, autojunk=False).get_opcodes():
            if what == "equal":
                out[k:k_end] = [x for _, x in self.here[i:i_end]]
            else:
                left += self.here[i:i_end]
        for k, block in enumerate(some):
            if out[k] is None and block in self.all:
                out[k] = self.all[block]
                left = [x for x in left if x[1] != out[k]]
        for k, block in enumerate(some):
            if out[k] is None:
                words = set(re.findall(r"\w+", block))
                was = max((x for x in left if _name(x[0]) == _name(block)), key=lambda x: len(words & set(re.findall(r"\w+", x[0]))), default=None)
                out[k] = self.anew(block, was[1] if was else "")
                left = [x for x in left if x is not was]
        return out

    def anew(self, block, was):
        """One in which something has changed, as Notion takes it. was: what it was there."""
        first, empty, inside, end = _opened(block)
        first_there, _, inside_there, _ = _opened(was)
        if not end:
            first, _, inside = block.partition("\n")
            first_there = was.partition("\n")[0]
        first = first_there if first_there and bare(first_there) == first else first
        return f"{first}\n{empty}{_merged(inside_there, inside, _Own(inside_there, self))}\n{end}" if end else "\n".join(filter(None, (first, inside)))


def _name(line):
    """The name of the tag that a line begins with, "$$" for an equation."""
    tag = BLOCK_RE.match(line)
    return tag.group(1) if tag else "$$" if line.strip() == "$$" else None


def _closed(lines, name):
    """The line after the block of Notion's own that begins with the first of these, or None when it has no end."""
    end, tag = _end(lines, 0), BLOCK_RE.match(lines[0])
    whole = tag.group(2) or lines[end - 1].rstrip().endswith(f"</{name}>") if tag else end > 1 and lines[end - 1].strip() == name
    return end if whole else None


def _under(some, at=None, numbers=None):
    """Blocks under each other: a blank line between them, but for the points of one list, whose numbers go on from the first. at: where each
    stood on the page before, None for a new one: a list that began right under another there still does. numbers: the one that a point has in the
    new text where a list begins with it."""
    out, last, was, kind = "", None, None, None  # last: the number the one before has now; was: the one it had
    for k, one in enumerate(some):
        point, given = POINT_RE.match(one), _number(one)
        began = at and at[k] and at[k - 1] == at[k] - 1 and given != (was or 0) + 1
        number = given if given is None or began or last is None else last + 1
        if given is not None and last is None and numbers and numbers[k] is not None:
            number = numbers[k]
        one = one if number == given else _with_number(one, number)
        sort = None if not point else "number" if number is not None else "box" if richtext.BOX_RE.match(one[point.end():] + " ") else "point"
        near = sort and sort == kind and (number is None or number == last + 1)
        out += ("" if not k else "\n" if near else "\n\n") + one
        last, was, kind = number, given, sort
    return out


def _number(block):
    """The number a block has as a point of a numbered list, or None."""
    m = NUMBER_RE.match(block)
    return m and int(m.group(1) or m.group(2))


def _with_number(block, number):
    """A numbered point with another number, and what's set in under it as far as that takes."""
    if block.startswith("<"):
        return re.sub(r'\bstart="\d+"', f'start="{number}"', block, count=1)
    old, _, words = block.partition(".")
    more = len(str(number)) - len(old)
    first, *rest = words.split("\n")
    return "\n".join([f"{number}.{first}", *(x and (" " * more + x if more > 0 else x[-more:]) for x in rest)])


def _lines(nodes):
    """Some blocks as the lines of Notion's Markdown."""
    out = []
    for n in nodes:
        if isinstance(n, str) or n.tag not in richtext.BLOCKS | {"img"}:
            block = [_words([n])]
        elif n.tag == "hr":
            block = ["---"]
        elif n.tag == "img":
            block = [f"![{_plain(n.attrs.get('alt') or '')}]({_address(n.attrs.get('src') or '')})"]
        elif re.fullmatch("h[1-6]", n.tag):
            block = [f"{'#' * min(int(n.tag[1]), 4)} {_words(n.kids, start=False)}"]
        elif n.tag == "p":
            block = [_words(n.kids)]
        elif n.tag == "pre":
            fence, *code = richtext._code_block(n).split("\n")
            ticks = "`" * (len(fence) - len(fence.lstrip("`")))
            language = fence[len(ticks):].lower()
            block = [ticks + (language if language in KNOWN else CALLED.get(language, "txt")), *code]
        elif n.tag == "blockquote":
            inner = _lines(n.kids)
            alone = len(n.kids) == 1 and (isinstance(n.kids[0], str) or n.kids[0].tag == "p")
            block = [f"> {x}" for x in inner] if alone else ["<quote>", *inner, "</quote>"]
        elif n.tag in LISTS:
            block = _list(n)
        elif n.tag == "table":
            block = _table(n)
        else:
            block = _lines(n.kids)
        if any(x.strip() for x in block):
            out += ([""] if out else []) + block
    return out


def _list(node):
    out, number = [], int(node.attrs.get("start") or 1)
    for li in (k for k in node.kids if isinstance(k, richtext._Node) and k.tag == "li"):
        done = li.attrs.get("data-checked")
        kids = [k for k in li.kids if isinstance(k, richtext._Node) and k.tag != "label"]
        kids = kids[0].kids if done is not None and len(kids) == 1 and kids[0].tag == "div" else kids
        mark, first = f"{number}. " if node.tag == "ol" else "- ", bool(kids) and kids[0].tag == "p" and not SIGN_RE.fullmatch(_words(kids[0].kids))
        out.append(mark + {"true": "[x] ", "false": "[ ] "}.get(done, "") + (_words(kids[0].kids) if first else ""))
        for k in kids[first:]:
            inner = _list(k) if k.tag in LISTS else _lines([k])
            if not POINT_RE.fullmatch(out[-1]) and (k.tag not in LISTS or POINT_RE.fullmatch(inner[0])):
                out.append("")  # an empty point right under words would be more of those, and one that's empty itself ends at an empty line
            out += [x and " " * len(mark) + x for x in inner]
        number += 1
    return out


def _table(node):
    def cell(c):
        """Notion's cells hold only words, so what's in one that holds more, such as a list, stands under each other."""
        words = inline("<br />".join(x.strip() for x in _lines(c.kids) if x.strip()))
        return re.sub(r"(?<!\\)\|", r"\\|", _words(richtext._read(words), start=False, cell=True))
    rows = [[cell(c) for c in row.kids] for row in node.kids[0].kids]
    return ["| " + " | ".join(row) + " |" for row in (rows[0], ["---"] * len(rows[0]), *rows[1:])]


def _words(nodes, start=True, cell=False):
    """Words with their marks. start: they begin a block, so what begins one of another sort is escaped. cell: they're all that's in one."""
    out = ""
    for text, marks in richtext._runs(nodes, KEEP):
        link = next((m for m in marks if ":" in m), None)
        if "raw" in marks:
            url = MENTION_RE.fullmatch(text)
            out += f'<mention url="{url.group(1)}" />' if url else text
            continue
        text = DASH_RE.sub(r"\1  •", text) if cell else text
        if "code" in marks:
            out += f"<code>{text.replace('</code>', CODE_END)}</code>"
            continue
        words = _plain(text).replace("\n", "<br />")
        for mark, tag in (("u", "u"), ("strong", "b"), ("em", "i"), ("s", "s")):
            words = f"<{tag}>{words}</{tag}>" if mark in marks else words
        out += f"[{words}]({_address(link)})" if link else words
    return START_RE.sub(lambda m: f"\\{m.group(1)}" if m.group(1) else f"{m.group(2)}\\", out) if start else out


def _address(url):
    return f"<{url}>" if re.search(r"[()\s]", url) else url


def _plain(text):
    return SIGNS_RE.sub(lambda m: f"\\:{m.group(1)}\\:" if m.group(1) else f"\\{m.group()}", text)


# ---------- one text in place of another ----------

def merged(given, text):
    """A new text of a page as Notion takes it, given what's there: each block that hasn't changed as it stands there, wherever it stands
    now, with all that relay's text doesn't say of it (a colour, somebody's comment on some words, the key in a file's address). So does one
    where only a box was ticked. ValueError, with the tag, when a block of Notion's own has lost its end."""
    sent = _merged(given, text, _Own(given))
    return _talked_about(given, sent) if TALK_RE.search(given or "") else sent


def _merged(given, text, own):
    """The same of a page, or of what's in a block of Notion's own on it. own: such blocks in it, and on the rest of the page."""
    def said(some):
        return [re.sub(r"\A\d+\.", "1.", to_text(x)) for x in some]  # a point is the same one with another number
    whole, there, last, first = blocks(given), {}, None, []
    for k, block in enumerate(whole):
        text_there = to_text(block)
        if text_there:
            # What it says is put as the new text's blocks are, or one that relay writes otherwise would never be the same. It's more than
            # one of them when a paragraph has others set in under it.
            last = {"says": said(pieces(text_there, own)) or [text_there], "at": k, "block": block, "before": first, "after": []}
            there.setdefault(_ticked(last["says"][0]), []).append(last)
            first = []
        elif last:  # an empty line, say: it goes with what it stands under
            last["after"].append(block)
        else:
            first.append(block)
    files, new, out, i, fresh = {unsigned(m.group()): m.group() for m in SIGNED_RE.finditer(given or "")}, pieces(text, own), [], 0, []
    says = said(new)
    while i < len(new):
        same = [(x, says[i:i + len(x["says"])]) for x in there.get(_ticked(says[i]), ())]
        found, number = next((x for x, now in same if now == x["says"]), None), _number(new[i])
        number = None if i and number and _number(new[i - 1]) == number - 1 else number
        block = found and found["block"]
        if not found:
            for x, now in same:
                block = _ticked(x["block"], "\n\n".join(now)) if [*map(_ticked, now)] == [*map(_ticked, x["says"])] else None
                if block:
                    found = x
                    break
        if found:
            there[_ticked(says[i])].remove(found)
            i += len(found["says"])
        else:
            fresh.append((len(out), set(re.findall(r"\w+", says[i]))))
            block = re.sub("|".join(re.escape(x) for x in files), lambda m: files[m.group()], new[i]) if files else new[i]
            i += 1
        out.append((found, block, number))
    for k, x in _instead(fresh, [x for some in there.values() for x in some], [x and x["at"] for x, _, _ in out]):
        block = out[k][1]
        dressed = _dressed(block, x["block"])
        out[k] = {**x, "at": None}, dressed if to_text(dressed) == to_text(block) else block, out[k][2]
    return _under(*zip(*[one for x, block, number in out for one in _around(x, block, number)])) if out else ""


def _around(x, block, number):
    """[(a block, where it stood on the page, None for a new one, its number in the new text)]: this one, with those that say nothing, an empty
    line, say, before it and after."""
    if not x:
        return [(block, None, number)]
    return [(one, None if x["at"] is None else x["at"] - len(x["before"]) + n, number if n == len(x["before"]) else None)
            for n, one in enumerate([*x["before"], block, *x["after"]])]


def _ticked(block, says=None):
    """A block with its boxes as a text has them, None when that has fewer or more; without a text, with none of them ticked."""
    boxes = [(m.group(2) or m.group(4)) in ("x", "true") for m in BOX_RE.finditer(says or "")]
    if says is not None and len(boxes) != len(BOX_RE.findall(block)):
        return None
    on = iter(boxes)

    def box(m):
        now = says is not None and next(on)
        return f"{m.group(1)}{'x' if now else ' '}" if m.group(1) is not None else f"{m.group(3)}{'true' if now else 'false'}"
    return BOX_RE.sub(box, block)


def _instead(fresh, left, at):
    """[(which of the new blocks, the one there whose place it takes)]: the one with the most of its words, else the next one that stood between
    the same two."""
    was = [set(re.findall(r"\w+", " ".join(x["says"]))) for x in left]
    alike = [(len(has & words) / len(has | words), k, n) for k, has in fresh for n, words in enumerate(was) if has & words]
    pairs, taken = {}, set()
    for much, k, n in sorted(alike, key=lambda x: (-x[0], x[1], x[2])):
        if much > 0.3 and k not in pairs and n not in taken:
            pairs[k] = left[n]
            taken.add(n)
    for k in (k for k, _ in fresh if k not in pairs):
        before = max((x for x in at[:k] if x is not None), default=-1)
        after = min((x for x in at[k:] if x is not None and x > before), default=len(at) + len(left))
        n = next((n for n, x in enumerate(left) if before < x["at"] < after and n not in taken), None)
        if n is not None:
            pairs[k] = left[n]
            taken.add(n)
    return pairs.items()


def _atoms(text):
    """Some words one by one: [(as they stand there, what they say, the spans they're in, whether they may be in one)]. What begins a line there,
    as a point does, or parts the cells of a table, may not."""
    out, spans, i, lead = [], (), 0, _lead(text, 0)
    while i < len(text):
        m = ATOM_RE.match(text, i)
        end = m.end()
        if m.group("mark"):
            open = 0
            for tag in re.compile(rf"\\.|<code>.*?</code>|<(/?){m.group('mark')}>", re.S).finditer(text, i):
                open += {"": 1, "/": -1}.get(tag.group(1), 0)
                if open == 0 and tag.group(1):
                    end = tag.end()
                    break
        if m.group("span"):
            spans = spans[:-1] if m.group().startswith("</") else (*spans, m.group())
        else:
            whole = m.group("tag") or m.group("fence")  # which doesn't say what the same as words would
            may = i >= lead and not whole and "\n" not in m.group() and m.group() != "|"
            out.append((text[i:end], whole or inline(text[i:end]), spans, may))
            lead = _lead(text, end) if "\n" in m.group() and not whole else lead
        i = end
    return out


def _lead(text, i):
    """Where the words begin of the line that goes on from here."""
    return re.compile(r" *(?:(?:-|\d{1,9}\.) +)*(?:\[[ x]\] +)?(?:#{1,6} +|> )?").match(text, i).end()


def _aligned(old, new):
    """[(whether they're the same, the part of the one, the part of the other)]: words are the same in the order they're in, and what stands
    between two of them as far as it is from either."""
    a, b = ([n for n, x in enumerate(some) if re.search(r"\w", x)] for some in (old, new))
    pairs = [(a[m.a + n], b[m.b + n]) for m in difflib.SequenceMatcher(None, [old[n] for n in a], [new[n] for n in b], autojunk=False).get_matching_blocks()
             for n in range(m.size)]
    out, i, k = [], 0, 0
    for i_end, k_end in [*pairs, (len(old), len(new))]:
        while i < i_end and k < k_end and old[i] == new[k]:
            out.append((True, i, i + 1, k, k + 1))
            i, k = i + 1, k + 1
        n = 0
        while i < i_end - n and k < k_end - n and old[i_end - n - 1] == new[k_end - n - 1]:
            n += 1
        out += [(False, i, i_end - n, k, k_end - n), (True, i_end - n, min(i_end + 1, len(old)), k_end - n, min(k_end + 1, len(new)))]
        i, k = i_end + 1, k_end + 1
    return [x for x in out if x[1] < x[2] or x[3] < x[4]]


def _dressed(new, there):
    """A new block with what its words have in the one whose place it takes, and relay's text doesn't say: a colour, or that a date is one."""
    if not re.search(r"<(?:span|mention|date|link-preview)\b", _quiet(there)):
        return new
    old, now, out = _atoms(_whole(_quiet(there))), _atoms(new), []
    for same, i, i_end, k, k_end in _aligned([x[1] for x in old], [x[1] for x in now]):
        if same:
            out += [(x[0] if "<" in x[0] else y[0], y[1], x[2] if y[3] else (), y[3]) for x, y in zip(old[i:i_end], now[k:k_end])]
        else:
            around = tuple(x for x in old[i - 1][2] if x in old[i_end][2]) if 0 < i and i_end < len(old) and all(x[3] for x in now[k:k_end]) else ()
            marks = [m for m in (INNER_RE.fullmatch(x[0]) for x in old[i:i_end]) if m]
            for raw, says, _, may in now[k:k_end]:
                inner = INNER_RE.fullmatch(raw)
                was = inner and next((m for m in marks if (m[1], m[4]) == (inner[1], inner[4])), None)
                if was:  # some words with the same mark, or the same address, of which only some are new
                    marks.remove(was)
                    raw = f"{inner[1]}{_dressed(inner[3], was[3])}{inner[4]}"
                out.append((raw, says, around, may))
    return _written(out)


def _whole(text):
    """Words with one mark, or one address, in one piece: Notion parts them where a colour begins, or a date stands."""
    more = None
    while text != more:
        text, more = re.sub(r"</([bisu])><\1>|(?<!\\)\](\((?:<[^<>\n]*>|[^\s()<>]+)\))\[(?=(?:[^\[\]\\]|\\.)+\]\2)", "", text), text
    return text


def _written(atoms):
    """What `_atoms` took apart, with its spans where they are now."""
    text, on = "", ()
    for raw, _, spans, _ in [*atoms, ("", "", (), True)]:
        same = next((n for n, (x, y) in enumerate(zip(on, spans)) if x != y), min(len(on), len(spans)))
        text += "</span>" * (len(on) - same) + "".join(spans[same:]) + raw
        on = spans
    return text


# ---------- what people have said of some words ----------

def _quiet(text):
    """A text without people's remarks on its words."""
    if "discussion-urls" not in text:
        return text
    out = []
    for raw, says, spans, may in _atoms(text):
        inner = may and "discussion-urls" in raw and INNER_RE.fullmatch(raw)
        raw = f"{inner[1]}{_quiet(inner[3])}{inner[4]}" if inner else raw
        out.append((raw, says, tuple(x for x in (re.sub(r' discussion-urls="[^"]*"', "", x) for x in spans) if x != "<span>"), may))
    return _written(out)


def _each(text, on=()):
    """[(each word, the addresses of the remarks on it)], a sign being a word too: "\\n" where a line ends, or a row of a table, and CELL where a cell
    does."""
    out, row = [], False
    for raw, says, spans, may in _atoms(text):
        about = (*on, *(url for x in spans for urls in re.findall(r'\bdiscussion-urls="([^"]*)"', x) for url in urls.split(",")))
        inner = may and "discussion-urls" in raw and INNER_RE.fullmatch(raw)
        if inner:
            out += _each(inner[3], about)
        elif may:  # somebody who's mentioned is one word
            says = MENTION_RE.sub(lambda m: " " + re.sub(r"\W", "", m.group(1)) + " ", says)
            out += [(word, about) for word in WORD_RE.findall(unescape(re.sub(r"<[^<>]*>", " ", says)))]
        elif raw.startswith(("<tr", "</tr")):
            row = raw.startswith("<tr")
            out += [("\n", ())] if row else [(CELL, ()), ("\n", ())]
        elif raw == "|" or raw.startswith("<td"):
            out.append((CELL, ()))
        elif "\n" in raw and not row:
            out.append(("\n", ()))
    return out


def _by_line(text):
    """The lines of a text that have words: [([each word in small letters, or CELL], [its number among all the words], [the remarks on it])]."""
    out, n = [([], [], [])], 0
    for word, on in _each(text):
        if word == "\n":
            out.append(([], [], []))
            continue
        for some, x in zip(out[-1], (word.lower(), n, on)):
            some.append(x)
        n += word != CELL
    return [x for x in out if set(x[0]) - {CELL}]


def _talked_about(given, sent):
    """A page's new text with people's remarks in the lines that have changed: on the same words, or on what stands there instead of them. A remark
    never goes on another line, which may say nearly the same: with its own line it's gone."""
    was, now = _by_line(given), _by_line(sent)
    still = {url for _, _, on in now for some in on for url in some}
    lost = list(dict.fromkeys(url for _, _, on in was for some in on for url in some if url not in still))
    if not lost:
        return sent
    many = [collections.Counter(word for words, _, _ in some for word in set(words)) for some in (was, now)]
    # How much a word says of a line: little when others have it too.
    says = {word: (0 if word == CELL else 0.02 if not re.match(r"\w", word) else 0.2 if word in SMALL else 1) * (1 if max(x[word] for x in many) < 2 else 0.1)
            for word in {*many[0], *many[1]}}

    def much(words):
        return sum(says[x] for x in words)
    same, pairs = _pairs(was, now, much, says)
    on = {}
    for url in lost:
        k = next(k for k, line in enumerate(was) if any(url in some for some in line[2]))
        at = [i for i, some in enumerate(was[k][2]) if url in some]
        for n in _whereabouts(k, at[0], at[-1] + 1, was, now, same, pairs, much):
            on.setdefault(n, []).append(url)
    again = _put_on(sent, on)
    return again if to_text(again) == to_text(sent) else sent


def _pairs(was, now, much, says):
    """({which of the new lines: which of the old ones is just the same}, {any new line: the old one that it was}): the most alike by what they have
    besides the words that somebody has a remark on, since those are what's changed then; of the others the most alike in all; else short ones that
    stand between the same two. Those that are alike only by words that other lines have too must have most of them, and stand between the same two."""
    left, same = {}, {}
    for k, (words, _, _) in enumerate(was):
        left.setdefault(tuple(words), []).append(k)
    for n, (words, _, _) in enumerate(now):
        if left.get(tuple(words)):
            same[n] = left[tuple(words)].pop(0)
    pairs, rest = dict(same), {k for some in left.values() for k in some}

    def between(n, end):  # which of the old lines stood between the two that are next to these new ones now
        before = next((pairs[x] for x in range(n - 1, -1, -1) if x in pairs), -1)
        return range(before + 1, next((pairs[x] for x in range(end, len(now)) if x in pairs), len(was)))
    for whole in (False, True):
        own, having, alike = {}, {}, []
        for k in sorted(rest):
            words, _, on = was[k]
            own[k] = {word for word, some in zip(words, on) if whole or not some}
            for word in own[k]:
                having.setdefault(word, []).append(k)
        for n, words in ((n, set(x[0])) for n, x in enumerate(now) if n not in pairs):
            common = collections.Counter()
            for word in words:
                for k in having.get(word, ()) if says[word] == 1 or len(having.get(word, ())) < 50 else ():
                    common[k] += says[word]
            for k, x in common.items():
                telling = [word for word in own[k] if _tells(word)]
                part = sum(word in words for word in telling) / len(telling) / 2 if x < 1 and telling else x and x / much(own[k])
                alike += [(x < 1, -part, abs(n - k), n, k)] if part >= 0.25 else []
        for common, _, _, n, k in sorted(alike):
            if n not in pairs and k in rest and (not common or k in between(n, n + 1)):
                pairs[n] = k
                rest.remove(k)
    n = 0
    while n < len(now):
        end = next((x for x in range(n, len(now)) if x in pairs), len(now))
        there = [k for k in between(n, end) if k in rest]
        if len(there) <= end - n and all(CELL not in was[k][0] and sum(_tells(x) for x in set(was[k][0])) < 3 for k in there):
            pairs.update(zip(range(n, end), there))
        n = end + 1
    return same, pairs


def _whereabouts(k, first, end, was, now, same, pairs, much):
    """The numbers of the words that a remark is on now, which was on some of an old line's. Its line may be one of two that have become one, or it
    may have become two itself."""
    old, best = was[k][0], (0, ())
    about, own = set(old[first:end]), {*old[:first], *old[end:]}
    for n, (words, numbers, _) in enumerate(now):
        its, common = pairs.get(n) == k, much(own.intersection(words))
        if n in same and not its or not its and not common and not about.issubset(words):
            continue
        fits, start, stop = _spot(old, first, end, words)
        part = common / much(own) if much(own) else float(fits > 1)
        if n in pairs and not its and fits < 2 and (part < 0.6 or common < 1 and (fits <= 1 or max(much([x]) for x in about) < 1)):
            continue  # it was another one, and doesn't have this one in it
        if n not in pairs and (fits <= 1 or much(set(words).intersection(old)) < 0.8 * much(set(words))):
            continue  # nor is it a part of this one
        best = max(best, (1 + part + fits, numbers[start:stop]), key=lambda x: x[0])
    return best[1]


def _tells(word):
    """Whether a word says anything of the line it's in."""
    return bool(re.match(r"\w", word)) and word not in SMALL


def _beside(old, words):
    """{which word of an old line: which of a new one is the same}, in the order they're in. A sign goes by the words next to it."""
    a, b = ([n for n, x in enumerate(some) if x == CELL or re.match(r"\w", x)] for some in (old, words))
    to = {a[m.a + n]: b[m.b + n] for m in difflib.SequenceMatcher(None, [old[n] for n in a], [words[n] for n in b], autojunk=False).get_matching_blocks()
          for n in range(m.size)}
    a, b = set(a), {*b, *to.values()}
    for step in (1, -1):
        for i, n in [*to.items(), (-1, -1) if step > 0 else (len(old), len(words))]:
            i, n = i + step, n + step
            while 0 <= i < len(old) and 0 <= n < len(words) and i not in a and n not in b and old[i] == words[n]:
                to[i], i, n = n, i + step, n + step
                a.add(i - step)
                b.add(n - step)
    return to


def _spot(old, first, end, words):
    """Where some words of an old line are in a new one, or what stands there instead: (how well that fits, its first word, the one after its last).
    2: with all of their line. 1.15: they're there. 1: others stand between the same two, or some of them do. 0: it's on what's nearest, or nowhere
    when nothing around them is there either, or nothing in the same cell."""
    to, size, real = _beside(old, words), end - first, [i for i, x in enumerate(old) if re.match(r"\w", x)]

    def next_to(step):  # whether the next word in the same cell is there, None when there's no other
        i = first - 1 if step < 0 else end
        while 0 <= i < len(old) and old[i] != CELL and i not in real:
            i += step
        return i in to if 0 <= i < len(old) and old[i] != CELL else None
    sides, here = [next_to(-1), next_to(1)], [to[i] for i in range(first, end) if i in to]
    if len(here) == size:
        whole = len(real) > 1 and all(i in to and to[i] - i == to[real[0]] - real[0] for i in real)
        return 2 if whole else 1.15 if any(sides) or any(map(_tells, old[first:end])) else 0.5, here[0], here[-1] + 1
    if False in sides and not any(_tells(old[i]) for i in to):
        to = {}  # only words that any line has
    low = max((x for i, x in to.items() if i < first), default=-1) + 1
    high = min((x for i, x in to.items() if i >= end), default=len(words))
    if False in sides or low == high:
        taken = {x for i, x in to.items() if not first <= i < end}
        run = next((n for n in range(len(words) - size + 1) if words[n:n + size] == old[first:end] and not taken.intersection(range(n, n + size))), None)
        if run is not None:
            return 1.15 if any(map(_tells, old[first:end])) else 0.5, run, run + size
    if to and not here and False in sides and True not in sides:
        return 0, 0, 0
    at = here[0] if here else low
    low = max([low, *(n + 1 for n in range(low, at) if words[n] == CELL)])
    high = next((n for n in range(max(at, low), high) if words[n] == CELL), high)
    if here:  # with what stands now where the others did
        low, high = max(low, here[0] - size - 2) if first not in to else here[0], min(high, here[-1] + size + 3) if end - 1 not in to else here[-1] + 1
    else:
        while low < high and not re.match(r"\w", words[low]) and any(re.match(r"\w", x) for x in words[low:high]):
            low += 1
        high = min(high, low + 2 * size + 2)
        while low < high and not re.match(r"\w", words[high - 1]) and any(re.match(r"\w", x) for x in words[low:high]):
            high -= 1
    if low < high:
        return float(False not in sides or len(here) * 2 >= size), low, high
    cell = [n for step, n in ((-1, low - 1), (1, low)) for n in itertools.takewhile(lambda n: 0 <= n < len(words) and words[n] != CELL, itertools.count(n, step))]
    near = next((n for n in cell if re.match(r"\w", words[n])), cell[0] if cell else None)
    return (0, 0, 0) if near is None else (0, near, near + 1)


def _put_on(text, on, n=0):
    """A text with remarks on some of its words. on: {a word's number: the addresses of those on it}, n: the number of its first word."""
    out = []
    for raw, says, spans, may in _atoms(text):
        size = len([x for x in _each(raw) if x[0] not in ("\n", CELL)]) if may else 0
        about = [tuple(on.get(x, ())) for x in range(n, n + size)]
        inner = len(set(about)) > 1 and INNER_RE.fullmatch(raw)
        if inner:
            raw = f"{inner[1]}{_put_on(inner[3], on, n)}{inner[4]}"
        elif size:
            about = [tuple(dict.fromkeys(url for some in about for url in some))]
        out.append([raw, says, spans, may, about if size or not may else None, not inner])
        n += size
    sides = []
    for atoms, last in ((out, -1), (out[::-1], 0)):  # what stands between two words of one remark is in it too
        beside, some = (), []
        for x in atoms:
            beside = beside if x[4] is None else x[4][last] if x[4] else ()
            some.append(beside)
        sides.append(some)
    for x, before, after in zip(out, sides[0], sides[1][::-1]):
        about = [url for url in before if url in after] if x[5] else ()
        x[2] = (*x[2], f'<span discussion-urls="{",".join(about)}">') if about else x[2]
    return _written([x[:4] for x in out])


def unsaid(given, sent):
    """The addresses of the remarks on words of a page that aren't in its new text any more: they go with their words."""
    return [url for urls, _ in TALK_RE.findall(given) for url in urls.split(",") if url not in sent]
