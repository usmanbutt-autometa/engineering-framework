---
name: feedback
description: Record feedback, decisions, approvals or bug reports that the PM gave in person, in the right places in the project's Notion. Use when the user says "the PM said…", names the PM ("<name> approved…", "<name> wants…"), "PM feedback", "log this decision", or relays anything decided in a meeting or conversation.
argument-hint: "[what the PM said, in any form]"
---

# Record in-person feedback

**In a developer-role project** (`role` is `developer` in the project's `.claude/relay.json`), stop: say in one line that in this project the PM keeps their own tickets, so there's nothing to record in the tracker, and offer to note it in the context repo's `NOW.md` instead (`${CLAUDE_PLUGIN_ROOT}/reference/tracker.md`, "The developer role").

Read `${CLAUDE_PLUGIN_ROOT}/reference/process.md` and `${CLAUDE_PLUGIN_ROOT}/reference/notion.md`, and for a bug report `${CLAUDE_PLUGIN_ROOT}/reference/modes.md` ("Definition of Done"), with the Read tool, one file per call. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path).

The PM's feedback mostly happens in person. This skill turns what the user tells you into a dated, findable record, so that decisions and approvals don't live only in someone's memory. In a solo project, what the user tells you is their own decision, recorded in their name (`process.md`, "Solo projects").

## 1. Take the notes as they come
Use `$ARGUMENTS`, or ask the user to dump what was said: rough bullets, Roman Urdu, half-sentences are all fine. Ask when it happened if it wasn't today. If the notes include anything that looks like a key, token or password, leave it out of Notion and say so (`${CLAUDE_PLUGIN_ROOT}/reference/notion.md`, rule 9).

## 2. Work out what each item is about
Match each item to an RD, BRD Feature, TAD section or ticket, and fetch those pages. If an item could belong to more than one place, ask.

## 3. Classify and place each item

| The PM… | Write it to |
|---|---|
| Answered a TAD §14 escalation | §14 item marked "Resolved YYYY-MM-DD: <answer>", plus a §15 line |
| Agreed the TAD and BRD match | §15 line "YYYY-MM-DD: BRD and TAD agreed (in person with <PM>)"; RD → `locked` |
| Raised questions on the TAD | §15 line per point; RD → `reconciling`; open points added to §14 |
| Added or changed a requirement | A §15 line "Requirement change from <PM>, BRD not yet updated: …" (`notion.md`, rule 3). Proposed edits to affected tickets ("Revised YYYY-MM-DD per <PM>: …"). Ask whether to add a note to the BRD now or leave it for the PM; if relay adds the note, follow with the "BRD updated" §15 line |
| Updated the BRD for an earlier change (or the user says the PM did) | A §15 line "BRD updated for the <date> requirement change" |
| Approved a spike recommendation | §15 line (or a BRD note if there's no TAD yet); spike ticket → `released` (or the project's done stage) |
| Passed a ticket in testing | Ticket → `ready_for_release`, and "Passed by <PM> on <version> (YYYY-MM-DD)" under its Definition of Done (`notion.md`, rule 3) |
| Said a release went out to production | The tickets in it → `released`, each with "Released in <version> (YYYY-MM-DD)"; confirm which ones (usually the `ready_for_release` ones). When every ticket of the RD is `released` (`notion.md`, rule 10), the RD → `released`. In `mvp`, `relay:release` does this on either release model when it cuts the production tag. In `professional` the Dev Champ cuts it, so record it here once the `vX.Y.Z` deployment is confirmed |
| Asked for changes on a ticket | Ticket back to `in_progress`, with a dated "Review feedback" line under Open Questions |
| Reported a bug | A new Bug ticket following the bug template's sections, Context starting "Reported in person by <PM>, YYYY-MM-DD". Fill in expected vs actual and the steps as told, with root cause as a hypothesis. §11 Definition of Done is the mode's list from modes.md, not the template's (`notion.md`, rule 5). Type Bug, assigned to the user, priority as the PM said (or ask), status `backlog`. Link the RD only if the bug traces back to a BRD Feature, as the bug template says. Ask whether it goes into the active sprint; if yes, set `todo` and the Sprint. Set RD and Sprint on the ticket (`notion.md`, rule 6) |
| Changed priority or order | Ticket Priority, and a dated note if it changes a dependency |
| Changed the focus | The context repo's `NOW.md`, rewritten whole (`/relay:context now`), on top of any Notion change above. A standing decision about how the work runs (a release model, no sprints) goes in `AGENTS.md`'s "Working agreements" instead |
| Said something with no clear home | Leave it in the summary and ask where it belongs |

## 4. Preview, then apply
Show a table: item → page and section → the exact text or status change. Apply only after the user confirms, and let them edit first. Right before creating a Bug ticket, search for it by name, and skip the create if another session has just made it (`notion.md`, rule 8). If it takes a key (`<PREFIX>-<n>`), number it right then and check it afterwards, as `/relay:tickets` step 6 does. Append dated lines; never rewrite earlier text (`notion.md`, rule 3). Re-fetch what you created, and any relation you wrote, to check it holds (rule 8).

If an item is about a ticket another session is building (its lane in `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" list`, run from the context root or a single repo's root, with its holder's name), forward it to that session as a direct message once it's recorded, if `ListAgents` lists it, saying whose word it is after the opening (`from the PM: …`), or else post it in the room for its ticket (`python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" room say "@<KEY> from the PM: …"`) ("The room and messages", moment 4, in `${CLAUDE_PLUGIN_ROOT}/reference/lanes.md`: the format there, 800 characters at most).

## 5. Report
List what was written, with links, plus any follow-up it creates. Examples: "VA-5's acceptance criteria changed, so `/relay:implement VA-5` picks it up", or "new bug #31 → `/relay:fix 31`".
