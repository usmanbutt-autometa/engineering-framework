#!/usr/bin/env python3
"""What relay says in the team's chat: that something waits for somebody, as soon as somebody else's step has made it theirs, and that a release is out.

A ticket action calls `after` once it's done (tickets.py). Whose turn that makes it is what `waiting` would say too (turns.py); here it's worked out from
the step alone (NEWS), so it takes hardly any more calls to the ticket app. Nothing is said of what's now the user's own turn.

A message goes out in the name of whoever did the step, so it says what they would: "I tried this, and it isn't right yet". It's for somebody who reads it on
a phone and may know nothing of code: a sentence or two, with what was said about it. No kind, stage or number of relay's stands in them; the number and the
command to go on with are below, in small print.

Who has which role, each person says in the chat itself once they've signed in there (introduce). The app's side is its connector,
connectors/chat/<app>.py, picked by chat.kind in the project's settings (tickets.md, "Telling the others").

A message is an extra. One that can't be sent undoes nothing and stops nothing: the action says so in a line of its own.
"""
import json
import re
import subprocess

import acting
import relay_config
import tickets
from tickets import KINDS, ROLES, STAGES, WORK, Refused

PO, EO, PE, CPO, CEM = "product_owner", "engineering_owner", "principal_engineer", "chief_product_officer", "client_expectation_manager"
OWNERS = tickets.APPROVERS["release"]
ONLY_THERE = "A yes counts only there, not as an answer here."  # with the command for an approval: on a phone, this is where people answer
SOON = 10  # seconds for a call to the ticket app that a message waits for; all of them together have twice that
MOST, LINES = 600, 10  # characters and lines of what somebody said that a message repeats
# What a comment has for whoever reads it as a page, with headings and links, and a chat would show as signs.
SIGNS = ((re.compile(r"<!--.*?-->", re.S), ""), (re.compile(r"!?\[([^\[\]\n]*)\]\([^\s()]*\)"), r"\1"), (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"), r"\1"),
         (re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"), r"\1"), (re.compile(r"^#{1,6}[ \t]+", re.M), ""), (re.compile(r"\n\s*\n"), "\n"))


class News:
    """Something to say. to: the roles whose turn it is, () for everybody; words: what it says, in pieces, of which (text, address) is a link; quote: what
    was said about it; run: what they type to go on with it, or else number: what it's called on the tickets. person: whose item it is, who alone is told when
    they're one of several with that role. account: for one person, whatever their role. Both are what somebody is called on the tickets. called: all that
    person may be called, for one who is written to by name where nobody there is known by any of these. about: the item it's about, where that's another one
    than the action's. also: a word on what they type."""

    def __init__(self, to, words, quote="", run="", number="", person="", account="", about=None, also="", called=()):
        self.to, self.words, self.quote, self.run, self.number, self.person, self.account, self.about = to, words, quote, run, number, person, account, about
        self.also, self.called = also, called


def link(item):
    """An item by what it's called, as a link. A design's title ends with that word (skills/tad), and the sentence says it already."""
    return re.sub(r"\s*[:,-]?\s+design$", "", item.title, flags=re.I) if item.kind == "tad" else item.title, item.url


def number(item):
    return "" if item.kind in ("release", "sprint", "meeting", "roadmap") else f"#{item.id}" if item.id.isdigit() else item.id


def building(item):
    return f"/relay:{'implement' if item.kind in ('ticket', 'chore') else 'fix'} {item.id}"


def day(date):
    return f"{date.day} {date:%B}"


def brief(text):
    """What somebody said, short enough for a chat, and without what only looks good on a page."""
    text = (text or "").strip()
    start = text[:8 * MOST]  # more of it than is ever shown
    for sign, instead in SIGNS:
        start = sign.sub(instead, start)
    whole = "\n".join(line.rstrip() for line in start.strip().split("\n"))
    cut = "\n".join(whole.split("\n")[:LINES])
    cut = cut if len(cut) <= MOST else cut[:MOST].rsplit(None, 1)[0]
    return cut + ("" if cut == whole and len(text) <= 8 * MOST else "\u2026")


# ---------- what each action makes whose turn ----------

def created(args, item, tool):
    this = link(item)
    if item.kind == "bug":
        return [News((EO,), ["I found a bug: ", this], run=building(item))]
    if item.kind == "ui":
        return [News((EO,), ["I'd like this to look or read differently: ", this], run=building(item))]
    if item.kind == "meeting" and item.stage == "open":
        return took_on(item, item.body)
    return arrived(item, None, "") + worth_a_word(item, tool)


def worth_a_word(item, tool):
    """To the principal engineer, who needn't be at a planning or a release: what in this one they may want a say in, before it's too late for that."""
    at = (item.kind, item.stage)
    if at not in (("sprint", "planning"), ("release", "in_review")):
        return []
    import sprints
    every = {i.id: i for i in tool.find()}
    if item.kind == "sprint":
        lines = [f"- {i.title}: {why}" for i, why in sprints.worth_a_word(tickets.listed(item.body), every)]
        return [News((PE,), ["We plan ", link(item), " next. You may want a say in this before we do:"], "\n".join(lines), "/relay:status")] if lines else []
    within = [every[i] for i in tickets.listed(item.body) if i in every]
    deployed = [i.title for i in within if tickets.deployment(tool.notes(i.id))[0] == "approved" or any("deployed" in why for why in sprints.weighs(i, every))]
    return [News((PE,), [link(item), " waits for both owners. It changes how the product is deployed, so you may want to be there when it goes out:"],
                 "\n".join(f"- {title}" for title in deployed))] if deployed else []


def took_on(item, text, before=()):
    """What each role has taken on in a meeting, or in a sprint's planning, that wasn't in it before."""
    fresh = [tickets.whose(need) for need in tickets.promised(item.kind, text) if need not in before]
    took = [(role, [what for roles, _, what in fresh if role in roles]) for role in ROLES]
    return [News((role,), ["This is yours from planning " if item.kind == "sprint" else "This is yours from our meeting ", link(item), ":"], "\n".join(what))
            for role, what in took if what]


def moved(args, item, tool):
    news = arrived(item, item.was, args.text)
    if item.kind in tickets.APPROVERS and item.stage == "in_review":
        notes = tool.notes(item.id)
        changes = since(notes)
        if changes is not None:  # they have seen it before, so what they want to know is what's different
            state, left = tickets.judge(item, notes, item.parent and tool.get(item.parent))
            news = [] if state == "approved" else [look_again(item, args.text or changes, left)]
    news += worth_a_word(item, tool)
    if item.then:  # the sprint that was planned begins as this one closes
        news = arrived(item.then, "planned", "")
        for n in news:
            n.about = item.then
    return news + ([] if not args.to or not args.text.strip() or any(args.to in n.to for n in news) else noted(args, item, args.text))


def since(notes):
    """What was changed in a design or a release since somebody last answered for it, in the words of whoever changed it. None when nobody has yet."""
    import turns  # here, since most actions don't need it
    said = [n.text for n in notes if n.trusted]
    answered = [i for i, text in enumerate(said) if tickets.MARK_RE.search(text)]
    if not answered:
        return None
    found = [(text, turns.REVISED_RE.match(text)) for text in said[answered[-1] + 1:]]
    return "\n".join(text[m.end():].strip() for text, m in found if m)


def look_again(item, changes, left=()):
    """To whoever approves something that has changed since they, or the other owner, last looked. left: who hasn't answered for it as it is now."""
    return News(left or tickets.APPROVERS[item.kind],
                ["I've changed the design for " if item.kind == "tad" else "I've changed ", link(item), ". Can you look at it again?"], changes,
                f"/relay:approve {item.id}", also=ONLY_THERE)


def arrived(item, was, text):
    """What it is to somebody else that an item is at its stage now, and where it was before (None for a new one)."""
    kind, at, this = item.kind, item.stage, link(item)
    if (kind, at) == ("rd", "ready"):
        return [News((EO,), [this, " is no longer on hold, so you can go on with it."] if was == "on_hold" else
                     ["I've written down what we need for ", this, ". Can you work out how to build it?"], run=f"/relay:tad {item.id}")]
    if (kind, at) == ("tad", "in_review"):
        return [News((PE,), ["The design for ", this, " is ready. Can you look at it and approve it?"], text, f"/relay:approve {item.id}", also=ONLY_THERE)]
    if (kind, at) == ("roadmap", "approved") and not item.back:  # its approval was cut short, and has gone through now
        return [News((PO, CEM), [this, " is approved. It counts from now on."], text or changed(item), "/relay:roadmap")]
    if (kind, at) == ("roadmap", "in_review"):
        return [News((CPO,), [this, " is ready. Can you look at it and approve it?"], text or changed(item), f"/relay:approve {item.id}", also=ONLY_THERE)]
    if (kind, at) == ("release", "in_review"):
        return [News(OWNERS, [this, " is ready to go out. Can you approve it?"], text, f"/relay:approve {item.id}", also=ONLY_THERE)]
    if (kind, at) == ("release", "released"):
        new = tickets.sections(item.body).get("What people will notice", "")
        return [News((), [this, " is out. Here's what's new:" if new else " is out."], new)]
    if (kind, at) == ("release", "rolled_back"):
        return [News((), ["We've taken ", this, " back:"], text)]
    if (kind, at) == ("sprint", "active"):
        days, goal = tickets.dates(item.body), tickets.sections(item.body).get("Goal", "")
        return [News((EO,), [this, f" has started{f', and runs until {day(days[1])}' if days else ''}.{' Our goal:' if goal else ''}"], goal, "/relay:status"),
                *took_on(item, item.body)]
    if STAGES.get(kind) != WORK or kind == "chore":
        return []
    if at == "staging":
        return [News((PO,), [this, " is ready for you to try."], text, f"/relay:test {item.id}")]
    if at == "ready_for_release":
        return [News((EO,), ["I tried ", this, ", and it works."], text, "/relay:release", person=item.person)]
    if at == "todo" and was in ("staging", "ready_for_release"):
        return [News((EO,), ["I tried ", this, ", and it isn't right yet:"], text, building(item), person=item.person)]
    return []


def changed(roadmap):
    """What's different on a roadmap from the one before, as its own text says it."""
    return tickets.sections(roadmap.body).get("What changed, and why", "")


def to_deploy(args, item, _):
    """A pull request that changes how the product is deployed: the principal engineer's yes comes before its merge."""
    return [News((PE,), ["What we've built for ", link(item), " changes how it's deployed. Can you look at it and approve it?"], args.text,
                 f"/relay:approve {item.id}", also=ONLY_THERE)]


def approved(args, item, state):
    if STAGES.get(item.kind) == WORK:
        return [News((EO,), ["I've approved how ", link(item), " is deployed, so it can be merged."], args.text, number=number(item), person=item.person)]
    if item.kind == "tad":
        left = "\n".join(f"- {x}" for x in args.point)
        more = " There's something for its tickets to settle:" if left and not args.text.strip() else ""
        return [News((EO,), ["I've approved the design for ", link(item), "." + more],
                     f"{args.text}\n{left}", f"/relay:tickets {item.parent}")]
    if item.kind == "roadmap":
        return [News((PO, CEM), ["I've approved ", link(item), ". It counts from now on."], args.text or changed(item), "/relay:roadmap")]
    if state != "approved":
        return []  # the other owner still has to look, and was told when it was handed on
    return [News((EO,), ["I've approved ", link(item), " as well, so it can go out now."], args.text, f"/relay:release {item.title}")]


def sent_back(args, item, _):
    if STAGES.get(item.kind) == WORK:
        return [News((EO,), ["How ", link(item), " is deployed needs a change before it can be merged:"], args.text, number=number(item), person=item.person)]
    if item.kind == "tad":
        return [News((EO,), ["The design for ", link(item), " needs a change before I can approve it:"], args.text, f"/relay:tad {item.parent}")]
    if item.kind == "roadmap":
        return [News((PO,), [link(item), " needs a change before I can approve it:"], args.text, "/relay:roadmap")]
    return [News((EO,), [link(item), " can't go out like this yet:"], args.text, f"/relay:release {item.title}")]


def noted(args, item, text):
    if not args.to or not item.open:
        return []  # nobody is told of a note on something that's finished (tickets.md)
    return [News((args.to,), ["I have a question about " if "?" in text else "About ", link(item), ":"], text, number=number(item),
                 person=item.person if args.to == EO else "")]  # the one whose ticket it is answers for how it's built, and for nothing else


def revised(args, item, record):
    """A change to what somebody else is to go by, or to approve, or to what they took on. record: the new text of a meeting or a sprint that counts by now."""
    if item.kind == "rd" and item.stage in tickets.BUILDABLE:
        news = [News((EO,), ["I've changed what we need for ", link(item), ":"], args.why, f"/relay:tad {item.id}")]
    elif item.kind in tickets.APPROVERS and item.stage in ("in_review", "approved") and not item.back:
        news = [look_again(item, args.why)]
    elif item.kind in ("meeting", "sprint"):
        news = took_on(item, record, () if item.stage == "expected" else tickets.promised(item.kind, item.body))
    else:
        news = []
    return news + ([] if not args.to or any(args.to in n.to for n in news) else [News((args.to,), ["I've changed ", link(item), ":"], args.why, number=number(item))])


def came(args, item, what):
    """Something from outside the team, which the item had to wait for."""
    return [] if item.kind in ("meeting", "sprint") else [News((EO,), ["Something ", link(item), " was waiting for has come:"], what, building(item), person=item.person)]


def assigned(args, item, account):
    run = building(item) if STAGES.get(item.kind) == WORK else ""
    return [News((), ["I've put your name on ", link(item), "."], run=run, number=number(item), account=account)] if account else []


PR_RE = re.compile(r"https?://[^/\s]+/([^/\s]+/[^/\s]+)/pull/\d+")


def to_merge(project, args, item, tool):
    """A pull request that waits for the one person the settings name for its merges, who may have no role here and no other way to hear of it: each, for work with
    one in several repos. Where nobody is named, whoever built it has the engineering owner's yes to get, in their own session."""
    if args.action != "move" or item.stage != "in_review" or STAGES.get(item.kind) != WORK:
        return []
    repos = [r for r in project.cfg.get("repos") or () if isinstance(r, dict)] if isinstance(project.cfg.get("repos"), list) else []
    at = [next((r for r in repos if str(r.get("github") or "").casefold() == m.group(1).casefold()), None) for m in PR_RE.finditer(args.text)]
    who = dict.fromkeys(relay_config.merger_names(relay_config.Project(project.cfg, project.config_root, "member", r) if r else project) for r in at or [None])
    return [News((), [link(item), " is built, and its pull request waits for you: can you read it, and merge it on GitHub?"], args.text, number=number(item),
                 account=names[0], called=names) for names in who if names and not own(tool, names)]


def own(tool, names):
    """Whether one of these is whoever sits here: what the ticket app calls them, or GitHub, which most people are called something else on."""
    def says(ask):
        try:
            return {called(x) for x in ask() if x}
        except (Refused, OSError, subprocess.SubprocessError, ValueError, AttributeError):
            return set()  # it's asked only so as not to tell them of their own

    def github():
        d = json.loads(subprocess.run(["gh", "api", "user"], capture_output=True, encoding="utf-8", errors="replace", timeout=SOON).stdout)
        return d.get("login"), d.get("name")
    wanted = {called(x) for x in names}
    return bool(wanted & says(lambda: [tool.mine()]) or wanted & says(github))


NEWS = {"create": created, "move": moved, "approve": approved, "send-back": sent_back, "ask-approval": to_deploy, "note": noted, "revise": revised, "got": came, "assign": assigned,
        "standup": lambda args, item, before: took_on(item, item.body, tickets.promised("meeting", before))}


# ---------- saying it ----------

def of(project):
    """The project's chat, through its connector."""
    return tickets.load("chat", project.chat["kind"]).connect(project.chat)


def after(project, t, args, done, out=print):
    """Tell the others what an action has just done, where that makes it their turn, and everybody what's for all. t: the actions, with the roles of whoever
    did it; done: (the item, what else the action knows of it), None for one that changed nothing."""
    if done is None or not project.chat:
        return
    chat, told, was, now = None, "nobody", {}, {}  # was, now: {an item's ID: the address of the first message about it}, before this and after it
    try:
        item, more = done
        news = [n for n in NEWS[args.action](args, item, more) + to_merge(project, args, item, t.tool) if n.account or not n.to or set(n.to) - set(t.roles)]
        if not news:
            return
        chat = of(project)
        for id in dict.fromkeys(subject(n.about or item) for n in news):  # before the chat is asked anything, since it has only some seconds for all of it
            was[id] = now[id] = "" if args.action == "create" and id == item.id else first(t, chat, id)  # nobody has said anything of a new one yet
        people = chat.people()
        for n in news:
            id = subject(n.about or item)
            said, now[id] = tell(chat, people, n, t.roles, now[id] or "")
            if said:
                out(said)
                told = "nobody else"
    except Exception as e:  # what was asked for is done: a message about it is an extra
        out(f"That's done, but {told} was told in the team's chat: {why(e)}")
    else:
        try:
            _, there, name = next((p for p in people if p[0] == chat.me), (chat.me, (), ""))
            mine = does_here(project, there)
            # A role that has changed, or was said too long ago, or before they had a name on the tickets.
            if mine is not None and not (chat.introduced(acting.said(mine)) and (name or not mine)):
                introduce(project, t.tool, chat, mine)
        except Exception as e:  # it's tried again with the next message
            out(f"{UNKNOWN}: {why(e)}")
    for id, at in now.items():  # last, whatever happened: the ticket app may take its time, and nobody is to wait for their message
        if was[id] is not None and at != was[id]:  # one that couldn't be read may have a thread, which goes on with the next message
            keep(t, chat, id, at, out)


def subject(item):
    """The ID of the item that a message about this one belongs with: a design is talked about with what it's for."""
    return item.parent if item.kind == "tad" and item.parent else item.id


def first(t, chat, id):
    """The address of the first message about an item, from the team's newest note on it that says so, or "" where none does. Only one in the project's own
    channel counts. None when the notes can't be read soon: the message goes out all the same, since only its thread hangs on them."""
    long = getattr(t.tool, "seconds", None)
    t.tool.seconds = SOON
    try:
        for _ in range(2):  # now and then a call is dropped, and the next one isn't
            try:
                return next((at for at in map(tickets.talked, reversed(t.tool.notes(id))) if chat.holds(at)), "")
            except Exception:
                pass
        return None
    finally:
        t.tool.seconds = long


def keep(t, chat, id, at, out):
    """Leave a note on an item that says where it's talked about: so everybody's relay answers there, and whoever reads the item finds the talk."""
    try:
        t.comment(id, t.says(tickets.TALK.format(chat.NAME, at)))
    except Exception as e:
        out(f"Item {id} got no note of where it's talked about ({why(e)}). There's nothing to do: the next message about it begins another thread")


UNKNOWN = "The team's chat doesn't know their role yet"


def why(e):
    return str(e) if isinstance(e, Refused) else f"something went wrong there ({type(e).__name__}: {e})"


def called(name):
    """A name as it's compared: a chat may give it back without the signs it uses for bold, and with other quotes."""
    return name.replace("*", "").replace("\u2019", "'").strip().casefold()


def tell(chat, people, n, mine, thread=""):
    """Write one message, as an answer to the first one about the same thing where there is one (thread, its address). (what to tell the user of it, or None
    when it turns out to be nobody's turn but their own; the address of the first one from now on)"""
    nobody, byname = [], ""
    if n.account:
        known = [p for p in people if p[2] and called(p[2]) in {called(x) for x in (n.account, *n.called)}]
        to = [p for p in known if p[0] != chat.me]
        if not to and (known or not n.called):
            return None if known else f"told nobody in {chat.NAME}: nobody has said there that they're {n.account} on the tickets", thread
        byname = "" if to else n.called[-1]
    else:
        to, named = [], {called(x) for x in (n.person, *n.person.split(","))} - {""}  # an item may have several people's names on it
        for role in (r for r in n.to if r not in mine):
            has = [p for p in people if role in p[1]]
            to += [p for p in [p for p in has if called(p[2]) in named] or has if p[0] != chat.me]
            nobody += [] if has else [role]
        if n.to and not to and not nobody:
            return None, thread
    words, quote = [*(x for who in [ROLES[role] for role in nobody] + [byname] * bool(byname) for x in ((who, ""), ": ")), *n.words], brief(n.quote)
    tickets.no_secrets(quote, *(w if isinstance(w, str) else w[0] for w in words))  # one that somebody has typed in the ticket app stays there
    thread = chat.say(list(dict.fromkeys(p[0] for p in to)), words, quote, n.run, n.number, thread, n.also)
    if not n.to and not n.account:
        return f"told everybody in {chat.NAME}", thread
    if byname:
        return f"wrote it in {chat.NAME} for {byname}, without a mention: nobody has said there that they're {' or '.join(n.called)} on the tickets", thread
    whose = f"{n.called[-1]}, who allows the merge," if n.called else "whoever takes it" if n.account else \
        "the " + " and the ".join(ROLES[r] for r in n.to if r not in mine and r not in nobody)
    return "; ".join([f"told {whose} in {chat.NAME}"] * bool(to) + [
        f"wrote it in {chat.NAME} for the {' and the '.join(ROLES[r] for r in nobody)}, without a mention: nobody has signed in there with that role yet "
        "(each person does once, `tickets.py sign-in chat`)"] * bool(nobody)), thread


# ---------- what was answered there ----------

def reads(project):
    """Whether the team lets relay read the answers in its own threads in the chat (chat.reads)."""
    return bool(project and project.chat and project.chat.get("reads") is True)


def answered(project, item, chat=None, above=None):
    """What the team has said in the chat on an item since relay began its thread there, where the settings let relay read that (chat.reads): [(the roles of whoever
    said it, what they're called on the tickets, the words, when)], without what's on the item already. Talk until somebody brings it here. above: the notes of the
    item it's talked about with, for a design (subject)."""
    if not reads(project):
        return []
    chat = chat or of(project)
    at = next((at for at in map(tickets.talked, reversed((item.notes if above is None else above) or [])) if at and chat.holds(at)), "")
    said = chat.answers(at) if at else []
    who = {member: (does, account) for member, does, account in chat.people()} if said else {}
    here = {bare(n.text) for n in item.notes or []}
    found = [(*who.get(member, ((), "")), words, when) for member, words, when in said]
    return [(roles, account, words, when) for roles, account, words, when in found if bare(said_there(roles, account, words, when, chat.NAME)) not in here]


def said_there(roles, account, words, when, called):
    """How what somebody said in the chat stands on an item, whole, so that a short word like "yes" is told from any other: with who, where and the minute."""
    who = " and ".join(ROLES[r] for r in roles)
    return (f"**{who}:** " if who else f"{account or 'Somebody on the team'}: ") + f"in {called}, {when[:10]} {when[11:16]} UTC: {words}"


def bare(text):
    """Only the letters and the numbers of a text: an app writes what stands out its own way."""
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def brought(t, item, said, called):
    """Put what was said in the chat on the item, each thing in the name of whoever said it there. [(who, why)] of what can't stand on one, which is left out."""
    left = []
    for roles, account, words, when in said:
        try:
            tickets.no_secrets(words)
            t.honest(words)
        except Refused as e:
            left.append((" and ".join(ROLES[r] for r in roles) or account or "somebody", str(e)))
            continue
        t.tool.note(item.id, said_there(roles, account, words, when, called))
    return left


# ---------- what relay says by itself ----------

WEEKLY = ("client_expectation_manager", "chief_product_officer", "principal_engineer")  # whom it's for: those who look after the product from further away


def weekly(project, t, item, out=print, strict=False):
    """Say that a week's report (item) is there, with the few lines on how it stands: where the settings name a channel for the reports of several products
    (reports.channel), there, else in the project's own. It mentions those it's for who have said in the project's channel what they do. strict: refuse when it
    can't be said, where nobody reads what this prints. Where it was said in the project's own channel, or ""."""
    if not project.chat:
        return ""
    where = (project.cfg.get("reports") or {}).get("channel")
    try:
        own = of(project)
        to = [who for who, does, _ in own.people() if set(does) & set(WEEKLY) and who != own.me]
        chat = tickets.load("chat", project.chat["kind"]).connect({**project.chat, "channel": where}) if where else own
        words, quote = ["This week in ", (str(project.cfg.get("project") or "the project"), item.url), ":"], brief(tickets.sections(item.body).get("In short", ""))
        tickets.no_secrets(quote)
        at = chat.say(to, words, quote)
    except Exception as e:  # the report is there: a message about it is an extra
        said = ("in the channel for reports, reports.channel in the settings: " if where else "") + why(e)
        if strict:
            raise Refused(said)
        out(f"That's done, but nobody was told in the team's chat: {said}")
        return ""
    out(f"told {'those it is for' if to else 'everybody'} in {chat.NAME}")
    if not own.holds(at):
        return ""
    keep(t, own, item.id, at, out)
    return at


def daily(project, lines, out=print, under=""):
    """Say what's still open, in one message with a line for each (clock.py). lines: [(the roles it's for, what it says, in pieces)]. Everybody who has one of
    them is mentioned; a role that nobody has said there that they have is named. under: the address of a message of the same day, in whose thread it goes."""
    if not project.chat:
        out("the project has no chat, so nobody was told")
        return
    chat, said = of(project), []
    people = chat.people()
    for roles, words in lines:
        to = list(dict.fromkeys(who for who, does, _ in people if set(does) & set(roles)))
        missing = [] if to else [(" and ".join(ROLES[r] for r in roles if r in ROLES), ""), ": "]
        tickets.no_secrets(*(w if isinstance(w, str) else w[0] for w in words))
        said.append((to, [*missing, *words]))
    chat.listed(["This is still open:"] if len(said) > 1 else [], said, under)
    out(f"told the team in {chat.NAME}")


# ---------- who's who, and signing in ----------

def does_here(project, there=()):
    """The roles whoever sits here has in this project for good: those they picked, or where they never have, the ones this session was started with (nobody
    sits at an agent's, and picks). there: what the chat says of them already. Somebody may have a window for each of their roles, so those add up."""
    mine = acting.chosen(project)
    if mine is None and acting.named():
        mine = [r for r in ROLES if r in (*acting.named(), *there)]
    return mine


def introduce(project, tool=None, chat=None, mine=None):
    """Have the chat say what whoever sits here does in this project. What to tell them, or None when there's nothing new."""
    if mine is None and does_here(project) is None:
        return None
    chat, account = chat or of(project), ""
    if mine is None:
        mine = does_here(project, next((p[1] for p in chat.people() if p[0] == chat.me), ()))
    if mine:
        try:
            account = (tool or tickets.tool_of(project)).mine()
        except Refused:
            pass  # they can be mentioned all the same
    if not chat.introduce(acting.said(mine), account):
        return None
    return f"{chat.NAME} says there now that they're the {acting.said(mine)}, so relay mentions them when it's their turn" if mine else \
        f"what {chat.NAME} said there of their role is gone, so relay mentions them no more"


def after_role(project, out=print):
    """Once somebody has picked their role for good, or has a name on the tickets: the chat gets to know it, or they get to know that there's a chat."""
    if not project.chat:
        return
    try:
        said = introduce(project)
    except Exception as e:
        said = f"{UNKNOWN}: {why(e)}"
    if said:
        out(said)


def sign_in(project, again=False):
    """Whoever sits here signs in to the team's chat, and is known there by their roles from then on. What to tell them. Somebody who has done so already
    isn't asked once more, except to be somebody else there (again)."""
    if not project.chat:
        raise Refused("this project has no chat for relay to write in: `chat` in its settings says which (config.md, \u201cThe team's chat\u201d)")
    module = tickets.load("chat", project.chat["kind"])
    chat, said = (None if again else module.signed_in(project.chat)) or module.sign_in(project.chat)
    try:
        more = introduce(project, None, chat)
        if does_here(project) is None:
            more = "They haven't picked their role here yet: once they have (relay:role), relay knows when to mention them"
    except Refused as e:
        more = None if str(e) in said else f"{UNKNOWN}: {e}"  # sign_in may have said why already
    return ". ".join(filter(None, [said, more]))


def make_app(project, kind=None):
    """Open the page where somebody makes the app that relay writes through, once for a team. What they do there."""
    kinds = [k for k, *_ in tickets.apps("chat")]
    kind = kind or (project and project.chat or {}).get("kind") or (kinds[0] if len(kinds) == 1 else None)
    if kind not in kinds:
        raise Refused(f"say which chat: {', '.join(kinds)}")
    module = tickets.load("chat", kind)
    page, then = module.make(reads(project))
    opened = module.signin.browse(page)
    return ("A page is open in their browser now, with everything filled in" if opened else "They open this page, where everything is filled in already") + \
        f": {then}.\nThe page{', should it not have opened' if opened else ''}: {page}"
