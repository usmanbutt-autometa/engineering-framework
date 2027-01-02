---
name: weekly-report
description: The week's report on the product, worked out from the tickets and GitHub, so nobody writes it. What people got, what's coming, what's wrong, what the team needs from others, how the building went, and what waits the longest. Shows it, answers questions about it, and on the user's yes saves it with the tickets and tells those it's for. Where the project has relay's timer, each week's is made by itself. Use for "weekly report", "how did the week go?", "what shipped this week?", "end of week", "progress report", "where are we losing time?" or "what do I tell the client?".
argument-hint: "[save]"
---

# The week's report

It's worked out from the tickets, what was said on them, and GitHub. So it can't be forgotten, and it says what is, not what somebody hopes.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md` with the Read tool ("The week's report" has what it goes by). The command is `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" report`.

**In a project where the user is only the developer** (`role` is `developer` in its settings), the report is the PM's: say so in one line, and stop.

**How to talk.** It's read by people who look after the product from further away. Say what people can do now, never file names, stages or commands. 🔒 Never make it about a person: not who was slow, who did how much, or whose bug it was, also when they ask. The report doesn't say, and the tickets aren't kept for that. Say what waits, and for which role.

## 1. What do they need?
- **How it's going:** run `report`. Give them "In short" in your own words, in at most five lines, the thing that needs somebody first. Then ask what they'd like to know more about. The rest of it, and `show <item>`, have the answers.
- **An earlier one:** `list --kind report --all`, then `show` it.
- **Where time is lost:** "How the work flows" and "Held up" in it. One week says little: look at the weeks before, and say what keeps coming back, and what could be tried in the retro (`/relay:meeting`).
- **Something to send the client:** step 4.

When a line of it looks wrong, look at the item before you say so. It goes by where things stand in the app: what somebody did and didn't move there isn't in it, and that's worth telling them.

## 2. What it can't know
What was only said. Ask once: **was anything decided or raised this week that isn't written down yet?** It goes where it belongs, and not into the report: what a meeting decided with `/relay:meeting`, a word on something as a note on it, something broken with `/relay:report`. Then run `report` again. What stands under "Not written down yet" is the same question, with its answer missing.

## 3. Keep it
**Where the settings say `reports.day`,** relay's timer makes each week's on that day, and this is for a look in between: don't save one, unless they ask. The next one goes on from the last that was saved, so one more in between makes two short ones.

Otherwise on their yes, `report --save`. It makes an item of its own, tells the client expectation manager, the chief product officer and the principal engineer in the team's chat, and remembers where everything stood, for the next one. Give them its link. If they'd like it each week without asking: `/relay:init`, "Change a setting".

## 4. For the client
A draft for the user to send, never sent by you. From "What people got" and "What's coming" alone, in the words of somebody who uses the product: what's new, what's next, and what you need from them, by when. Nothing on how the building went, on who waits for whom, or on a bug they don't know of. Something they haven't been told is coming, or a day, goes in only when the roadmap says they may hear it. Show it, and ask what should be different.
