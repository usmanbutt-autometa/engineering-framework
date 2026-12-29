# `.claude/relay.json`

A project's settings, one file, the same for everyone who works on it. It's committed at the code repo's root, or in the context repo when the product has several code repos (context-repo.md), and it changes like code does: in a PR that somebody reads (`/relay:init`, "Change a setting"). Whoever pulls has it.

The hooks read it to decide whether a repo is a relay project, which rules apply, and which mode it's in.

- **The base branch's copy decides.** In a lane, the hooks go by the main checkout's file, not the lane's own, so a branch can't loosen the rules it's checked by, and a change counts once it's merged and pulled. Only while the main checkout has none, as when a project is being set up, does the lane's own count.
- **Nothing personal goes in.** One person's role is kept on their own machine (tickets.md, "Who's acting"), and their own Claude Code settings in `.claude/settings.local.json`, which git ignores.
- **Nothing secret goes in:** names and addresses, never values. In a public repo, everybody can read it.
- **Never in the home folder,** whose `.claude/` is Claude Code's own settings folder: the hooks ignore it there.

If it can't be read or doesn't fit the shape below, the git guard asks before every push, merge, tag and deploy until it's fixed.

Sections: "Shape" · "Fields" · "Tickets on a board" · "In a context repo" · "Projects without a connector".

## Shape

```json
{
  "project": "Sample App",
  "relay_version": "0.30.0",
  "mode": "mvp",
  "tracker": { "kind": "github", "repo": "your-org/sample-app" },
  "repo": {
    "github": "your-org/sample-app",
    "release_model": "tags",
    "base_branch": "main",
    "release_branch": "main",
    "merge_method": "squash"
  },
  "apps": [
    { "name": "bot", "dir": "bot", "deploys": "voice bot host", "port": 7860 },
    { "name": "app", "dir": "app", "deploys": "Vercel", "port": 3000 }
  ],
  "shared": ["contracts"],
  "checks": [
    { "dir": "bot", "lint": "uv run ruff check", "typecheck": "uv run pyright", "test": "uv run pytest", "deps": "uv lock --check", "build": "docker build -t bot:check ." },
    { "dir": "app", "lint": "npm run lint", "typecheck": "npm run typecheck", "test": "npm test", "deps": "npm ci --dry-run --ignore-scripts --no-audit --no-fund", "build": "npm run build", "secrets": "gitleaks git --redact" }
  ],
  "production": { "identifiers": ["<the production database's project ref>", "<the production API's host, e.g. api.example.app>"] }
}
```

## Fields

`project`, `mode`, `tracker` and `repo` are what every project needs; the rest is there when the project has something to say.

