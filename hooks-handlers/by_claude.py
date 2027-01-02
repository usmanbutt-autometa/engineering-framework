#!/usr/bin/env python3
"""What another Claude finds inside GitHub, with nobody there, put where people read it (rules.md, "Claude inside GitHub"). GitHub starts this, in a project that
has chosen to have it (templates/repo/.github/workflows/relay-review.yml and relay-bugs.yml):
  by_claude.py review <n>   look at what pull request n changes, say on it what was found, and fail while something serious is left
  by_claude.py bug          look into the most urgent bug that nobody has looked into yet, and leave what was found on it for the engineering owner
  by_claude.py alert <n>    file the alert that opened issue n as a bug, with what was found, and tell the engineers

That Claude reads, and can do nothing else (look): it has no shell, writes no file, goes by no setting of the repo's, and gets none of the team's keys. So
whatever the text of a change, a bug or an alert talks it into ends in its answer, of which only the words are put down (word). It fixes nothing and approves
nothing: a fix has a plan that the engineering owner says yes to, like any other. What it's told is in reference/inside-github.md."""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hub  # noqa: E402
import plans  # noqa: E402
import relay_config  # noqa: E402
import rhythm  # noqa: E402
import secret_scan  # noqa: E402
import telling  # noqa: E402
import tickets  # noqa: E402
from tickets import KINDS, Refused  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")  # its own sign-in, and all it gets of what's secret here
KEEPS = ("PATH", "HOME", "USER", "LANG", "TMPDIR", "HTTPS_PROXY", "NO_PROXY", "NODE_EXTRA_CA_CERTS")
ONLY_READS = ("--restricted", "--safe-mode", "--strict-mcp-config", "--tools", "Read,Grep,Glob", "--permission-mode", "dontAsk")
DOLLARS, MINUTES = "10", 30  # the most one look may take, in money where it's paid by use
ALERTS = 5  # how many alerts it looks into in a day: when everything breaks at once, the others are filed as they are
LONGEST = 20_000  # characters of a bug, or of a comment
SECOND_LOOK = "<!-- relay:second look -->"  # by which its comment on a pull request is known again
SERIOUS = ("critical", "important")  # as relay's reviewer has them
LOOKED = "relay has looked into this by itself"  # how its note on a bug opens
ALERT = "An alert from the live system said so"


# ---------- what it's asked for ----------

def shape(**fields):
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": {
        key: what if isinstance(what, dict) else {"type": "string", "enum": what} if isinstance(what, list) else {"type": "string"} for key, what in fields.items()}}


CAUSE = {"cause": str, "where": str, "fix": str, "test": str, "sure": ["sure", "likely", "a guess"], "looked": str}
SHAPES = {"A review": shape(summary=str, issues={"type": "array", "items": shape(severity=[*SERIOUS, "minor"], where=str, what=str)}),
          "A bug": shape(**CAUSE),
          "An alert": shape(title=str, happens=str, should=str, steps=str, often=str, matters=str, **CAUSE)}


class NoAnswer(Refused):
    """Claude looked at this one and came to nothing, so another look may well do the same. Anything else that goes wrong has nothing to do with what it looked at."""


