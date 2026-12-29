"""One board for every kind of item: the columns that relay's stages have in an app which gives a whole project one set of them.

The names are the plain words people know from any board, wherever there's one for a stage. A connector makes the columns (COLUMNS) with
its app's own groups and colours, and says where a card is with `stand`.
"""
import re

from tickets import DONE, Refused

KINDS = {"rd": "RD", "tad": "TAD", "ticket": "Ticket", "bug": "Bug", "ui": "UI change", "chore": "Chore", "spike": "Spike",
         "release": "Release", "sprint": "Sprint", "meeting": "Meeting"}  # what each kind is called there
COLUMNS = ("Backlog", "Draft", "Todo", "Ready", "On Hold", "In Progress", "In Review", "Approved", "Staging", "Ready for Release",
           "Released", "Done", "Cancelled", "Rolled Back")  # in the order a board shows them
_WORK = {"backlog": "Backlog", "todo": "Todo", "in_progress": "In Progress", "in_review": "In Review", "staging": "Staging",
         "ready_for_release": "Ready for Release", "released": "Released", "cancelled": "Cancelled"}
STAGES = {  # each kind's own
    "rd": {"draft": "Draft", "ready": "Ready", "in_development": "In Progress", "released": "Released", "on_hold": "On Hold",
           "rejected": "Cancelled"},
    "tad": {"draft": "Draft", "in_review": "In Review", "approved": "Approved"},
    "ticket": _WORK, "bug": _WORK, "ui": _WORK, "chore": _WORK,
    "spike": {"todo": "Todo", "in_progress": "In Progress", "answered": "Done", "cancelled": "Cancelled"},
    "release": {"draft": "Draft", "in_review": "In Review", "approved": "Approved", "released": "Released", "rolled_back": "Rolled Back",
                "cancelled": "Cancelled"},
    "sprint": {"planning": "Draft", "planned": "Ready", "active": "In Progress", "closed": "Done", "cancelled": "Cancelled"},
    "meeting": {"expected": "Todo", "open": "In Progress", "closed": "Done"},
}
SHUT = {"approved": "Done", "draft": "Cancelled"}  # a TAD's, once its RD is finished: whether it was approved is what's left to know


def plain(name):
    """A column's or a kind's name, however somebody spelled it: "Ready for release", "ready_for_release"."""
    return re.sub(r"[\W_]+", " ", name or "").strip().casefold()


def kind_of(names):
    """The kind that one of these names is of, or None."""
    said = {plain(name) for name in names}
    return next((kind for kind, name in KINDS.items() if plain(name) in said), None)


def stand(kind, column, over=False, off=False):
    """(its stage, whether it's open, the column's name when that's none of its kind's stages) of a card in a column. over: the app counts
    that column among what's finished; off: among what was called off, which says enough by itself."""
    stage = next((s for s, name in STAGES.get(kind, {}).items() if plain(name) == plain(column)), None)
    shut = next((s for s, name in SHUT.items() if plain(name) == plain(column)), None) if kind == "tad" else None
    where = column if kind not in (None, "tad") and stage is None and not off else ""
    return stage or shut, stage not in DONE if stage else not (over or off), where


def closing(stage, open):
    """The column of a TAD that's closed or opened at the stage it has: with its RD, the only one that ever is."""
    stage = stage or "draft"  # None: somebody moved it to a column that's no TAD's
    return STAGES["tad"][stage] if open else SHUT["approved" if stage == "approved" else "draft"]


class Numbered:
    """What an app has whose items' numbers start with the project's short name (SHOP-14): short, and shorts, those they have started with."""

    def number(self, id):
        """The number in an item's ID: 14 of SHOP-14, shop-14, 14, #14 or its address."""
        m = re.fullmatch(r"#?(?:([^\W_]+)-)?(\d+)", str(id).split("?")[0].rstrip("/").rsplit("/", 1)[-1].strip())
        if not m or m.group(1) and m.group(1).upper() not in self.shorts:
            raise Refused(f"\u201c{id}\u201d isn't the number of an item in this project: those look like {self.short}-14")
        return int(m.group(2))

    def called(self, said):
        """An item's number as the app writes it, or None when that's none of this project's."""
        try:
            return f"{self.short}-{self.number(said)}"
        except Refused:
            return None
