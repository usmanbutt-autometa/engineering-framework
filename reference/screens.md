# Screen checks

A page a ticket changes, compared with the screen the design gave for it, at each screen size and in each language the project lists (`screens` in `.claude/relay.json`; config.md). `/relay:verify` runs it, and so does `/relay:implement`'s step 8, whenever the config has `screens` and the ticket changes what a page looks like. When the config also names a pairs folder, each change gets a before/after pair too ("Before and after pairs"). The screen-checker agent runs both and looks at the images, so they stay out of the main conversation ("The screen checker").

## What it compares

- **Sizes** (`screens.profiles`): each `{name, width, height, scale, engine, mobile, compare}`, such as the user's desktop screen (1920×1080), their Android phone (360×800 at scale 2) and an iPhone (393×852 at scale 3, `engine: "webkit"`, Safari's engine; without a Mac with Xcode there's no iOS Simulator, so this is the nearest to an iPhone, and the note says so). `compare: false` marks a size the references don't cover: desktop-only designs shrink to a desktop page on a phone, so comparing them says nothing. Those sizes get the build's screenshot and its checks alone.
- **Languages** (`screens.languages`): each `{code, dir, suffix}`. The build gets each language's code in `screens.language_cookie`; the reference's file for a language other than the first carries its `suffix` before `.html` (`home.html` → `home-sorani.html`). A screen with no file for a language is reported as having no reference there, not compared.
- **References** (`screens.references`): where the designs are, either a site they're published at (its index lists the screens) or a folder of prototypes in the context repo (`mockups/`, say), whose files are compared as they are (`file://`), relative paths resolved from the spec's `references_root` (the context root). Find the screens the ticket's pages correspond to by name. **When a ticket says which prototype it was written against** (a QA ticket titled "UI differences from prototype `mockups/admin/v1.1`"), compare against exactly that folder, even when a newer one exists: it's the ticket's acceptance baseline. A prototype that's a one-page app opens at its `index.html`, with the screen's route after `#` when it has one; if it changes screens only by clicking, take its screenshot by hand in a browser and say so. If nothing fits, ask the user which.

## Where the build runs

- **The lane's own server**, on the lane's port, is quickest. With only the local database, pages behind sign-in hold little content, so a comparison of a content-heavy page means little there: say so, or run it against staging's data if the user has its env file.
- **The PR's preview**, once it's pushed, runs on the shared environment's data. Check it loads before using it (`curl -s -o /dev/null -w '%{http_code}' <url>` gives 200, and the page isn't an error page).
- **Pages behind sign-in** need the user's session. The user signs in once per environment, themselves, in a browser Playwright opens; give them the command to run with `!` (it waits for them to sign in and close the window): `npx playwright open --save-storage=<relay temp>/screens/<env>-session.json <url>/signin`, run in the lane (on the local database, after signing up a test account there). relay never sees their password. The file holds their session: it stays in relay's temp folder (`$TMPDIR/relay-$(id -u)/screens/`), never in a repo, and is never printed.

## Running it

1. **Browsers.** The project's own Playwright drives them, so nothing is installed into the project. If a result says a browser won't start, run `npx playwright install chromium webkit` in the lane once; it downloads to the user's cache.
2. **The spec,** written to `$TMPDIR/relay-$(id -u)/screens/<key>/spec.json` (the screen checker writes it from the facts you send):
   ```json
   {"project": "<the lane>", "out": "<same folder>/out",
    "profiles": [...], "languages": [...], "language_cookie": "...",
    "storage_state": "<the session file, for signed-in pages>",
    "pairs": [{"name": "home", "reference": "<references>/screens/<file>.html", "build": "http://localhost:<port>/home"}]}
   ```
   `profiles`, `languages` and `language_cookie` come from the config; `references_root` is the context root when references are files; `full_page: true` takes whole pages rather than the first screen.
3. **Run:** relay's `hooks-handlers/screens.mjs` with node, given the spec's path, which the screen checker does. It prints one JSON line, one result per page, size and language:
   - `compare`: an image with the reference and the build side by side, labelled; `differs`: the share of pixels that clearly differ (a guide to where to look, never a verdict: different titles and artwork move it too).
   - `build`: the build's own screenshot, for a size with nothing to compare.
   - `overflow`: the page is that many pixels wider than the screen, so it scrolls sideways: a bug unless the page is meant to.
   - `direction`: a right-to-left language's page reads left to right (the language didn't take, or the page ignores it).
   - `note`: no reference for that language; `error`: what went wrong for that one.

