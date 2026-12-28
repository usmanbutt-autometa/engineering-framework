---
name: context
description: Keep the project's shared notes, what a session or a new teammate needs to know about the code: how it's put together, how it's run, what each environment is, and why technical choices were made. They live in the repo and change in the same PR as the code. Writes the first ones from the real code, checks that they're still true, and, for a product of several repos, sets up the context repo they share. Use for "document this repo", "write the notes", "are the notes up to date?", "why was X chosen?", "set up a context repo", "rewrite NOW".
argument-hint: "[create|check|adopt|now]"
---

# The shared notes

After a compaction or resume: re-read this file from your step, and the reference file that step names, then go on.

Read `${CLAUDE_PLUGIN_ROOT}/reference/notes.md` with the Read tool: what goes in, where, and what never does. The starting files are in `${CLAUDE_PLUGIN_ROOT}/templates/repo/`.

**What went wrong once, and mustn't again,** is a lesson: `/relay:learnings`.

**A question about the code** ("why was X chosen?", "what runs where?") is answered from the notes, with the file it's in. If they don't say, find out, answer, and offer to write it down.

**Which one:** `$ARGUMENTS`; without any, `check` when `claude-context/` is there (in a context repo, its own check), and `create` when it isn't. `now` and `adopt` are for a context repo. In a product owner's session, answer questions and stop there: the notes are the engineering owner's to change.

## create
For a code repo. One that's already begun goes on from its first step not yet done.

1. **Look before you write.** What's there already: `CLAUDE.md`, `README.md`, `docs/`, `claude-context/`. It's kept, and linked rather than repeated. Then read the code for what a newcomer would ask: the entry points, how a request or a job travels, where data is kept, what's reached over the network, how it's started, tested and shipped. Run the setup, the tests and the app once, from the README's own words: what doesn't work as written is the first thing worth noting.
2. **Ask once** for what the code can't tell, in one short list: what trips people up, why the odd-looking parts are as they are, which environments exist. Skip what nobody knows.
3. **Write it in a lane:** the one `/relay:init` is already in, or a docs lane of its own, `git fetch origin`, then `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" add . notes docs/shared-notes --kind docs` (`${CLAUDE_PLUGIN_ROOT}/reference/lanes.md`, "Docs lane"). Only the files that have something to say (notes.md, "The files"). `CLAUDE.md` gets the line that leads to `claude-context/INDEX.md`; keep the rest of one that's there, and move what's long into the notes only if the user agrees.
4. **Choices already made:** list the technical choices you can see and the ones in answered spikes and approved TADs (`python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" list --kind spike --all`, and `--kind tad`), with the reason as far as it's known. The user picks which are worth a file in `decisions/`. Don't invent a reason: "nobody remembers" is an answer, and then it isn't a decision to record.
5. **Check it against the code** before anyone reads it: every path exists, every command ran, every name is spelled as in the code. Have a subagent that hasn't seen the conversation read the notes and the code, and name what's untrue, what's missing for a newcomer, and what only repeats the code.
6. **Show it, and open the PR** on the user's yes (`${CLAUDE_PLUGIN_ROOT}/reference/merge-steps.md`, step 9): somebody reads it like code. From its merge on, relay refuses a PR that changes code and says nothing here.

## check
Read `${CLAUDE_PLUGIN_ROOT}/reference/context-check.md` with the Read tool, and go through it for what this is: "In the code repo", or "In a context repo". Read-only: say what's untrue first, then what's missing, then what's in the wrong place, a line each with the file. Offer the fixes as one PR: a docs lane's, or in a context repo as context-repo.md, "Working in it", says.

## A context repo, for a product of several repos
Read `${CLAUDE_PLUGIN_ROOT}/reference/context-repo.md` with the Read tool, for its layout and rules, and follow its "Creating one" for `create` when the product has more than one code repo, "Adopting a folder" for `adopt`, and "Rewriting NOW.md" for `now`. Each code repo in it still has its own `claude-context/`. A repo that joins the product later goes through steps 3 and 4 of "Creating one".
