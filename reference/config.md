# `.claude/relay.json`

One file per project. Its home is the project's context repo (see context-repo.md), where it's committed. Without a context repo, it can sit at a code repo's root, kept out of git through `.git/info/exclude` so it never reaches the company repo (the guard refuses to commit it in a code repo). Never put it in the home folder, whose `.claude/` is Claude Code's own settings folder; the hooks ignore it there. The hooks read it to decide whether a repo is a relay project, which rules apply, and which mode it's in. If it can't be read or doesn't fit the shape below, the git guard asks before every push, merge, tag and deploy until it's fixed.

## Shape

```json
{
  "project": "Sample App",
  "relay_version": "0.15.2",
  "mode": "mvp",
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
  "production": { "identifiers": ["<Production Supabase project ref>", "<production API host, e.g. api.example.app>"] },
  "people": {
    "me": { "name": "Sam", "notion": "user://<user id>", "github": "your-account" },
    "pm": { "name": "Priya", "notion": "user://<user id>" },
    "dev_champ": { "name": "Alex", "github": "alex-dev" },
    "solo": false
  },
  "repo": {
    "github": "your-org/sample-app",
    "release_model": "branches",
    "base_branch": "staging",
    "release_branch": "main",
    "merge_method": "merge"
  },
  "apps": [
    { "name": "bot", "dir": "bot", "deploys": "voice bot host", "port": 7860 },
    { "name": "app", "dir": "app", "deploys": "Vercel", "port": 3000 },
    { "name": "functions", "dir": "supabase/functions", "deploys": "Supabase Edge Functions" }
  ],
  "shared": ["contracts", "supabase"],
  "checks": [
    { "dir": "bot", "lint": "uv run ruff check", "typecheck": "uv run pyright", "test": "uv run pytest", "deps": "uv lock --check", "build": "docker build -t bot:check ." },
    { "dir": "app", "lint": "npm run lint", "typecheck": "npm run typecheck", "test": "npm test", "deps": "npm ci --dry-run --ignore-scripts --no-audit --no-fund", "build": "npm run build", "secrets": "gitleaks git --redact" },
    { "dir": "supabase/functions", "lint": "deno lint", "typecheck": "deno check */index.ts", "test": "deno test --allow-env", "deps": "deno install --frozen" }
  ],
  "rd_prefixes": {
    "https://app.notion.com/p/<page id>": "VA"
  }
}
```

## Fields

