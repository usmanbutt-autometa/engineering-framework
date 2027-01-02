---
name: tickets
description: Turn an RD's approved TAD into tickets, as the engineering owner, each written so that an agent can build it without having seen anything else, and check that every requirement has one. Also adds or changes a single ticket, and files a chore, such as an upgrade or a clean-up. Use when the user says "create the tickets", "break down the TAD", "split this up", "add a ticket for…", or "we should upgrade…". Not for bugs.
argument-hint: "[RD's number]"
---

# Make the tickets

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md` with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`. After a compaction, re-read this from the step you were on.

**Whose it is.** Only a session acting for the engineering owner makes tickets (session start says this one's role). In another role's session, stop in one line.

## 1. Read
`show <rd> --notes` for `$ARGUMENTS` (or ask which), then its TAD, with `--notes` too, and any tickets it lists already. The approval may leave points for the tickets, P1, P2 and so on (`show <rd>` lists them): each goes into one. If the TAD isn't approved, stop and say whose answer it waits for; tickets are refused until then.

## 2. Propose the list
Start from the TAD's "Tickets", and look again now that it's settled: split what's more than one agent session, and join what's trivial. Each ticket leaves the product working when it's merged. Show a table: title (what's true once it's done), the requirements it covers, what it depends on, and its size. Every requirement is covered, every check in the RD lands in some ticket, and so does every point of the approval.

## 3. Write each one
Follow `${CLAUDE_PLUGIN_ROOT}/templates/ticket.md`, with its headings as they are.
- **Covers:** the RD's requirement numbers, and the approval's points it settles: "R1, P2". Say under "How" or "Done when" what such a point asks: whoever builds it reads only the ticket. A ticket that only prepares says so: "nothing by itself: it sets up sending email".
- **Size:** small, medium or large, as the TAD has it. Large is as much as one agent session holds. A sprint's planning goes by it.
- **What and why:** enough to start cold, naming the RD and TAD by number.
- **Done when:** the RD's own checks for what it covers, sharpened by the TAD, never invented.
- **How:** where the change goes, what to reuse, the shape of the data, new dependencies and settings by name, and what not to touch. Check names in the code: it may have moved since the TAD.
- **Tests:** the ones to write, and what to try by hand.
- **Depends on:** the tickets that come first, by their numbers alone, a line each (why goes under "How": the app may show only the number), and what has to come from outside the team, a box each, saying from whom: `- [ ] a test key for the payments, from the client`. It can't be planned in a sprint until that has come, and the product owner sees what they have to get. Start it with "Engineering owner:" when it's yours to get.

Show the table and the first ticket in full, and offer the others. One yes covers them all.

## 4. Create them
In order of what depends on what, so that "Depends on" can name real numbers:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" create ticket --parent <rd> --title "<title>" --file - <<'TICKET_ENDS'
<the ticket>
TICKET_ENDS
```
They start at `backlog`, where a sprint's planning finds them. Where nobody plans sprints, add `--stage todo` for the ones the user wants next. If one is refused, stop and fix that one: "already open" means it's there, so go on to the next.

Then `show <rd>`. It says "no ticket covers" for a requirement or a point that was missed: propose one, or `revise` the ticket it belongs in. Finish with the links, in the order to build them.

## One ticket on its own
The same, under the RD it belongs to. If no requirement asks for it, it isn't a ticket yet: something broken, or that should only look different, is filed with `/relay:report`, and a new need goes to the product owner as an RD.

**An upgrade, a clean-up or a move,** which nobody will see in the product, is a chore: write it by `${CLAUDE_PLUGIN_ROOT}/templates/chore.md`, with what goes wrong while it isn't done, and `create chore --title "<title>" --file -`, under an RD only when it belongs to one. How urgent it is, the user says (`priority <id> <urgent, high, medium or low>`). What people would notice is no chore.

To change one, show old and new, then `revise <id> --why "<why>" --file -`, and check that the lines it prints are the ones the user agreed to.
