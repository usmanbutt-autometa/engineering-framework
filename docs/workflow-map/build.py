"""Builds relay's workflow map: a swimlane flowchart (lanes = layers, rows = steps).

Writes map.html next to this file (the full page, for the Notion embed) and, when Google Chrome is
installed, renders two light-theme images for the README: ../workflow-map.png (the chart and its
legend) and ../workflow-layers.png (the eight layers).
Run it after changing relay's flow: python3 docs/workflow-map/build.py
"""
import os
import subprocess
from html import escape as e

HERE = os.path.dirname(os.path.abspath(__file__))
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

LABEL_W, LANE_W, NODE_W, HEADER, BAND_W = 178, 168, 128, 58, 74
LANES = [("pm", "The PM"), ("notion", "Notion"), ("context", "Context repo"),
         ("code", "Code & quality"), ("git", "Git & GitHub"), ("release", "Release & deploy")]
LX = {k: LABEL_W + i * LANE_W for i, (k, _) in enumerate(LANES)}
W = LABEL_W + len(LANES) * LANE_W + BAND_W + 8

# rows: key, stage, command, height
ROWS = [
    ("setup", "Setup", "/relay:context create", 104),
    ("req", "Requirements", "the PM's step", 100),
    ("spike", "Spike (optional)", "/relay:spike", 100),
    ("tad", "Technical design", "/relay:tad", 100),
    ("recon", "Reconcile → Locked", "/relay:feedback", 100),
    ("tickets", "Tickets", "/relay:tickets", 100),
    ("sprint", "Sprint", "/relay:sprint", 100),
    ("build", "Build", "/relay:implement", 142),
    ("tests", "PM tests", "/relay:feedback", 100),
    ("bug", "Bug fix", "/relay:fix", 100),
    ("release", "Release", "relay:release", 100),
    ("weekly", "Weekly report", "/relay:weekly-report", 100),
    ("any", "Any time", "", 88),
]
RY, y = {}, HEADER
for key, _, _, h in ROWS:
    RY[key] = (y, h)
    y += h
H = y + 10

nodes, edges = {}, []


def node(nid, row, lane, lines, badges=(), span=1, kind="", mono_first=False):
    top, _ = RY[row]
    x = LX[lane] + 20
    w = NODE_W + (span - 1) * LANE_W
    h = 60
    nodes[nid] = dict(x=x, y=top + 30, w=w, h=h, lines=lines, badges=badges, kind=kind, mono=mono_first, lane=lane)


def edge(a, b, how="h", label="", style=""):
    edges.append((a, b, how, label, style))


# ---- nodes (≤ 18 characters a line)
node("setup", "setup", "notion", [
    "/relay:context create  ·  /relay:init",
    "Links the Notion databases and the status map  ·  creates the context repo  ·  switches relay on per code repo",
    "records each repo's release model, apps and checks (with deps), the mode, and Production's identifiers"],
    span=5, kind="wide", mono_first=True)

node("pm-req", "req", "pm", ["Creates the RD,", "writes the BRD"])
node("n-req", "req", "notion", ["RD row with the", "BRD page", "(BRD stages)"])
edge("pm-req", "n-req", "h", "writes")

node("n-spike", "spike", "notion", ["Spike ticket; a", "dated note on the", "BRD Feature"])
node("c-spike", "spike", "context", ["research/ write-up", "+ ADR"])
node("k-spike", "spike", "code", ["Hands-on trials", "(scratch, outside", "the project)"])
edge("k-spike", "c-spike", "h", "data")
edge("c-spike", "n-spike", "h", "result")

node("pm-tad", "tad", "pm", ["Gets a “take to", "the PM” list"])
node("n-tad", "tad", "notion", ["TAD under the RD:", "deps, env vars,", "services, state"])
node("c-tad", "tad", "context", ["ADRs; services and", "state tables in", "ARCHITECTURE.md"])
edge("n-tad", "pm-tad", "h", "list")
edge("n-tad", "c-tad", "h", "writes")

node("pm-recon", "recon", "pm", ["Asks, answers,", "agrees", "(in person)"])
node("n-recon", "recon", "notion", ["§15 lines, §14", "items resolved,", "RD → Locked"])
edge("pm-recon", "n-recon", "h", "", "relay")

