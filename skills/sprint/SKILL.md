---
name: sprint
description: Plan, start or close a sprint in the project's Notion Sprints database. Covers Monday planning, pulling tickets in, and carrying unfinished work over so nothing is dropped. Use when the user says "plan the sprint", "start a sprint", "sprint planning", "close the sprint", or "end of sprint".
argument-hint: "[plan|close]"
---

# Plan or close a sprint

**In a developer-role project** (`role` is `developer` in the project's `.claude/relay.json`), stop: say in one line that in this project the PM plans and closes the sprints (`${CLAUDE_PLUGIN_ROOT}/reference/tracker.md`, "The developer role").

Read `${CLAUDE_PLUGIN_ROOT}/reference/process.md` and `${CLAUDE_PLUGIN_ROOT}/reference/notion.md`, with the Read tool, one file per call. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path).

Sprint planning happens on Monday. Only one sprint is `active` at a time, and the Sprint row is the live record of what's in scope. `$ARGUMENTS` says `plan` or `close`; with neither, plan if no sprint is active, otherwise ask.

## Plan and start
1. Look for an active sprint. If one exists and its end date has passed, close it first (below).
2. Look at the existing sprint rows for their naming and length; weekly is the default.
3. Propose a new sprint:
   - Name, following the existing pattern
   - Dates, Monday to the end of the week unless existing sprints show otherwise
   - Goal: the RDs in scope and what should be true by the end
   - The RDs relation, if the property exists
4. Propose tickets in this order:
   - anything `in_progress`
   - then `todo`
   - then the highest-priority `backlog` tickets whose dependencies are met, including Bugs the PM filed

   Size it to the week. Let the user edit.
5. After a preview and confirmation:
   - create the sprint, searching the Sprints database for its name right before, and skipping the create if another session has just made it (`notion.md`, rule 8)
   - link its tickets from the ticket side: add the sprint to each ticket's Sprint, keeping any sprint already there (`notion.md`, rule 6)
   - move the chosen `backlog` tickets to `todo`
   - set the sprint `active`
6. Rewrite the context repo's `NOW.md` for the new sprint (`/relay:context now`): a new focus is the one time it's rewritten whole, in 40 lines or fewer, and committed by path (`git commit -m "docs(context): …" -- NOW.md`).

## Close
1. List the sprint's tickets that aren't `ready_for_release`, `released` or `cancelled`.
2. For each, ask whether it carries over to the next sprint or goes back to `backlog`. Never drop one silently.
3. Suggest an end-of-week `/relay:weekly-report` before closing, if this week has none yet.
4. After confirmation, apply the carry-overs and set the sprint `complete`. A carry-over adds the next sprint to the ticket's Sprint and keeps the closed one, and a ticket going back to `backlog` keeps it too: the closed sprint's Tickets is its record of scope (`notion.md`, rule 6).