## Before and after pairs

What a ticket changed, page by page, for whoever reviews it: the page on the base code beside the same page on the ticket's lane.

- **When:** the ticket changes what a page looks like and the config names a pairs folder (`screens.pairs_dir`). It's on top of the comparison with the designs, not instead of it: the designs say whether the page is right, and the pair shows what the ticket changed.
- **Before** is the base code: the repo's main checkout, on `<base>` as always and pulled (`git pull --ff-only`), running on the app's usual port (`lane.py ports <main checkout>` names it, and says who answers there now; lanes.md, "Ports"), or a shared environment's URL while it runs that base. **After** is the ticket's lane on its own port (`lane.py ports <lane>`). Both sides need the same data, and one session file serves both: two local servers on the same local database, or both on the shared environment's data. Otherwise the pair shows other data, not the change.
- **One image per change, size and language,** before on the left and after on the right, each labelled, under a title naming the ticket, the change, the page, the size and the language. A ticket with several changes gives each its own pair, named after the change it shows.
- **Named** `<KEY>-<profile><suffix> (<what changed>).png`, such as `APP-384-design (footer links removed).png`. The first language has no suffix, and the others carry their `suffix` from the config, or `-<code>` (`APP-384-design-sorani (…).png`). Write the change as what someone looking would see, short and lower-case. Characters a file name can't hold (`/`, `:`) become `-`, and two pairs with the same change get the page's name added.
- **Part of a long page:** a change in one part of it (a footer, a card) takes `selector`, the element to capture, since a whole page shrinks too small to read. The element must be there on both sides, so for something removed, pick what holds it. Otherwise `full_page: true` takes whole pages.
- **The folder:** `<pairs_dir>/<KEY>/`, from the config's root (Client App's is `.relay/screenshots`). It's git-ignored and never committed: check `git check-ignore` says so, and add it to `.git/info/exclude` when it doesn't. The raw shots stay in relay's temp folder, beside the spec.
- **The spec** is the one above with `"mode": "pairs"`, the ticket's `key`, `before_base` and `after_base`, and `out` set to the folder; each pair is `{"name", "path", "change", "selector"}`, the path being the page's on both servers. Each result names its `image`, with `before_status`, `after_status`, `differs` (0 means after looks the same as before), `overflow` (after's) and `before_overflow` (the base code's, so not the ticket's).
- Give the folder's path in the report and the handoff note.

## The screen checker

Don't open the images in the main conversation: each costs 1–2k tokens and is re-read on every later turn. Send the `relay:screen-checker` agent (relay's `agents/screen-checker.md`). It runs the script in either mode, opens every image it made, and returns one line per image (its path, and OK or what looks wrong), with what it couldn't check.

- **Start the servers first** (the lane's, and the main checkout's for pairs), and have the session file ready: the checker starts nothing and installs nothing.
- **Give it** a spec's path, or the facts to write one: the mode, the lane, `out`, the config's `profiles`, `languages` and `language_cookie`, the session file's path, and the pages. For references, each page's reference and build URL; for pairs, the key, both bases, and each page's path and change. Tell it what the ticket changes.
- **Its verdict** is what goes into the report. Open a single image only when its line flags something you need to see before fixing it.
- After a fix, send it again for those pages.

If `relay:screen-checker` isn't available, send a fresh general-purpose subagent instead, with the body of relay's `agents/screen-checker.md` (everything below its front matter) followed by the same facts.

## Reading it

- The screen checker opens each image and lists each visible difference the ticket owns: layout, spacing, sizes, type, colour, wording, a missing or extra element, alignment in the right-to-left language. It leaves out differences in content (other titles, other artwork, the reference's placeholder text). In a pair, anything that moved besides the change is a regression to look at.
- For sizes with nothing to compare, it looks at the `build` images for what breaks on a small screen: cut-off or overlapping text, controls too small to tap, something off the edge.
- Fix what's the ticket's, then send it again for those pages.
- **Report:** which pages, sizes and languages were compared, and on which build (lane or preview, local or shared data), and the pairs folder's path. What's left and why goes in the handoff note's "Please look at" (tracker.md). Real phones are the user's: they check the preview on their own devices, so say which sizes were only seen in Playwright.