node("n-tickets", "tickets", "notion", ["Tickets from TAD", "§12, linked to RD", "→ Backlog / To Do"], badges=("M",))
edge("n-recon", "n-tickets", "v", "only once Locked", "gate")

node("n-sprint", "sprint", "notion", ["Sprint row: tickets", "Backlog → To Do,", "sprint Active"])
node("c-sprint", "sprint", "context", ["NOW.md", "rewritten"])
edge("n-sprint", "c-sprint", "h", "edits")

node("n-build", "build", "notion", ["In Progress →", "In Review →", "Staging"], badges=("M",))
node("c-build", "build", "context", ["claude-context/,", "ADRs, NOW.md"])
node("k-build", "build", "code", ["Test-first code,", "checks incl. deps,", "reviewer, verify"])
node("g-build", "build", "git", ["Branch → PR", "(local gate under", "tags) → merge"], badges=("M", "R"))
edge("n-build", "k-build", "top", "ticket")
edge("k-build", "c-build", "h", "docs")
edge("k-build", "g-build", "h", "PR")
edge("g-build", "n-build", "bottom", "status + PR link")

node("pm-tests", "tests", "pm", ["Tests it locally", "or on Staging"], badges=("M",))
node("n-tests", "tests", "notion", ["Passed → Ready for", "Release + version;", "bug → Backlog"])
edge("pm-tests", "n-tests", "h", "", "relay")

node("n-bug", "bug", "notion", ["Bug ticket: root", "cause appended", "after a preview"])
node("k-bug", "bug", "code", ["Reproduce, failing", "test, then fix"])
node("g-bug", "bug", "git", ["fix/ branch → PR", "→ merge"], badges=("M",))
edge("n-tests", "n-bug", "v", "")
edge("n-bug", "k-bug", "top", "bug")
edge("k-bug", "g-bug", "h", "PR")

node("pm-rel", "release", "pm", ["Says it went out", "(professional)"])
node("n-rel", "release", "notion", ["Released, with", "“Released in vX”;", "RD when all are"])
node("g-rel", "release", "git", ["branches: release", "PR, vX.Y.Z on", "main · tags: on rc"], badges=("R",))
node("r-rel", "release", "release", ["Staging, then Prod", "vX.Y.Z; /health,", "rollback check"], badges=("M", "R"))
edge("pm-rel", "n-rel", "h", "", "relay")
edge("g-rel", "r-rel", "h", "ships")
edge("r-rel", "n-rel", "top", "updates (mvp)")

node("pm-week", "weekly", "pm", ["In-person items", "(via you)"])
node("n-week", "weekly", "notion", ["Report page under", "the sprint, from", "live data"])
node("g-week", "weekly", "git", ["Merged PRs in", "each code repo"])
edge("pm-week", "n-week", "h", "", "relay")
edge("g-week", "n-week", "top", "merged PRs")

node("any", "any", "notion", [
    "/relay:status  ·  /relay:verify  ·  /relay:context now · check",
    "Where everything stands, Notion/git drift, what each environment runs, PM feedback since it was last recorded, what's next"],
    span=5, kind="anytime", mono_first=True)


# ---- drawing
def text_lines(n):
    out = []
    lh = 14.5
    n_lines = len(n["lines"])
    cy = n["y"] + n["h"] / 2
    first = cy - (n_lines - 1) * lh / 2 + 4
    for i, line in enumerate(n["lines"]):
        cls = "nt mono" if (i == 0 and n["mono"]) else "nt"
        out.append(f'<text class="{cls}" x="{n["x"] + n["w"] / 2}" y="{first + i * lh:.1f}" text-anchor="middle">{e(line)}</text>')
    return "".join(out)


def badge_svg(n):
    out, bx = [], n["x"] + n["w"] - 2
    for b in reversed(n["badges"]):
        cls = "bm" if b == "M" else "br"
        out.append(f'<circle class="{cls}" cx="{bx}" cy="{n["y"] + 2}" r="8.5"/>'
                   f'<text class="{cls}t" x="{bx}" y="{n["y"] + 5.6}" text-anchor="middle">{b}</text>')
        bx -= 21
    return "".join(out)


