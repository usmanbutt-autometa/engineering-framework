---
name: tickets
description: Turn a Locked RD's TAD §12 breakdown into tickets in the project's Notion Tickets database, each written from Ticket-Template-2.0 so an agent can implement it cold. Also adds a single ad-hoc ticket. In a Plane project that allows writes, creates them as work items under the RD instead, and files a bug ticket when the user asks for one. Use when the user says "create tickets", "break down the TAD", "decompose the RD", or "add a ticket for…". Otherwise not for bugs (use /relay:feedback or /relay:fix).
argument-hint: "[RD name or URL]"
---

# Create tickets

**In a developer-role project** (`role` is `developer` in the project's `.claude/relay.json`), unless `tracker.writes` is `create` or `all`, stop: say in one line that in this project the PM writes the tickets, so a question about one goes to them through the user (`${CLAUDE_PLUGIN_ROOT}/reference/tracker.md`, "The developer role"). When it is, go on only for an RD assigned to the user (tracker.md, "Whose RD"); if it isn't theirs, stop with one line.

**In a Plane project** (`tracker.kind` is `plane`) whose `tracker.writes` is `create` or `all`, the tickets are Plane work items under the RD, not Notion rows: read `${CLAUDE_PLUGIN_ROOT}/reference/tracker.md` too, and where a step below reads or writes Notion, follow its "Tickets in Plane". With `create`, a step that would change something that exists (the RD's status or owners, a line on its TAD) isn't made: list it for the user ("Writing to Plane").

Read `${CLAUDE_PLUGIN_ROOT}/reference/process.md`, `${CLAUDE_PLUGIN_ROOT}/reference/notion.md` and `${CLAUDE_PLUGIN_ROOT}/reference/modes.md` ("Definition of Done"), with the Read tool, one file per call. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path).

## 1. Gather
- Fetch the RD named in `$ARGUMENTS` (a name or URL; with none, ask which), its BRD and TAD, and the tickets already linked to it, so you don't create duplicates.
- Fetch the ticket template (`notion.templates.ticket`).

## 2. Check the gate
The RD must be `locked`, or the project's equivalent when `locked` is `null`.
- In `professional` mode, stop if it isn't.
- In `mvp` mode, ask whether the PM approved in person. If yes, record that first, as `/relay:feedback` does: a §15 line and RD → `locked`. Then continue. If not, warn that the tickets may change once the RD is reconciled, and continue only on the user's explicit go; the RD's status stays as it is. In a solo project, the user's own go is the approval: record it the same way, as theirs (`process.md`, "Solo projects").

Also, if the BRD was edited after the TAD, read its dated "Revised" lines. If a change isn't reflected in the TAD, run `/relay:tad` in revision mode first.

## 3. Propose the list
Start from TAD §12, but don't copy it one-for-one: split anything bigger than one agent session, and merge trivial items.

For each ticket propose:
- a name `<PREFIX>-<n> · <title>`. Ask for the RD's prefix once and save it in `rd_prefixes`. Enablers take letters: `<PREFIX>-A`, `<PREFIX>-B`. The numbers are provisional: another session may take them first, so step 6 numbers each ticket right before creating it.
- Type (Feature/Task/Spike), Priority, estimate S/M/L
- the BRD Feature it implements
- its dependencies

Show it as a table and let the user edit it.

## 4. Write each body from the template
- **Metadata table:** the Status and Sprint rows say "see page properties". The Feature and Feature Set / BRD rows point at a Features database relay doesn't use: put the BRD Feature's name in the first and a mention of the BRD in the second. The Estimate row gets the S/M/L estimate from step 3.
- **§1 Context:** mention the RD, the BRD and the TAD pages, naming the BRD Feature and the TAD § number (Notion gives no link to a section).
- **§2 Problem/Goal** and **§3 Scope**, in and out.
- **§4 Acceptance Criteria** as Given/When/Then, taken from the BRD Feature's criteria and sharpened by the TAD. Never invented.
- **§5 Technical Approach:** the apps and files likely touched (app folders from `apps`), patterns to follow (from the TAD's reuse map), data shapes, and an explicit "do NOT touch". Shared code goes in its `shared` folder, never copied into an app. A ticket that changes two repos gets a lane and a PR in each, the shared or database side merged first: the PR property holds the main one, and both are listed under its "PRs:" line (`notion.md`, rule 2; `${CLAUDE_PLUGIN_ROOT}/reference/lanes.md`, "A ticket in two repos"). Name any new dependency, with its reason from the TAD, any new env var, any new backing service with its client module, where any new state lives (from the "Processes" part of TAD §11), and, for an app that takes requests, its local port and the env var other apps find it by (from the "Port binding" part). Where the ticket touches them, also these, each from the TAD §11 part named: its process types and copies, and the limit that binds first ("Concurrency"), what each process type does on stop and if killed ("Disposability"), what it logs and must never log ("Logs"), and the one-off tasks it needs on existing data ("Admin processes").
- **§6 Testing:** the specific tests to write, plus manual steps where automation can't reach.
- **§7 Dependencies:** link the other tickets.
- **§8 Risk and rollback:** how this change rolls back (the previous release, or the platform's earlier deployment) and whether its migration keeps the previous release working.
- **§9 Definition of Done:** for the current mode, from modes.md, "Definition of Done". MVP mode uses the full list with the three V0 lines in place of their professional versions, and its "also gets" lines in place of the full list's "(if the ticket …)" lines (see "The MVP-mode list" there). The ticket gets each of that list's "also gets" lines whose condition it meets, and none of the others. In `professional` mode, keep the full list's "(if the ticket …)" lines that apply instead, plus the build-time line. Setting up CI or platform deploys is listed as a human step (the Dev Champ's in `professional` mode).
- **§10 Instructions for the Implementing Agent:** verbatim from the template.
- **§11 Open Questions**, or "None".
- **🧩 Linked RD:** the template's closing "🧩 Linked Feature" section, renamed, with a mention of the RD.

## 5. Set properties
- Name, Type, Priority
- Assignee: the user
- RD relation, set on the ticket (`notion.md`, rule 6)
- Status `backlog`, or `todo` if it's going into the active sprint
- Product, if the property exists (`product_value`)
- Sprint, only if the user wants it in the active one

On the RD, set Implementation Owner to the user.

## 6. Confirm, create, check
**In Plane,** show each draft and create it only once the user approves it, in dependency order: one `workitem` `create` with `parent` set to the RD and every field in it, after a search for its title. Plane gives its key, so skip the numbering below. Then read each one back and list any assignee Plane added that the user didn't ask for, for them to remove by hand (tracker.md, "Writing to Plane").

**In Notion,** preview the count and titles, and confirm. Create the tickets one at a time, each with its finished content in the create call itself, not through a Notion template (see `${CLAUDE_PLUGIN_ROOT}/reference/notion.md`). Create them in dependency order, so a ticket's §7 links tickets that already exist. For each one:
1. Right before the create, search the Tickets database for its title, and skip it if it's already there: another session may have just made it.
2. Number it now. Query the Tickets data source for the highest key with the RD's prefix (rows mode filtered on names starting `<PREFIX>-`, with a limit of 100, or SQL; while a result says `has_more`, follow it: the next page, or a narrower filter such as a `Ticket ID` range, as `notion.md`'s "Querying" says, so the highest key isn't on a page you didn't read), comparing the numbers, not the text, and skipping lettered enablers. Use the next number.
3. Create it at once, with `allow_async: false`, waiting on any `async_task` that still comes back. If a create fails, search for the ticket before trying again (`notion.md`, rule 8).
4. Query again for that key. If two tickets now share it, the one created later (`createdTime`) is renumbered to the next free number. If that's yours, rename it and tell the user; if it's the other session's, leave it, since that session's own check renumbers it.

Then re-fetch them and report the links, with any renumbering. Suggest `/relay:sprint` to schedule them.

## One ad-hoc ticket
Same template and properties, and the same search, numbering and check around creating it (step 6). Link the RD if there is one, and confirm before creating. In a Plane project that allows writes, a bug ticket the user asks for is one of these, written as tracker.md's "A bug ticket" says.
