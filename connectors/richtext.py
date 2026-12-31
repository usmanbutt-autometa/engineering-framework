"""relay's texts for an app that keeps them as HTML: Markdown to HTML (to_html) and back (to_text).

relay works on Markdown: an item's version, its boxes and its requirements are read from the lines of its text. An app's editor
saves the same content in its own way, with classes and IDs of its own, so to_text gives every form of one content the same text:
opening an item and saving it again changes nothing. Its way of writing Markdown is the one relay's templates have. An approval is
for what to_text gives, so once it gives another text for the same content, the earlier approvals of that text end.

It covers what the templates and people's notes use: headings, paragraphs with their line breaks, lists, boxes, tables, code,
quotes, rules, bold, italics, strikethrough, underlining, links and pictures. What only styles a text, such as a colour, is no part
of it: `merged` leaves that where nothing else has changed. It keeps to what the editors of such apps allow (TipTap, and others
made with ProseMirror), since they put anything else right by themselves when somebody opens it: code has no other mark, a picture
stands by itself, and a point starts with a paragraph.

An app's own tags are named in `keep`: {tag: (INLINE, its attributes that say something)} (a mention), or with BLOCK (a picture),
leaves one in the text, both ways, so that a text relay writes again loses none. {tag: words} says it in words instead,
words(its attributes). ANY stands for each other tag that no page has by itself (a file, an embedded map), and ALONE for one that
stands by itself where it's alone in its paragraph: relay doesn't know what those are, so it leaves them as and where they are.
"""
import difflib
import re
from html import escape, unescape
from html.parser import HTMLParser

