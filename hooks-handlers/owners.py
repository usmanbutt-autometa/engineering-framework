#!/usr/bin/env python3
"""Protected code: the parts of a repo that change only with the yes of whoever knows them best (rules.md, "Protected code").

Which parts those are, and whose yes they need, the team decides itself, in its technical meeting, and writes into the file GitHub has for that, CODEOWNERS.
relay keeps no list of its own, and no repo starts with one. So GitHub asks those people for a review by itself, whoever opens the pull request, and where its
branch rules allow it, it holds the merge as well. relay's guard does for every merge that goes through Claude (guard_rules.check_owners).

The patterns are GitHub's: nearly git's own for what to ignore, and the last line that fits a file is the one that counts."""
import collections
import functools
import re

FILES = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")  # where GitHub looks, and the first it finds counts
EVERYTHING = ("*", "**", "/**", "**/*", "/*")  # a line for all there is says who's asked to look, and protects nothing by itself

Line = collections.namedtuple("Line", "pattern owners")


def lines(text):
    """The lines of such a file that say something, in order. A line with no owner takes what it names out of the ones above it."""
    found = []
    for line in (text or "").lstrip("\ufeff").split("\n"):
        line = re.sub(r"(?:^|(?<=\s))#.*", "", line).strip()
        words = re.split(r"(?<!\\)\s+", line) if line else []
        found += [Line(words[0].replace("\\ ", " "), tuple(words[1:]))] if words else []
    return found


@functools.lru_cache(maxsize=None)
def pattern_re(pattern):
    """What a pattern fits, as GitHub reads it: a folder with all that's in it, also deeper down, but "docs/*" only what's right in there."""
    anchored = "/" in pattern.rstrip("/")
    body = pattern.strip("/")
    out, i = "", 0
    while i < len(body):
        if body.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif body.startswith("**", i):
            out, i = out + ".*", i + 2
        elif body[i] in "*?":
            out, i = out + ("[^/]*" if body[i] == "*" else "[^/]"), i + 1
        else:
            out, i = out + re.escape(body[i]), i + 1
    end = "/.*" if pattern.endswith("/") else "" if anchored and re.search(r"(?:^|/)\*$", body) else "(?:/.*)?"
    return re.compile(("" if anchored else "(?:.*/)?") + out + end)


def fits(pattern, path):
    return bool(pattern_re(pattern).fullmatch(path))


def of(text, path):
    """Whose yes a change to a file needs, by the last line of the file that fits it: (the pattern, the owners), or None when it isn't protected."""
    return by(lines(text), path)


def by(said, path):
    """The same, by the lines of the file."""
    found = next((line for line in reversed(said) if fits(line.pattern, path)), None)
    return found if found and found.owners and found.pattern not in EVERYTHING else None


def protected(text):
    """The lines that protect something."""
    return [line for line in lines(text) if line.owners and line.pattern not in EVERYTHING]


def touched(text, paths):
    """{the pattern: (its owners, the files)} of the protected code among some files."""
    found, said = {}, lines(text)
    for path in dict.fromkeys(paths):
        line = by(said, path)
        if line:
            found.setdefault(line.pattern, (line.owners, []))[1].append(path)
    return found
