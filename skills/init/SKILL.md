---
name: init
description: Set up relay for an Autometa project. Links the project's Notion Delivery databases, maps their statuses, picks MVP or professional mode, and checks the repo's scaffolding. Use when the user says "set up relay", "onboard me to <project>", "switch to professional mode" or "we're past MVP", or when another relay skill finds no .claude/relay.json. For a new project, /relay:context create comes first.
argument-hint: "[Delivery page URL or project name] [mvp|professional]"
---

# Set up a project

After a compaction or resume: re-read this file from your step, and the reference file that step names, then continue from your step. Step 0's "show the config, ask what to change" is only for a fresh start.

First read `${CLAUDE_PLUGIN_ROOT}/reference/process.md` and `${CLAUDE_PLUGIN_ROOT}/reference/config.md`, with the Read tool, one file per call. Each later step names the reference file it needs.

Input: `$ARGUMENTS`, a Delivery page URL or project name, optionally followed by a mode.

## 0. Already set up?
If `.claude/relay.json` already exists and this is a fresh start, this is a re-run. Show the current config, ask what to change, and for a mode change go straight to step 7. After a compaction, a config this run wrote isn't a re-run: continue from your step.
- If a repo's entry lacks `release_model`, `apps` or `shared` (configs from before relay 0.5), or its `checks` lack `deps` (before 0.7), or the config has no `production` field (before 0.9), offer to fill them in with step 5. A missing `release_model` already means `branches`, so nothing changes for that repo until the user picks `tags`. Offer `build` and `secrets` checks the same way.
- **Upgrades.** If `relay_version` is missing or older than relay's own (`version` in `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`), read `${CLAUDE_PLUGIN_ROOT}/reference/upgrades.md` and offer, one at a time, the changes each newer version made, as it says. Then write relay's version to `relay_version`.
- To move a repo from `branches` to `tags`, go through "Switching a repo to `tags`" in `${CLAUDE_PLUGIN_ROOT}/reference/release-models.md` one step at a time, and change the config only at its step 6.

## 0b. The user's part, and where tickets live
Ask both before anything else on a new project; read `${CLAUDE_PLUGIN_ROOT}/reference/tracker.md` once either isn't the default.
- **Role:** is the user the project's PM and developer (or working with its PM through relay's whole process: `role` stays out, `full`), or only its developer, building what a PM assigns, never changing a ticket (`role: developer`)? A client's project where a PM and a senior dev run things is usually `developer`.
- **Tracker:** Notion (steps 1 to 3) or Plane. For Plane: have the user connect it for this project (tracker.md, "Reading a Plane ticket"), then read the workspace and project with its read actions (`project` `list`, `member` `me`), and record `tracker` (`kind`, `workspace`, `project`, `url`, `keys`: the project's identifier, plus any it had before, which the repo's history shows as older keys in branch names and commit subjects). Skip steps 1 to 3, which are Notion's.
- **A developer-role project** also gets:
  - `handoff`: where the user sends the handoff note (`channel`) and to whom (`to`);
  - `people.pm` and the Dev Champ, by name, from the user;
  - the repo's own conventions, measured, not guessed: read its last ~200 commits on the base branch and its last ~15 merged PRs (`gh pr list --state merged`, `gh pr view <n> --json title,body`) and record `conventions` (`branch_types` and `commit_types` from what's there, `subject_max` from the longest subject rounded up) and a conventions file in the context repo describing the titles, the PR body's shape and order, how tickets are cited, the trailers and footer, and who reviews and merges, each with a real example;
  - from the repo's own CLAUDE.md and docs: `migrations.idempotent` if they require migrations safe to run twice, `production.env_files` for any env file holding Production's credentials, and `ask_before` for commands they name as touching a shared environment's data;
  - `screens`, when the user checks pages against published designs: the designs' site, the user's screen sizes and devices, and the app's languages and the cookie it reads one from (from its code);
  - `professional` mode at step 7: merging is the Dev Champ's.

## 1. Find the Delivery space
- Given a name, search Notion for "<project> Delivery". Pages are named `<Project> Delivery` or `<Project> - Delivery`. Some wrap each database in its own page; follow those through.
- Fetch the RD, Tickets and Sprints databases and record their data source URLs. List any other databases under `notion.extra`.

## 2. Map statuses
- Fetch each data source's schema. Map every logical stage in `${CLAUDE_PLUGIN_ROOT}/reference/config.md` to the project's option by meaning ("BRD Review" and "BRD In Progress" are the same stage). Use `null` where the project has no such stage.
- Show the mapping as a table. Ask only about the stages you couldn't match with confidence.
- Record which ticket properties exist (`ticket_properties`), and whether `Product` has an option for this project (`product_value`).

## 3. Templates
Look for TAD, Ticket, Bug and Weekly Report templates on the Delivery page first. If one is missing, ask the user for the company's own template. If the project has no Bug template, ask which one to use.

## 4. People
- `me`: Notion get-self, plus the user's GitHub login from `gh api user --jq .login`.
- `pm`: the BRD Owner on the project's RDs. Confirm the name with the user.
- `dev_champ`: the Repository Registry in the Git Repository & Branching Guide. If the repo isn't listed, ask; `{"name": "TBD"}` is fine in MVP mode.
- `solo`: ask once whether the user works alone, as both PM and developer (`process.md`, "Solo projects"). If they do, record `people.solo: true`.