INLINE, BLOCK, ALONE, ANY = "inline", "block", "alone", "*"
OWN_RE = re.compile(r"(?:\A|\n\n)<!-- (relay:[^<>\n]*?) -->\s*\Z")  # how a note ends that says something to relay itself
FENCE_RE = re.compile(r"( {0,3})(`{3,}|~{3,})[ \t]*([^`\s]*)[^`]*$")
HEAD_RE = re.compile(r" {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
RULE_RE = re.compile(r" {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
QUOTE_RE = re.compile(r" {0,3}> ?")
ITEM_RE = re.compile(r"( *)([-*+]|\d{1,9}[.)])( +|$)")
BOX_RE = re.compile(r"\[([ xX]| {0,2})\](?: +|$)")
ROW_RE = re.compile(r"\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-*:?\s*$")  # the line under a table's heading
SPECIAL = "\\`*_[]<>~"


# ---------- Markdown to HTML ----------

def to_html(text, keep={}):
    text = (text or "").replace("\r\n", "\n").replace("\0", "")
    own = OWN_RE.search(text)
    text = text[:own.start()] if own else text
    try:
        html = "".join(_blocks(_split(text), keep))
    except RecursionError:  # hundreds of quotes or lists, one in the other: nobody's text
        html = f"<p>{'<br>'.join(escape(text, quote=False).split(chr(10)))}</p>"
    return html + (f"<p><code>{escape(own.group(1), quote=False)}</code></p>" if own else "")


def _split(text):
    """A text's lines, with their tabs as spaces, but for what's code: there only the ones that set the code itself in."""
    out, fence, inside, quoted = [], None, 0, 0
    for line in text.split("\n"):
        if fence and quoted and not QUOTE_RE.match(line):
            fence = None  # the quote it's in has ended, and so has the code
        if fence:
            lead = re.match(rf"(?: {{0,3}}> ?){{0,{quoted}}}", line).group()
            line, set_in = line[len(lead):], inside - len(lead)
            space = re.match(r"[ \t]*", line).group()
            if set_in > 0 and "\t" in space:
                at = 0
                while at < len(space) and len(space[:at].expandtabs(4)) < set_in:
                    at += 1
                line = " " * max(set_in, len(space[:at].expandtabs(4))) + line[at:]
            fence = None if re.fullmatch(rf"\s*{re.escape(fence[0])}{{{len(fence)},}}\s*", line) else fence
            line = lead + line
        else:
            line = line.expandtabs(4)
            before = re.match(r"(?: *(?:[-*+]|\d{1,9}[.)]|>) +)*", line).group()
            bare = " " * len(before) + line[len(before):]
            opens = FENCE_RE.match(bare.lstrip(" "))
            fence, inside, quoted = (opens.group(2), len(bare) - len(bare.lstrip(" ")), before.count(">")) if opens else (None, 0, 0)
        out.append(line)
    return out


def _starts(line):
    """Whether a line begins a block of its own, also right under a paragraph."""
    item = ITEM_RE.match(line)
    return bool(FENCE_RE.match(line) or HEAD_RE.match(line) or RULE_RE.match(line) or QUOTE_RE.match(line)
                or item and item.group(3) and len(item.group(1)) < 4)


def _table_at(lines, i):
    return "|" in lines[i] and i + 1 < len(lines) and "|" in lines[i + 1] and bool(ROW_RE.fullmatch(lines[i + 1]))


def _blocks(lines, keep):
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        fence, head, item = FENCE_RE.match(line), HEAD_RE.match(line), ITEM_RE.match(line)
        if not line.strip():
            i += 1
        elif fence:
            i, body = i + 1, []
            while i < len(lines) and not re.fullmatch(rf" {{0,3}}{re.escape(fence.group(2)[0])}{{{len(fence.group(2))},}}\s*", lines[i]):
                body.append(re.sub(rf"^ {{0,{len(fence.group(1))}}}", "", lines[i]))
                i += 1
            out.append(_code_html(body, fence.group(3)))
            i += 1
        elif head:
            words = _paragraph(head.group(2), keep)
            tag = f"h{len(head.group(1))}"
            out.append(f"<{tag}>{' '.join(x[3:-4] for x in words if x.startswith('<p>'))}</{tag}>")
            out += [x for x in words if not x.startswith("<p>")]
            i += 1
        elif RULE_RE.match(line):
            out.append("<hr>")
            i += 1
        elif QUOTE_RE.match(line):
            body = []
            while i < len(lines) and QUOTE_RE.match(lines[i]):
                body.append(QUOTE_RE.sub("", lines[i], count=1))
                i += 1
            out.append(f"<blockquote>{''.join(_blocks(body, keep)) or '<p></p>'}</blockquote>")
        elif item:
            i = _list(lines, i, out, keep)
        elif line.startswith("    "):
            body = []
            while i < len(lines) and (lines[i].startswith("    ") or not lines[i].strip()):
                body.append(lines[i][4:])
                i += 1
            out.append(_code_html("\n".join(body).rstrip().split("\n"), ""))
        elif _table_at(lines, i):
            most = len(_cells(lines[i + 1]))
            rows = [_row(line, most)]
            i += 2
            while i < len(lines) and "|" in lines[i] and not _starts(lines[i]):
                rows.append(_row(lines[i], most))
                i += 1
            wide = max(map(len, rows))
            out.append("<table><tbody>" + "".join(
                "<tr>" + "".join(f"<{tag}>{_cell_html(c, keep)}</{tag}>" for c in row + [""] * (wide - len(row))) + "</tr>"
                for tag, row in zip(["th"] + ["td"] * len(rows), rows)) + "</tbody></table>")
        else:
            body = [line.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not _starts(lines[i]) and not _table_at(lines, i):
                body.append(lines[i].strip())
                i += 1
            out += _paragraph("\n".join(body), keep)
    return out


def _code_html(lines, language):
    code = "<br>".join(escape(x, quote=False) for x in lines)  # some editors cut a code block at an empty line
    return f"<pre><code{f' class={chr(34)}language-{escape(language)}{chr(34)}' if language else ''}>{code}</code></pre>"


def _paragraph(text, keep):
    """A paragraph as HTML blocks: itself, and each picture in it, which stands by itself."""
    out = []
    for k, part in enumerate(_inline(text, keep).split("\0")):
        if not k % 2:
            part = re.sub(r"^(?:\s|<br>)+|(?:\s|<br>)+$", "", part)
            part = part and f"<p>{part}</p>"
        out += [part] if part else []
    return out


def _list(lines, i, out, keep):
    """Add the list that starts at line i, boxes apart from other points, as editors have them; the line after it."""
    first = ITEM_RE.match(lines[i])
    ordered, at, items = first.group(2)[0].isdigit(), len(first.group(1)), []
    while i < len(lines):
        m = ITEM_RE.match(lines[i])
        if not m or m.group(2)[0].isdigit() != ordered or not at - 1 <= len(m.group(1)) <= at + 1 or RULE_RE.match(lines[i]):
            break
        inside, body = m.end() if m.group(3) else m.end() + 1, [lines[i][m.end():]]
        if len(m.group(3)) > 4:  # code, set in from where the point's own words would begin
            inside = len(m.group(1) + m.group(2)) + 1
            body = [lines[i][inside:]]
        i += 1
        while i < len(lines):
            deep = len(lines[i]) - len(lines[i].lstrip(" "))
            if not lines[i].strip():
                ahead = next((x for x in lines[i:] if x.strip()), "")
                if len(ahead) - len(ahead.lstrip(" ")) < min(inside, at + 2):
                    break
                body.append("")
            elif deep >= at + 2:
                body.append(lines[i][min(deep, inside):])
            elif _starts(lines[i]) or ITEM_RE.fullmatch(lines[i]):
                break
            else:  # a line that goes on with the point without being set in
                body.append(lines[i].strip())
            i += 1
        box = None if ordered else BOX_RE.match(body[0])
        items.append((m.group(2), box and box.group(1).strip().lower() == "x", [body[0][box.end():], *body[1:]] if box else body))
        while i < len(lines) and not lines[i].strip() and any(x.strip() for x in lines[i:]):
            ahead = next(x for x in lines[i:] if x.strip())
            if not ITEM_RE.match(ahead) or ITEM_RE.match(ahead).group(2)[0].isdigit() != ordered:
                break
            i += 1
    while items:
        boxes = items[0][1] is not None
        n = next((k for k, x in enumerate(items) if (x[1] is not None) != boxes), len(items))
        inner = ["".join(_blocks(body, keep)) for _, _, body in items[:n]]
        inner = [text if text.startswith("<p>") else "<p></p>" + text for text in inner]
        if boxes:
            out.append('<ul data-type="taskList">' + "".join(
                f'<li data-type="taskItem" data-checked="{"true" if done else "false"}"><label><input type="checkbox"'
                f'{" checked" if done else ""}><span></span></label><div>{text}</div></li>'
                for (_, done, _), text in zip(items, inner)) + "</ul>")
        else:
            start = int(items[0][0][:-1]) if ordered else 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}{f' start={chr(34)}{start}{chr(34)}' if start != 1 else ''}>" + "".join(f"<li>{t}</li>" for t in inner) + f"</{tag}>")
        items = items[n:]
    return i


def _row(line, most):
    """The cells of a table's row, of at most this many. Each pipe begins one that isn't escaped, unless that makes one too many: then
    a pipe in code is the code's own, as in `string | null`."""
    return min(_cells(line), _cells(line, True), key=lambda cells: abs(len(cells) - most))


def _cells(row, whole=False):
    """What's between the pipes of a table's row. whole: a piece of code is never taken apart."""
    row, cells, i, never = row.strip(), [""], 0, set()
    i = 1 if row.startswith("|") else 0
    while i < len(row):
        code = _code_at(row, i, never) if whole and row[i] == "`" else None
        if row.startswith("\\|", i):
            bit, i = "|", i + 2
        elif row[i] == "\\":
            bit, i = row[i:i + 2], i + 2
        elif code:
            bit, i = row[i:code[1]].replace("\\|", "|"), code[1]
        elif row[i] == "`":
            bit = TICKS_RE.match(row, i).group()
            i += len(bit)
        elif row[i] == "|":
            cells.append("")
            bit, i = "", i + 1
        else:
            bit, i = row[i], i + 1
        cells[-1] += bit
    if len(cells) > 1 and not cells[-1].strip():
        cells.pop()  # after the last pipe
    return [c.strip() for c in cells]


def _cell_html(cell, keep):
    """A cell with line breaks in it may hold anything, such as a list. One in a single line is only words: "- 5%"."""
    lines = re.split(r"<br\s*/?>", cell)
    return "".join(_blocks(lines, keep) if len(lines) > 1 else _paragraph(cell, keep)) or "<p></p>"


ADDRESS_RE = re.compile(r"https?://[^\s<>\"'`\\\[\]]+")
NEXT_RE = re.compile(r"[\\`!\[<*_~\n]|https?://")  # where something other than plain text may begin
TICKS_RE = re.compile("`+")
ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!~<>|&])")
IMAGE_RE = re.compile(r"!\[([^\[\]]*)\]\(([^\s()]*(?:\([^\s()]*\)[^\s()]*)*)(?:\s+\"[^\"]*\")?\)")
LINK_RE = re.compile(r"\[((?:[^\[\]\\]|\\.|\[[^\[\]]*\])+)\]\(([^\s()]*(?:\([^\s()]*\)[^\s()]*)*)(?:\s+\"[^\"]*\")?\)", re.S)
WEB_RE = re.compile(r"(?:https?|mailto|tel):", re.I)  # where a link may go; any other stays as it was typed
BREAK_RE = re.compile(r"<br\s*/?>|\n")
TAG_RE = re.compile(r"<(strong|em|s|u)>")  # a mark as a tag, where no sign can say it: in part of a word, or underlined
PAIRS = {"**": "strong", "~~": "s", "*": "em", "_": "em"}  # the longer sign first


