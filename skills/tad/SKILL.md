---
name: tad
description: Write or revise the TAD (technical approach) for an RD, as the engineering owner. Reads the RD and the real code, asks Product only what's theirs to decide, says how each requirement will be met and in which tickets, and sends it for approval. Use when the user says "write the TAD", "technical analysis", "how would we build RD <n>", when a TAD was sent back, or when its RD has changed.
argument-hint: "[RD's number]"
effort: xhigh
---

# Write a TAD

A TAD says how an RD will be built, and in which pieces. The principal engineer approves it before there are any tickets.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md` with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`. After a compaction, re-read this from the step you were on.

**Whose it is.** Only a session acting for the engineering owner writes a TAD (session start says this one's role). In another role's session, stop in one line, and offer to leave the point as a note on the RD.

## 1. Pick the RD
Take `$ARGUMENTS`, or `list --kind rd --stage ready` and ask which. Then `show <id> --notes`: the whole text and every comment, never a summary.
- **It's a draft:** stop. The product owner hands it over first; offer to leave them a note.
- **It has a TAD already** (`show` lists it): step 6.

## 2. Read before you write
- **The code this touches:** `CLAUDE.md`, `claude-context/INDEX.md` and what it links, the structure, the closest thing that already exists, and its tests. Run it when you're not sure what it does.
- **What's been found out already:** the spikes under this RD (`show` lists them), and any other on the subject (`list --kind spike --all`). One that's still open comes first: say so, and stop.
- **The context repo,** when there is one: `PRODUCT.md`, `ARCHITECTURE.md` and `decisions/`.
- **What running it well asks:** `${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor.md` is an index. Read only the files for what this adds: a dependency, a setting or secret, a service, state that has to last, an app that takes requests, slow or timed work, a task on existing data, logs. When it changes how something ships, read `release-models.md`, "Build, release and run", too.

Try out what reading can't settle, small and outside the repo. A big unknown, such as which supplier, is a `/relay:spike` first.

## 3. Ask Product only what's theirs
What people get is the product owner's to decide; how it's built is yours to propose and the user's to settle. Collect the product questions, show them to the user, and on their yes leave them in one note: `note <rd> --to product_owner --text "<numbered, each with the answer you'd suggest>"`.
- **What it may cost comes first,** when the design needs something that's paid by use (an AI model, text messages, maps) and the RD doesn't say. Work out roughly what each way would cost, each time and in a month, and ask before you design around one.
- If the work can go on with your suggestion, go on, and write it under "Decisions" as assumed for Product.
- If the answer would change the approach, put the question under "Open questions". The TAD stays a draft until it's answered.

Ask the user about an engineering choice only when a wrong pick would be expensive to undo, with the one you'd make and why (AskUserQuestion, or in text).

## 4. Write it
Follow `${CLAUDE_PLUGIN_ROOT}/templates/tad.md`, with its headings as they are. How deep it goes is the user's call: a small RD gets a short TAD, and a section that doesn't apply says so in a line.
- **How each requirement is met:** a line for every requirement by its number, concrete enough to follow each of its checks through. A change to what the RD asks is never made silently: it's a question for Product.
- **What changes:** real names of files, tables and routes, checked in the code, with the schema when the data changes. Reuse before you add. Each new dependency has its reason. Settings by name, which of them are secret, and who sets them where; never a value. For what's paid by use: what it costs each time and in a month, what building and trying it costs, and what keeps it from costing more.
- **Deployment:** every file that changes how the product is built, hosted or released, by its path from the repo's root, with what changes in it, and none that stays as it is. What's named here is approved with the TAD. What isn't, the principal engineer is asked about again at the pull request (tickets.md, "How it's deployed").
- **What could go wrong:** who can do what, and what it could give away; what happens to the data that's there, and to the previous release while this one goes out; what a failure halfway leaves; how it's undone.
- **Tickets:** each fits one agent session and leaves the product working when it's merged, with what it covers, what it depends on, and its size (small, medium, large). Setting something up first is a ticket too. Say what has to come from outside the team first, a key, an account or a text, and from whom: nothing is planned before it's there, so the product owner has to know early.
- **Decisions:** what was chosen, why, and what was turned down.

Show the whole TAD, then the two or three things the approver is likeliest to question. Ask one thing: send it for approval, save it as a draft, or change something.

## 5. Save it
On their yes, exactly the text they saw:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" create tad --parent <rd> --title "<the RD's title>: design" --stage <in_review or draft> --file - <<'TAD_ENDS'
<the TAD>
TAD_ENDS
```
If it's refused, fix what it names; a requirement you can't meet is a question for Product, not a line to fill in. A draft that's finished later goes with `move <id> in_review`.

Finish with its link and what's next: the principal engineer answers with `/relay:approve <id>` in their session, and then `/relay:tickets <rd>` makes the tickets. Never approve it from here on your own; when the user holds both roles and asks for it, follow `/relay:approve`.

## 6. Revise one
`show <tad> --notes` and `show <rd> --notes` say why:
- **Sent back:** the note says what to change. Answer each point, in the text or, when you disagree, to the user first.
- **The RD changed:** find what changed in its latest notes and text, and carry it through every section. If the TAD still holds as it is, say so to the user, and on their yes leave that on it: `note <tad> --to principal_engineer --text "Still holds: <why the change doesn't touch it>"`. Until you've written something on it, it waits for you and not for the approver.
- **The user wants something else:** the same, from their words.

Show only what changes, old and new. On their yes, send the whole text straight from here, no temporary files, with `revise <tad> --why "<what changed>" --file - <<'TAD_ENDS'`, and check that the lines it prints are the ones they agreed to. An approved one goes back to waiting by itself; a draft goes with `move <tad> in_review`.

If there are tickets already, say which ones this changes, and offer to `revise` them, or to move one that isn't needed to `cancelled` with a note.