## 5. Repo
Read `${CLAUDE_PLUGIN_ROOT}/reference/init-steps.md` now, and follow its step 5 for each code repo (in a context repo, each repo under `repos/`): its origin and branches, its release model, its apps and shared folders, the twelve-factor checks, backing services and production identifiers, how it's built, released and started, where its state lives, and its checks.

## 6. Repo scaffolding
In a developer-role project the repo is the team's: skip this step, and offer nothing for it.

Check each code repo against the Project Repository Structure Guide:
- `CLAUDE.md` as a short entry point that links into `claude-context/`
- `claude-context/` with INDEX.md, architecture.md, testing.md, changelog.md, environments/local.md (the pinned runtime versions, the versions of the Supabase and Vercel CLIs used for releases, the setup command such as `uv sync --locked` or `npm ci`, and any system tools), and integrations/<service>.md for each service
- `.github/pull_request_template.md`: the Git Conventions §5 template plus the claude-context checklist line
- `.env.example` in each runnable folder
- a `.gitignore` covering env files, logs and build output
- a `.gitattributes` with `claude-context/changelog.md merge=union`, so two PRs that each add a changelog line don't conflict. Say plainly that GitHub's merge button ignores it: it works only because relay merges `<base>` into a branch locally before every merge (`${CLAUDE_PLUGIN_ROOT}/reference/merge-steps.md`, step 10). Offer it to each code repo as its own `chore/` PR, from a docs lane (`${CLAUDE_PLUGIN_ROOT}/reference/lanes.md`, "Docs lane"). Lanes made before that PR merges still read their own copy, so the line also goes in the repo's `.git/info/attributes`, which covers every lane: `lane.py add` puts it there

Report what's missing and offer to add it as a `chore/` ticket-sized PR through the normal build flow. Never add it silently.

## 7. Mode
Read `${CLAUDE_PLUGIN_ROOT}/reference/modes.md`.
- Ask `mvp` or `professional`. Default to `mvp` for a product still being built, and explain the difference with its mode table.
- When switching to professional, go through its "Going professional" checklist and report what's done and what's missing. Don't change GitHub settings yourself: branch protection and environments belong to the Dev Champ.

## 8. Write the config
- The config's home is the project's context repo: `.claude/relay.json` there, with each code repo as an entry in `repos`, in the shape shown in `${CLAUDE_PLUGIN_ROOT}/reference/config.md`. With no context repo, offer `/relay:context create` first. Only if the user doesn't want one, write it at the code repo's root. Never write it in the home folder: `~/.claude/` is Claude Code's own settings folder. If session start says this repo belongs to a context repo, edit that config; a second one at the code repo's root is ignored by the hooks, and session start and `/relay:context check` report it.
- At a code repo's root only:
  - append `.claude/relay.json`, `.claude/settings.local.json` and `.claude/worktrees/` to that repo's `.git/info/exclude`, each once, and don't touch `.gitignore` (the guard refuses to commit it in a code repo)
  - switch relay on for this repo alone: write `.claude/settings.local.json` with `"enabledPlugins": {"relay@skills-dir": true}`, the template's compaction cap (`"autoCompactWindow": 300000`, unless the file already sets one; ask the user if they want another size), the template's effort for build sessions (its `modelSettings`, `high`; context-repo.md, "Why this shape") and, if the user wants rtk here, rtk's hook (see the context-repo template), merging with any existing file. In a repo with TypeScript, offer its code intelligence too: `"typescript-lsp@claude-plugins-official": true` in the same `enabledPlugins`, then the one-time steps in `${CLAUDE_PLUGIN_ROOT}/reference/context-repo.md` ("Why this shape"), with `--scope local`
  - merge the context-repo template's `permissions.ask` rules (`${CLAUDE_PLUGIN_ROOT}/templates/context-repo/.claude/settings.json`) into that file's `permissions.ask`, adding only the missing ones, so each push, PR merge, rebase and hard reset asks here too
  - give Claude the lanes folder. Lanes sit beside a single repo, at `../<repo>.worktrees`, outside the session's working folder, so Claude's file tools and `cd` can't reach them until it's listed under `permissions.additionalDirectories`. Claude can't grant itself that, so give the user this command to run with `!` from the repo's root (it keeps what the file holds, and adds the folder once):
    ```
    ! mkdir -p ../<repo>.worktrees && python3 -c 'import json,os;p=".claude/settings.local.json";d=json.load(open(p)) if os.path.exists(p) else {};a=d.setdefault("permissions",{}).setdefault("additionalDirectories",[]);w=os.path.abspath("../<repo>.worktrees");w in a or a.append(w);json.dump(d,open(p,"w"),indent=2)'
    ```

  In a context repo, the template's `.claude/settings.json` already switches relay on and sets the compaction cap, both files are committed, and the lanes sit inside the context folder, so no extra folder is needed. Each code repo under `repos/` gets relay's local switch, its `.git/info/exclude` lines and its read rules in the context repo's `.claude/settings.json`, as in `/relay:context` create step 3.
- Write `relay_version`: relay's version, from `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`.
- If the product has a wiki page under 📦 Products, link it in `notion.wiki`.

## 9. Report
In a few lines: the project, the mode, each repo's release model and apps, the databases linked, any status-mapping gaps, any scaffolding gaps, and the next step (usually `/relay:status`). Tell the user the git guard and the edit check apply at once, and the session-start notes from the next session in this repo (or after `/clear`).
