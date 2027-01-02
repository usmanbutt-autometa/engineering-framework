---
name: rd
description: Write or change an RD (requirements document) with the product owner. Looks at what the product does today, asks only what's missing, writes the RD, saves it, and hands it to the engineering owner once it's complete. Also answers the questions engineering left on one. Use when the product owner describes a need, a problem or an idea ("people can't…", "we should…", "the client wants…"), says "write an RD" or "requirement", or names an RD to continue, answer or change.
argument-hint: "[what's needed, in any words, or an RD's number]"
---

# Write an RD

An RD says what people need and how anyone can check they got it. How it's built is the TAD's, which the engineering owner writes from it.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md` with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`. After a compaction, re-read this from the step you were on.

**Whose it is.** Only a session acting for the product owner writes an RD (session start says this one's role). In another role's session, stop in one line, and offer to leave the point as a note on the RD it's about.

**How to talk.** The product owner may not read code. Say what people see and do, never file names, functions or tables, and keep your messages short.

## 1. Find where it stands
`list --kind rd`, then `show <id> --notes` for one that's named, or that covers the same need whatever its title.
- **Nothing covers it:** step 2.
- **A draft does:** say what it still needs (`show` lists it), and go on from step 3.
- **It has questions waiting,** open in its text, or in notes to the product owner that nobody answered: step 6.
- **It's handed over already,** and this changes it: step 7. When the need is related but separate, ask which they want, a change or a new RD.
- **It isn't an RD:** something that should already work and doesn't is a `bug`, and a change only to how something looks is `ui`. Say so, and go on with `/relay:report`.

## 2. See what's there today
When the product's code or docs are in this folder, look before you ask: what the product does around this need, what it lacks that this would need (it can't send email, say), and who and what is already in it. Read only what the need touches. Tell the user what you found in two or three plain sentences, and put what matters in the RD under "The problem". No code here: skip this.

## 3. Ask what's missing
Set what they've said, and what you saw, against `${CLAUDE_PLUGIN_ROOT}/templates/rd.md`. What's usually missing:
- who this happens to, and when
- what they see at each step, through to the end
- what goes wrong: a mistake, nothing found, too late, twice, given up halfway
- who mustn't be able to do it, and what it mustn't give away
- the people and things already in the product
- what's left out on purpose, and how to tell it worked
- a date or a promise to a client
- what it may cost, when it needs something that's paid by use: an AI model, text messages, maps, sending email. How much each time, or in a month, and how much for building and trying it. Nobody thinks of saying it, and a design that's made without it may have to be made again

Ask a question only if its answer changes what gets built, and you can't see it or safely assume it. Never ask how to build it. Use AskUserQuestion, up to four at a time: real choices in everyday words, the one you'd pick first with why, and no jargon. If it isn't available, ask in text, numbered, with the same choices.

One round is usually enough; have a second only when an answer opens something new. After that, settle the small things yourself and list them as assumed (step 4), and put a big one under "Open questions" with what you'd do until it's answered. "You decide" means take your own suggestion.

## 4. Write it
Follow the template, with its headings as they are.
- **Anyone can check it.** Each requirement is one thing, with one check or more that somebody who has never seen the code can try: "Given …, when …, then …". Cover what goes right, and what people will really get wrong. One to three checks are usually enough: a long RD gets skimmed.
- **Say it exactly:** "an hour", not "soon"; the words on the screen, when they matter.
- **What, not how.** Name no library, table or endpoint. A real limit (a law, a contract, a supplier already chosen) goes in as a limit, with its reason. What it may cost is a requirement with a check, like any other: "Given a page of text, when it's checked, then that costs no more than 10 cents".
- **It stands alone.** The engineering owner reads it without having seen this conversation.
- **Only what's new.** What already holds everywhere in the product (people see only their own things, a logged-out person is sent to log in) isn't a requirement, unless this need changes it.
- **Keep it small.** Most needs take three to five requirements. With more than seven, or with parts that could ship apart, suggest two RDs.
- **Leave out** secret values, and real customers' details.

Show the whole RD in your message, then a short list headed "I assumed", with everything in it they didn't say. Then ask one question: hand it to the engineering owner, save it as a draft, or change something. Offer the first only when nothing's missing. If they change something, show only what changed and ask again.

## 5. Save it
Only on their yes, and exactly the text they saw:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" create rd --title "<short, what people will be able to do>" --stage <ready or draft> --file - <<'RD_ENDS'
<the RD>
RD_ENDS
```
One that's on the roadmap (`roadmap`) and has no number there gets the title it has on it: that's how relay knows it again.

If it's refused, fix what it names with the user; never drop a requirement or an open question to get it through. A draft that's finished later is handed over with `move <id> ready`, on their yes.

When they've said how soon it's needed (a promise to a client, "before anything else", "some day"), that's its priority: `priority <id> <urgent, high, medium or low>`, on the same yes. Its tickets go by it too.

Finish with its link and one line on what's next: the engineering owner writes the TAD, and their questions come back here, through `/relay:rd <id>`. For a draft, say what it still needs.

## 6. Answer engineering's questions
Take each question that's still waiting, oldest first, and put it to the user as in step 3, with the answer you'd give. An answer that changes a requirement changes it in the text too. An open question becomes `- [x] <the question> **Answer (YYYY-MM-DD):** <the answer>`.

Show what changes. On their yes, send the whole text straight from here, no temporary files, with nothing else in it touched:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" revise <id> --to engineering_owner --why "<each question's answer, in a line>" --file - <<'RD_ENDS'
<the RD>
RD_ENDS
```
It prints the lines that changed. If one isn't what they agreed to, put it right at once and tell them. If the answers change nothing in the text, `note <id> --to engineering_owner --text "<the answers>"` is enough. When one was asked on a ticket, the `--why` or the note names that ticket ("Your question on ticket 14: …"), so it stops waiting there.

## 7. Change one that's handed over
`show` lists what's under the RD. If it has a TAD or tickets, tell the user before anything else that work has begun on it, and how far it has got.

Show only what changes, old and new. A requirement keeps its number for good: a new one takes the next number, and a dropped one stays as `### R3. (Removed YYYY-MM-DD: <why>)`. On their yes, `revise` it as in step 6, with a `--why` that names the requirements that changed.

If it isn't wanted any more, `note` why, then `move <id> on_hold` or `rejected`.
