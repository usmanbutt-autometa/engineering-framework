# Git, PR and code rules

From the Git Conventions Guide, the Git Repository & Branching Guide and the CI/CD & Deployment Pipeline. The `relay` git guard (and, for secret values in files, Notion and messages to other sessions, its secret hook) enforces the rules marked 🔒 in this file and the others below, in every repo of a relay project: a repo with its own `.claude/relay.json`, or one listed under `repos` in its context repo's config (a listed repo always follows the context repo's config, even if it has a `relay.json` of its own). A command that names a repo (`git -C`, `--git-dir`, a deploy's `--cwd`) gets that repo's rules, wherever it's run from; from inside a relay project, so does `gh -R`. If the config can't be read or doesn't fit its shape, the guard asks before every push, merge, tag and deploy. When the guard refuses, its reason says what to do instead; when it asks, the question is the user's decision. How the guard reads commands, the exact commands each rule covers, and what it deliberately doesn't check are in guard.md; no skill needs to load it.

The rules are split by topic, so each skill reads only what it needs:
- this file: branches, commits, PRs, migrations, the local gate
- lanes.md: lanes (one worktree per ticket), the project room and messages between sessions
- twelve-factor.md: the index of `twelve-factor/`, one file per factor, I to IV, VI to IX, XI and XII (codebase, dependencies, config, backing services, processes, port binding, concurrency, disposability, logs, admin processes)
- release-models.md: release models, release tags, build, release and run (factor V), rollbacks and hotfixes
- modes.md: the mode table, the Definition of Done, going professional
- merge-steps.md: `/relay:implement`'s steps 9 to 11 (the PR, the merge, the report)

Below, `<base>` is the branch a repo's work branches off and merges into (release-models.md).

Sections: "A project's own conventions" · "Always, in every mode" · "Branch names" · "Migrations" · "The local gate".

## A project's own conventions

A client's repo has its own way of writing branches, commits and PRs, and work there follows it. The project's config says how (`conventions` in `.claude/relay.json`, at the top or on a repo's entry; config.md):
- 🔒 `branch_types` and `commit_types`: the types its branches and commit subjects use (such as `feat/`, `perf/`, `ci/`), in place of the lists below.
- 🔒 `subject_max`: the longest commit subject, in place of 72 (50 to 120).
- `file`: a file in the context repo describing the rest, measured from the repo's history: how its titles read, what its PR bodies hold and in what order, how tickets are cited, the trailers and footer, who reviews and merges. Read it before the first commit of a ticket and before opening its PR, and follow it over the PR template rules below.
- 🔒 `migrations.idempotent` (beside `conventions`): every migration a commit adds or changes must be safe to run twice; the guard names each statement that isn't, and its fix.

Rules this file marks 🔒 then hold with the project's values; everything else below still applies unless the conventions file says otherwise.

## Always, in every mode

- Branch off `<base>`, in the ticket's own lane (lanes.md). 🔒 Never commit or push directly to `main`, or to `staging` under `branches`, and under `branches` 🔒 never branch off `main` (a `hotfix/` branch, the exception, asks: release-models.md, "Rolling back and hotfixes"). The guard doesn't check other starting points.
- 🔒 Commits: Conventional Commits, `type(scope): subject`, with a lowercase scope. Types: feat, fix, chore, refactor, docs, style, test, perf, ci, hotfix, revert, build. Imperative, ≤ 72 chars, no trailing period. The body explains *why*. One logical change per commit. Use scopes that name the real area (`bot`, `app`, `db`, `gemini`, `auth`).
- **Squash WIP commits before the PR opens,** without an interactive rebase: `git reset --soft $(git merge-base origin/<base> HEAD) && git commit`, with a message for the whole change. A ticket's branch is pushed from its first commit, so until the PR opens it's the lane's alone, and pushing the squashed history with `git push --force-with-lease` is fine; never once the PR is open.
- 🔒 PRs target `<base>` (`gh pr create --base <base>`), and a PR is never retargeted anywhere else (`gh pr edit --base`).
- The PR title uses the same Conventional Commits format. Fill in the repo's PR template: what, why, how to test, the linked Notion ticket URL, and a checklist ticked honestly. Keep the PR to one ticket, and don't mix a refactor in with feature work.
- 🔒 Never commit `.env*` (except `.env.example`, `.env.sample` or `.env.template`), keys, certificates or credentials. If a secret was ever committed, treat it as compromised and rotate it.
- Never commit commented-out code or debug leftovers.
- If the PR changes architecture, env vars, deployment or an integration, update the matching `claude-context/*.md` in the same PR. Add a dated line to `claude-context/changelog.md`.
- **Without a context repo.** These rules point at the context repo's `ARCHITECTURE.md` (components, how apps are reached, process types, backing services, contracts, where state lives), `ENVIRONMENTS.md` (environments, rollback steps, service copies, logs, one-off tasks), `decisions/` and `NOW.md`. A project with no context repo keeps the tables in each code repo, in `claude-context/architecture.md` and `claude-context/environments/linking-map.md`, and its ADRs in `claude-context/decisions/`, all changed through a docs lane's PR (lanes.md, "Docs lane") or the ticket's own PR. It has no `NOW.md`, so skills skip rewriting it. Every skill uses these homes instead.
- Paste the PR URL into the ticket's **PR** property (the main PR, or the latest one) and under its "PRs:" line (notion.md, rule 2), and keep the ticket **Status** in step with reality. In a developer-role project the ticket is the PM's: the PR goes in the handoff note instead (tracker.md).
- Lint, type-check, tests and the dependency check (`deps`) pass locally for every app the diff touches (every app, if it touches a `shared` folder), and so do the build (`build`) and the secret scan (`secrets`) where the config has them.
- **Re-checked right before every merge,** under both release models. Run `git fetch origin`. If `<base>` has moved since the checks ran (`git merge-base --is-ancestor origin/<base> HEAD` fails), merge `origin/<base>` into the branch, rename any of its migrations the base has overtaken ("Migrations"), and run the checks again. Check once more right before `gh pr merge`, and repeat if it moved. Merging the base in locally is also what lets a repo's `.gitattributes` line `claude-context/changelog.md merge=union` settle the changelog lines two PRs both add: GitHub's merge button ignores it.
- Delete the branch, and remove its lane, after merge.

## Branch names
- 🔒 `type/short-description`, lowercase apart from a ticket key, hyphens, ≤ 50 chars. Types: `feature/`, `fix/`, `hotfix/`, `chore/`, `refactor/`, `docs/`.
- **The ticket key leads,** and may keep its capitals: `<type>/<key>-<short-desc>`, such as `feature/VA-8-agent-settings`. A bug with no key uses its Ticket ID: `fix/<ticket id>-<short-desc>`. A docs lane's branch is `docs/<slug>` (lanes.md, "Docs lane"), and a hotfix's `hotfix/<key>-<short-desc>`.
- Ticket Type → branch: Feature → `feature/`, Bug → `fix/`, Task → `chore/` (or `refactor/`/`docs/` if that's what it is), Spike → usually no branch.

## Migrations
How a repo's database migrations are written and kept in order. Applying them to a hosted database is a release step (release-models.md, "Build, release and run").
- **Created with the CLI only:** `supabase migration new <name>`, which names the file with the current time. Never write a migration file with a timestamp you made up: one that sorts before a migration a database already has is skipped there.
- **Applied locally with `supabase migration up`.** If an older migration was skipped (merging the base in brought one in that's older than one already applied), add `--include-all`. Every lane shares the local database, so a `supabase db reset` asks first while other lanes or sessions exist (lanes.md).
- 🔒 **Never write to the `supabase_migrations` schema by hand** (inserting, editing or deleting its rows to mark a migration applied or not): the guard asks. If a database's history is wrong, tell the user.
- **They stay in order across lanes.** A database that already has a newer migration takes an older one only with `--include-all`. So whenever you merge the base into a lane, list the base's migrations (`git ls-tree --name-only origin/<base> supabase/migrations/`) and the lane's own, not yet merged (`git diff --name-only --diff-filter=A origin/<base>...HEAD -- supabase/migrations/`). If one of the lane's is older than or equal to the base's newest, rename it to the current time: `git mv` it to `supabase/migrations/<new timestamp>_<name>.sql`, with the timestamp from `date -u +%Y%m%d%H%M%S`. Then reset the local database with `supabase db reset`, not just `migration up`, since it recorded the old name: it asks first while other lanes share the local database or another session holds it, and once it's done it's posted to the project room (lanes.md, "The room and messages", moment 3). Note the rename in the PR. Never rename a migration that's already merged or applied to a hosted database.
- **Backward compatible:** add first, and remove in a later release (expand, then contract), so the previous release still runs on the new schema and a rollback works. A migration that drops or renames a column or table, narrows a type, or adds `NOT NULL` without a default says in its PR how the previous release copes.
- **No per-deploy values,** in migrations or deploy configs. A webhook or function URL, a project ref or a host that differs between environments reaches a migration only through Vault or `current_setting(…)`, and `supabase/config.toml` only through `env(…)`. A deploy config or workflow (`fly.toml`'s `[env]`, a workflow's `env:`) holds only references to the host's or the GitHub Environment's vars (`${{ vars.X }}`, `${{ secrets.X }}`), never a literal per-environment value. Otherwise one commit can't run in every environment.

## The local gate
Under `tags`, PRs get no CI run: on GitHub's free plan, CI runs only on push to `main`, to save Actions minutes. So the local run is the only check before a merge, and it has to be trustworthy:
1. **Test what will be merged.** On the branch, `git fetch origin` and merge `origin/<base>` in. If that brought in a dependency change, install from the lockfiles (`uv sync --locked`, `npm ci`). Then run the `checks` of every app the diff touches. If the diff touches a `shared` folder, run every app's checks. Lint, type-check, tests and the dependency check must pass, and so must the build and the secret scan where the config has them.
2. **Record it in the PR description:** the commit tested (`git rev-parse --short HEAD`), each command, and its result.
3. **Right before the merge,** `git fetch origin`. If `main` has moved since the tested commit (`git merge-base --is-ancestor origin/main HEAD` fails), repeat step 1 and update the record. In `professional` mode the PR asks the Dev Champ to do the same.
4. **After the merge,** check the CI run of the merge commit: `gh run list --commit <merge sha>` (the merge commit is `gh pr view <n> --json mergeCommit`), and `gh run watch <id>` while it runs. If it fails, say so at once and fix forward with a new PR. The ticket doesn't move on while `main` is red. A repo with no CI yet skips this step.