def _address(text, i):
    """The web address at i in a text, as far as it goes: not the comma after it, nor a bracket it doesn't open itself."""
    m = ADDRESS_RE.match(text, i)
    found = m.group() if m and not (i and (text[i - 1].isalnum() or text[i - 1] in "_/")) else ""
    while found and (found[-1] in ".,;:!?}*_~" or found[-1] == ")" and found.count(")") > found.count("(")):
        found = found[:-1]
    return found if len(found) > len("https://") else ""


def _inline(text, keep={}, linked=False, deep=False):
    """A paragraph's text as HTML, read once from left to right, with a \\0 on each side of a picture. linked: it's a link's own
    words, in which there's no other link and no code; deep: it's in some mark, where no picture can stand."""
    out, at, i, never = [], 0, 0, set()  # at: where the plain text before i begins; never: signs that nothing closes any more
    names = [tag for tag in keep if tag != ANY]
    kept = re.compile(rf"<({'|'.join(names)})\b[^<>]*>(?:\s*</\1>)?") if names else None

    def put(html, end):
        nonlocal at, i
        out.extend((escape(text[at:i], quote=False), html))
        at = i = end
    while True:
        found = NEXT_RE.search(text, i)
        if not found:
            return "".join(out) + escape(text[at:], quote=False)
        i, c = found.start(), text[found.start()]
        code, esc = _code_at(text, i, never) if c == "`" else None, ESCAPE_RE.match(text, i) if c == "\\" else None
        image, raw = IMAGE_RE.match(text, i) if c == "!" else None, kept.match(text, i) if kept and c == "<" else None
        link, tag = LINK_RE.match(text, i) if c == "[" and not linked else None, TAG_RE.match(text, i) if c == "<" else None
        web = "" if linked or c not in "<h" else _address(text, i + (c == "<"))
        web = web if web and (c == "h" or text.startswith(">", i + 1 + len(web))) else ""
        if code:
            put(escape(code[0], quote=False) if linked else f"<code>{escape(code[0], quote=False)}</code>", code[1])
        elif esc:
            put(escape(esc.group(1), quote=False), esc.end())
        elif image and linked:
            put(escape(image.group(1), quote=False), image.end())
        elif image and not deep and WEB_RE.match(image.group(2)):
            put(f'\0<img src="{escape(image.group(2))}" alt="{escape(image.group(1))}">\0', image.end())
        elif link and IMAGE_RE.fullmatch(link.group(1)) and WEB_RE.match(link.group(2)) and not deep:  # a picture that leads somewhere
            words = IMAGE_RE.fullmatch(link.group(1)).group(1) or link.group(2)
            put(f'{_inline(link.group(1), keep)}<a href="{escape(link.group(2))}">{escape(words, quote=False)}</a>', link.end())
        elif link and WEB_RE.match(link.group(2)):
            put(f'<a href="{escape(link.group(2))}">{_inline(link.group(1), keep, True, True)}</a>', link.end())
        elif link:  # to a file, or part of a page: it leads nowhere from there, so it stays as it was typed
            words, to = link.group(1), text[i + 1 + len(link.group(1)):link.end()]
            put(f"[{_inline(words, keep, linked, deep)}{escape(to, quote=False)}", link.end())
        elif c in "<\n" and BREAK_RE.match(text, i):
            put("<br>", BREAK_RE.match(text, i).end())
        elif web:
            put(f'<a href="{escape(web)}">{escape(web, quote=False)}</a>', i + len(web) + 2 * (c == "<"))
        elif raw:
            html = raw.group() if raw.group().endswith(f"</{raw.group(1)}>") else f"{raw.group()}</{raw.group(1)}>"
            alone = not text[:raw.start()].strip() and not text[raw.end():].strip()
            put(f"\0{html}\0" if not deep and (keep[raw.group(1)][0] == BLOCK or keep[raw.group(1)][0] == ALONE and alone) else html, raw.end())
        elif tag and text.find(f"</{tag.group(1)}>", i) > 0:
            end = text.find(f"</{tag.group(1)}>", i)
            put(f"{tag.group()}{_inline(text[tag.end():end], keep, linked, True)}</{tag.group(1)}>", end + len(tag.group()) + 1)
        else:
            sign = next((x for x in PAIRS if text.startswith(x, i)), None)
            end = _closed(text, i, sign, never) if sign else None
            if end:
                inner = text[i + len(sign):end]
                alone = IMAGE_RE.fullmatch(inner) and not deep  # a picture in bold is a picture
                html = _inline(inner, keep, linked, not alone)
                put(html if alone else f"<{PAIRS[sign]}>{html}</{PAIRS[sign]}>", end + len(sign))
            else:  # plain after all
                i = TICKS_RE.match(text, i).end() if c == "`" else i + len(sign or c)


