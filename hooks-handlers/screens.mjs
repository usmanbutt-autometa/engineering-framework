#!/usr/bin/env node
// relay's screen check (reference/screens.md), at each screen size and in each language a project's config lists,
// as one image per pair, in one of two modes:
//   references (the default)  each page of a build next to its reference screen, with how much of it differs
//   pairs (mode "pairs")      each page before a ticket's change (the base code) next to after it (the ticket's lane)
//
//   node screens.mjs <spec.json>
//
// The spec (written by the skill or the screen-checker agent, in relay's temp folder):
//   project        the code checkout whose Playwright to use (@playwright/test or playwright): nothing is installed
//   out            the folder for the images: for pairs, the project's pairs folder for the ticket
//   profiles       [{name, width, height, scale?, engine? ("chromium" | "webkit"), mobile?, compare?}]: compare
//                  false for a size the references don't cover (desktop-only designs on a phone), which gets the
//                  build's screenshot and its checks alone
//   languages      [{code, dir?, suffix?}]: a reference's file for a language other than the first carries its
//                  suffix before .html (app-01-home.html -> app-01-home-sorani.html), and so does a pair's image name
//   language_cookie  the cookie the build reads its language from, set to each language's code
//   storage_state  optional: a Playwright storage state file (the user's signed-in session) for the build's pages,
//                  and for pairs both sides'
//   full_page      optional: whole pages rather than the first screen
//   pairs          references: [{name, reference, build}]: the reference's for the first language; a reference that
//                  isn't a URL is a file (a prototype checked out beside the code), absolute or relative to
//                  references_root
//                  pairs: [{name, path, change, selector?}]: the page's path on both servers, what the ticket changes
//                  there (it ends the image's name), and optionally the element to capture rather than the screen
//   key, before_base, after_base  pairs only: the ticket's key, and the base URLs of the base code's server (or a
//                  shared environment) and of the lane's server
//
// It prints one JSON line, {results: [...]}, a row per pair, profile and language:
//   references  {pair, profile, language, build, build_status, overflow?, direction?, reference_status?, compare?,
//               differs?, sizes?, note?, error?}
//   pairs       {pair, profile, language, image, before_status, after_status, differs, overflow?, before_overflow?,
//               direction?, sizes?, note?, error?}: image is <out>/<key>-<profile><suffix> (<change>).png, the suffix
//               being none for the first language and the language's suffix (or -<code>) for the others; the two
//               screenshots it's made of stay in a "shots" folder beside the spec
// "differs" is the share of pixels that differ clearly (any channel by more than 40 of 255): a guide to where to
// look, never a verdict (for a pair, 0 means after looks the same as before). "overflow" is how many pixels the
// page (the build's, or after's) is wider than the screen (it scrolls sideways); "direction" says when a language's
// page doesn't read the way its dir says (the language cookie didn't take, or the page ignores it). A reference
// that answers with an error (no Sorani version of that screen) gets a note and no comparison; a pair whose side
// answers with one gets a note and its image. Exit 3 when the project has no Playwright, 2 on a bad spec.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

function fail(code, message) {
  process.stderr.write(`relay screens: ${message}\n`);
  process.exit(code);
}

const specPath = process.argv[2];
if (!specPath) fail(2, "usage: node screens.mjs <spec.json>");
let spec;
try {
  spec = JSON.parse(fs.readFileSync(specPath, "utf8"));
} catch (e) {
  fail(2, `can't read the spec: ${e.message}`);
}
const pairsMode = spec.mode === "pairs";
if (spec.mode && !pairsMode) fail(2, `mode is "pairs" or left out, not ${JSON.stringify(spec.mode)}`);
for (const key of ["project", "out", "profiles", "languages", "pairs", ...(pairsMode ? ["key", "before_base", "after_base"] : [])]) {
  if (!spec[key]) fail(2, `the spec has no ${key}`);
}
if (pairsMode) {
  spec.pairs.forEach((pair, i) => {
    for (const key of ["name", "path", "change"]) {
      if (typeof pair[key] !== "string" || !pair[key].trim()) fail(2, `pairs[${i}] has no ${key}`);
    }
  });
}

const require = createRequire(path.join(path.resolve(spec.project), "package.json"));
let pw;
for (const name of ["@playwright/test", "playwright"]) {
  try {
    pw = require(name);
    break;
  } catch {
    // the next one
  }
}
if (!pw) fail(3, `no Playwright in ${spec.project}: install the project's dependencies first (npm ci)`);

// A reference given as a file path becomes a file:// URL; a URL is used as it is.
function referenceUrl(ref) {
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(ref)) return ref;
  const [file, hash] = ref.split("#");
  const url = pathToFileURL(path.resolve(spec.references_root || ".", file)).toString();
  return hash ? `${url}#${hash}` : url;
}

