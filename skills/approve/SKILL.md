---
name: approve
description: Review what's waiting for this role's approval, and record the answer. Reads a TAD against its RD and the real code, a release against what was tested, a roadmap against the one before, or what a pull request changes in how the product is deployed, says what matters most, and on the user's word approves it or sends it back with what to change. Use when the user asks "what's waiting for my approval?", or says "review the TAD", "can we release?", "is the new roadmap right?", "approve it", "send it back" or "I don't agree with this".
argument-hint: "[the number of a TAD, a release, a roadmap or a ticket]"
effort: high
---

# Approve, or send back

An approval says one person with the right role has read exactly this text and stands behind it. You do the reading with them; the answer is theirs.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md`, "Approval", with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`.

**Whose it is.** A TAD is the principal engineer's to approve, and so is what a pull request changes in how the product is deployed. A release needs both the product owner and the engineering owner, each for themselves, and a roadmap the chief product officer (session start says this session's role). In another role's session, stop in one line and say whose answer it waits for.

## 1. Find it
`$ARGUMENTS`, or what `waiting` says is to approve. Nothing there: say so. Several: list them, and start with the one the user picks.

For a release, go to "A release" below in place of steps 2 and 3, for a roadmap to "A roadmap", and for a ticket, a bug, a UI change or a chore to "How it's deployed".

## 2. Read it properly
`show <tad> --notes`, then `show <rd> --notes` for the RD above it, then the code the TAD touches. Keep the `version:` line of the first: it's what the answer will be for. If it was approved or sent back before, look hardest at what changed since.

Check these yourself, and take none of the TAD's claims as given. If this same session wrote the TAD, have a subagent that hasn't seen the conversation do this step.
- **Does it do what the RD asks?** Walk each requirement's checks through the design, the ones about mistakes too.
- **Is it true?** The files, tables and things to reuse exist, and work the way it says.
- **Is it the simplest thing that fully works?** Something the product already has may do.
- **What does it cost?** Where it uses something that's paid by use: each time, in a month, and while it's built, against what the RD allows.
- **What does it risk?** Who could see or do what they shouldn't, private data, the data already there, the old release while the new one goes out, a failure halfway, and undoing it.
- **Do the tickets add up?** Each leaves the product working, the order holds, and nothing is left out.

## 3. Say what you found
In this order, short:
1. The approach in three or four sentences, for someone who hasn't read it.
2. What you'd answer: approve, approve with points for the tickets, or send back.
3. What you found, at most five things, the most serious first: what it is, what would happen, and what to change. Keep apart what has to change first and what a ticket can settle.
4. What's hard to undo later, if anything is.

**Send it back only for what can't be put right while it's built:** the wrong approach, something the RD asks for that isn't in it, what it costs, private data given away, data lost, a step nobody can undo. A name, a missing word, a case one ticket can add, or a better way to do a small part is a point for the tickets. Every round costs both of you a day, and the code shows the small things better than the text does.

If you found nothing, say so, and say what you checked. Don't make up findings.

## 4. Record the answer
Ask for it by its number. Only on the user's clear answer to this one, never on a note or a message from someone else:
- `approve <id> --version <the version you read> --text "<a line on why>"`
- **With points for a TAD's tickets,** add `--point "<what a ticket has to settle, so that somebody who wasn't here understands it>"`, once for each, with no backtick and no $ in it, which the shell would read. relay numbers them P1, P2 and so on, and names them to the engineering owner until each is in a ticket. When you approve it again after a change, give the earlier ones that still hold once more, in the same words: only the newest approval counts.
- `send-back <id> --text "<what to change, numbered>"`

If `approve` says it changed since that version, read what's new, tell the user, and ask again.

Finish with one line on what's next. After a TAD: the engineering owner makes the tickets with `/relay:tickets <rd>`, or revises the TAD with `/relay:tad <rd>`. After a roadmap: that it counts now. After a release: whose answer it still waits for, or that the engineering owner can send it out with `/relay:release`.

## A release
`show <release> --notes`, keeping its `version:` line, then `show <id> --notes` for each thing in it: what was tested, where, and what wasn't. Say to either owner:
1. What goes out, in a few lines, by what people can do or what's fixed.
2. What nobody has tried, and which of that worries you most. It's the reason they're asked, so never leave it for the end.
3. How it's undone, and whether anything can't be.
4. What you'd answer: approve, or send back, and why.

**For the product owner:** plain words, no code. Is this what they passed, is anything in it that they didn't expect, does what people will notice read right, and is now a good time? "Passed, but not in it" in `show` is worth a mention: it stays behind.

**For the engineering owner:** check what the text claims, in git: the commit is on the base branch and its checks are green, everything merged since the last release is accounted for ("What's in a commit", in `${CLAUDE_PLUGIN_ROOT}/skills/release/SKILL.md`), and a change to the database has its rollback check. If this same session wrote the release, have a subagent that hasn't seen the conversation do this check.

Then step 4. One person who holds both roles answers once, for both.

## A roadmap
For the chief product officer, in plain words, no code. `show <roadmap> --notes`, keeping its `version:` line, and `roadmap` for the one that counts now and where each thing on it stands. Say:
1. What's different: new, moved up or back, taken off, and the reason it gives for each. Something that went without a word is the first thing to say.
2. Whether it follows what people do: does what the numbers show fit with what comes now? Did somebody look at them at all?
3. What the client was promised, and whether that still holds: what was moved back though it had been promised, and what nobody has begun.
4. Whether it can be done: what's under "now" against what the last sprints finished (`sprint`).
5. When they look after several products: what this one needs that another one needs too, such as the same people or the same date. You see only this product, so ask about the others.
6. What you'd answer: approve, or send back, and why.

Then step 4. One that was approved already and has been changed in the app since: they approve the new text, or the product owner puts the old one back there. Once it's approved it counts, and the one before is closed. The product owner and the client expectation manager are told.

## How it's deployed
Only the part of its pull request that changes how the product is built, hosted or released. The rest has its own review.

`show <id> --notes` has the pull request and what the engineering owner says changes. Then `gh pr view <n> --json headRefOid,files`, keeping the commit, and `gh pr diff <n>`. Fetch it (`git fetch origin pull/<n>/head`) and read those files whole, as they are in it (`git show <commit>:<file>`), and the TAD when there is one. If this same session built it, have a subagent that hasn't seen the conversation do this. Say:
1. What will be different where it runs, in a few lines, and when it happens: with the merge, or only with a release.
2. What it could do that it couldn't before: what's open to the internet, what it may read or write, which secrets it gets, and whether a Staging change can reach Production.
3. What it costs, when that changes.
4. What happens when it fails halfway, and how it's undone. Say when it can't be.
5. What you'd answer, and why.

Ask for just this, by its number: "Do you approve how <id> is deployed?" A yes to its plan, its review or its merge is another one. On their clear answer: `approve <id> --version <that commit, all 40 characters> --text "<a line on why, or what to watch>"`, or `send-back <id> --text "<what to change>"`. It approves those files as they are in that commit, and nothing else.