def _code_at(text, i, never):
    """(the code between the backticks at i and as many after it, where that ends), or None."""
    ticks = TICKS_RE.match(text, i).group()
    if len(ticks) in never:
        return None
    for m in TICKS_RE.finditer(text, i + len(ticks)):
        if len(m.group()) == len(ticks):
            code = text[i + len(ticks):m.start()]
            return code[1:-1] if len(code) > 2 and code[0] == code[-1] == " " and code.strip() else code, m.end()
    never.add(len(ticks))
    return None


def _closed(text, i, sign, never):
    """Where the bold, italics or strikethrough that `sign` opens at i ends, or None when it opens nothing."""
    def word(k):
        return 0 <= k < len(text) and (text[k].isalnum() or text[k] == "_")

    def space(k):
        return not 0 <= k < len(text) or text[k].isspace()
    start, single = i + len(sign), len(sign) == 1
    if sign in never or space(start) or text[start] == sign[0] or single and (word(i - 1) or text[i - 1:i] == sign):
        return None
    j = start
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
        elif c == "`":
            code = _code_at(text, j, never)
            j = code[1] if code else TICKS_RE.match(text, j).end()
        elif c == "h" and _address(text, j):
            j += len(_address(text, j))
        elif c == "[" and LINK_RE.match(text, j):
            j = LINK_RE.match(text, j).end()
        elif text.startswith(sign, j):
            run = len(text[j:]) - len(text[j:].lstrip(c)) if c == "*" else len(sign)
            if single and run >= 2:  # **bold** inside *italics*: past its end, but for the star that closes both
                inner = _closed(text, j, "**", never)
                j = inner + 2 if inner else j + run - (1 if not space(j - 1) else 0) if run > 2 else j + run
                if not inner and run > 2 and not space(j - 1) and not word(j + 1):
                    return j
                continue
            if not space(j - 1) and j > start and not (single and word(j + 1)):
                return j + run - len(sign)
            j += run
        else:
            j += 1
    never.add(sign)
    return None


