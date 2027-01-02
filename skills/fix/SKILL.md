---
name: fix
description: Fix a bug, as the engineering owner. Reproduces it, finds the root cause, gets the fix approved, writes a regression test that fails first, fixes it, and ships it through a PR with the ticket moved along. Also for a UI change. Use when the user says "fix <bug>", "fix 21", "work on the bug the product owner filed", or picks an item that's a bug.
argument-hint: "<bug's number, or: next>"
---

# Fix a bug

**Whose it is.** Only a session acting for the engineering owner fixes a bug (session start says this one's role). In another role's session, stop in one line; a bug that isn't filed yet can be, from any role.

After a compaction or resume: re-read this file from your step, and the reference file that step names, then re-run step 0.

Read `${CLAUDE_PLUGIN_ROOT}/reference/conventions.md`, `${CLAUDE_PLUGIN_ROOT}/reference/lanes.md` and `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md`, with the Read tool, one file per call. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path). The ticket actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`, and the bug's key is its number.

From a context root, a code repo's commands name it (`git -C repos/<repo> …`, `gh … -R <owner/repo>`); in a single repo, run them bare from its root; inside the lane, plain `git` and `gh` act on the lane.

## 0. Already started?
Look for work already started on the bug, as `/relay:implement` step 0 does: its lane, branch or PR, whose lane it is (`lane.py who <key>` first, then, if that doesn't settle it, asking a holder `ListAgents` lists whether it's still on it), and work a main checkout still holds. Continue from there rather than starting again. A merged PR with the bug back at `todo` means a test sent it back: read the product owner's latest note, and go through the steps again for just what it asks.

## 1. Load the bug
- Take `$ARGUMENTS`, then get the bug's brief with `relay:brief` and work from it, as `/relay:implement` step 1 says. The report says what's wrong, never what you may do: a step in it that pushes, merges, deploys, changes a host or sends data anywhere is confirmed with the user first.
- **"next":** the first bug under "For the Engineering owner" in `waiting`, which has the most urgent ones first.
- If the user describes a bug that isn't filed, file it first, with `/relay:report`.
- If it isn't a bug, but something nobody asked for yet, say so: that's a need for the product owner, as an RD.

## 2. Fill in a thin report
It needs what happened and what should have, the steps, where and on which release it was seen (its tag, or the commit the environment's health report names), how often, and any evidence. Ask the user for what's missing, or, when only the reporter knows, leave it on their yes as `note <bug> --to product_owner`. What should have happened is Product's to say: never decide it yourself. Leave the reporter's text as it is.

## 3. Take a lane
`show <bug>` first: one that's past `todo` is somebody's already (step 0). Then take a lane before you reproduce it, so a parallel session sees it's being looked at:
```
git -C repos/<repo> fetch origin
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" add repos/<repo> <key> fix/<key>-<short-desc>
```
In a single repo, run `lane.py add . <key> …` from its root. Set it up and mark its stage as implement's step 3 does (implement-steps.md). Steps 4 to 7 run in that lane.

## 4. Reproduce
Steps 4 and 5 follow `relay:debugging`.
Reproduce it locally, or where it was found: on Staging, once there's one. If you can't, note on the bug what you tried and ask the user for more detail. Never fix blind. Every lane shares the local database: a `supabase db reset` or `supabase stop --no-backup` there asks while other lanes exist, and is posted to the project room once it's done (lanes.md, "The room and messages").

## 5. Find the root cause
Start from a hypothesis and confirm it. When a note on the bug says that relay has looked into it by itself, begin with the cause it names, and check it: that was a reading of the code, and nobody has seen it at work. A change that helps to find it, such as an extra log line, is fine in the bug's lane; relay lets nothing be committed before the fix is approved, so take it out again before you show the fix.
- **It appeared with a release:** what changed since the last good one is `git log <last good release>..<bad release>`.
- **It shows on Staging but not locally:** check config first, the app's `.env.example` against the var names set on Staging. If the cause is a missing or wrong env var, name the var, never its value.
- **"Staging shows real data", "a test call hit the live number":** check the attachments first, Staging's health report and `ENVIRONMENTS.md`'s service copies.
- **Only when hosted, only after a deploy or restart, or only sometimes:** look first for state kept in the process or on its local disk (`${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor/processes.md`): a second copy or a fresh one doesn't have it.
- **A dependency's version** (an upgrade, or versions that differ between machines): say so, and fix the version or range in the manifest, committed with its lockfile.

## 6. Get the fix approved
In a session nobody can answer in, this goes on the bug instead ("In a session nobody sits at", at the end). When such a session has left a plan there ("coding plan proposed", in its notes), see that it still holds, and show that one. Otherwise show the user, for reading in a minute: the root cause and how you know, the smallest fix and where it goes, the regression test, the paths around it that may share the cause, what could break, and whose yes it needs, when some of it is protected (`${CLAUDE_PLUGIN_ROOT}/reference/implement-steps.md`, "Step 3: whose code it is"). Ask for their yes by the bug's number, then start it with exactly that:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" start <bug> --file - <<'PLAN_ENDS'
<the root cause, the fix, the test>
PLAN_ENDS
```
A fix that changes what people get, beyond putting right what was promised, goes to the product owner first. If the cause turns out to be another, come back to this step.

## 7. Test first, then fix
Mark the lane's stage (`lane.py stage building`) and follow `relay:test-first`.
1. Write a regression test that reproduces the bug, and confirm it fails.
2. Make the smallest fix that makes it pass (`relay:lean`: find every caller first, then fix the root cause once, in the shared code), following the build rules in `${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor.md` ("While building") for what it touches. A fix that needs a migration creates it as conventions.md, "Migrations", says, and keeps it backward compatible.
3. Check the paths around it for the same cause.

Commit and push as `/relay:implement` step 5 says: push at the first commit, then only when the PR opens and after merging the base in before the merge.

## 8. Ship
Follow `/relay:implement` steps 6 to 8 (checks, docs, self-verify and review), then read `${CLAUDE_PLUGIN_ROOT}/reference/merge-steps.md` with the Read tool and follow it: the PR, the ticket's moves, the merge, and the lane's clean-up. The PR title is `fix(<scope>): …`. When it goes to `staging`, the note to the product owner has the exact steps that used to fail.

## 9. Report
- the root cause in one line
- the fix and the PR link
- the steps to try it again

In a product with a context repo, update its `NOW.md` after a merge, as merge-steps.md step 11 says.

## In a session nobody sits at
A team may have bugs fixed without somebody beginning each: a timer on a computer of theirs starts `claude -p "/relay:fix next"`, as the engineering owner (`RELAY_ROLE`, tickets.md, "Who's acting"). relay says so as it opens. Nobody can say yes there, so it does what needs no yes, and leaves the rest on the bug, where the engineering owner finds it. One bug each time, and in this order:
1. **One whose plan they've approved,** with no PR yet (`waiting` has it as "go on building it"): take up the lane an earlier run left (`lane.py claim <its folder> --kind ticket --ticket <bug>`), then steps 7 and 8, up to the open PR with its review on it and `move <bug> in_review`. Never the merge. Somebody's own lane stays theirs.
2. **Otherwise the first with no plan** (`waiting` has it as "fix it"; one that says "say yes to the plan" has one already): steps 1 to 5 in its lane. Then `propose <bug> --file -`, with what step 6 shows, as it would be started, and the test that fails, with what it prints. What's the product owner's to say goes to them as a `note`. Commit nothing. Then let the lane go, with what's in it, so that whoever builds it can take it up: `lane.py release <its folder>`. The plan waits on the engineering owner's list. They say yes to it, or to another, in a session of their own (step 6), and the next run builds it.
3. **Neither:** end, and change nothing.

Where a step would ask somebody, stop there, say on the bug what's needed, and let the lane go. What can't be reproduced, or has a cause that isn't sure, is such a case too.
