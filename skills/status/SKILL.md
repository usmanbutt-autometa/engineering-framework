---
name: status
description: Show where the current Autometa project stands and what to do next. Covers the RDs and their stage, the user's tickets by status, new bugs, open PRs, and anything out of sync between Notion and git. Read-only. Use when the user asks "what's next", "where are we", "status", "what should I work on".
argument-hint: "[RD name]"
---

# Project status

**When the project's tracker isn't Notion or its role is `developer`** (`tracker.kind` and `role` in its `.claude/relay.json`), read `${CLAUDE_PLUGIN_ROOT}/reference/tracker.md` first, and follow it wherever this skill says Notion. List the user's assigned tickets from the tracker there, read-only.

Read `${CLAUDE_PLUGIN_ROOT}/reference/process.md`, `${CLAUDE_PLUGIN_ROOT}/reference/notion.md` and `${CLAUDE_PLUGIN_ROOT}/reference/modes.md` ("The mode table"), with the Read tool, one file per call. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path); if it's missing, suggest `/relay:init` and stop.

This skill never writes. It ends by offering fixes, which run only if the user asks. The one exception is `git -C repos/<repo> fetch origin --tags` in each code repo before reading git: it changes only the local copies of GitHub's branches and tags, so tags the Dev Champ cut elsewhere don't show as drift.

From the context root, a code repo's commands name it: `git -C repos/<repo> …` and `gh … -R <owner/repo>` (`repos[].github`). In a single repo, run them bare from its root.

With an RD name or URL in `$ARGUMENTS`, report on that RD only (its tickets, PRs and drift); otherwise on the whole project.

