#!/usr/bin/env python3
"""relay 0.27.0: screens.mjs's pairs mode, each page before a ticket's change beside after it, one image per pair,
size and language, named after the change. The spec's checks need only node. The run needs a checkout with Playwright
and its browsers installed, named in RELAY_TEST_PLAYWRIGHT (read-only: nothing is written there); it serves its two
pages on localhost, so it needs no network."""
import functools
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "hooks-handlers", "screens.mjs")
NODE = shutil.which("node")

PAIRS = {"mode": "pairs", "key": "APP-7", "before_base": "http://127.0.0.1:1", "after_base": "http://127.0.0.1:2",
         "profiles": [{"name": "phone", "width": 360, "height": 640}], "languages": [{"code": "en"}],
         "pairs": [{"name": "home", "path": "/", "change": "footer links removed"}]}


@unittest.skipUnless(NODE, "no node on this machine")
class PairsSpec(unittest.TestCase):
    def run_spec(self, spec):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "pairs.json")
        with open(path, "w") as f:
            json.dump({"project": folder, "out": os.path.join(folder, "out"), **spec}, f)
        p = subprocess.run([NODE, SCRIPT, path], capture_output=True, text=True)
        return p.returncode, p.stderr

    def test_an_unknown_mode(self):
        code, err = self.run_spec({**PAIRS, "mode": "pair"})
        self.assertEqual(code, 2)
        self.assertIn('mode is "pairs" or left out', err)

    def test_pairs_need_a_key_and_both_bases(self):
        for key in ("key", "before_base", "after_base"):
            spec = dict(PAIRS)
            del spec[key]
            code, err = self.run_spec(spec)
            self.assertEqual(code, 2, key)
            self.assertIn(f"the spec has no {key}", err)

    def test_each_pair_names_its_change(self):
        code, err = self.run_spec({**PAIRS, "pairs": [{"name": "home", "path": "/"}]})
        self.assertEqual(code, 2)
        self.assertIn("pairs[0] has no change", err)

    def test_a_good_spec_goes_on_to_look_for_playwright(self):
        code, err = self.run_spec(PAIRS)
        self.assertEqual(code, 3)
        self.assertIn("no Playwright in", err)


def serve(folder):
    handler = functools.partial(type("Quiet", (http.server.SimpleHTTPRequestHandler,),
                                     {"log_message": lambda *a: None}), directory=folder)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


PAGE = """<!doctype html><meta name="viewport" content="width=device-width"><body style="margin:0;font:16px system-ui">
<header style="background:{colour};color:#fff;padding:16px">Shop</header><main style="padding:16px">{extra}Welcome</main>
<footer id="foot" style="background:#222;color:#ddd;padding:16px">{links}</footer>
<script>if (/(^|; )lang=ku/.test(document.cookie)) document.documentElement.dir = "rtl";</script>"""


@unittest.skipUnless(NODE and os.environ.get("RELAY_TEST_PLAYWRIGHT"), "RELAY_TEST_PLAYWRIGHT names no checkout")
class PairsRun(unittest.TestCase):
    def test_one_image_per_pair_size_and_language_named_after_its_change(self):
        work = tempfile.mkdtemp()
        sites = {}
        for side, colour, links, extra in (("before", "#c0392b", "Gift cards · Jobs · Help", ""),
                                           ("after", "#2c7be5", "Help", '<div style="width:600px;height:4px"></div>')):
            os.makedirs(os.path.join(work, side))
            with open(os.path.join(work, side, "index.html"), "w") as f:
                f.write(PAGE.format(colour=colour, links=links, extra=extra))
            sites[side] = serve(os.path.join(work, side))
        for server in sites.values():
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        out = os.path.join(work, "screenshots", "APP-7")
        spec = {**PAIRS, "project": os.environ["RELAY_TEST_PLAYWRIGHT"], "out": out, "language_cookie": "lang",
                "before_base": f"http://127.0.0.1:{sites['before'].server_port}",
                "after_base": f"http://127.0.0.1:{sites['after'].server_port}/",
                "languages": [{"code": "en", "dir": "ltr"}, {"code": "ku", "dir": "rtl", "suffix": "-sorani"}],
                "pairs": [{"name": "home", "path": "/", "change": "header blue"},
                          {"name": "footer", "path": "index.html", "change": "footer: links/removed", "selector": "#foot"},
                          {"name": "gone", "path": "/nope.html", "change": "header blue"}]}
        path = os.path.join(work, "tmp", "pairs.json")
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:
            json.dump(spec, f)
        p = subprocess.run([NODE, SCRIPT, path], capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = json.loads(p.stdout)["results"]
        self.assertEqual(len(rows), 6)
        names = sorted(os.path.basename(r["image"]) for r in rows)
        self.assertEqual(names, sorted(os.listdir(out)))
        self.assertEqual(names, sorted([
            "APP-7-phone (header blue, home).png", "APP-7-phone-sorani (header blue, home).png",
            "APP-7-phone (footer- links-removed).png", "APP-7-phone-sorani (footer- links-removed).png",
            "APP-7-phone (header blue, gone).png", "APP-7-phone-sorani (header blue, gone).png"]))
        home = next(r for r in rows if r["pair"] == "home" and r["language"] == "en")
        self.assertEqual((home["before_status"], home["after_status"]), (200, 200))
        self.assertGreater(home["differs"], 0)
        self.assertGreater(home["overflow"], 200)  # after's page is wider than the phone
        self.assertNotIn("before_overflow", home)
        gone = next(r for r in rows if r["pair"] == "gone" and r["language"] == "en")
        self.assertIn("answers 404", gone["note"])
        self.assertTrue(os.path.isdir(os.path.join(work, "tmp", "shots")))  # the raw shots, beside the spec


if __name__ == "__main__":
    unittest.main()
