#!/usr/bin/env python3
"""The menus relay shows, as Claude Code's AskUserQuestion takes them: {"questions": […]}, up to four in one call, each with two
to four options.

They're here, and not in the skills, so that everybody is asked the same plain questions, and so that an app joins its menu by
having a connector and nothing else (apps). `tickets.py role` prints the one for a person's role, and `tickets.py menu` the ones a
project is set up with, each with what the answers mean for the project's settings.
"""
import json

import acting

LIMIT = 4  # questions in one call, and options in one question
ROLE = "What's your role in this project? First the product side. Pick more than one if you have several."
BUILDS = "And in engineering? Pick more than one if you have several."
DOES = {"product_owner": "You say what's needed, plan the sprints, and try finished work before it goes out",
        "chief_product_officer": "You decide what comes first, and approve the roadmap",
        "client_expectation_manager": "You look after what the client is told, and what they were promised",
        "engineering_owner": "You design it, build it with Claude, and release it",
        "principal_engineer": "You approve how things will be built"}
NO_ROLE = "None of these"
HOW_LONG, ONLY_HERE = "For how long?", "Only this session"
# What a team chooses an app for: the folder its connectors are in, and where the choice goes in the settings. The last option of
# each is for a team whose app isn't in the list, with what that means for the settings where it means something.
APPS = {"tickets": ("tracker", "Tickets", "Where should your team's tickets live?",
                    ("Another app", "relay can't use it yet. Pick this to say which one you have")),
        "chat": ("chat", "Chat", "Where does your team talk?",
                 ("Nowhere yet", "relay sends no messages", "no chat in them"))}
TIMER = "relay's timer (config.md, \"What runs by itself\")"
# The rest of what a project is set up with: (heading, question, ((label, what it is, what it means for relay.json), …)[, whether several may be picked]).
TEAM = (
    ("Merging", "Who lets finished code in?", (
        ("The engineering owner", "After a separate Claude has reviewed it, and they've looked at it themselves", "nothing in them"),
        ("One person you name", "They read every change, and merge it on GitHub",
         "people.dev_champ: ask who that is, and their account"))),
    ("Releases", "How do new versions go out?", (
        ("Straight from main", "Finished work goes into main, and a release gives it a version number. The simplest",
         'repo.release_model "tags"'),
        ("Through a staging branch", "Finished work goes into staging, and from there into main",
         'repo.release_model "branches"'))),
    ("Testing", "Where is a new version tried before people get it?", (
        ("At its own address", "People call it staging: the same product, with its own data", "Staging's row in the notes' environments"),
        ("On a preview", "Good for a simple website: each change gets an address of its own for a while",
         "no Staging, with the reason, in the notes' environments"))),
    ("Online", "Can people reach the product yet?", (
        ("Not yet", "It only runs on your own computers, so that's where it's tried until then", "no addresses in the notes yet"),
        ("Only for testing", "There's an address where the team tries it", "ask for its address, for the notes"),
        ("Yes, people use it", "It's live, so it changes only through a release both owners approve",
         "ask for its address, for the notes, and what identifies it, for production.identifiers"))),
    ("Reports", "Should relay report on the week by itself, and say in a morning what's still open?", (
        ("Yes, on Fridays", "What people got, what's coming and what's stuck. Never about a person", f'reports.day "friday", and {TIMER}'),
        ("Yes, on Mondays", "The same, for the week that's gone", f'reports.day "monday", and {TIMER}'),
        ("Not yet", "Anybody can ask for a report at any time", "nothing in them"))),
    ("Meetings", "Which of these does your team hold? relay then says when one has left no record.", (
        ("Stand-ups", "A few lines each day, also from the chat", f'meetings["stand-up"], {{"every": "day", "from": "…"}}, from today on. For this and the others: what relay says of them by itself takes {TIMER}'),
        ("A demo and a pre-planning", "Near the end of each sprint, before the next one is planned",
         'meetings.demo and meetings["pre-planning"], each {"before": "2 days", "from": "…"}: how many working days before the next sprint, as they like, from today on'),
        ("A technical meeting", "The engineers by themselves, every two weeks or so", 'meetings.technical, {"every": "2 weeks", "from": "…"}: ask for the day of the first one'),
        ("A roadmap meeting", "What comes now, next and later, about once a month", 'meetings.roadmap, {"every": "month", "from": "…"}: ask for the day of the first one')), True),
)


def ask(question, heading, options, several=False):
    return {"question": question, "header": heading, "multiSelect": several,
            "options": [{"label": label, "description": about} for label, about in options]}


def role(change=False):
    """The menu for whom the user acts for, in two questions, since one has no room for all; with change, when it's known already, also for
    how long."""
    asks = [ask(question, heading, [(acting.ROLES[r], DOES[r]) for r in some] + [(NO_ROLE, none)], several=True) for question, heading, some, none in (
        (ROLE, "Your role", acting.PRODUCT, "Your role is in engineering, or you have none"),
        (BUILDS, "Engineering", acting.ENGINEERING, "You can still look around, ask, and report what's broken"))]
    if change:
        asks.append(ask(HOW_LONG, "How long", (("From now on", "Each time you open this project"),
                                               (ONLY_HERE, "Everywhere else your role stays as it was"))))
    return {"questions": asks}


def setup(found):
    """(the calls that ask what a project is set up with, what each answer means for its settings). found: the apps that have a
    connector, {what for: [(kind, name, what it is, {setting it needs: what that is})]}."""
    asks, means = [], []
    for use, (key, heading, question, other) in APPS.items():
        apps = found.get(use) or []
        if apps:
            more = [name for _, name, _, _ in apps[LIMIT - 1:]]  # there's room for three, and the last one names the rest
            last = (other[0], f"{', '.join(more)}, or one relay can't use yet. Pick this to say which") if more else other[:2]
            asks.append(ask(question, heading, [(name, about) for _, name, about, _ in apps[:LIMIT - 1]] + [last]))
        for kind, name, _, needs in apps:
            means.append(f'{name}: {key}.kind "{kind}"' + "".join(f"; {key}.{k}, {what}" for k, what in needs.items()))
        means += [f"{other[0]}: {what}" for what in other[2:] if apps]
    for heading, question, options, *several in TEAM:
        asks.append(ask(question, heading, [(label, about) for label, about, _ in options], several=bool(several)))
        means += [f"{label}: {mean}" for label, _, mean in options]
    return [{"questions": asks[i:i + LIMIT]} for i in range(0, len(asks), LIMIT)], means


def text(menu):
    return json.dumps(menu, ensure_ascii=False)