# ---------- HTML to Markdown ----------

VOID = {"br", "hr", "img", "input", "meta", "link", "col", "wbr"}
BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "pre", "blockquote", "table", "thead", "tbody", "tr", "hr", "section", "article"}
MARKS = {"strong": "strong", "b": "strong", "em": "em", "i": "em", "s": "s", "del": "s", "strike": "s", "u": "u", "ins": "u"}
SIGNS = {"strong": "**", "em": "_", "s": "~~", "u": None}  # None: only a tag says it


class _Node:
    def __init__(self, tag, attrs=(), inside=False):
        self.tag, self.attrs, self.kids, self.inside = tag, dict(attrs), [], inside  # kids: nodes and strings; inside: a paragraph


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("div")
        self.open = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs, any(re.fullmatch("p|h[1-6]", n.tag) for n in self.open))
        self.open[-1].kids.append(node)
        if tag not in VOID:
            self.open.append(node)

    def handle_startendtag(self, tag, attrs):
        self.open[-1].kids.append(_Node(tag, attrs, any(re.fullmatch("p|h[1-6]", n.tag) for n in self.open)))

    def handle_endtag(self, tag):
        if any(n.tag == tag for n in self.open[1:]):
            while self.open.pop().tag != tag:
                pass

    def handle_data(self, data):
        self.open[-1].kids.append(data)


def _read(html):
    tree = _Tree()
    tree.feed(html or "")
    tree.close()
    return tree.root.kids


def to_text(html, keep={}):
    try:
        parts = _texts(_read(html), keep)
    except RecursionError:
        return " ".join(unescape(re.sub(r"<[^>]*>", " ", html)).split())
    own = re.fullmatch(r"`(relay:[^`<>\n]*)`", parts[-1][1]) if parts else None
    if own:  # what a note says to relay itself is its last line, and nothing that's quoted
        return _join([*parts[:-1], ("own", f"<!-- {own.group(1)} -->")])
    text = _join(parts)
    return re.sub(r"<!--(?= relay:[^<>\n]* -->\s*\Z)", r"\\<!--", text)  # nor what somebody typed to look like it


def _join(parts):
    """Blocks as one text: [(what it is, its text), …], a blank line between them, but for points under points and for what a rule
    closes off, such as relay's own last line."""
    out = ""
    for k, (kind, text) in enumerate(parts):
        before = parts[k - 1][0] if k else None
        out += ("" if not k else "\n" if (before, kind) in (("ul", "ul"), ("hr", "p")) else "\n\n") + text
    return out


def _own(n, keep):
    """What `keep` says of a node, when it's one of the app's own: a tuple, or the function that says it in words. None for any other."""
    return keep.get(n.tag) or ("-" in n.tag and not "".join(map(_raw, n.kids)).strip() and keep.get(ANY)) or None


def _is_picture(n, keep):
    """Whether it stands by itself, as a picture does."""
    if not isinstance(n, _Node) or n.tag == "img":
        return isinstance(n, _Node)
    own = _own(n, keep)
    return isinstance(own, tuple) and (own[0] == BLOCK or own[0] == ALONE and not n.inside)


def _is_block(n, keep):
    return isinstance(n, _Node) and (n.tag in BLOCKS or _is_picture(n, keep) or any(_is_block(k, keep) for k in n.kids))


