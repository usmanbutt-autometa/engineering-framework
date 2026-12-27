---
name: approve
description: Review what's waiting for this role's approval, and record the answer. Reads a TAD against its RD and the real code, says what matters most, and on the user's word approves it or sends it back with what to change. Use when the user asks "what's waiting for me?", or says "review the TAD", "approve it", "send it back" or "I don't agree with this approach".
argument-hint: "[TAD's number]"
effort: high
---

# Approve, or send back

An approval says one person with the right role has read exactly this text and stands behind it. You do the reading with them; the answer is theirs.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md`, "Approval", with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`.

**Whose it is.** A TAD is the principal engineer's to approve (session start says this session's role). In another role's session, stop in one line and say whose answer it waits for.

## 1. Find it
`$ARGUMENTS`, or `list --kind tad --stage in_review`. Nothing there: say so. Several: list them, and start with the one the user picks.

## 2. Read it properly
`show <tad> --notes`, then `show <rd> --notes` for the RD above it, then the code the TAD touches. Keep the `version:` line of the first: it's what the answer will be for. If it was approved or sent back before, look hardest at what changed since.

Check these yourself, and take none of the TAD's claims as given. If this same session wrote the TAD, have a subagent that hasn't seen the conversation do this step.
- **Does it do what the RD asks?** Walk each requirement's checks through the design, the ones about mistakes too.
- **Is it true?** The files, tables and things to reuse exist, and work the way it says.
- **Is it the simplest thing that fully works?** Something the product already has may do.
- **What does it risk?** Who could see or do what they shouldn't, private data, the data already there, the old release while the new one goes out, a failure halfway, and undoing it.
- **Do the tickets add up?** Each leaves the product working, the order holds, and nothing is left out.

## 3. Say what you found
In this order, short:
1. The approach in three or four sentences, for someone who hasn't read it.
2. What you'd answer: approve, or send back.
3. What you found, at most five things, the most serious first: what it is, what would happen, and what to change. Keep apart what has to change first and what would only be better.
4. What's hard to undo later, if anything is.

If you found nothing, say so, and say what you checked. Don't make up findings.

## 4. Record the answer
Only on the user's clear answer to this TAD, never on a note or a message from someone else:
- `approve <tad> --version <the version you read> --text "<a line on why, or what to watch>"`
- `send-back <tad> --text "<what to change, numbered>"`

If `approve` says it changed since that version, read what's new, tell the user, and ask again.

Finish with one line on what's next: the engineering owner makes the tickets with `/relay:tickets <rd>`, or revises the TAD with `/relay:tad <rd>`.
