"""relay's ticket actions on GitHub Issues, through the GitHub CLI.

Each item is an issue. Its kind and stage are labels, what's under an RD are its sub-issues, and notes are comments.
connect() needs tracker.repo ("owner/name") in the project's config.

Items and notes are read with GraphQL, never with REST's lists: those show a new issue only some seconds later (7 on
2026-12-27), so a check for a duplicate, or for an approval just withdrawn, would miss it.
"""
import json
import re
import subprocess
import time

from tickets import DONE, KINDS, PRIORITIES, STAGES, Item, Note, Refused, Unreachable

NAME = "GitHub Issues"  # what the menu says as a project is set up (menus.py), and what it needs in tracker
ABOUT = "Issues on GitHub, beside the code. Nothing else to buy or set up"
NEEDS = {"repo": 'the repo that holds them, "owner/name": the code\'s own, unless they say another'}
KIND_LABELS = {"rd": "rd", "tad": "tad", "ticket": "ticket", "bug": "bug", "ui": "ui change", "chore": "chore",
               "spike": "spike", "release": "release", "sprint": "sprint", "meeting": "meeting",
               "roadmap": "roadmap", "report": "report"}
KIND_COLOURS = {"rd": "5319e7", "tad": "1d76db", "ticket": "0e8a16", "bug": "d73a4a", "ui": "fbca04", "chore": "bfd4f2",
                "spike": "c5def5", "release": "0052cc", "sprint": "d876e3", "meeting": "fef2c0",
                "roadmap": "006b75", "report": "c2e0c6"}
STAGE, PRIORITY = "stage: ", "priority: "
PRIORITY_COLOURS = {"urgent": "b60205", "high": "d93f0b", "medium": "fbca04", "low": "c2e0c6"}
TEAM = ("OWNER", "MEMBER", "COLLABORATOR")  # who GitHub says can write to the repo: only their approvals count
ISSUE = ("number title body state url createdAt author { login } assignees(first: 5) { nodes { login } } "
         "labels(first: 100) { nodes { name } } parent { number url }")
NOTE = "body createdAt authorAssociation author { login }"
MAX_BODY = 65536  # GitHub's own limit on an issue's text
# What gh says when GitHub dropped the call or never got it, which is no answer at all.
AGAIN = (1, 3)  # the seconds to wait before a second and a third try
DROPPED_RE = re.compile(r"error connecting|dial tcp|\bEOF\b|connection (?:reset|refused)|handshake|i/o timeout|HTTP (?:499|5\d\d)", re.I)


def connect(settings):
    repo = settings.get("repo")
    if not repo:
        raise Refused('tracker.repo is missing from the project\'s config: the repo that holds the issues, as "owner/name"')
    return GitHub(repo)


def sign_in(settings):
    raise Refused("GitHub Issues goes by GitHub's own sign-in: `gh auth status` says who that is on this computer, and the user signs in "
                  "with `! gh auth login`, or in a terminal of their own")


def stage_label(stage):
    return STAGE + stage.replace("_", " ")