| Field | Meaning |
|---|---|
| `project` | The project's name, as session start and the skills show it |
| `relay_version` | The relay version that last wrote or upgraded this config (`version` in relay's `.claude-plugin/plugin.json`), as N.N.N (`0.15.2`). `/relay:init` writes it. Session start compares it with the relay on this machine: an older project is offered the changes it missed, and a person whose relay is older than the project is told to update it |
| `mode` | `mvp` or `professional`; see modes.md |
| `tracker` | Where the tickets live. `kind` names the app, one that has a connector (`connectors/tickets/<kind>.py`), with what that one needs. `github`: issues in the repo that `repo` names (`"owner/name"`). `plane`: the project whose items' numbers start with `project`, in capitals (`"SHOP"` for SHOP-14), in `workspace`, as in its address (`"acme"` for app.plane.so/acme); `url` only when the team runs Plane itself, its address (`"https://plane.example.com"`); and `keys`, the short names the project had before, if any. `notion`: the database on the page at `page` (its address, from "Copy link"), whose items' numbers start with `project`, and `keys` as in Plane. They're read and changed only with the ticket actions (tickets.md), and what has to be right in the app is in "Tickets on a board". For the older ways, see "Projects without a connector" |
| `people.dev_champ` | Who approves and merges every PR in `professional` mode, `{"name", "github"}`: relay calls them the Dev Champ. Not needed in `mvp` |
| `repo.github` | The code repo on GitHub, as `<owner>/<repo>`: what `gh -R`, `gh api repos/…` and the deployments lookups name |
| `repo.release_model` | `tags` (main only; release tags mark what Staging and Production run) or `branches` (work merges into `staging`, then `main`). Missing means `branches`, so write it. See release-models.md, "Release models" |
| `repo.base_branch` / `release_branch` | The branch work merges into, and the production branch. Under `tags`, `base_branch` is ignored: work branches off and merges into `release_branch` |
| `repo.merge_method` | `merge`, `squash` or `rebase`, matching the repo's existing history |
| `apps` | Each deployable app in the repo: `name`, `dir` (relative to the repo root; `.` when the whole repo is one app), and optionally `deploys` (where it runs) and `port`, the local port its server listens on by default (3000 for Next.js), left out for an app that takes no requests or whose platform serves it locally (Supabase Edge Functions). Each lane runs the app on `port` + 10 × its slot (lanes.md, "Ports"; twelve-factor/port-binding.md). Each app folder has its own manifest, config and deploy, a lockfile (its own, or the workspace root's), and never imports from another app's folder (twelve-factor/codebase.md). Missing means every `checks` folder counts as an app |
| `shared` | Folders more than one app uses: contracts, schemas, shared packages, migrations. Apps get shared code as a declared dependency (a workspace package, a `uv` path dependency, generated types), never by a relative import. A diff touching a shared folder runs every app's checks. Missing means none |
| `checks` | Per runnable folder: `lint`, `typecheck`, `test`, and `deps`, which fails when the lockfile is out of date with the manifest, without installing anything (`uv lock --check`; `npm ci --dry-run --ignore-scripts --no-audit --no-fund`). Any command may be `null`. Optionally also `build` (`npm run build` for a Next.js app, `docker build -t <app>:check .` for an app with a Dockerfile) and `secrets` (`gitleaks git --redact`, on one entry per repo: it scans the whole repo and catches random tokens the guard can't recognise). The local gate and the checks before a PR run every command an entry has. Only a command that has been seen to pass goes in |
| `checks[].audit`, `integration`, `e2e`, `node` | Optional, to run what the repo's CI runs before a PR: the dependency audit (`npm audit --audit-level=high`), tests against a running local database (`npm run test:integration`) and end-to-end tests (`npm run test:e2e`), both run only while Docker is; and `node`, the major version CI runs (`"22"`), so a check on another Node is flagged rather than taken as CI's result |
| `production.identifiers` | Each Production service's exact identity: the bare Supabase project ref, and the full host of anything else (the database host, the API host). Never an apex domain that Staging, email or the public site shares. They aren't secrets; each is at least 6 characters, and each is matched as a whole host or ref (`staging.api.example.app` doesn't match `api.example.app`). The same values are what `/health` fingerprints are compared with. The guard asks before commands that would reach them and blocks them in code; session start warns about local files that point at them (twelve-factor/backing-services.md). Missing means no Production checks |
| `production.env_files` | Env files that hold Production's credentials (`[".env.production"]`). The guard refuses any command that reads, loads or copies one, and the secret hook refuses reading it, so Production's credentials never reach a local run, a script or the conversation. Missing means none: such a file is then asked about like any env file |
| `pr_cadence` | `ticket` (the default: one PR per ticket) or `batch`: a day's tickets, or near it, go up as one PR closing them all (merge-steps.md, "Batches") |
| `conventions` | A repo's own commit and PR style, at the top or on a repo's entry (that one wins): `branch_types` and `commit_types` (lowercase lists, replacing the Git Conventions Guide's), `subject_max` (50 to 120, replacing 72), and `file`, a file beside the config (in a team's own context repo, `.relay/CONVENTIONS.md`) describing the rest (conventions.md, "A project's own conventions"). Missing means the Guide's rules |
| `migrations` | `idempotent: true` makes the guard refuse a commit whose migration isn't safe to run twice, naming each statement and its fix; `dir` is the migrations folder (`supabase/migrations` by default). At the top or on a repo's entry. Missing means not checked |
| `ask_before` | Commands only this project knows to be risky, each `{"command", "unless", "why"}`: the guard asks the user before any command line that contains `command`, unless it contains `unless` (a text or a list), giving `why` (`{"command": "test:bdd", "unless": ["@smoke"], "why": "The full suite changes real staging data"}`) |
| `screens` | For comparing pages with their designs (screens.md): `references` (the site the designs are published at), `profiles` (each `{name, width, height, scale, engine, mobile, compare}`: `engine` `chromium` or `webkit`; `compare` false for a size the designs don't cover), `languages` (each `{code, dir, suffix}`, the first being the references' own), `language_cookie` (the cookie the app reads its language from) and `pairs_dir` (the folder, from the config's root, for each UI ticket's before/after pairs, such as `.relay/screenshots`: git-ignored, never committed; missing means no pairs; screens.md, "Before and after pairs") |
| `voice` | `terse` (default): short chat replies, with full sentences for anything saved, questions, warnings and analysis. `normal` turns that off |

**Checked, not trusted.** The hooks check this file's shape: bad JSON, a field of the wrong type, or a value outside its list (`mode` other than `mvp` or `professional`, `release_model` other than `branches` or `tags`, a production identifier shorter than 6 characters) is named at session start, with its line or field, and the guard asks before every push, merge, tag and deploy until it's fixed.

## Tickets on a board

In Plane and in Notion a project's items share one board, and somebody who may change it runs `tickets.py setup` once. What has to be right in the app itself:

- **Its columns.** `setup` adds the ones that are missing, and leaves those there as they are. relay goes by their names, so don't rename or delete them. A column of the team's own is fine, but says nothing to relay: it asks where such an item stands.
- **Dragging a card** says where it stands, and relay goes by that at once. It decides nothing: a plan, a design and a release are approved with relay by the one whose approval it is. A card somebody drags to In Progress has no plan yet, so nothing is built for it before one is approved; one dragged to Ready for Release still waits for the product owner to say what they tried. A ticket belongs in none of the other columns, not in Done either (that's for spikes, sprints and meetings): relay then asks where it stands.
- **An item somebody makes there by hand** is relay's once it has its kind: one of relay's labels in Plane, "Kind" in Notion. Without one it's the team's own, and relay says nothing of it.
- **The app is for the project management alone.** What it could do by itself stays off for this project, so there's nothing to choose: whatever moves, closes or archives a card, or refuses a move.
- **A limit on calls.** relay asks only for what may have changed, so a day's work stays under it. The first look at a long list may take a few minutes, and goes on from where it was when it's asked again.

### In Plane

- **Who's in it.** An admin of the project runs `setup`. Everybody who writes, tests or approves is a member of it (the paid plans call that a contributor). A guest or a commenter can't use the actions, and what they write counts as no approval.
- **Each person's key,** from their settings (their picture, Settings, Personal Access Tokens). It has a last day, so let it last a year: when it runs out, relay asks for another. Plane also saves the key in a file in their downloads, `secret-key-….csv`: they delete that one.
- **What stays off:** its workflows; its GitHub link's moving of items with pull requests; and closing or archiving old items, since relay no longer finds an archived one.
- **60 calls a minute** for each person, in every plan as far as Plane's documents say.
- **Empty columns:** Display, "Show empty groups" hides them.
- **Cycles, modules, pages and estimates** are the team's own. relay neither reads nor changes them.

### In Notion

- **The page.** Somebody makes an empty page that the whole team may edit, and its address ("Copy link") is `tracker.page`. `setup` makes a database there, in two parts: "Tickets", with a board and a few lists, and "Notes". Properties, views and pages of the team's own may be added, and the database may be moved about on that page. Moved to another page, its own address goes into `tracker.page`; and a copy of it on the same page stops relay, which can't know which one is the team's.
- **The board shows every column,** also an empty one, or nobody could drag a card there. Those that only RDs, TADs and releases use (Draft, Ready, Approved) stay empty on it: "•••" at the top of a column hides it.
- **What relay says is in Notes,** not in Notion's comments: an approval, a plan, a question to a role. Each is a row with whose it is and when, and stands on its item under "Notes". Notion doesn't give a comment to other programs any more once somebody has resolved it, and an approval mustn't go with a click. Only what `approve` wrote there is an approval: a row that somebody made by hand, or has changed since, counts for nothing.
- **Whose it is.** Notion says of what a person's token makes that the token made it ("Created by"). So relay puts the person themselves in "Written by", on every item and every note. Each person is in Notes once as well ("works here with relay"), by which the others' relay knows whose token is whose.
- **People's own comments,** on an item's page or on some words in its text, are read until they're resolved: that says it's settled. When relay changes a text they stay on their words, or on what stands there instead of them. One whose line is taken out goes with it, since Notion keeps none without its words: relay says which. With more than 60 open items, `waiting` asks for those of 60 at a time, and says when some are older; what's shown of one item is always as it is now.
- **What people put in a text there,** such as a callout, a file or a colour, stays as it is when relay changes something else in it. How it looks is no part of the text, so another colour ends no approval.
- **Who's in it.** Everybody who writes, tests or approves may edit the page, and signs in with relay once, also when they then work by hand there: that's how everybody's relay knows that their word counts. Somebody who may only comment can't use the actions, and what they write is only text, also when they were given something to do.
- **Each person's token,** a personal access token, from the page that opens when they sign in. It lasts a year at most: when it runs out, relay asks for another. Who may make one goes by the plan: on Free only the workspace's owners; on Plus every member; on Business and Enterprise its owners, until one of them allows all members (Settings, Connections). A guest never can.
- **Names.** Notion gives a program no list of the people in a workspace. relay knows those who have signed in, those who have written something there by hand, and those somebody has put in "For": only they can be given work.
- **180 calls a minute** for each person, 600 on Business and Enterprise.

## In a context repo

The same file, committed at `.claude/relay.json` in the context repo. Repo-specific settings move into `repos`, one entry per code repo, so each repo can have its own branches and checks. The hooks guard a nested repo only if it's listed here, and a listed repo always uses this config: a `.claude/relay.json` of its own is ignored, and session start and `/relay:context check` report it.

```json
{
  "project": "Sample App",
  "relay_version": "0.30.0",
  "mode": "mvp",
  "tracker": { "kind": "github", "repo": "your-org/sampleapp-context" },
  "context": { "github": "your-org/sampleapp-context" },
  "repos": [
    {
      "path": "repos/sample-app",
      "github": "your-org/sample-app",
      "release_model": "tags",
      "base_branch": "main",
      "release_branch": "main",
      "merge_method": "squash",
      "apps": [{ "name": "app", "dir": "app", "port": 3000 }],
      "shared": ["contracts"],
      "checks": [{ "dir": "app", "lint": "npm run lint", "test": "npm test" }]
    }
  ],
  "production": { "…": "as above" }
}
```

| Field | Meaning |
|---|---|
| `context.github` | The context repo on GitHub, in the team's organisation |
| `repos[].path` | Where the code repo sits, relative to the context repo |
| `repos[].github`, `release_model`, `base_branch`, `release_branch`, `merge_method`, `apps`, `shared`, `checks` | As `repo`, `apps`, `shared` and `checks` above, per repo. Each repo has its own release model, so a new repo can start on `tags` while an older one stays on `branches` |
| `repos[].dev_champ` | Optional `{ "name", "github" }`: this repo's Dev Champ, when it isn't `people.dev_champ`. The guard's professional-mode messages and the skills use it for that repo |

## Projects without a connector

The older ways to keep tickets: in databases of the company's own in Notion, or in a client's Plane, read with the app's own tools (notion.md, tracker.md). A Notion project is one of these as long as its `tracker` names no `page`. The skills that use the ticket actions don't work there. A Plane project is a client's with `role` `developer`, or with `tracker.writes` `create` or `none`; any other goes through the ticket actions, as above. Such a config is one person's, kept out of a client's repo: it sits in that person's context repo, or at a code repo's root with a line in `.git/info/exclude`.

```json
{
  "notion": {
    "delivery_page": "https://app.notion.com/p/<page id>",
    "wiki": null,
    "rd": "collection://<data source id>",
    "tickets": "collection://<data source id>",
    "sprints": "collection://<data source id>",
    "extra": {},
    "product_value": "Sample App",
    "ticket_properties": ["Name", "Type", "Status", "Priority", "Assignee", "Deadline", "RD", "Sprint", "PR", "Product", "Ticket ID"],
    "templates": {
      "tad": "https://app.notion.com/p/<page id>",
      "ticket": "https://app.notion.com/p/<page id>",
      "bug": "https://app.notion.com/p/<page id>",
      "weekly_report": "https://app.notion.com/p/<page id>"
    }
  },
  "status_map": {
    "rd": {
      "brd_drafting": "BRD Drafting",
      "brd_review": "BRD In Progress",
      "brd_finalized": "BRD Finalized",
      "tad_started": "TAD Started",
      "tad_completed": "TAD Completed",
      "reconciling": "Back-and-forth",
      "locked": "Locked",
      "in_development": null,
      "staging": null,
      "released": "Released",
      "on_hold": "On Hold",
      "rejected": "Rejected"
    },
    "ticket": {
      "backlog": "Backlog",
      "todo": "To Do",
      "in_progress": "In Progress",
      "in_review": "In Review",
      "staging": "Staging",
      "ready_for_release": "Ready for Release",
      "released": "Released",
      "cancelled": "Cancelled"
    },
    "sprint": { "planned": "Planned", "active": "Active", "complete": "Complete" }
  },
  "people": {
    "me": { "name": "Sam", "notion": "user://<user id>", "github": "your-account" },
    "pm": { "name": "Priya", "notion": "user://<user id>" },
    "solo": false
  },
  "rd_prefixes": { "https://app.notion.com/p/<page id>": "VA" }
}
```

| Field | Meaning |
|---|---|
| `tracker` (`notion`, `plane`) | `kind` `notion` without a `page` (what a config without a `tracker` gets; the `notion` fields below) or a client's `plane`, with `workspace` (its slug), `project` (its name), `url` and `keys`, the ticket keys' prefixes the project uses (`["APP", "AP"]`, every one it has had, in capitals). tracker.md says how a skill reads it |
| `tracker.writes` | What Claude may change in the tracker: `none` (it only reads; the default for `role: developer`), `create` (Plane only: the hook asks the user before each new work item, page, or link or attachment that goes with one, naming its title and parent, and refuses every change to an existing item, every comment, delete or archive, and any action it doesn't know) or `all` (anything; the default for every other role). Where the tickets go through the ticket actions, only those change them, whatever this says. In a client's Plane, with `create` or `all`, a TAD page and an RD's tickets are written by hand when the user asks, for an RD assigned to them. The hook can't tell whose RD a ticket goes under, so each create is the user's yes (tracker.md, "Writing to Plane") |
| `role` | `full` (the default: the user is the project's PM and developer, or works with one through relay's whole process) or `developer`: the user builds what the PM assigns, the tracker is read-only (the hook refuses any change to a ticket) unless `tracker.writes` says otherwise, the PM's skills stop, and each ticket ends with a handoff note (tracker.md) |
| `handoff` | For a developer-role project: `channel` (where the user sends the handoff note, such as `Slack`) and `to` (who it's for). Missing means the PM, with no channel named |
| `people.me`, `people.pm` | The user, and the PM: each an object (`name`, and optionally `notion` and `github`) |
| `people.solo` | `true` when the user works alone as both PM and developer (process.md, "Solo projects"). Skills then skip the questions about what the PM said, and the user's own word is the PM's (a pass, an approval), recorded as theirs on what it's about. Session start asks once when no PM is recorded, or the PM is the user, and writes it with the user's OK. Missing means `false` |
| `context.shared`, `context.kept_by` | `shared: true` when the context repo is the team's own (a repo a PM or the team keeps, handed to every session), not one relay set up: its files stay theirs, and its checkout stays as they have it: the hooks refuse edits, commits and pushes there. A change for the team goes in a draft (a worktree in `.relay/drafts/`, on a branch), where every commit, push and PR asks the user and nothing reaches its main but through a PR the user merges on GitHub (relay refuses a merge into it). relay's own files go where git ignores them: `.relay/` (NOW.md, the conventions file, a batch's notes), `.claude/relay.json`, `.claude/settings.local.json` and `repos/`, each in the repo's `.git/info/exclude`. `kept_by` names who keeps it. context-repo.md, "A team's own context repo" |
| `notion.delivery_page` | The project's Delivery page URL, where its databases and templates live |
| `notion.wiki` | The product's wiki page under 📦 Products, or `null` when it has none |
| `notion.rd` / `tickets` / `sprints` | Data source URLs from fetching each database |
| `notion.extra` | Any other databases on the Delivery page, by name |
| `notion.product_value` | Value for the `Product` select on tickets, if the property exists and has a matching option; otherwise `null` |
| `notion.ticket_properties` | Properties the Tickets database actually has, so writes never set missing ones |
| `notion.templates` | Prefer the copies on the Delivery page; for one that's missing, the company's own |
| `status_map` | Logical stage → this project's option name. `null` means the project has no such stage |
| `rd_prefixes` | Ticket name prefix per RD (`VA-1 · …`), asked for once per RD |
