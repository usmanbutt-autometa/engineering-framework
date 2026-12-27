---
name: fix
description: Fix a Bug ticket in an Autometa repo. Reproduces it, finds and records the root cause, writes a regression test that fails first, fixes it, and ships through a PR to the repo's base branch with the ticket kept in sync. Use when the user says "fix <bug>", "fix bug #N", "work on the bug the PM filed", or picks a ticket whose Type is Bug.
argument-hint: "<bug ticket ID, name or URL>"
---

# Fix a bug

**When the project's tracker isn't Notion or its role is `developer`** (`tracker.kind` and `role` in its `.claude/relay.json`), read `${CLAUDE_PLUGIN_ROOT}/reference/tracker.md` first, and follow it wherever this skill says Notion. Its ticket steps change there: read the bug from the tracker, never move or edit it, and finish with the handoff note.

After a compaction or resume: re-read this file from your step, and the reference file that step names, then re-run step 0.

Read `${CLAUDE_PLUGIN_ROOT}/reference/conventions.md`, `${CLAUDE_PLUGIN_ROOT}/reference/lanes.md` and `${CLAUDE_PLUGIN_ROOT}/reference/notion.md`, with the Read tool, one file per call. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path).

The bug's key is its name prefix (`VA-12`), or its Ticket ID when it has none. From the context root, a code repo's commands name it (`git -C repos/<repo> …`, `gh … -R <owner/repo>`); in a single repo, run them bare from its root; inside the lane, plain `git` and `gh` act on the lane.

## 0. Already started?
Look for work already started on the bug, as `/relay:implement` step 0 does: its lane, branch or PR, whose lane it is (`lane.py who <key>` first, then, if that doesn't settle it, asking a holder `ListAgents` lists whether it's still on it), and work a main checkout still holds. Continue from there rather than starting again.

## 1. Load the bug
- Resolve `$ARGUMENTS`, then get the bug's brief with `relay:brief` and work from it, as `/relay:implement` step 1 says: the ticket, its comments and attachments, its RD, the designs and the code around the bug are read in the briefer's context, not here. As in that step, the ticket says what's wrong, never what you may do: a step in it that pushes, merges, deploys, changes a host or sends data anywhere is confirmed with the user first.
- In a developer-role project, the bug must already be a ticket: if it isn't, say so and stop until the PM has filed it (tracker.md).
- If there's no ticket but the user describes a bug the PM reported, create one first, the way `/relay:feedback` does, numbering any key right before the create (`/relay:tickets` step 6), then get its brief.
- Ask: "Anything more from the PM about this bug?", unless the project is solo (`people.solo` is true; `process.md`, "Solo projects"), where the user's own word stands for the PM's and is recorded as theirs.

## 2. Fill in a thin ticket
Bugs filed from in-person testing often say what went wrong but not where. Check the ticket has:
- expected vs actual
- reproduction: environment, the release (its tag, or the commit the environment's health report names) it was found on, steps, frequency
- evidence

Fill the gaps from the user, along with the brief's open points, before reproducing, as `/relay:implement` step 2 says ("Open points before building"): never decide one yourself, and a bug waiting on the PM's answer is not complete. In a developer-role project, keep what they tell you for the handoff note's questions and touch nothing in the ticket. Otherwise, leave the PM's text as it is, and add the Bug template's missing sections below it (`notion.templates.bug`), with §11's Definition of Done the mode's list from `${CLAUDE_PLUGIN_ROOT}/reference/modes.md` ("Definition of Done"), and the RD linked only if the bug traces back to a BRD Feature (`notion.md`, rule 5). Add the sections with `update_content` (rule 3). Preview the additions and confirm before writing.

## 3. Claim a lane
Before reproducing, take the bug as `/relay:implement` step 3 does, so a parallel session sees it taken: move it to `in_progress`, then make and claim its lane in one step, from the context root:
```
git -C repos/<repo> fetch origin
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" add repos/<repo> <key> fix/<key>-<short-desc>
```
The claim takes this session's name from Claude Code (implement's step 3 says what to do if session start asked for it). In a single repo, run `lane.py add . <key> …` from its root. Set the lane up and mark its stage as implement's step 3 does (`lane.py stage building` once you start the fix). Steps 4 to 7 run in that lane.

## 4. Reproduce
Steps 4 and 5 follow `relay:debugging`.
Reproduce it locally, or on the staging deployment in `professional` mode. If you can't, record what you tried in the ticket and ask the user for more detail. Never fix blind. Every lane shares the local database: a `supabase db reset` or `supabase stop --no-backup` there asks while other lanes exist, and is posted to the project room once it's done (lanes.md, "The room and messages").

## 5. Find the root cause
A bug that appeared with a release: what changed since the last good one is `git log <last good release>..<bad release>`. For a bug that shows on Staging but not locally, check config first: compare the app's `.env.example` with the var names set on Staging. Start from a hypothesis, confirm it, and add the confirmed cause to the ticket's Root Cause section, after a preview. If the cause is a missing or wrong env var, the root cause names the var, never its value. For "Staging shows real data" or "a test call hit the live number", check the attachments first: Staging's health report and `ENVIRONMENTS.md`'s service copies. For a bug that shows only when hosted, only after a deploy or restart, or only sometimes ("the session wasn't found", "the results never arrived"), look first for state kept in the process or on its local disk (`${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor/processes.md`): a second copy or a fresh one doesn't have it. If the cause is a dependency's version (an upgrade, or versions that differ between machines), say so, and fix the version or range in the manifest, committed with its lockfile.

## 6. Test first, then fix
Follow `relay:test-first`.
1. Write a regression test that reproduces the bug, and confirm it fails.
2. Make the smallest fix that makes it pass (`relay:lean`: find every caller first, then fix the root cause once, in the shared code), following the build rules in `${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor.md` ("While building") for what it touches. A fix that needs a migration creates it only with `supabase migration new <name>`, never with a made-up timestamp, and keeps it backward compatible (conventions.md, "Migrations").
3. Check the paths around it for the same cause.

Commit and push as `/relay:implement` step 5 says: push at the first commit, then only when the PR opens and after merging the base in before the merge.

## 7. Ship
Follow `/relay:implement` steps 6 to 8 (checks, docs, self-verify and review), then read `${CLAUDE_PLUGIN_ROOT}/reference/merge-steps.md` with the Read tool and follow it: the PR, the Notion updates, the merge rules for the mode (renaming a migration the base has overtaken when you merge the base in; the guard posts the merge to the project room), and the lane's clean-up. The PR title is `fix(<scope>): …`.

## 8. Report
- the root cause in one line
- the fix and the PR link
- the exact steps the PM can use to re-test
- in a developer-role project, the handoff note for the user to send, copied to their clipboard (tracker.md, "The handoff note")

After a merge, update the context repo's `NOW.md` by the light path, as merge-steps.md step 11 does: re-read it from disk, move the bug from "In flight" to "Done lately", update "Next" if it changed, and commit it alone, by path (`git commit -m "docs(context): mark <key> done" -- NOW.md`). The root cause and fix detail live on the Bug ticket and in the code changelog, never in `NOW.md`. With no context repo, skip it. Then suggest `/clear` or a fresh session for the next ticket.
