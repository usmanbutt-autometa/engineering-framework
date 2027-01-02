---
name: sprint
description: Plan a sprint with the product owner, before and after the meeting the team has about it. Before it, lists what's left over, what can be planned, and what can't yet and why. After it, turns the meeting's transcript, notes or a short summary into the sprint and saves it. Also says how the running sprint is going, changes what's in it, and closes it. Use when the product owner says "I have to plan the sprint", "sprint planning", "what should go in the next sprint?", "the meeting's over", "here's the transcript" (of a planning or grooming meeting), "add this to the sprint", "how's the sprint going?" or "close the sprint", and when somebody says that something the team was waiting for has come.
argument-hint: "[the meeting's transcript or summary, or a file with it]"
---

# Plan a sprint

The team decides what goes in a sprint in its own meeting, which you're not in. Your part is what comes before and after it: a list that's ready to choose from, and the sprint written down as they decided it.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md` with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`. After a compaction, re-read this from the step you were on.

**Whose it is.** Only the product owner plans, changes or closes a sprint (session start says this session's role). Anyone else can ask how it's going (step 4), and leaves what they think of it as a note: `note <sprint> --to product_owner`.

**How to talk.** The product owner may not read code. Say what people will be able to do, never file names, stages or commands, and keep your messages short.

## 1. Where it stands
Run `sprint`. It says how the running sprint is doing, whether one is being planned, how much the last ones finished, and what the next one could take. Take its word for what can be planned: it looks at every item, its design, and what it waits for.

- **They want to plan:** step 2. When one is being planned already, its list is there: show it again (`show <sprint>`), with anything that has changed since.
- **They've had the meeting,** or come with what was said: step 3. If they come with a question instead and a sprint is being planned, ask in one line whether the meeting has been.
- **Something else about the running one:** step 4.

## 2. Before the meeting: the list
Give them what they need to choose, in this order, each thing in a line that says what people get from it, with its number:
1. **Left over:** what the running sprint hasn't finished. What's being built or tested goes on by itself, so it's in the next one too: it's finished there. For the rest, they choose again.
2. **What the roadmap has for now** (`sprint` has it first): each with how far it is. Something with nothing written up for it needs an RD before it can be planned: that's theirs, `/relay:rd`.
3. **Ready to choose from:** what belongs to that first, after anything urgent, and then what matters most, by the priority it has, and else by what you know of it: something broken that stops people, a promise to a client, what other work waits for. Say why the first few are first. With its size, when it has one.
4. **Not ready yet:** each with what it waits for and from whom, and what they could do about it before the meeting. A question the client hasn't answered, or a key that hasn't come, is theirs to chase; a design or tickets that aren't there are the engineering owner's.
5. **How much fits:** how much the last sprints finished, as they were. None yet: say so, and that the engineering owner's word counts in the meeting.
6. **Worth the principal engineer's word:** what `sprint` names there. They needn't be in the meeting: the team's chat tells them once the list is saved, and what they say is on the sprint (`show <sprint> --notes`). If they haven't answered by the meeting, the team knows what it's deciding without them.

Leave out what isn't there: a short list needs no headings.

**When it runs:** as the last one did (`sprint` says the dates), unless they say otherwise. For a first sprint ask one thing: how long theirs are, and which day they start on. Any length is fine.

Then save the list, so that the meeting can look at it and any session can go on from it. It's only a proposal, so it needs no yes of its own:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" create sprint --title "<Sprint 4>" --file - <<'SPRINT_ENDS'
<templates/sprint.md, with what you'd suggest under "What's in it", what isn't ready under "What was left out", and "Not yet: the meeting is still to come." under "Decided in the meeting">
SPRINT_ENDS
```
If the app doesn't know a sprint yet, run `setup` once and try again.

End with its link, for the meeting, and with this, in your own words: **when the meeting is over, give me its transcript, or just tell me in a few sentences what was decided, and I'll write the sprint down.** It doesn't have to be today or in this conversation: relay keeps asking for it.

## 3. After the meeting: the sprint
Read `${CLAUDE_PLUGIN_ROOT}/reference/meetings.md` with the Read tool, and follow it for whatever they give you.

**Which meeting was it?** One about an item or a few, as a grooming often is, plans no sprint, so make none: what was cleared up goes on each item (4 below), and a change to the running sprint is step 4. One that did plan a sprint, and none is being planned here yet? Run `sprint`, and make it as in step 2, without going through the list with them.

Look for:
- the goal, and the dates when they changed
- what's in, and who takes it when that was said
- what was left out, and why
- sizes, and what was cleared up about an item: an answer, a smaller scope, a new order
- what somebody promised to get or do, by when: a box in "Decided in the meeting" that says who, so that relay reminds them (tickets.md, "A meeting")
- what came up and has no item yet

Show the whole sprint as you'd save it, with what's being built or tested already in it too, then your questions, then what came up that isn't in it. What can't be planned yet still can't, even if the meeting put it in: say so, with what it waits for, and leave it out until that has come. If much more is in it than the last sprints finished, say that once.

Ask if this is what was decided. Only on their yes, and exactly as they saw it:
1. `revise <sprint> --why "what the planning meeting decided" --file -` with the text of `${CLAUDE_PLUGIN_ROOT}/templates/sprint.md`, its headings as they are. Each line of "What's in it" starts with the item's number: `- 14: <what people can do then>. Medium, for Sam.`
2. `move <sprint> active --to engineering_owner --text "<the goal and what's in it, in two lines>. Say so here if something's wrong."` When the sprint before it is over, that one closes, and the chosen work is next in line. When it still runs, this one waits as `planned` and begins when that's closed. When it's refused, it names what can't be planned: tell the user, and leave that out or get it ready first.
3. **Names:** `people` lists who can be given work in the app. `assign <item> <account>` for each item the meeting gave to somebody whose account is clear. For anyone else, the sprint's own line says it; tell the user which. An item without a name is taken by whoever starts it.
4. What was cleared up about an item goes on that item: `note <item> --to engineering_owner --text "From the planning meeting: …"`. What the meeting put before the rest gets it as its priority: `priority <item> <urgent or high>`.

Tell them in a few lines: what's in the sprint and until when, how the one before it ended and what went back to the backlog, and that the engineering owner sees it the next time they open relay. Then offer to write up what came up new.

## 4. While it runs
What you write here is read by the whole team too: why something moves in terms of the work, never of a person ("31 is Sam's now", not why).

- **How's it going?** From `sprint`: what's finished, what isn't and why, how many days are left, and whether it will hold, in a few plain lines. Never count what's still being tested as finished.
- **Something has to go in,** or come out. Look first whether it can (`sprint`), and whether anything that stays needs what comes out: then that comes out too. Say how full it is, and ask what comes out for it, if anything. On their yes, `revise <sprint> --why "<what came in, what went out, and why>" --file -` with the whole text; the work follows by itself. Then tell the engineering owner, who plans by it: `note <sprint> --to engineering_owner --text "<the same, in a line or two>. Say so here if something's wrong."`
- **Something they were waiting for has come,** such as a key or an answer from a client: `got <item> --what "<a few of its words>"`. So is something promised in the meeting that's done: `got <sprint> …`. Never take the key itself: ask where it has been put, and leave that as a note.
- **It's over:** saving the next one closes it. When the next one is planned already, or there won't be one, say what's finished and what isn't, and on their yes `move <sprint> closed --text "<in a line, how it went>"`: the planned one begins with it, before its first day too. Tell them what goes on, what went back to the backlog, and what was called off. relay then waits for the notes of their retro (`/relay:meeting`), unless they've given them already. If they hold none: `move <retro> closed --text "we hold none"`. The engineering owner's look at what came back stays open in it, and isn't theirs to take out.
- **One that hasn't begun is off:** on their yes, `move <sprint> cancelled --text "<why, in a line>"`. Nothing in it moves.