def _texts(kids, keep):
    """[(what it is, its text), …] of the blocks among some nodes; what stands between them on its own is a paragraph too."""
    parts, loose = [], []

    def flush():
        text = _lines(loose, keep)
        if text:
            parts.append(("p", text))
        loose.clear()
    for n in kids:
        if not _is_block(n, keep):
            loose.append(n)
            continue
        flush()
        if _is_picture(n, keep):
            parts.append(("p", _as_it_is(n, keep)))
        elif n.tag == "hr" or n.attrs.get("data-type") == "horizontalRule":
            parts.append(("hr", "---"))
        elif re.fullmatch("h[1-6]", n.tag):
            text = _lines([k for k in n.kids if not _is_picture(k, keep)], keep, "h")
            parts += [("h", f"{'#' * int(n.tag[1])} {text}")] if text else []
            parts += [("p", _as_it_is(k, keep)) for k in n.kids if _is_picture(k, keep)]
        elif n.tag == "pre":
            parts.append(("pre", _code_block(n)))
        elif n.tag in ("ul", "ol", "table"):
            text = _table(n, keep) if n.tag == "table" else _points(n, keep)
            parts += [(n.tag, text)] if text else []
        elif n.tag == "blockquote":
            text = _join(_texts(n.kids, keep))
            parts += [("quote", "\n".join(f"> {x}".rstrip() for x in text.split("\n")))] if text else []
        else:
            parts.extend(_texts(n.kids, keep))
    flush()
    return parts


def _raw(node):
    return node if isinstance(node, str) else "\n" if node.tag == "br" else "".join(map(_raw, node.kids))


def _as_it_is(n, keep):
    """A picture, or one of the app's own tags with what it says: how large somebody has drawn it is no part of the text."""
    if n.tag == "img":
        return f"![{re.sub(r'[][]', '', n.attrs.get('alt') or '')}]({_target(n.attrs.get('src') or '')})"
    says = _own(n, keep)[1:] or [k for k in n.attrs if k not in ("class", "style")]
    return f"<{n.tag}{''.join(f' {k}={chr(34)}{escape(n.attrs[k])}{chr(34)}' for k in says if n.attrs.get(k))}></{n.tag}>"


def _code_block(pre):
    code = next((k for k in pre.kids if isinstance(k, _Node) and k.tag == "code"), pre)
    m = re.search(r"(?:^|\s)language-(\S+)", code.attrs.get("class") or "")
    text = _raw(code).strip("\n")
    fence = "`" * max(3, 1 + max((len(x) for x in re.findall(r"^\s*(`{3,})", text, re.M)), default=0))
    return f"{fence}{m.group(1) if m else ''}\n{text}\n{fence}"


def _points(node, keep):
    out, n = [], int(node.attrs.get("start") or 1) if str(node.attrs.get("start") or 1).isdigit() else 1
    for li in (k for k in node.kids if isinstance(k, _Node) and k.tag == "li"):
        box = li.attrs.get("data-checked")
        kids = [k for k in li.kids if not (box is not None and isinstance(k, _Node) and k.tag == "label")]
        parts, mark = _texts(kids, keep), f"{n}. " if node.tag == "ol" else "- "
        text = ""
        for k, (kind, t) in enumerate(parts):
            tight = kind in ("ul", "ol") and parts[k - 1][0] != "table"
            text += ("" if not k else "\n" if tight else "\n\n") + ("***" if kind == "hr" else t)  # "- ---" is a rule, and no point
        if text:  # an empty point says nothing
            lead = mark + ({"true": "[x] ", "false": "[ ] "}.get(box, "") if node.tag == "ul" else "")
            out.append(lead + text.replace("\n", "\n" + " " * len(mark)))
            n += 1
    return re.sub(r"(?m)^ +$", "", "\n".join(out))


def _table(node, keep):
    def rows(n):
        for k in n.kids:
            if isinstance(k, _Node):
                if k.tag == "tr":
                    yield [c for c in k.kids if isinstance(c, _Node) and c.tag in ("th", "td")]
                elif k.tag != "table":
                    yield from rows(k)
    lines, down = [], {}  # down: how many more rows a cell from above covers, by column
    for row in rows(node):
        line = []

        def covered():
            while down.get(len(line)):
                down[len(line)] -= 1
                line.append("")
        for c in row:  # a merged cell stands where it begins, and what else it covers is empty
            covered()
            wide, deep = (int(c.attrs.get(x) or 1) if str(c.attrs.get(x) or 1).isdigit() else 1 for x in ("colspan", "rowspan"))
            for k in range(max(1, min(wide, 100))):
                down[len(line)] = deep - 1
                line.append("" if k else _cell(c, keep))
        covered()
        lines.append(line)
    wide = max(map(len, lines), default=0)
    if not wide:
        return ""
    out = ["| " + " | ".join(line + [""] * (wide - len(line))) + " |" for line in lines]
    return "\n".join([out[0], "|" + "---|" * wide, *out[1:]])