## Gather
1. **RDs:** every row that isn't released, rejected or on hold. Record its status, BRD/TAD/Implementation owners, and all its tickets (any status, anyone's, read from its Tickets relation) for the roll-up checks. Note RDs where the user is TAD or Implementation Owner.
2. **Tickets:** those assigned to the user that aren't released or cancelled, plus every Bug that is unassigned or was created in the last 7 days (SQL on `createdTime`). Use filtered queries, and if one comes back with `has_more`, narrow it (`notion.md`, "Querying"). Record Ticket ID, name, type, status, priority, PR and sprint. For a ticket with work in flight, read the "PRs:" line in its body too: the PR property holds only one.
3. **Sprint:** the active sprint, its dates and its Weekly Report sub-pages, or the fact that there is none.
4. **Git**, in each code repo (under `repos/` in the context repo):
   - the main checkout's branch (`git -C repos/<repo> branch --show-current`; it should be `<base>`) and any uncommitted changes there (`git -C repos/<repo> status --short`)
   - the lanes: `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" list repos/<repo>` (in a single repo, from its root with no folder): each lane's path, branch, kind, ticket, holder (by name), stage and idle time, and for each lane's branch whether its PR has merged (`gh pr list -R <owner/repo> --state merged --head <branch> --json number`)
   - `gh pr list -R <owner/repo> --author @me --state open --json number,title,headRefName,url,reviewDecision`
   - recently merged PRs: `gh pr list -R <owner/repo> --author @me --state merged --limit 10 --json number,title,mergedAt,url`
   - on both models, if `<base>` has CI: its latest run (`gh run list -R <owner/repo> --branch <base> --limit 1 --json status,conclusion,displayTitle,url`)
   - on both models: the latest release tags (`git -C repos/<repo> tag --list 'v*' '*/v*' --sort=-v:refname | head -5`, where `<app>/` tags belong to one app), and what each environment runs: `gh api 'repos/<github>/deployments?per_page=50' --jq '.[] | [.environment, .ref, .sha, .created_at] | @tsv'`, keeping the newest per environment and skipping preview deployments of PR branches. For an app on Vercel whose CLI is logged in, also `vercel list --environment production --json` (and the Staging environment's name from `ENVIRONMENTS.md`): each deployment's `meta`, where Vercel records the git details it was made from: the commit, and for a deploy from a machine any flag saying the folder had uncommitted changes
   - where a repo uses a hosted Staging database: `supabase migration list --remote=<Staging's project ref>` (from `ENVIRONMENTS.md`'s Service copies), for the migrations it has. Name the project; never change the main checkout's link (`supabase link` there asks)
   - release tools: for an app on Vercel, whether `vercel` is a dev dependency (in its `package.json` or the workspace root's); for a repo with a `supabase/` folder, whether `supabase` is
5. **Context repo:** the date `NOW.md` was last rewritten, and its focus. With no context repo, say so once and suggest `/relay:context create`.
6. **PM feedback**, from the TADs of the RDs at `tad_started` or later and the tickets already fetched:
   - the date of the newest line recorded from the PM: a §15 line that names them ("in person with <PM>", "from <PM>"), a "per <PM>" or "Passed by <PM>" line, or a bug "Reported in person by <PM>". The engineer's own §15 lines don't count. Dates and names may be mentions or plain text, so read both (`notion.md`, "Dates and people").
   - the requirement changes still waiting for the BRD: §15 "Requirement change … BRD not yet updated" lines with no later "BRD updated for the <date> requirement change" line

## Check for drift
- `<base>`'s latest CI run failed (either release model) → list it first under "Next up": fix forward before new work.
- An environment runs a commit that isn't on its branch, so it was deployed from outside the codebase or skipped the release steps (twelve-factor V). Say which environment and commit:
  - under `tags`, a commit that isn't on `main` (`git -C repos/<repo> merge-base --is-ancestor <sha> origin/main` fails), or a Staging or Production commit with no release tag (`git -C repos/<repo> tag --points-at <sha> --list 'v*' '*/v*'` is empty)
  - under `branches`, Staging on a commit that isn't on `origin/staging`, or Production on one that isn't on `origin/main`, or a Production commit with no `vX.Y.Z` once the repo has release tags
  - a Vercel deployment whose `meta` shows it was made from a folder with uncommitted changes, even on the right commit: the release may hold code no commit has
  Only deployments recorded on GitHub, or on a platform whose CLI is logged in, show up here.
- Staging's database has a migration that isn't in `origin/<base>`'s `supabase/migrations` → it was pushed from a laptop and no commit records it.
- A ticket's PRs (its PR property and "PRs:" line) are all merged but its status is still `in_review` → check "Ticket status after merge" in the mode table:
  - in `mvp`, it should be `staging` (under `tags`, once `main`'s CI is green; with a hosted Staging, once an rc containing it is deployed)
  - in `professional`, it stays `in_review` until it's deployed to Staging and verified there, so flag it only once that has happened
- RD status out of step with its tickets (`notion.md`, rule 10: Spikes and cancelled tickets don't count, and an RD never moves back): every ticket `released` but the RD isn't; all `staging` or later but the RD is before `staging`; or a ticket `in_progress` while the RD is before `in_development`. Skip any stage the project doesn't have.
- A ticket at `ready_for_release` whose merge commit is in a deployed `vX.Y.Z` (or `<app>/vX.Y.Z`) → it should be `released`.
- Staging's health report (`/health`, or the startup log line) fingerprints a production identifier in `services` or in `baked` (the values built into the browser code), or names a commit other than the latest rc (under `branches`, `origin/staging`'s newest) → Staging is attached to Production, or is behind: fix it before the PM tests. Production's report fingerprinting none of the production identifiers → Production may be on a Staging copy.
- A var in an app's `.env.example` isn't set on a hosted Staging (names only, when the host's CLI is logged in: `vercel env ls`, `fly secrets list`, `supabase secrets list --remote=<Staging's project ref>`, `pcc secrets list`, `gh secret list`) → set it before the PM tests.
- A release tool used but not declared → say it once, for example "vercel is used for deploys but isn't a dev dependency: add it with npm install -D vercel". Release lanes run the lockfile's copy (`npx`).
- A ticket is `in_progress` but has no lane, branch or PR.
- Two tickets with the same name, or two Weekly Reports for one sprint and week → parallel sessions may have created one twice: name both, and offer to cancel or archive the newer once the user picks.
- A code repo's main checkout isn't on `<base>`, or has uncommitted changes → work there belongs in a lane; name the branch and the files, and offer the move (`${CLAUDE_PLUGIN_ROOT}/reference/lanes.md`, "Moving work out of a main checkout").
- A lane whose PR has merged → offer its clean-up ("Clean up the lane" in `${CLAUDE_PLUGIN_ROOT}/reference/merge-steps.md`), asking first if it has uncommitted work.
- An RD has tickets other than Spikes but its status is before `locked` → ask whether the PM approved in person (in a solo project, whether the user approves), and record it with `/relay:feedback`.
- The BRD was edited after its TAD and has a dated "Revised" line the TAD doesn't cover → the TAD and its tickets may be stale (`/relay:tad` in revision mode). An edit date alone isn't drift.
- A ticket isn't in any sprint while one is active, or no sprint is active at all.
- The Tickets database has blank or untitled rows.
- `NOW.md` was last rewritten before the latest merged PR or ticket status change → offer `/relay:context now`.
- A ticket body's metadata Status disagrees with its property. Mention this once, not per ticket.

## Output
- **First, ask** (unless the project is solo: `process.md`, "Solo projects"): "Anything from the PM since <date of the newest recorded feedback>?" If yes, record it with `/relay:feedback` before acting on the rest.
- One short table per RD: RD status, then the RD's tickets grouped by ticket status.
- **Bugs** waiting for the user, if any.
- **Out of sync**: the drift found, one line each.
- **Lanes**: one line each, with its ticket or kind and its branch: **held** (and which session holds it, by name, with its stage and idle time), **stale** (its session closed and nothing run in it for over 30 minutes, with its idle time) or **merged** (its PR has merged, so it's ready to clean up).
- **For <PM>**: requirement changes still waiting for the BRD, one line each with its date and RD, to hand over in person (in a solo project, for the user to make).
- **Next up**: one to three concrete actions with the command, chosen by priority and then by satisfied dependencies, skipping tickets another session holds (a held lane). A ticket with a stale lane comes after the rest, with its idle time. Under `tags`, if `main` has merged work that no rc contains yet (`git -C repos/<repo> log <newest release tag>..origin/main`, per app where `<app>/` tags are used), one of them can be sending it to Staging: say "send it to Staging". Under `branches`, if Staging runs an older commit than `origin/staging`, the same; and if every ticket in `origin/main..origin/staging` is `ready_for_release`, the release to Production: say "release to Production". In `professional` mode, a ticket still `in_review` whose PR the Dev Champ has merged can be finished with `/relay:implement <ticket>`. Bugs the PM filed come before new features at the same priority. Example: `/relay:fix 23` or `/relay:implement VA-8`.
