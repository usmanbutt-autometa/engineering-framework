---
name: roadmap
description: What comes now, next and later in the product, and why. Says where each thing on the roadmap stands and what the client may hear of it. Before the team's roadmap meeting, lists what there is to talk about: what the numbers show, what came up in retros, demos and calls with the client, the engineers' own work that keeps waiting, and needs that are on no roadmap. After it, turns the transcript, notes or a few sentences into the next roadmap, which counts once the chief product officer has approved it. Use for "what's on the roadmap?", "when do we get…?", "what may the client know?", "we have our roadmap meeting tomorrow", "here's what we said about the roadmap", "put this on the roadmap" or "move this to later". The next two weeks are relay:sprint.
argument-hint: "[a question, or the meeting's transcript or summary, or a file with it]"
---

# The roadmap

One page says what the product gets now, next and later. The team talks about it in a meeting of its own, about every second planning, which you're not in. Your part is what comes before and after it, and answering whoever asks.

Read `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md`, "A roadmap", with the Read tool. The actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`. After a compaction, re-read this from the step you were on.

**Whose it is.** Anybody may ask. Only the product owner writes it, and it counts once the chief product officer has said yes (session start says this session's role). Somebody else with something for it leaves that with the product owner: `note <roadmap> --to product_owner --text "…"`, or as a meeting's record while there's no roadmap yet (`/relay:meeting`). It comes up before the next meeting.

**How to talk.** They may not read code. Say what people will be able to do, never file names, stages or commands, and keep it short.

## 1. Where it stands
Run `roadmap`. It gives the one that counts, with where each thing on it stands and what the client may hear of it, the next one if somebody is writing it, and what there is to talk about.

- **A question:** answer it from there, in a sentence or two: what, when, and why. For "why did that move?", the older ones say it under "What changed, and why": `list --kind roadmap --all`, then `show <id>`. It isn't on it? Then say that, and never what it probably is.
- **"What may the client know?"** Only what says "may be told" or "promised". For the rest, say that it isn't for the client yet, and whom to ask: the client expectation manager, or the product owner.
- **Something was promised and nobody has begun it:** say so, whatever they asked.
- **Somebody changed it, or moved its card, in the app:** say that first. `roadmap` says what puts it right.
- **The meeting is still to come:** step 2. **It has been held,** or something has to change: step 3.

## 2. Before the meeting
**The numbers come first,** since a roadmap follows what people really do. What do they use every day, what does hardly anybody use, where do they give up? The product owner looks at that with the client, in whatever the team measures it with. Ask for it: a few sentences, a screenshot or an export will do. They measure nothing yet? That's worth a line too, and perhaps a need of its own.

Then give them the list for the meeting, each thing in a line, in this order:
1. **What the numbers show.**
2. **What was promised to the client,** and how far it is.
3. **What's under "now" and hasn't moved,** and what's done and can go.
4. **What came up since the last one,** from `roadmap`: the retros, the client, the demos, what somebody left for it. Put together what means the same.
5. **The engineers' own work that keeps waiting,** and what it holds up. The principal engineer says in the meeting what it takes.
6. **Needs that are on no roadmap.**

Say of the first few why they matter most. Then save it, so that everybody can look at it in the meeting. It's only a proposal, so it needs no yes of its own:
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" create roadmap --title "<Roadmap, February 2027>" --file - <<'ROADMAP_ENDS'
<templates/roadmap.md: the one that counts, as it is, with what the numbers show, "Not yet: the meeting is still to come." under "What changed, and why", and at the end the list, under a heading "## To talk about">
ROADMAP_ENDS
```
One is being written already? `revise` that. If the app doesn't know a roadmap yet, run `setup` once and try again.

Who should be there: the chief product officer, the principal engineer and the client expectation manager. End with its link, and with this, in your own words: **when it's over, give me its transcript, or just tell me in a few sentences what was decided, and I'll write it down.** relay keeps asking for it.

## 3. After the meeting
Read `${CLAUDE_PLUGIN_ROOT}/reference/meetings.md` with the Read tool, and follow it for whatever they give you. Look for what comes now, what was moved and why, what was taken off, and for each thing what the client may hear. Nobody said that? Then it's "not yet", and you ask.

Write the next roadmap by `${CLAUDE_PLUGIN_ROOT}/templates/roadmap.md`, its headings as they are:
- **A line for each thing:** what people will be able to do, a full stop or a colon, why, and at the end `Client:` with `may be told`, `not yet`, `only for us`, or `promised,` and for when. Its number comes first when it has one (`- 14: …`), and none when it hasn't.
- **"Now" is what the next sprints are for.** More than a handful there is no order any more: ask what comes first.
- **No dates,** but for what was promised.
- **Nothing gets lost.** "What changed, and why" says what became of each thing that was talked about, also of what was left out. "Taken off" says why something went. Then "To talk about" goes.

Show what would change against the one that counts, each with its reason: new, moved, taken off, and what the client may now hear. Then your questions, one for each thing you couldn't tell. Ask if that's what was decided. Only on their yes, and exactly as they saw it:
1. `revise <roadmap> --why "what the meeting decided" --file -` with the whole text. None there yet: `create` it, as above.
2. `move <roadmap> in_review --text "<what changed, in two or three lines>"`. The chief product officer is told, and reads it with `/relay:approve`. Until their yes the old one counts, so say that too. Is the user the chief product officer as well? Their yes to what was decided isn't that one: once it's handed over, ask for it by itself, "Do you approve roadmap <number>?", and go on with `/relay:approve`.
3. What somebody took on is a record of its own, with just that: `create meeting --title "Roadmap meeting, <the day>"`, with the line `**Meeting:** roadmap` (`/relay:meeting`, step 3).

Then offer to write up what's under "now" and has no number, with `/relay:rd`, by the same name as on the roadmap: that's how relay finds it until the next one has its number.

**A change in between** is the next roadmap as well, however small: what was approved stays as it was. Say so, and offer to make it now, or to keep it for the meeting as a note.

## 4. Once it counts
The client expectation manager is told, and may now say to the client what the roadmap says they may hear. Planning a sprint (`/relay:sprint`) begins with what's under "now".