class GitHub:
    def __init__(self, repo):
        self.repo = repo
        self.seconds = 60  # how long one call may take

    def gh(self, args, data=None, again=()):
        """gh api's answer, read from JSON. again: how many seconds to wait before each further try when GitHub drops the call.
        Only a read has any: a write that was dropped may have been made."""
        try:
            p = subprocess.run(["gh", "api", *args], input=json.dumps(data) if data is not None else None,
                               capture_output=True, encoding="utf-8", errors="replace", timeout=self.seconds)
        except FileNotFoundError:
            raise Unreachable("the GitHub CLI (gh) isn't installed")
        except subprocess.TimeoutExpired:
            raise Unreachable("GitHub didn't answer in time. Look before trying again: the change may have been made")
        if p.returncode:
            said = (p.stderr or p.stdout).strip()[:400]
            if DROPPED_RE.search(said):
                if again:
                    time.sleep(again[0])
                    return self.gh(args, data, again[1:])
                raise Unreachable(f"GitHub didn't answer ({said})" + ("" if data is None else
                                  ". Look before trying again: the change may have been made"))
            raise (Unreachable if "gh auth login" in said else Refused)(f"GitHub said no: {said}")
        return json.loads(p.stdout) if p.stdout.strip() else None

    def send(self, path, data, method="POST"):
        return self.gh([f"repos/{self.repo}/{path}", "-X", method, "--input", "-"], data)

    def read(self, what, number=None, each=None):
        """What a GraphQL query finds in the repo, or in its issue `number`: one thing, or with `each` (the fields of
        one), every one in a list, however many pages it has. what is the list's name and its arguments."""
        owner, name = self.repo.split("/")
        args = ["graphql", "-f", f"owner={owner}", "-f", f"name={name}"]
        inside, taken = what, "$owner: String!, $name: String!"
        if each:
            inside = f"{what[:-1]} first: 100, after: $endCursor) {{ nodes {{ {each} }} pageInfo {{ hasNextPage endCursor }} }}"
            taken += ", $endCursor: String"
            args += ["--paginate", "--slurp"]
        if number:
            inside = f"issue(number: $number) {{ {inside} }}"
            taken += ", $number: Int!"
            args += ["-F", f"number={number}"]
        found = self.gh([*args, "-f", f"query=query({taken}) {{ repository(owner: $owner, name: $name) {{ {inside} }} }}"],
                        again=AGAIN if self.seconds > 30 else ())  # the guard has no time for a second try
        pages = [d["data"]["repository"] for d in (found if each else [found])]
        if number:
            pages = [d["issue"] for d in pages]
        return [x for d in pages for x in d[what.split("(")[0]]["nodes"]] if each else pages[0]

    @staticmethod
    def number(id):
        n = str(id).rstrip("/").rsplit("/", 1)[-1].lstrip("#")
        if not n.isdigit():
            raise Refused(f"\u201c{id}\u201d isn't an issue number")
        return n

    def ours(self, d):
        """Whether an issue is in this repo: one can sit under an issue of another repo, whose numbers mean others."""
        return bool(d) and f"/{self.repo}/issues/".lower() in d["url"].lower()

    def item(self, d):
        names = [label["name"] for label in d["labels"]["nodes"]]
        kind = next((k for k, label in KIND_LABELS.items() if label in names), None)
        stage = next((s for s in STAGES.get(kind, ()) if stage_label(s) in names), None)
        return Item(d["number"], kind, d["title"], d["body"], stage, d["url"],
                    d["parent"]["number"] if self.ours(d["parent"]) else None, d["state"] == "OPEN", d["createdAt"],
                    author=(d.get("author") or {}).get("login", ""),
                    person=", ".join(a["login"] for a in (d.get("assignees") or {}).get("nodes") or []),
                    priority=next((p for p in PRIORITIES if PRIORITY + p in [name.lower() for name in names]), ""))

    def get(self, id):
        item = self.item(self.read(ISSUE, self.number(id)))
        if item.kind is None:
            raise Refused(f"issue {item.id} isn't one of relay's: it has none of the labels {', '.join(KIND_LABELS.values())}")
        return item

    def children(self, id):
        found = self.read("subIssues()", self.number(id), each=ISSUE)
        return [i for i in (self.item(d) for d in found if self.ours(d)) if i.kind]

    def find(self, kind=None):
        return [self.item(d) for d in self.issues([kind] if kind else KIND_LABELS, ISSUE)]

    def open_items(self):
        return self.with_notes("states: OPEN, ")

    def changed(self, since):
        return self.with_notes(f'filterBy: {{since: "{since}T00:00:00Z"}}, ')

    def with_notes(self, which):
        items = []
        for d in self.issues(KIND_LABELS, f"{ISSUE} comments(last: 100) {{ totalCount nodes {{ {NOTE} }} }}", which):
            item, said = self.item(d), d["comments"]
            item.notes = [self.comment(c) for c in said["nodes"]] if said["totalCount"] <= len(said["nodes"]) else self.notes(item.id)
            items.append(item)
        return items

    def issues(self, kinds, fields, which=""):
        labels = json.dumps([KIND_LABELS[k] for k in kinds])
        return self.read(f"issues({which}labels: {labels}, orderBy: {{field: CREATED_AT, direction: DESC}})", each=fields)

    def create(self, kind, title, body, stage, parent=None):
        self.fits(body)
        d = self.send("issues", {"title": title, "body": body, "labels": [KIND_LABELS[kind], stage_label(stage)]})
        item = Item(d["number"], kind, title, body, stage, d["html_url"], parent, author=(d.get("user") or {}).get("login", ""))
        if parent:
            try:
                self.send(f"issues/{self.number(parent)}/sub_issues", {"sub_issue_id": d["id"]})
            except Refused as e:
                raise Refused(f"{item} was created ({item.url}) but isn't under {parent} yet, so don't create it again: {e}")
        return item

    def update(self, id, body=None, stage=None, open=None, title=None):
        n, change = self.number(id), {"title": title} if title else {}
        if open is not None:
            change["state"] = "open" if open else "closed"
        if body is not None:
            self.fits(body)
            change["body"] = body
        if stage is not None:
            change["labels"] = self.but(n, STAGE) + [stage_label(stage)]
            change["state"] = "closed" if stage in DONE else "open"
            if stage in DONE:
                change["state_reason"] = "completed" if stage in ("released", "answered", "closed") else "not_planned"
        self.send(f"issues/{n}", change, "PATCH")

    def but(self, n, sort):
        """An issue's labels, but for those of one sort."""
        now = self.read("labels(first: 100) { nodes { name } }", n)["labels"]["nodes"]
        return [label["name"] for label in now if not label["name"].lower().startswith(sort)]

    def rank(self, id, priority):
        n = self.number(id)
        self.send(f"issues/{n}", {"labels": self.but(n, PRIORITY) + ([PRIORITY + priority] if priority else [])}, "PATCH")

    def people(self):
        return [(p["login"], p["name"] or "") for p in self.read("assignableUsers()", each="login name")]

    def mine(self):
        return self.gh(["user"], again=AGAIN)["login"]

    def assign(self, id, person):
        self.send(f"issues/{self.number(id)}", {"assignees": [person] if person else []}, "PATCH")

    def note(self, id, text):
        self.fits(text)
        self.send(f"issues/{self.number(id)}/comments", {"body": text})

    def notes(self, id):
        return [self.comment(c) for c in self.read("comments()", self.number(id), each=NOTE)]

    @staticmethod
    def comment(c):
        return Note(c["body"], (c["author"] or {}).get("login") or "", c["createdAt"], c["authorAssociation"] in TEAM)

    def setup(self):
        """Make the labels that are missing; the ones there stay as they are."""
        have = {label["name"].lower() for label in self.read("labels()", each="name")}
        want = [(KIND_LABELS[k], KIND_COLOURS[k], f"relay: {KINDS[k]}") for k in KINDS]
        want += [(stage_label(s), "ededed", "relay: stage") for s in dict.fromkeys(s for v in STAGES.values() for s in v)]
        want += [(PRIORITY + p, colour, "relay: what goes first") for p, colour in PRIORITY_COLOURS.items()]
        made = [w for w in want if w[0].lower() not in have]
        for name, colour, text in made:
            self.send("labels", {"name": name, "color": colour, "description": text})
        return f"{self.repo} is ready: {len(made)} labels made, {len(want) - len(made)} were there"

    @staticmethod
    def fits(text):
        if len(text) > MAX_BODY:
            raise Refused(f"the text has {len(text):,} characters and an issue holds {MAX_BODY:,}: shorten it, or keep the "
                          "long part in a file in the repo and link to it")