def look(part, reads, out=print):
    """What a Claude that can only read finds. part: what it's to do, one of SHAPES and a heading of inside-github.md; reads: {a file's name: its text}, which it
    gets beside the code in this folder."""
    program = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")  # where its installer puts it
    env = {k: v for k, v in os.environ.items() if k in KEEPS or k in KEYS and v}
    with tempfile.TemporaryDirectory() as folder:
        for name, text in reads.items():
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                f.write(text)
        told = (f"Read {ROOT}/reference/inside-github.md, and do what it says under \u201c{part}\u201d. What it's about is in {folder}: {', '.join(reads)}. The code is in the "
                "folder you're in.")
        try:
            p = subprocess.run([program, "-p", told, *ONLY_READS, "--add-dir", ROOT, folder, "--model", "opus", "--effort", "high", "--max-budget-usd", DOLLARS,
                                "--no-session-persistence", "--output-format", "json", "--json-schema", json.dumps(SHAPES[part])],
                               env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=MINUTES * 60, stdin=subprocess.DEVNULL)
        except FileNotFoundError:
            raise Refused("Claude Code isn't installed here, which the workflow does first")
        except subprocess.TimeoutExpired:
            raise NoAnswer(f"Claude hadn't finished after {MINUTES} minutes, so there's no answer")
    try:
        d = json.loads(p.stdout)
    except ValueError:
        d = None
    d = d if isinstance(d, dict) else {}
    found = d.get("structured_output")
    at_its_end = str(d.get("subtype") or "").startswith("error_max") or d.get("is_error") and re.search(r"maximum (?:budget|number of turns)", str(d.get("result") or ""), re.I)
    if at_its_end or not p.returncode and d.get("is_error") is False and not isinstance(found, dict):
        raise NoAnswer(f"Claude gave no answer to this: it takes more than {DOLLARS} dollars, or it couldn't put one into words that relay can read")
    if p.returncode or d.get("is_error") or not isinstance(found, dict):
        why = (str(d.get("result") or p.stderr or "").strip().split("\n") or [""])[-1][:300]
        raise Refused(f"Claude gave no answer here{': ' * bool(why)}{why}. Run this again; when it goes on, its key in the repo's secrets is missing or wrong, or what it "
                      "may use has run out")
    out(f"that look took {d.get('num_turns') or '?'} steps, and about {d.get('total_cost_usd') or 0:.2f} dollars where it's paid by use")
    return found


def word(said, key, most=4000):
    """One thing it said, as plain text: nothing in it opens what only relay writes, and one with a secret in it is left out."""
    text = str(said.get(key) or "")
    while re.search(r"<!--|-->", text):  # taking one out may make another
        text = re.sub(r"<!--|-->", "", text)
    text = text.strip()[:most]
    return "(left out: something in it looks like a secret)" if secret_scan.find(text) else text


def git(*args):
    """What git says here, or Refused: a look at half of it would pass for a look at all."""
    try:
        p, why = subprocess.run(["git", "-c", "core.quotePath=false", *args], capture_output=True, encoding="utf-8", errors="replace", timeout=120), ""
    except (OSError, subprocess.SubprocessError) as e:
        p, why = None, str(e)
    if p is None or p.returncode:
        raise Refused(f"git {args[0]} doesn't work here: {p.stderr.strip() if p else why}. The workflow's checkout needs the whole history (fetch-depth: 0)")
    return p.stdout


def here(project):
    """The repo this runs in, as GitHub says it, or the project's first one."""
    return os.environ.get("GITHUB_REPOSITORY") or hub.repos(project)[0][0]


# ---------- a pull request ----------

def asked_for(project, text):
    """{a file's name: its text} of what a pull request was made for, by the items its text names: each with the plan that was approved, the requirement it comes
    from and that one's design. Nothing where relay can't reach them from here: the change is looked at all the same."""
    if project is None or not project.connected:
        return {}
    import guard_rules  # it knows how a pull request names its items
    found = {"ticket.md": {}, "requirement.md": {}, "design.md": {}}
    try:
        t = tickets.Tickets(tickets.tool_of(project), [], project=project)
        for id in guard_rules.named_items(text, project)[:10]:
            item = t.tool.get(id)
            plan = tickets.planned(t.tool.notes(item.id))
            rd = t.above(item)
            for name, i, more in (("ticket.md", item, plan and f"## The plan that was approved\n\n{tickets.OWN_RE.sub('', plan.text).strip()}"),
                                  ("requirement.md", rd, ""), ("design.md", rd and t.tad_of(rd), "")):
                if i:
                    found[name][i.id] = "\n\n".join(filter(None, [f"# {KINDS[i.kind]} {i.id}: {i.title}", tickets.plain(i.body), more]))
    except Refused:
        pass
    return {name: "\n\n".join(texts.values()) for name, texts in found.items() if texts}


def settled(project, commit):
    """The project by the settings its base branch has: what a pull request makes of them says neither where the team's keys go nor what of it is looked at."""
    try:
        cfg = json.loads(git("show", f"{commit}:{relay_config.CONFIG_PATH}"))
    except (Refused, ValueError):
        return None
    return relay_config.Project(cfg, project.config_root, project.kind) if project is not None and isinstance(cfg, dict) else None


