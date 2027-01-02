---
name: approve
description: Review what's waiting for this role's approval, and record the answer. Reads a TAD against its RD and the real code, or a release against what was tested, says what matters most, and on the user's word approves it or sends it back with what to change. Use when the user asks "what's waiting for my approval?", or says "review the TAD", "can we release?", "approve it", "send it back" or "I don't agree with this".
argument-hint: "[TAD's or release's number]"
effort: high
---

# Approve, or send back

An approval says one person with the right role has read exactly this text and stands behind it. You do the reading with them; the answer is theirs.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md`, "Approval", with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`.

**Whose it is.** A TAD is the principal engineer's to approve, and a release needs both the product owner and the engineering owner, each for themselves (session start says this session's role). In another role's session, stop in one line and say whose answer it waits for.

## 1. Find it
`$ARGUMENTS`, or `list --stage in_review --kind tad` for the principal engineer and `--kind release` for an owner. Nothing there: say so. Several: list them, and start with the one the user picks.

For a release, go to "A release" below in place of steps 2 and 3.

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

Finish with one line on what's next. After a TAD: the engineering owner makes the tickets with `/relay:tickets <rd>`, or revises the TAD with `/relay:tad <rd>`. After a release: whose answer it still waits for, or that the engineering owner can send it out with `/relay:release`.

## A release
`show <release> --notes`, keeping its `version:` line, then `show <id> --notes` for each thing in it: what was tested, where, and what wasn't. Say to either owner:
1. What goes out, in a few lines, by what people can do or what's fixed.
2. What nobody has tried, and which of that worries you most. It's the reason they're asked, so never leave it for the end.
3. How it's undone, and whether anything can't be.
4. What you'd answer: approve, or send back, and why.

**For the product owner:** plain words, no code. Is this what they passed, is anything in it that they didn't expect, does what people will notice read right, and is now a good time? "Passed, but not in it" in `show` is worth a mention: it stays behind.

**For the engineering owner:** check what the text claims, in git: the commit is on the base branch and its checks are green, everything merged since the last release is accounted for ("What's in a commit", in `${CLAUDE_PLUGIN_ROOT}/skills/release/SKILL.md`), and a change to the database has its rollback check. If this same session wrote the release, have a subagent that hasn't seen the conversation do this check.

Then step 4. One person who holds both roles answers once, for both.