def label(x, y_, txt, anchor="middle", cls="el"):
    return f'<text class="{cls}" x="{x:.1f}" y="{y_:.1f}" text-anchor="{anchor}">{e(txt)}</text>' if txt else ""


def edge_svg(a, b, how, lab, style):
    A, B = nodes[a], nodes[b]
    cls = {"relay": "edge relay", "gate": "edge gate"}.get(style, "edge")
    marker = "url(#arr-accent)" if style == "gate" else "url(#arr)"
    if how == "h":
        y_ = A["y"] + A["h"] / 2
        if A["x"] < B["x"]:
            x1, x2 = A["x"] + A["w"], B["x"] - 3
        else:
            x1, x2 = A["x"], B["x"] + B["w"] + 3
        return (f'<line class="{cls}" x1="{x1}" y1="{y_}" x2="{x2}" y2="{y_}" marker-end="{marker}"/>'
                + label((x1 + x2) / 2, y_ - 6, lab))
    if how == "v":
        x_ = A["x"] + A["w"] / 2
        y1, y2 = A["y"] + A["h"], B["y"] - 3
        return (f'<line class="{cls}" x1="{x_}" y1="{y1}" x2="{x_}" y2="{y2}" marker-end="{marker}"/>'
                + label(x_ + 9, (y1 + y2) / 2 + 4, lab, "start", "el gate-l" if style == "gate" else "el"))
    ax, bx = A["x"] + A["w"] / 2, B["x"] + B["w"] / 2
    if how == "top":
        gy = A["y"] - 16
        d = f'M{ax},{A["y"]} V{gy} H{bx} V{B["y"] - 3}'
        return f'<path class="{cls}" d="{d}" marker-end="{marker}"/>' + label((ax + bx) / 2, gy - 5, lab)
    gy = A["y"] + A["h"] + 22
    d = f'M{ax},{A["y"] + A["h"]} V{gy} H{bx} V{B["y"] + B["h"] + 3}'
    return f'<path class="{cls}" d="{d}" marker-end="{marker}"/>' + label((ax + bx) / 2, gy + 14, lab)


svg = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Relay workflow as a swimlane flowchart. Lanes are the PM, Notion, the context repo, code, Git and GitHub, and release; rows are the steps from setup to the weekly report. The PM writes the RD and BRD in Notion; relay writes the TAD, tickets, sprints and statuses in Notion, code and docs in the repos, PRs and merges in GitHub, and release tags; in-person feedback reaches Notion only when you relay it.">']
svg.append('<defs>'
           '<marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="currentColor"/></marker>'
           '<marker id="arr-accent" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="accent-fill" d="M0,0 L10,5 L0,10 z"/></marker>'
           '</defs>')
# lane bands and headers
for k, title in LANES:
    x = LX[k]
    svg.append(f'<rect class="band band-{k}" x="{x + 4}" y="{HEADER - 8}" width="{LANE_W - 8}" height="{H - HEADER - 2}" rx="10"/>')
    svg.append(f'<rect class="chip chip-{k}" x="{x + 4}" y="12" width="{LANE_W - 8}" height="30" rx="8"/>')
    svg.append(f'<text class="lane-t" x="{x + LANE_W / 2}" y="32" text-anchor="middle">{e(title)}</text>')
# session band (right)
bx = LABEL_W + len(LANES) * LANE_W + 4
svg.append(f'<rect class="session" x="{bx}" y="12" width="{BAND_W - 8}" height="{H - 24}" rx="10"/>')
mid = (12 + H - 12) / 2
svg.append(f'<text class="session-t" transform="translate({bx + (BAND_W - 8) / 2 - 8},{mid}) rotate(-90)" text-anchor="middle">Claude Code session: runs under every step</text>')
svg.append(f'<text class="session-s" transform="translate({bx + (BAND_W - 8) / 2 + 10},{mid}) rotate(-90)" text-anchor="middle">Enforced by code: session-start rules and warnings  ·  git guard on every command  ·  secret hook on reads, Notion and messages  ·  the project room at each prompt  ·  plus permission settings for push, merge, rebase, reset</text>')
# row separators and stage labels
for key, stage, cmd, h in ROWS:
    top, hh = RY[key]
    if key != "setup":
        svg.append(f'<line class="sep" x1="10" y1="{top}" x2="{LABEL_W + len(LANES) * LANE_W}" y2="{top}"/>')
    ly = top + 30 + 26
    svg.append(f'<text class="stage" x="16" y="{ly}">{e(stage)}</text>')
    if cmd:
        svg.append(f'<text class="cmd" x="16" y="{ly + 17}">{e(cmd)}</text>')