def review(project, n, out=print):
    """Look at a pull request, and say on it what was found, in the one comment there is for that. 1 while something serious is left, by which its check fails."""
    repo = here(project)
    d = hub.ask("api", f"repos/{repo}/pulls/{n}")
    base, head = d["base"]["sha"], d["head"]["sha"]
    project = settled(project, base)
    if project is not None and project.base != project.release and (d["head"]["ref"], d["base"]["ref"]) == (project.base, project.release):
        out("this one only takes what's tested to Production: each change in it has been looked at already")
        return 0
    if not any(plans.is_code(path) for path in git("diff", "--name-only", "--no-renames", f"{base}...{head}").split("\n") if path):
        out("it changes no code, so there's nothing to look at")
        return 0
    said = look("A review", {"change.diff": git("diff", f"{base}...{head}"), "files.txt": git("diff", "--stat=200", f"{base}...{head}"),
                             "commits.txt": git("log", "--format=%h %ad %B", "--date=short", f"{base}..{head}"), **asked_for(project, d.get("body"))}, out)
    issues = [i for i in said.get("issues") or () if isinstance(i, dict)]
    left = [i for i in issues if str(i.get("severity")).lower() in SERIOUS]
    rows = ["| " + " | ".join(" ".join(x.replace("|", "\\|").split()) for x in (word(i, "severity"), f"`{word(i, 'where', 200)}`", word(i, "what", 800))) + " |" for i in issues]
    body = "\n".join([SECOND_LOOK, f"**A second look, by another Claude** ({'something serious is left' if left else 'nothing serious is left'}, as of `{head[:7]}`)", "",
                      word(said, "summary"), *(["", "| How serious | Where | What |", "|---|---|---|", *rows] if rows else []), "",
                      "It reads the change by the same list as relay's reviewer, and decides nothing: whoever allows the merge does."])[:LONGEST]
    there = next((c["id"] for c in hub.ask("api", f"repos/{repo}/issues/{n}/comments?per_page=100") or ()
                  if (c.get("user") or {}).get("type") == "Bot" and (c.get("body") or "").startswith(SECOND_LOOK)), None)  # its own, and not one that quotes it
    hub.send(f"repos/{repo}/issues/" + (f"comments/{there}" if there else f"{n}/comments"), {"body": body}, "PATCH" if there else "POST")
    out(f"said on the pull request: {len(left)} serious, {len(issues) - len(left)} small")
    return 1 if left else 0


# ---------- what's broken ----------

def history():
    """The last changes and the files each one touched: when something began to go wrong, one of them did it."""
    return git("log", "-n", "400", "--no-merges", "--date=short", "--name-only", "--format=%n%h %ad %s")


def unsolved(tool):
    """The bugs that nobody has looked into yet, each with its notes, the most urgent first."""
    items = tool.open_items()
    open_ = {i.id: i for i in items}
    for item in sorted((i for i in items if i.kind == "bug" and i.stage in ("backlog", "todo") and not i.where and not tickets.outside(i)),
                       key=lambda i: (tickets.urgency(i, open_), i.stage != "todo", i.at)):
        notes = tool.notes(item.id) if item.notes is None else item.notes
        if not any(LOOKED in n.text[:200] or tickets.is_plan(n) or tickets.is_plan(n, tickets.PROPOSED) for n in notes):
            yield item, notes


def cause(said):
    """What it found, for the engineering owner, as what it is: a reading of the code."""
    if not word(said, "cause"):
        return f"{LOOKED}.\n\nIt found no cause in the code. {word(said, 'looked')}"
    return "\n\n".join([f"{LOOKED}.", f"**Likely cause** ({word(said, 'sure') or 'not said how sure'}): {word(said, 'cause')}", *(
        f"**{head}:** {word(said, key)}" for head, key in (("Where", "where"), ("What could put it right", "fix"), ("A test that would show it", "test")) if word(said, key)),
        "It only read the code, and ran nothing. Nobody has seen this cause at work yet."])


