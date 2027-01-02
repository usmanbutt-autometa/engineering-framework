---
name: role
description: Say what the user's role in this project is, or change it - product owner, engineering owner, principal engineer, chief product officer, client expectation manager, several of them or none - for good or for this session alone. relay asks by itself the first time somebody opens a project; this is for later. Use for "I'm the engineering owner here", "switch me to product owner", "change my role", "what's my role?", "I have both roles", or when a step was refused for its role and the user says that role is theirs.
argument-hint: "[your role]"
---

# Your role

What a role decides is recorded in its name. So whose it is, the user says, and never you: relay lets it through when the last thing they picked or wrote is just that, and asks them otherwise. The command is `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" role`.

- **They said which** ("I'm the engineering owner"): keep just that, `role engineering_owner`, with commas between several, or `role none`. "As well" is on top of what they are now, so name them all. Add `--here` when they mean this session alone: "in this session", "in this window", "for now".
- **They didn't:** `role` by itself says what they are now, and prints the menu, in two questions: the product side, and engineering. Show it with AskUserQuestion, word for word, and keep what they pick. Without it, show both lists in text, numbered straight on from the first to the last, so that no number is there twice; "Only this session" is `--here`.
- **It isn't one of these** ("designer"): say which roles relay knows so far. Until theirs is one, `role none` lets them look around, ask, and file what's broken.

It prints what the role means from here on, and what waits for it. Tell them in a line or two: their role, for good or for this session, and the first thing that waits.

## Somebody new
When they say they're new here, give them a way in, a step at a time, and let them stop after any:
1. **What this is.** In a few sentences from the README and `claude-context/INDEX.md`: what people do with the product, and what it's made of. Then what the team is at now: `status`, in three lines.
2. **How the work goes here,** for their role alone: what comes to them, what they decide, and who has the step before and after. Who that is, the team's chat has pinned in its channel, when there is one. relay tells them when it's their turn, so there's nothing to learn by heart.
3. **Their computer.** For engineering: get it running, by `claude-context/environments/local.md`, each step tried. What's wrong or missing in there is worth a line in a pull request, and a good first one. For the product side: where they can open it.
4. **Something to begin with.** For engineering, the small ticket that `role` named, with `/relay:implement`. Nothing small there? Ask who's been here longest. For a product owner, something that waits to be tried (`/relay:test`): nothing shows the product better. For the others, what waits for them, or last week's report (`list --kind report --all`).

Each session keeps the role it opened with. So two can be open side by side with different ones, and a change for good reaches another when it's opened again. One that was started with `RELAY_ROLE` keeps that one whatever is picked: the user takes it out of how they start Claude Code, or out of `env` in `.claude/settings.local.json`, where an older set-up kept it, and starts again.
