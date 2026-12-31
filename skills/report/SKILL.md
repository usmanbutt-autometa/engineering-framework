---
name: report
description: File a bug, or a change to how something looks, from however someone describes it. Checks that it isn't filed already, asks only what the fixer would need, writes it from the template and saves it on a yes. Use when anyone says something is broken, wrong, slow, ugly or confusing in the product ("I found a bug", "this doesn't work", "the button is in the wrong place", "file it"). Not for something new that people need: that's /relay:rd.
argument-hint: "[what's wrong, in any words]"
---

# File a bug or a UI change

Any role can file one. The engineering owner fixes it from what's written, without having been there.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md` with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`.

## 1. What is it?
- **A bug** (`bug`): something that should work and doesn't, or that says or does the wrong thing.
- **A UI change** (`ui`): it works, and should look or read differently.
- **Neither:** nobody has asked for it yet, so it's a new need. Say so, and go on with `/relay:rd`. An upgrade or a clean-up that nobody would see in the product is a chore, which the engineering owner files (`/relay:tickets`).

When what they describe is a line of "Done when" that isn't met, on a ticket that's at `staging`, the ticket goes back instead: `/relay:test`, step 4.

`list --kind bug` or `list --kind ui`, and look at any that could be the same (`show <id> --notes`). If it's there, say so, and offer to add what's new as a `note`. One that was released and is back is a new bug that names the old one.

## 2. Ask what's missing
Look at what the product does there when its code is in this folder, but don't hunt for the cause: that's the fixer's work, and a guess written down as a fact misleads them. Then ask, in one round and in everyday words, only what you can't see and the fixer would have to come back for. For a bug, that's usually the exact steps, what they saw, on what phone or browser, and whether it happens every time. They may not know: write "Not known" and go on.

If two readings of "what should happen" are possible and an RD doesn't settle it, the product owner decides. In another role's session, write both and leave them a note.

## 3. Write it, and save it
Follow `${CLAUDE_PLUGIN_ROOT}/templates/bug.md` or `ui.md`, with its headings as they are. One problem each: two problems are two reports. Quote messages exactly, and keep what was seen apart from what's only supposed. No secret values, and no real customer's details.

Show it with its title, which says what goes wrong and where ("Refusing a date leaves a page that can't be reloaded", not "Date bug"). On their yes:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" create <bug or ui> --title "<title>" --parent <the RD it traces back to> --file - <<'REPORT_ENDS'
<the report>
REPORT_ENDS
```
Leave `--parent` out when it traces back to none. A picture helps, and can't be sent from here: give them the link, and tell them to add it there.

If they said "just file it", file it without another question, and show them what you filed.

**How urgent it is** the product owner says. In their session, suggest it with the report, by how much it matters, and on the same yes `priority <id> <urgent, high, medium or low>`. In another role's session, leave it to them.

Finish with the link. When it stops people, or loses or shows data it shouldn't, say so plainly and suggest `move <id> todo`, so it's next.