def bug(project, out=print):
    """Look into the most urgent bug that nobody has looked into, and leave on it what was found. It's the engineering owner's to check (/relay:fix)."""
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and datetime.date.today().weekday() not in rhythm.days(project.cfg):
        out("nothing to do: the team doesn't work today")
        return
    tool = tickets.patient(tickets.tool_of(project))
    item, notes = next(unsolved(tool), (None, None))
    if item is None:
        out("there's no bug that nobody has looked into yet")
        return
    text = [f"# {item.title}", tickets.plain(item.body), *(f"## Said about it\n\n{tickets.OWN_RE.sub('', n.text).strip()}" for n in tickets.ours(notes))]
    t = tickets.Tickets(tool, [], project=project)
    try:
        said = look("A bug", {"bug.md": "\n\n".join(text)[:LONGEST], "history.txt": history()}, out)
    except NoAnswer as e:  # the next day it's another one's turn
        t.note(item.id, f"{LOOKED}.\n\nIt came to nothing: {e}.", "engineering_owner")
        raise
    out(f"left on {t.note(item.id, cause(said), 'engineering_owner')}")


def alert(project, n, out=print):
    """File an alert as a bug, with what was found, tell the engineers, and close the issue that it came as, with the way to the bug. The same one again is only
    noted there, and with many in a day the others are filed as they came, for bug() to look into. So is one that Claude gave no answer to: no alert gets lost."""
    repo, looks, failed = here(project), False, None
    d = hub.ask("api", f"repos/{repo}/issues/{n}")
    t = tickets.Tickets(tickets.patient(tickets.tool_of(project)), [], project=project)
    came = f"{ALERT}: [{' '.join(re.sub(r'[][<>]', ' ', d['title']).split())}]("
    from_alerts = [i for i in t.tool.open_items() if i.kind == "bug" and ALERT in i.body]
    same = next((i for i in from_alerts if came in i.body), None)
    if same:
        item = t.note(same.id, f"The same alert came again: {d['html_url']}")
    else:
        looks = sum(i.at[:10] == datetime.datetime.now(datetime.timezone.utc).date().isoformat() for i in from_alerts) < ALERTS
        try:
            said = look("An alert", {"alert.md": f"# {d['title']}\n\n{d.get('body') or ''}"[:LONGEST], "history.txt": history()}, out) if looks else {}
        except Refused as e:
            said, failed = {}, e
        item = t.create("bug", word(said, "title", 120) or word(d, "title", 120), "\n\n".join(f"## {head}\n\n{text or 'Not known'}" for head, text in (
            ("What happens", "\n\n".join(filter(None, [word(said, "happens"), f"{came}{d['html_url']})"]))), ("What should happen", word(said, "should")),
            ("Steps", word(said, "steps")), ("Where and how often", word(said, "often")), ("How much it matters", word(said, "matters")))), stage="todo")
        if said or isinstance(failed, NoAnswer):
            t.note(item.id, cause(said) if said else f"{LOOKED}.\n\nIt came to nothing: {failed}.", "engineering_owner")
    out(f"{'noted on' if same else 'filed as'} {item}")
    hub.send(f"repos/{repo}/issues/{n}/comments", {"body": f"{'It was filed already' if same else 'Filed'}: {item.url}"})
    hub.send(f"repos/{repo}/issues/{n}", {"state": "closed"}, "PATCH")
    if looks:
        telling.daily(project, [(("engineering_owner", "principal_engineer"), ["An alert came from the live system: ", (item.title, item.url), *(
            [". relay has looked into it, and what it found is there"] if said else [])])], out)
    if failed:
        raise failed


def main(argv):
    try:
        project = relay_config.find_project(os.getcwd())
        if argv[:1] == ["review"] and len(argv) == 2:
            return review(project, int(argv[1]))
        if argv != ["bug"] and (argv[:1] != ["alert"] or len(argv) != 2):
            raise Refused("by_claude.py review <n> | bug | alert <n>")
        if project is None or not project.connected:
            raise Refused("this folder has no relay project whose tickets relay can reach")
        bug(project) if argv == ["bug"] else alert(project, int(argv[1]))
    except (Refused, hub.Unknown) as e:
        print(f"relay: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
