---
name: meeting
description: Write down what was said in a meeting, a call or a hallway, so that what was decided is with the tickets, where the whole team and every session finds it. Takes a transcript, notes or a few sentences about any meeting (a call with the client, a retro, a demo, a grooming, a technical one), shows what it understood, saves the record, puts each decision where it's needed, and keeps reminding of what somebody promised. Also says what to bring to a meeting that's still to come, and finds what was decided before. Use for "we had a meeting", "here's the transcript", "the client said…", "<name> wants…", "log this decision", "what did we decide about…?", "we have our retro tomorrow", "stand-up's done, nothing new", or when something promised in a meeting is done. Planning a sprint is relay:sprint, and the roadmap is relay:roadmap.
argument-hint: "[the transcript, notes or a summary, or a file with it]"
---

# Write down a meeting

What's decided in a room is lost on whoever wasn't there, Claude included. This makes a record of it, with the tickets, and sees to what follows from it.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md` and `${CLAUDE_PLUGIN_ROOT}/reference/meetings.md` with the Read tool, one file per call. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`. After a compaction, re-read this from the step you were on.

**Whose it is.** Any role can write a meeting down; normally the product owner does, after each one. What follows from it keeps its own rules: an RD is the product owner's to change, a design or a ticket the engineering owner's. 🔒 A "yes" somebody gave in a meeting is no approval here: they give it themselves, in their own session.

**How to talk.** With a product owner, say what people will be able to do, never file names, stages or commands. Keep it short.

## 1. What do they need?
- **It's still to come:** step 2.
- **It was a stand-up:** "A stand-up", below.
- **It's about the roadmap:** go on in `relay:roadmap`, before it and after it.
- **It has been held,** or somebody said something in passing: step 3.
- **Something promised in one is done:** `got <meeting> --what "<a few of its words>"`. The record closes by itself with the last one; the one of the stand-ups closes with its sprint.
- **They ask what was decided:** `search <two or three words>`, then `show` what fits. Answer in a line or two, with the day and the item that says it. Nothing? Try another word for it once or twice, then say that it isn't written down, and never what it probably was.
- **relay waits for the notes of one that wasn't held:** `move <meeting> closed --text "It wasn't held."` That's enough: never whose reason it was.
- **Every box in one was ticked in the app:** `move <meeting> closed`.

## 2. Before it: what to bring
A short list they can take along, from what's written down:
- **Retro:** how the sprint went (`sprint`), and what went wrong on the way (`lessons`), by what keeps coming back. Never by whose work it was.
- **A call with the client:** what the team waits for from them and the questions that are open (`waiting --role product_owner`), what they were promised (`list --kind meeting`), what on the roadmap they may hear of (`roadmap`), and what's new since they last saw it.
- **Demo:** what's finished since the last one, each as something people can do now, in the order to show it.
- **Grooming:** the items to go through, and what's unclear in each.
- **The engineers' technical one:** `agenda` has it, protected code first (`${CLAUDE_PLUGIN_ROOT}/reference/rules.md`, "The technical meeting").

Then save it, so that any session can go on from it. It's only what to bring, so it needs no yes of its own. One that waits already (`list --kind meeting --stage expected`) is revised instead.
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" create meeting --title "<Call with the client, 5 January 2027>" --stage expected --file - <<'MEETING_ENDS'
**Date:** <2027-01-05, when it's known>
**Meeting:** <which one: client, demo, retro and so on, by templates/meeting.md>

## What it was about

<what it's for, then the list>
MEETING_ENDS
```
End with this, in your own words: **when it's over, give me its transcript, or just tell me in a few sentences what was decided, and I'll write it down.** relay asks for it from that day on.

## 3. After it: the record
Which meeting it was says what to look for and where its record goes (meetings.md, "Which meeting it was"). A sprint's planning goes on in `relay:sprint`, step 3. A grooming about an item or two, or one remark, needs no record of its own: skip to step 4. Only when somebody took something on does it get one, with just that. If relay waits for its notes, close it with where they are: `move <meeting> closed --text "What was cleared up is on 14 and 15."`

Show what you understood, as you'd save it, then your questions, one for each thing you couldn't tell. Ask if that's right. Only on their yes, and exactly as they saw it, by `${CLAUDE_PLUGIN_ROOT}/templates/meeting.md`, its headings as they are:
- **A new one:** `create meeting --title "<what it was, and the day>" --file -`
- **One that relay waits for:** `revise <meeting> --why "its notes" --file -`, with `--title` when it was held on another day than its title says. Keep the boxes that are there.

**What somebody took on is a box that says who:** `- [ ] Engineering owner: ask the host about backups, by 2027-01-08`. A role when it's one of relay's (tickets.md, "Who's acting"), since relay then shows it to them each time they open a session, until it's done. Otherwise the name: the product owner is reminded to ask. A question that's still open is something to do as well: who finds out.

**One thing is asked for in one place.** What an item waits for already (a box under its "Depends on") gets no second box here: say it under "Decided", with the day they gave, and leave that day as a note on the item.

## A stand-up
One line for each thing somebody is stuck on, and a box for what somebody took on, as in step 3. Nobody is stuck? Then that's the line. Said in a sentence, such as "stand-up's done, nothing new", it's saved as they said it, with no question first. From a transcript, or from what was said in the chat, show your lines and save them on their yes:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" standup --text - <<'STANDUP_ENDS'
- <Who or what is stuck, on what, and the item's number>
- [ ] <Product owner>: <what they took on>, by <2027-01-08>
STANDUP_ENDS
```
`--day 2027-01-05` when it wasn't today. Then step 4, for what's about an item.

## 4. What follows from it
The record says each thing in a line. Whoever does the work reads it where they work, so on the same yes:
- **It's about an item:** `note <item> --to <whose it is> --text "From the <meeting>, <day>: <what was decided>"`. Nobody is told of a note on something that's finished: what has to be done about that is written up new, or is a box in the record.
- **It changes what people get:** the RD changes with it. In the product owner's session go on with `/relay:rd`; in another, the note goes to them, on the RD.
- **Something new:** offer to write it up now, `/relay:rd` for a need, `/relay:report` for something broken or ugly; an upgrade, a clean-up or work that keeps being put off is a chore, which the engineering owner files. Then `revise` the record, so that "Came up" has its number.
- **Something the team waited for has come:** `got <item> --what "<a few of its words>"`.
- **What's in the sprint changes:** `/relay:sprint`, step 4.
- **How the team or Claude should work from now on:** a lesson. It goes in the repo, so in the engineering owner's session go on with `/relay:learnings`, and in another it's a box for them: `- [ ] Engineering owner: a lesson for the team: <what to do, and what happened>`.

End with the record's link, what was put where, who has something to do by when, and what you left out, if anything (meetings.md, "What's saved, and what never is").