def _cell(c, keep):
    """A cell's text, its line breaks as <br>. What's more than words, such as a list, has at least one (_cell_html)."""
    text, before = "", None
    for kind, t in _texts(c.kids, keep):
        text += ("" if before is None else "\n" if before == kind == "p" else "\n\n") + t
        before = kind
    if "\n" in text or before not in (None, "p"):
        text = text if "\n" in text else "\n" + text
    else:  # in a single line nothing begins but words, so nothing at its start needs care
        bare = re.sub(r"\A(\d*)\\(?=[-+*#>|.)`~_])", r"\1", text)
        text = bare if _cell_html(bare, keep) == _cell_html(text, keep) else text
    return text.replace("|", "\\|").replace("\n", "<br>")


def _lines(nodes, keep, how="p"):
    """Some inline nodes as Markdown, a line break as a new line, in a paragraph ("p") or a heading ("h"). What would read as
    something else there is escaped: each text is read back, and only one that doesn't come out the same is written with more care."""
    runs = _runs(nodes, keep)
    if how == "h":
        runs = [(text.replace("\n", " "), marks) for text, marks in runs]
    for care in range(4):
        text = _marked(runs, care)
        if how == "h":
            text = text[:-1] + "\\#" if care and text.endswith("#") else text
        else:
            text = "\n".join(map(_plain_start, text.split("\n"))) if text else ""
        if care == 3 or not text or _reads_as(f"# {text}" if how == "h" else text, keep) == _words(runs):
            return text


def _words(runs):
    """What some runs say, word by word, for comparing two: whose mark a space between them has doesn't show."""
    return [(x, None if x in " \n" else marks) for text, marks in runs for x in re.split(r"([ \n])", text) if x]


def _reads_as(text, keep):
    """The words of a paragraph or a heading when it's read back, None when it isn't one any more."""
    kids = _read("".join(_blocks(text.split("\n"), keep)))
    one = kids[0] if len(kids) == 1 and isinstance(kids[0], _Node) and kids[0].tag in ("p", "h1") else None
    return one and _words(_runs(one.kids, keep))


def _plain_start(line):
    m = ITEM_RE.match(line)
    if m:
        return f"{line[:m.end(2) - 1]}\\{line[m.end(2) - 1:]}"
    return "\\" + line if HEAD_RE.match(line) or RULE_RE.match(line) or FENCE_RE.match(line) or line[:1] in (">", "|") else line


def _target(href):
    """An address as it can stand in brackets."""
    href = re.sub(r"\s", "%20", href.strip())
    return href if re.fullmatch(r"[^()]*(?:\([^()]*\)[^()]*)*", href) else href.replace("(", "%28").replace(")", "%29")


def _runs(nodes, keep):
    """What some inline nodes say, however they're nested: [(text, its marks), …], neighbours with the same marks as one. Marks are
    "strong", "em", "s", "u", an address (it's a link to there), and by themselves "code" and "raw" (a tag that's kept). A line break
    has none, a space has those that the words on both sides of it share, and an address is always a link to itself."""
    parts = []

    def add(text, marks):
        if parts and parts[-1][1] == marks and "raw" not in marks:
            text, marks = parts.pop()[0] + text, marks
        if text:
            parts.append((text, marks))

    def walk(nodes, marks):
        for n in nodes:
            if isinstance(n, str):
                text, at = re.sub(r"[ \t\r\n\f\u00a0]+", " ", n.replace("\ufe0f", "")), 0  # an editor drops that one as somebody types
                for m in re.finditer("https?://", text) if not any(":" in x for x in marks) else ():
                    web = _address(text, m.start()) if m.start() >= at else ""
                    if web:
                        add(text[at:m.start()], marks)
                        add(web, marks | {web})
                        at = m.start() + len(web)
                add(text[at:], marks)
            elif n.tag == "br":
                add("\n", frozenset())
            elif _own(n, keep):
                own = _own(n, keep)
                add(*((_as_it_is(n, keep), frozenset({"raw"})) if isinstance(own, tuple) else (own(n.attrs), marks)))
            elif n.tag == "img":
                add(_as_it_is(n, keep), frozenset({"raw"}))
            elif n.tag == "code":  # no other mark goes with it, in any editor
                code = " ".join(_raw(n).replace("\ufe0f", "").split())
                add(code or " ", frozenset({"code"}) if code else marks)
            elif n.tag == "a" and WEB_RE.match((n.attrs.get("href") or "").strip()):
                walk(n.kids, frozenset({*(x for x in marks if ":" not in x), _target(n.attrs["href"])}))
            elif n.tag == "a" and n.attrs.get("href") and not re.match(r"\s*(?:javascript|data|vbscript):", n.attrs["href"], re.I):
                add("[", marks)
                walk(n.kids, marks)
                add(f"]({_target(n.attrs['href'])})", marks)
            elif n.tag not in ("input", "style", "script"):
                walk(n.kids, marks | {MARKS[n.tag]} if n.tag in MARKS else marks)
    walk(nodes, frozenset())
    found = parts[:]
    parts.clear()
    between = last = None  # what stands between the words before and the next: (" " or a line break, the marks it would have)
    for text, marks in found:
        for k, line in enumerate([text] if marks & {"code", "raw"} else re.sub(" {2,}", " ", text).split("\n")):
            words = line if marks & {"code", "raw"} else line.strip(" ")
            if k:
                between = ("\n", frozenset())
            elif line[:1] == " " and words != line and not between:
                between = (" ", (last or marks) & marks)
            elif between:
                between = (between[0], between[1] & marks)
            if words and between and last is not None:
                add(*between)
            if words:
                add(words, marks)
                between, last = None, marks
            if line[-1:] == " " and words and words != line and between is None:
                between = (" ", marks)
    return parts


