"""relay's ticket actions on GitHub Issues, through the GitHub CLI.

Each item is an issue. Its kind and stage are labels, what's under an RD are its sub-issues, and notes are comments.
connect() needs tracker.repo ("owner/name") in the project's config.
"""
import json
import subprocess

from tickets import DONE, KINDS, STAGES, Item, Note, Refused

KIND_LABELS = {"rd": "rd", "tad": "tad", "ticket": "ticket", "bug": "bug", "ui": "ui change"}
KIND_COLOURS = {"rd": "5319e7", "tad": "1d76db", "ticket": "0e8a16", "bug": "d73a4a", "ui": "fbca04"}
STAGE = "stage: "
TEAM = ("OWNER", "MEMBER", "COLLABORATOR")  # who GitHub says can write to the repo: only their approvals count
MAX_BODY = 65536  # GitHub's own limit on an issue's text


def connect(settings):
    repo = settings.get("repo")
    if not repo:
        raise Refused('tracker.repo is missing from the project\'s config: the repo that holds the issues, as "owner/name"')
    return GitHub(repo)


def stage_label(stage):
    return STAGE + stage.replace("_", " ")


class GitHub:
    def __init__(self, repo):
        self.repo = repo

    def api(self, path, data=None, method=None, pages=False):
        """One call to GitHub's API: a GET, or a POST (or method) of data."""
        cmd = ["gh", "api", f"repos/{self.repo}/{path}"]
        if pages:
            cmd += ["--paginate", "--slurp"]
        if data is not None:
            cmd += ["-X", method or "POST", "--input", "-"]
        try:
            p = subprocess.run(cmd, input=json.dumps(data) if data is not None else None, capture_output=True,
                               encoding="utf-8", errors="replace", timeout=60)
        except FileNotFoundError:
            raise Refused("the GitHub CLI (gh) isn't installed")
        except subprocess.TimeoutExpired:
            raise Refused("GitHub didn't answer within a minute. Look before trying again: the change may have been made")
        if p.returncode:
            raise Refused(f"GitHub said no to {path}: {(p.stderr or p.stdout).strip()[:400]}")
        found = json.loads(p.stdout) if p.stdout.strip() else None
        return [x for page in found for x in page] if pages else found

    @staticmethod
    def number(id):
        n = str(id).rstrip("/").rsplit("/", 1)[-1].lstrip("#")
        if not n.isdigit():
            raise Refused(f"\u201c{id}\u201d isn't an issue number")
        return n

    def ours(self, url):
        """Whether an issue is in this repo: one can sit under an issue of another repo, whose numbers mean others."""
        return f"/{self.repo}/issues/".lower() in url.lower()

    def item(self, d, parent=None):
        names = [l["name"] if isinstance(l, dict) else l for l in d.get("labels") or []]
        kind = next((k for k, label in KIND_LABELS.items() if label in names), None)
        stage = next((s for s in STAGES.get(kind, ()) if stage_label(s) in names), None)
        return Item(d["number"], kind, d.get("title") or "", d.get("body"), stage, d.get("html_url") or "", parent,
                    d.get("state") == "open")

    def get(self, id):
        d = self.api(f"issues/{self.number(id)}")
        if "pull_request" in d:
            raise Refused(f"{d['number']} is a pull request, not a ticket")
        up = d.get("parent_issue_url")
        item = self.item(d, self.number(up) if up and self.ours(up) else None)
        if item.kind is None:
            raise Refused(f"issue {item.id} isn't one of relay's: it has none of the labels {', '.join(KIND_LABELS.values())}")
        return item

    def children(self, id):
        n = self.number(id)
        found = self.api(f"issues/{n}/sub_issues?per_page=100", pages=True)
        return [i for i in (self.item(d, n) for d in found if self.ours(d.get("html_url") or "")) if i.kind]

    def find(self, kind=None):
        label = f"&labels={KIND_LABELS[kind].replace(' ', '%20')}" if kind else ""
        found = self.api(f"issues?state=all&per_page=100{label}", pages=True)
        return [i for i in (self.item(d) for d in found if "pull_request" not in d) if i.kind]

    def create(self, kind, title, body, stage, parent=None):
        self.fits(body)
        d = self.api("issues", {"title": title, "body": body, "labels": [KIND_LABELS[kind], stage_label(stage)]})
        item = self.item(d, parent)
        if parent:
            try:
                self.api(f"issues/{self.number(parent)}/sub_issues", {"sub_issue_id": d["id"]})
            except Refused as e:
                raise Refused(f"{item} was created ({item.url}) but isn't under {parent} yet, so don't create it again: {e}")
        return item

    def update(self, id, body=None, stage=None):
        n, change = self.number(id), {}
        if body is not None:
            self.fits(body)
            change["body"] = body
        if stage is not None:
            now = [l["name"] for l in self.api(f"issues/{n}")["labels"]]
            change["labels"] = [l for l in now if not l.startswith(STAGE)] + [stage_label(stage)]
            change["state"] = "closed" if stage in DONE else "open"
            if stage in DONE:
                change["state_reason"] = "completed" if stage == "released" else "not_planned"
        self.api(f"issues/{n}", change, "PATCH")

    def note(self, id, text):
        self.fits(text)
        self.api(f"issues/{self.number(id)}/comments", {"body": text})

    def notes(self, id):
        return [Note(c.get("body"), (c.get("user") or {}).get("login") or "", (c.get("created_at") or "")[:10],
                     c.get("author_association") in TEAM)
                for c in self.api(f"issues/{self.number(id)}/comments?per_page=100", pages=True)]

    def setup(self):
        """Make the labels that are missing; the ones there stay as they are."""
        have = {l["name"].lower() for l in self.api("labels?per_page=100", pages=True)}
        want = [(KIND_LABELS[k], KIND_COLOURS[k], f"relay: {KINDS[k]}") for k in KINDS]
        want += [(stage_label(s), "ededed", "relay: stage") for s in dict.fromkeys(s for v in STAGES.values() for s in v)]
        made = [w for w in want if w[0].lower() not in have]
        for name, colour, text in made:
            self.api("labels", {"name": name, "color": colour, "description": text})
        return f"{self.repo} is ready: {len(made)} labels made, {len(want) - len(made)} were there"

    @staticmethod
    def fits(text):
        if len(text) > MAX_BODY:
            raise Refused(f"the text has {len(text):,} characters and an issue holds {MAX_BODY:,}: shorten it, or keep the "
                          "long part in a file in the repo and link to it")