# edges under nodes
for ed in edges:
    svg.append(edge_svg(*ed))
for nid, n in nodes.items():
    svg.append(f'<rect class="node {n["kind"]} n-{n["lane"]}" x="{n["x"]}" y="{n["y"]}" width="{n["w"]}" height="{n["h"]}" rx="8"/>')
    svg.append(text_lines(n))
    svg.append(badge_svg(n))
svg.append("</svg>")
SVG = "\n".join(svg)

page = open(os.path.join(HERE, "template.html"), encoding="utf-8").read().replace("<!--SVG-->", SVG)
# A complete document for Notion's HTML embed: the template's title, fonts and style go in <head>.
title_end = page.index("</title>") + len("</title>")
head, rest = page[:title_end], page[title_end:]
before, after = rest.split('<div class="wrap">', 1)
doc = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
       '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
       + head + before.replace("<style>", "<style>\nhtml { -webkit-text-size-adjust: 100%; }\nbody { margin: 0; }", 1)
       + '</head>\n<body>\n<div class="wrap">' + after + '\n</body>\n</html>\n')
open(os.path.join(HERE, "map.html"), "w", encoding="utf-8").write(doc)
print("built map.html", W, H)

# Light-theme images for the README: the chart with its legend, and the eight layers.
fonts = page[page.index("<link"):page.index("<style>")]
style = page[page.index("<style>"):page.index("</style>") + 8]
legend = page[page.index('<ul class="legend"'):page.index("</ul>", page.index('<ul class="legend"')) + 5]
layers = page[page.index('<section aria-labelledby="layers">'):page.index("</section>", page.index('<section aria-labelledby="layers">')) + 10]
WIDTH = 1292  # CSS pixels; the PNGs are rendered at twice that
MEASURE = ("<script>window.addEventListener('load',()=>document.fonts.ready.then(()=>"
           "document.body.setAttribute('data-h',Math.ceil(document.querySelector('.shot').getBoundingClientRect().height))))</script>")


def shot_page(body, extra_css=""):
    return ('<!doctype html><html data-theme="light"><head><meta charset="utf-8">' + fonts + style +
            '<style>body{margin:0;background:#ffffff}.shot{width:' + str(WIDTH - 24) + 'px;padding:12px;'
            'background:var(--surface)}' + extra_css + '</style></head><body><div class="shot">' + body +
            '</div>' + MEASURE + '</body></html>')


def render(name, html):
    """Render html to ../<name>.png at the height of its content, measured in Chrome first."""
    path = os.path.join(HERE, name + ".html")
    open(path, "w", encoding="utf-8").write(html)
    png = os.path.join(HERE, "..", name + ".png")
    try:
        common = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--virtual-time-budget=5000"]
        dom = subprocess.run(common + [f"--window-size={WIDTH},4000", "--dump-dom", "file://" + path],
                             capture_output=True, text=True).stdout
        height = int(dom.split('data-h="', 1)[1].split('"', 1)[0])
        subprocess.run(common + ["--force-device-scale-factor=2", f"--window-size={WIDTH},{height}",
                                 f"--screenshot={png}", "file://" + path], capture_output=True)
        print("rendered", os.path.relpath(png, HERE), f"({WIDTH}x{height} CSS px)")
    finally:
        os.remove(path)


if os.path.exists(CHROME):
    render("workflow-map", shot_page(SVG + legend, ".shot > svg{width:" + str(WIDTH - 24) + "px;min-width:0}"
                                                    ".shot .legend{margin:10px 8px 4px}"))
    render("workflow-layers", shot_page(layers, ".shot section{margin:0;padding:8px 8px 4px}"))
else:
    print("Google Chrome not found: install it to render the PNGs")