def _marked(runs, care):
    """Runs as Markdown, with as much care as it takes. The mark that reaches furthest goes around the others, and of those that
    reach as far always the same one, so it doesn't matter how an app nests them. With the most care a mark is a tag: no sign can
    say that part of a word is in italics."""
    out = ""
    while runs:
        (text, marks), signs = runs[0], [*SIGNS, *(m for m in runs[0][1] if ":" in m)]
        if text[:1] in (" ", "\n") and marks - {"code", "raw"}:  # where two marks overlap, neither can begin with a space
            out, runs = out + text[0], [(text[1:], marks)] * (len(text) > 1) + runs[1:]
            continue
        reach = {m: next((k for k, run in enumerate(runs) if m not in run[1]), len(runs)) for m in signs if m in marks}
        if not reach:
            out += _code(text) if "code" in marks else text if "raw" in marks or not care else _escaped(text, care > 1)
            runs = runs[1:]
            continue
        mark = max(reach, key=reach.get)
        group, runs = [(t, m - {mark}) for t, m in runs[:reach[mark]]], runs[reach[mark]:]
        if mark in SIGNS:
            sign = SIGNS[mark] if care < 3 else None
            out += f"{sign}{_marked(group, care)}{sign}" if sign else f"<{mark}>{_marked(group, care)}</{mark}>"
        elif group == [(mark, frozenset())] and _address(mark, 0) == mark:
            out += f"<{mark}>" if care else mark
        else:
            # "Done!" before a link makes no picture of it: the sign is escaped, unless it is already.
            out = re.sub(r"((?<!\\)(?:\\\\)*)!\Z", r"\1\\!", out) + f"[{_marked(group, care)}]({mark})"
    return out


def _code(text):
    ticks = "`" * (1 + max((len(x) for x in re.findall("`+", text)), default=0))
    pad = " " if text[:1] == "`" or text[-1:] == "`" else ""
    return f"{ticks}{pad}{text}{pad}{ticks}"


def _escaped(text, all=False):
    """A plain text as Markdown: as it is where that reads the same by itself, else with what isn't plain in it escaped."""
    if not any(c in text for c in SPECIAL) or not all and unescape(re.sub(r"</?a\b[^<>]*>", "", _inline(text))) == text:
        return text
    return re.sub(r"([\\`*_\[\]<>~])", r"\\\1", text)


# ---------- a text that's written again ----------

class _Cuts(HTMLParser):
    """Where the blocks of a text begin in its HTML: only those that are in no other."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.lines, self.deep, self.found = [0, *(m.end() for m in re.finditer("\n", html))], 0, []
        self.feed(html)
        self.close()

    def handle_startendtag(self, tag, attrs):
        if not self.deep:
            line, column = self.getpos()
            self.found.append(self.lines[line - 1] + column)

    def handle_starttag(self, tag, attrs):
        self.handle_startendtag(tag, attrs)
        self.deep += tag not in VOID

    def handle_endtag(self, tag):
        self.deep = max(0, self.deep - (tag not in VOID))


def _pieces(html, keep):
    """[(what it says, its HTML), …] of a text's blocks. One that says nothing, such as an empty line, goes with the one before it."""
    whole = re.fullmatch(r"\s*<div>(.*)</div>\s*", html or "", re.S)
    if whole and len(_Cuts(html).found) == 1:  # some put all of it in one
        return _pieces(whole.group(1), keep)
    cuts, out = _Cuts(html or "").found, []
    for start, end in zip([0, *cuts], [*cuts, len(html or "")]):
        piece = html[start:end] if html else ""
        says = to_text(piece, keep)
        if says or not out:
            out.append([says, piece])
        else:
            out[-1][1] += piece
    return out


def merged(old, new, keep={}):
    """A text's new HTML, in which each block that says what it did before (old) is as somebody has made it there: a colour, a callout, an empty line.
    All of it says what `new` says."""
    was, now = _pieces(old, keep), _pieces(new, keep)
    out, at = [], 0
    for a, b, n in difflib.SequenceMatcher(None, [x for x, _ in was], [x for x, _ in now], autojunk=False).get_matching_blocks():
        out += [html for _, html in now[at:b] + was[a:a + n]]
        at = b + n
    html = "".join(out)
    return html if to_text(html, keep) == to_text(new, keep) else new