function withSuffix(url, suffix) {
  if (!suffix) return url;
  const u = new URL(url);
  u.pathname = u.pathname.replace(/(\.html?)?$/, (ext) => `${suffix}${ext || ""}`);
  return u.toString();
}

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const fileSafe = (s) => String(s).replace(/[/\\:*?"<>|\x00-\x1f]+/g, "-").trim().slice(0, 150);

async function shoot(context, url, file, selector) {
  const page = await context.newPage();
  let status = null;
  let overflow = 0;
  let dir = null;
  try {
    const response = await page.goto(url, { waitUntil: "networkidle", timeout: 45000 });
    status = response ? response.status() : null;
    await page.waitForTimeout(spec.settle_ms ?? 600);
    // clientWidth, not innerWidth: Chromium's phone emulation widens innerWidth to a page that overflows
    overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    dir = await page.evaluate(() => getComputedStyle(document.documentElement).direction);
    if (selector) {
      await page.locator(selector).first().screenshot({ path: file, animations: "disabled", timeout: 15000 });
    } else {
      await page.screenshot({ path: file, fullPage: !!spec.full_page, animations: "disabled" });
    }
  } finally {
    await page.close();
  }
  return { status, overflow, dir };
}

// A page of the build (or either side of a pair) in one language: its cookie for the page's site, then the shot.
async function shootIn(context, url, file, lang, selector) {
  if (spec.language_cookie) {
    await context.addCookies([{ name: spec.language_cookie, value: lang.code, url: new URL(url).origin }]);
  }
  return shoot(context, url, file, selector);
}

// The page's own checks: sideways scrolling, and a language that doesn't read the way its dir says.
function pageChecks(row, shot, lang) {
  if (shot.overflow > 1) row.overflow = shot.overflow;
  if (lang.dir && shot.dir && shot.dir !== lang.dir) {
    row.direction = `${lang.code} should read ${lang.dir}, and the page reads ${shot.dir}`;
  }
}

// Both images side by side under a title, each with its caption, and the share of pixels that clearly differ, drawn
// in a page of their own at the shots' scale, so the labels keep their size beside the pages.
async function compare(browser, leftFile, rightFile, out, title, captions, scale = 1) {
  const page = await browser.newPage({ viewport: { width: 400, height: 300 }, deviceScaleFactor: scale });
  const [a, b] = [leftFile, rightFile].map((f) => fs.readFileSync(f).toString("base64"));
  await page.setContent(`<!doctype html><body style="margin:0;background:#777;font:14px system-ui;color:#fff">
    <div style="padding:6px 10px;font-weight:600">${esc(title)}</div>
    <div style="display:flex;gap:12px;align-items:flex-start;padding:0 10px 10px">
      <figure style="margin:0"><figcaption>${esc(captions[0])}</figcaption><img id="a" src="data:image/png;base64,${a}"></figure>
      <figure style="margin:0"><figcaption>${esc(captions[1])}</figcaption><img id="b" src="data:image/png;base64,${b}"></figure>
    </div></body>`);
  const differs = await page.evaluate(async (scale) => {
    const imgs = [document.getElementById("a"), document.getElementById("b")];
    await Promise.all(imgs.map((i) => (i.complete ? null : new Promise((r) => (i.onload = r)))));
    for (const i of imgs) i.style.width = `${i.naturalWidth / scale}px`;
    const w = Math.min(imgs[0].naturalWidth, imgs[1].naturalWidth);
    const h = Math.min(imgs[0].naturalHeight, imgs[1].naturalHeight);
    const data = imgs.map((img) => {
      const c = document.createElement("canvas");
      c.width = w;
      c.height = h;
      const ctx = c.getContext("2d");
      ctx.drawImage(img, 0, 0);
      return ctx.getImageData(0, 0, w, h).data;
    });
    let n = 0;
    for (let i = 0; i < data[0].length; i += 4) {
      if (Math.abs(data[0][i] - data[1][i]) > 40 || Math.abs(data[0][i + 1] - data[1][i + 1]) > 40 ||
          Math.abs(data[0][i + 2] - data[1][i + 2]) > 40) n++;
    }
    const sizes = imgs.map((i) => `${i.naturalWidth}x${i.naturalHeight}`);
    return { share: Math.round((n / (w * h)) * 1000) / 10, sizes };
  }, scale);
  const { width, height } = await page.evaluate(() => ({
    width: document.body.scrollWidth, height: document.body.scrollHeight,
  }));
  await page.setViewportSize({ width: Math.min(width, 8000), height: Math.min(height, 8000) });
  await page.screenshot({ path: out, fullPage: true });
  await page.close();
  return differs;
}

// The references mode's row: a page of the build, and beside its reference where the size has one.
async function referenceRow(row, browser, contexts, pair, profile, i, lang) {
  const stem = path.join(spec.out, `${pair.name}-${profile.name}-${lang.code}`);
  const built = await shootIn(contexts.build, pair.build, `${stem}-build.png`, lang);
  row.build = `${stem}-build.png`;
  row.build_status = built.status;
  pageChecks(row, built, lang);
  if (profile.compare === false || !pair.reference) return;
  const base = referenceUrl(pair.reference);
  const refUrl = i === 0 ? base : withSuffix(base, lang.suffix);
  const ref = await shoot(contexts.other, refUrl, `${stem}-reference.png`);
  row.reference_status = ref.status;
  if (ref.status && ref.status >= 400) {
    row.note = `no reference for this language (${refUrl} answers ${ref.status})`;
    return;
  }
  const title = `${pair.name} · ${profile.name} ${profile.width}x${profile.height} · ${lang.code}`;
  const c = await compare(browser, `${stem}-reference.png`, `${stem}-build.png`, `${stem}-compare.png`, title,
    ["Reference", "Build"], profile.scale);
  row.compare = `${stem}-compare.png`;
  row.differs = c.share;
  if (c.sizes[0] !== c.sizes[1]) row.sizes = c.sizes;
}

// Each pair's image is named after the change it shows; a change two pairs share gets the page's name too.
function pairImage(pair, profile, i, lang) {
  const suffix = i === 0 ? "" : lang.suffix || `-${lang.code}`;
  const shared = spec.pairs.filter((p) => p.change === pair.change).length > 1;
  const change = shared ? `${pair.change}, ${pair.name}` : pair.change;
  return path.join(spec.out, `${fileSafe(spec.key)}-${fileSafe(profile.name)}${fileSafe(suffix)} (${fileSafe(change)}).png`);
}

// The pairs mode's row: the page on the base code (before) beside the same page on the lane (after), as one image.
async function pairRow(row, browser, contexts, pair, profile, i, lang) {
  const stem = path.join(shots, `${fileSafe(pair.name)}-${fileSafe(profile.name)}-${fileSafe(lang.code)}`);
  const urls = [spec.before_base, spec.after_base].map((b) => `${b.replace(/\/+$/, "")}/${pair.path.replace(/^\/+/, "")}`);
  const before = await shootIn(contexts.other, urls[0], `${stem}-before.png`, lang, pair.selector);
  const after = await shootIn(contexts.build, urls[1], `${stem}-after.png`, lang, pair.selector);
  row.before_status = before.status;
  row.after_status = after.status;
  pageChecks(row, after, lang);
  if (before.overflow > 1) row.before_overflow = before.overflow;
  const failed = [["before", before, urls[0]], ["after", after, urls[1]]].filter(([, s]) => s.status >= 400);
  if (failed.length) row.note = failed.map(([side, s, url]) => `${side} (${url}) answers ${s.status}`).join("; ");
  const image = pairImage(pair, profile, i, lang);
  const title = `${spec.key} (${pair.change}) · ${pair.name} · ${profile.name} ${profile.width}x${profile.height} · ${lang.code}`;
  const c = await compare(browser, `${stem}-before.png`, `${stem}-after.png`, image, title,
    [`Before · ${urls[0]}`, `After · ${urls[1]}`], profile.scale);
  row.image = image;
  row.differs = c.share;
  if (c.sizes[0] !== c.sizes[1]) row.sizes = c.sizes;
}

const results = [];
fs.mkdirSync(spec.out, { recursive: true });
const shots = path.join(path.dirname(path.resolve(specPath)), "shots");
if (pairsMode) fs.mkdirSync(shots, { recursive: true });
for (const profile of spec.profiles) {
  const engine = profile.engine === "webkit" ? pw.webkit : pw.chromium;
  let browser;
  try {
    browser = await engine.launch();
  } catch (e) {
    const name = profile.engine || "chromium";
    const why = String(e && e.message ? e.message : e).split("\n")[0].slice(0, 200);
    for (const pair of spec.pairs) {
      for (const lang of spec.languages) {
        results.push({ pair: pair.name, profile: profile.name, language: lang.code,
          error: `${name} won't start (${why}); if it isn't installed for this Playwright: npx playwright install ${name}` });
      }
    }
    continue;
  }
  const options = {
    viewport: { width: profile.width, height: profile.height },
    deviceScaleFactor: profile.scale || 1,
    isMobile: !!profile.mobile,
    hasTouch: !!profile.mobile,
    reducedMotion: "reduce",
  };
  const signedIn = { ...options, ...(spec.storage_state ? { storageState: spec.storage_state } : {}) };
  for (const [i, lang] of spec.languages.entries()) {
    // The build's context (for a pair, the lane's), and the other side's: the reference's, or the base code's,
    // which is signed in too.
    const contexts = { build: await browser.newContext(signedIn), other: await browser.newContext(pairsMode ? signedIn : options) };
    for (const pair of spec.pairs) {
      const row = { pair: pair.name, profile: profile.name, language: lang.code };
      try {
        await (pairsMode ? pairRow : referenceRow)(row, browser, contexts, pair, profile, i, lang);
      } catch (e) {
        row.error = String(e && e.message ? e.message : e).split("\n")[0];
      }
      results.push(row);
    }
    await contexts.build.close();
    await contexts.other.close();
  }
  await browser.close();
}
process.stdout.write(JSON.stringify({ results }) + "\n");
