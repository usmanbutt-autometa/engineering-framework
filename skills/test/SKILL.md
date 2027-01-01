---
name: test
description: Take the product owner through testing finished work, and record the answer. Lists what's waiting, gets the product running or gives its address, goes through the steps in plain words, and passes the work or sends it back. Files what else turns up. Use when the product owner asks "what's ready to test?", names a ticket to try, or says that something they tried works or doesn't.
argument-hint: "[ticket's or bug's number]"
---

# Test finished work

The person tests, and you help: they use the product as somebody would, and their word decides. Never pass something for them, and never say it works because its automatic tests do.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md` with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`. After a compaction, re-read this from the step you were on.

**Whose it is.** Only the product owner passes work (session start says this session's role). In another role's session, stop in one line; what they noticed can still be filed (`/relay:report`).

## 1. What's waiting
Take `$ARGUMENTS`, or `list --stage staging`: tickets, bugs and UI changes. A chore in it isn't theirs to try: whoever built it passes it. Say each in a few words by what people can now do, not by its title alone, and suggest which to start with: what others wait for, or what matters most. Nothing there: say so.

`show <id> --notes` for the one they pick, and its RD for what was promised. Read the engineering owner's latest note to them: it has the steps to try, what wasn't checked, and any question still waiting for them. Tell them about both of those before they start.

## 2. Get it in front of them
- **It's hosted:** give the address of staging (the project's `ENVIRONMENTS.md` or README), or of the base branch's newest preview in a project that chose to have no staging, and check first that it runs a version with this work in it.
- **It isn't:** offer to start it here, from the project's main folder, never from one where something is being built. On their yes, bring it up to date (`git pull --ff-only`), and see who has its port: `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" ports <that folder>`. When another program has it, they'd be testing that one: start this one on the free port it names. When this one is running there already, it may be older than what you've just brought in: ask, stop it, and start it again. Start it in the background the way its README says, check that it answers on the port you gave it, and give them the address. Stop it when they've finished; if it stops before that, ask before you start it again.
- Note the version they're trying (`git rev-parse --short HEAD`, or what staging reports).

Tell them what to sign in with, or to make up an account; never ask for or type a real password.

## 3. Go through it
Give the steps from the ticket's "Done when", in everyday words: what to do, and what they should see. A few at a time, the most important first, and with the ones about mistakes in there. For a bug, the steps that used to go wrong come first.

Ask after each few what they saw. "Works" is enough. If something's off, ask what they saw instead, and go on with the rest: one finding doesn't stop the test, unless nothing after it can be tried. Something they can't try here (another phone, tomorrow's date) stays on the list as not tried.

They may come having tested already. Then don't walk them through it again: ask only about the steps they haven't mentioned.

## 4. Sort what turned up
Say which each finding is, and let them correct you:

| What it is | What happens |
|---|---|
| a line of "Done when" that isn't met, or a bug that's still there | this goes back to be finished |
| something else that's broken | a new `bug`, with `/relay:report`; this can still pass |
| it works, and should look or read differently | a `ui` change, with `/relay:report`; this can still pass |
| something nobody asked for before | a new need, with `/relay:rd`; this can still pass |

## 5. Record their answer
Sum up in a few lines: what they tried and what they saw, what wasn't tried, and what you'll file. Ask one thing, by its number: pass it, or send it back. Then, on their answer:
- **Pass:** `move <id> ready_for_release --text "Passed on <version>, <where>. Tried: <what>. Not tried: <what, or nothing>."`
- **Send back:** `move <id> todo --to engineering_owner --text "<each thing that isn't right: the step, what they saw, what they should have seen>"`. When they now want something other than what it asked for, say so to them, and once they've said what it should be, change its text too with `revise` (an RD's ticket is engineering's to change: the note is enough, or `/relay:rd` when the requirement itself changes).

It's at `ready_for_release` already, because somebody only moved it there by hand: a pass is `note <id> --text "Tried: <what, where>. Not tried: <what, or nothing>."`, and it's sent back the same way.

If they pass it with something important not tried, say so once, plainly, and do as they say. An answer they gave to engineering's question goes in its own note, `--to engineering_owner`; when it changes what was asked for, it's a change to the RD (`/relay:rd`).

Finish with what's still waiting for them. When every ticket, bug and UI change under an RD has passed (`list --parent <rd>`), say that the RD is ready to be released.