| Field | Meaning |
|---|---|
| `project` | The project's name, as session start and the skills show it |
| `relay_version` | The relay version that last wrote or upgraded this config (`version` in relay's `.claude-plugin/plugin.json`), as N.N.N (`0.15.2`). `/relay:init` and `/relay:context create` write it. Session start compares it with the installed relay and, when it's older or missing, suggests `/relay:context check` (`/relay:init` for a single repo), which offers the template changes the project missed |
| `mode` | `mvp` or `professional`; see modes.md |
| `voice` | `terse` (default): short chat replies, with full sentences for anything saved, questions, warnings and analysis. `normal` turns that off |
| `notion.delivery_page` | The project's Delivery page URL, where its databases and templates live |
| `notion.wiki` | The product's wiki page under 📦 Products, or `null` when it has none |
| `notion.rd` / `tickets` / `sprints` | Data source URLs from fetching each database |
| `notion.extra` | Any other databases on the Delivery page, by name |
| `notion.product_value` | Value for the `Product` select on tickets, if the property exists and has a matching option; otherwise `null` |
| `notion.ticket_properties` | Properties the Tickets database actually has, so writes never set missing ones |
| `notion.templates` | Prefer the copies on the Delivery page; for one that's missing, the company's own |
| `status_map` | Logical stage → this project's option name. `null` means the project has no such stage |
| `people` | `me` from Notion get-self; `pm` from the RDs' BRD Owner; `dev_champ` from the Repository Registry, or ask. Each is an object (`name`, and optionally `notion` and `github`), so an unknown Dev Champ is `{"name": "TBD"}` |
| `people.solo` | `true` when the user works alone as both PM and developer (process.md, "Solo projects"). Skills then skip the questions about what the PM said, and the user's own word is the PM's (a pass, an approval), recorded with `/relay:feedback` as theirs. Session start asks once when no PM is recorded, or the PM is the user, and writes it with the user's OK. Missing means `false` |
| `repo.github` | The code repo on GitHub, as `<owner>/<repo>`: what `gh -R`, `gh api repos/…` and the deployments lookups name |
| `repo.release_model` | `branches` (work merges into `staging`, then `main`) or `tags` (main only; release tags mark what Staging and Production run). Missing means `branches`, so older configs keep working. See release-models.md, "Release models" |
| `repo.base_branch` / `release_branch` | The branch work merges into, and the production branch. Under `tags`, `base_branch` is ignored: work branches off and merges into `release_branch` |
| `repo.merge_method` | `merge`, `squash` or `rebase`, matching the repo's existing history |
| `apps` | Each deployable app in the repo: `name`, `dir` (relative to the repo root; `.` when the whole repo is one app), and optionally `deploys` (where it runs) and `port`, the local port its server listens on by default (3000 for Next.js), left out for an app that takes no requests or whose platform serves it locally (Supabase Edge Functions). Each lane runs the app on `port` + 10 × its slot (lanes.md, "Ports"; twelve-factor/port-binding.md). Each app folder has its own manifest, config and deploy, a lockfile (its own, or the workspace root's), and never imports from another app's folder (twelve-factor/codebase.md). Missing means every `checks` folder counts as an app |
| `shared` | Folders more than one app uses: contracts, schemas, shared packages, migrations. Apps get shared code as a declared dependency (a workspace package, a `uv` path dependency, generated types), never by a relative import. A diff touching a shared folder runs every app's checks. Missing means none |
| `checks` | Per runnable folder: `lint`, `typecheck`, `test`, and `deps`, which fails when the lockfile is out of date with the manifest, without installing anything (`uv lock --check`; `npm ci --dry-run --ignore-scripts --no-audit --no-fund`). Any command may be `null`. Optionally also `build` (`npm run build` for a Next.js app, `docker build -t <app>:check .` for an app with a Dockerfile) and `secrets` (`gitleaks git --redact`, on one entry per repo: it scans the whole repo and catches random tokens the guard can't recognise). The local gate and the checks before a PR run every command an entry has. A config without `deps` works as before, and `/relay:init` offers to fill it in |
| `production.identifiers` | Each Production service's exact identity: the bare Supabase project ref, and the full host of anything else (the database host, the API host). Never an apex domain that Staging, email or the public site shares. They aren't secrets; each is at least 6 characters, and each is matched as a whole host or ref (`staging.api.example.app` doesn't match `api.example.app`). The same values are what `/health` fingerprints are compared with. The guard asks before commands that would reach them and blocks them in code; session start warns about local files that point at them (twelve-factor/backing-services.md). Missing means no Production checks |
| `rd_prefixes` | Ticket name prefix per RD (`VA-1 · …`), asked for once per RD |
| `checks[].audit`, `integration`, `e2e`, `node` | Optional, to run what the repo's CI runs before a PR: the dependency audit (`npm audit --audit-level=high`), tests against a running local database (`npm run test:integration`) and end-to-end tests (`npm run test:e2e`), both run only while Docker is; and `node`, the major version CI runs (`"22"`), so a check on another Node is flagged rather than taken as CI's result |
| `production.env_files` | Env files that hold Production's credentials (`[".env.production"]`). The guard refuses any command that reads, loads or copies one, and the secret hook refuses reading it, so Production's credentials never reach a local run, a script or the conversation. Missing means none: such a file is then asked about like any env file |
| `role` | `full` (the default: the user is the project's PM and developer, or works with one through relay's whole process) or `developer`: the user builds what the PM assigns, the tracker is read-only (the hook refuses any change to a ticket) unless `tracker.writes` says otherwise, the PM's skills stop, and each ticket ends with a handoff note (tracker.md) |
| `tracker` | Where tickets live: `kind` `notion` (the default; the `notion` fields above), `plane`, or `github` (issues in the repo `repo` names, `"owner/name"`, which it needs; read and changed only with the ticket actions, tickets.md); for Plane, `workspace` (its slug), `project` (its name), `url` and `keys`, the ticket keys' prefixes the project uses (`["APP", "AP"]`, every one it has had, in capitals). tracker.md says how a skill reads it |
| `tracker.writes` | What Claude may change in the tracker: `none` (it only reads; the default for `role: developer`), `create` (Plane only: the hook asks the user before each new work item, page, or link or attachment that goes with one, naming its title and parent, and refuses every change to an existing item, every comment, delete or archive, and any action it doesn't know) or `all` (anything; the default for every other role). With `create` or `all` and `tracker.kind` `plane`, `/relay:tad` and `/relay:tickets` write the TAD page and the RD's tickets to Plane, and in a developer-role project they run only for an RD assigned to the user. The hook can't tell whose RD a ticket goes under, so each create is the user's yes (tracker.md, "Writing to Plane") |
| `pr_cadence` | `ticket` (the default: one PR per ticket) or `batch`: a day's tickets, or near it, go up as one PR closing them all (merge-steps.md, "Batches") |
| `context.shared`, `context.kept_by` | `shared: true` when the context repo is the team's own (a repo a PM or the team keeps, handed to every session), not one relay set up: its files stay theirs, and its checkout stays as they have it: the hooks refuse edits, commits and pushes there. A change for the team goes in a draft (a worktree in `.relay/drafts/`, on a branch), where every commit, push and PR asks the user and nothing reaches its main but through a PR the user merges on GitHub (relay refuses a merge into it). relay's own files go where git ignores them: `.relay/` (NOW.md, the conventions file, a batch's notes), `.claude/relay.json`, `.claude/settings.local.json` and `repos/`, each in the repo's `.git/info/exclude`. `kept_by` names who keeps it. context-repo.md, "A team's own context repo" |
| `handoff` | For a developer-role project: `channel` (where the user sends the handoff note, such as `Slack`) and `to` (who it's for). Missing means the PM, with no channel named |
| `conventions` | A repo's own commit and PR style, at the top or on a repo's entry (that one wins): `branch_types` and `commit_types` (lowercase lists, replacing the Git Conventions Guide's), `subject_max` (50 to 120, replacing 72), and `file`, a file in the context repo (in a team's shared one, `.relay/CONVENTIONS.md`) describing the rest (conventions.md, "A project's own conventions"). Missing means the Guide's rules |
| `migrations` | `idempotent: true` makes the guard refuse a commit whose migration isn't safe to run twice, naming each statement and its fix; `dir` is the migrations folder (`supabase/migrations` by default). At the top or on a repo's entry. Missing means not checked |
| `ask_before` | Commands only this project knows to be risky, each `{"command", "unless", "why"}`: the guard asks the user before any command line that contains `command`, unless it contains `unless` (a text or a list), giving `why` (`{"command": "test:bdd", "unless": ["@smoke"], "why": "The full suite changes real staging data"}`) |
| `screens` | For comparing pages with their designs (screens.md): `references` (the site the designs are published at), `profiles` (each `{name, width, height, scale, engine, mobile, compare}`: `engine` `chromium` or `webkit`; `compare` false for a size the designs don't cover), `languages` (each `{code, dir, suffix}`, the first being the references' own), `language_cookie` (the cookie the app reads its language from) and `pairs_dir` (the folder, from the config's root, for each UI ticket's before/after pairs, such as `.relay/screenshots`: git-ignored, never committed; missing means no pairs; screens.md, "Before and after pairs") |

## In a context repo

The same file, committed at `.claude/relay.json` in the context repo. Repo-specific settings move into `repos`, one entry per code repo, so each repo can have its own branches and checks. The hooks guard a nested repo only if it's listed here, and a listed repo always uses this config: a `.claude/relay.json` of its own is ignored, and session start and `/relay:context check` report it.

```json
{
  "project": "Sample App",
  "relay_version": "0.15.2",
  "mode": "mvp",
  "context": { "github": "your-account/sampleapp-context" },
  "repos": [
    {
      "path": "repos/sample-app",
      "github": "your-org/sample-app",
      "release_model": "branches",
      "base_branch": "staging",
      "release_branch": "main",
      "merge_method": "merge",
      "apps": [{ "name": "bot", "dir": "bot", "port": 7860 }, { "name": "app", "dir": "app", "port": 3000 }, { "name": "functions", "dir": "supabase/functions" }],
      "shared": ["contracts", "supabase"],
      "checks": [
        { "dir": "bot", "lint": "uv run ruff check", "typecheck": "uv run pyright", "test": "uv run pytest", "deps": "uv lock --check" },
        { "dir": "app", "lint": "npm run lint", "typecheck": "npm run typecheck", "test": "npm test", "deps": "npm ci --dry-run --ignore-scripts --no-audit --no-fund" },
        { "dir": "supabase/functions", "lint": "deno lint", "typecheck": "deno check */index.ts", "test": "deno test --allow-env", "deps": "deno install --frozen" }
      ]
    }
  ],
  "notion": { "…": "as above" },
  "status_map": { "…": "as above" },
  "production": { "…": "as above" },
  "people": { "…": "as above" },
  "rd_prefixes": { "…": "as above" }
}
```

| Field | Meaning |
|---|---|
| `context.github` | The context repo on the user's personal GitHub |
| `repos[].path` | Where the code repo sits, relative to the context repo |
| `repos[].github`, `release_model`, `base_branch`, `release_branch`, `merge_method`, `apps`, `shared`, `checks` | As `repo`, `apps`, `shared` and `checks` above, per repo. Each repo has its own release model, so a new repo can start on `tags` while an older one stays on `branches` |
| `repos[].dev_champ` | Optional `{ "name", "github" }`: this repo's Dev Champ, when it isn't `people.dev_champ`. The guard's professional-mode messages and the skills use it for that repo |

**Checked, not trusted.** The hooks check this file's shape: bad JSON, a field of the wrong type, or a value outside its list (`mode` other than `mvp` or `professional`, `release_model` other than `branches` or `tags`, a production identifier shorter than 6 characters) is named at session start, with its line or field, and the guard asks before every push, merge, tag and deploy until it's fixed.
