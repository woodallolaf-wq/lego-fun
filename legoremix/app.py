"""A local web page for legoremix: pick a set (or upload a parts list), say what to build,
and see it built in 3D.  Standard library only; it listens on 127.0.0.1, so only this
computer can reach it.

    python remix.py app            then open http://127.0.0.1:8765
"""
from __future__ import annotations

import json
import re
import threading
import time
import traceback
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import catalog, export
from .objects import REGISTRY
from .pipeline import run_build

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
PAGE = Path(__file__).with_name("app.html")
BUILD_LOCK = threading.Lock()          # one build at a time: they are CPU-heavy
MAX_UPLOAD = 5 * 1024 * 1024

# ideas to click on, per kind of object
EXAMPLES = {
    "car": ["a cool sports car", "a black muscle car with gold wheels", "an offroad jeep",
            "a pickup truck", "a small car with wheels that turn"],
    "mosaic": ["a heart mosaic"],
}


def ideas():
    out = []
    for key, ot in REGISTRY.items():
        ex = EXAMPLES.get(key) or [f"a {ot.words[0]}"]
        out.append({"key": key, "title": ot.title, "blurb": ot.blurb, "examples": ex})
    return out


def recent(limit=12):
    """Models built before, newest first."""
    rows = []
    if OUT.is_dir():
        for index in OUT.glob("*/index.html"):
            head = index.read_text(encoding="utf-8", errors="ignore")
            if 'id="prompt"' not in head:          # pages from the old gallery version
                continue
            m = re.search(r"<title>(.*?)</title>", head[:4000])
            rows.append((index.stat().st_mtime, index.parent.name, m.group(1) if m else index.parent.name))
    rows.sort(reverse=True)
    return [{"url": f"/out/{name}/index.html", "title": title,
             "when": time.strftime("%b %d, %H:%M", time.localtime(mtime))} for mtime, name, title in rows[:limit]]


def split_sets(text):
    return [s for s in re.split(r"[\s,;+]+", text or "") if s]


class Handler(SimpleHTTPRequestHandler):
    server_version = "legoremix"
    offline = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(OUT), **kwargs)

    def log_message(self, fmt, *args):      # keep the terminal quiet
        pass

    def send_json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            html = PAGE.read_text(encoding="utf-8").replace("/*__IDEAS__*/", json.dumps(ideas()))
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif url.path == "/api/sets":
            q = parse_qs(url.query).get("q", [""])[0].strip()
            if len(q) < 2:
                return self.send_json([])
            try:
                con = catalog.connect()
                rows = catalog.search_sets(con, q, 12)
                return self.send_json([{"set_num": r["set_num"], "name": r["name"], "year": r["year"],
                                        "num_parts": r["num_parts"], "theme": r["theme"],
                                        "img_url": r["img_url"]} for r in rows])
            except Exception as e:  # noqa: BLE001 - shown to the person, not swallowed
                return self.send_json({"error": f"The catalog isn't ready: {e}. Run: python remix.py setup"}, 500)
        elif url.path == "/api/recent":
            return self.send_json(recent())
        elif url.path.startswith("/out/"):
            self.path = url.path[len("/out"):]        # served from the out folder
            return super().do_GET()
        else:
            self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path != "/api/build":
            return self.send_error(404)
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_UPLOAD:
            return self.send_json({"error": "That upload is too big (5 MB at most)."}, 413)
        try:
            data = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self.send_json({"error": "Bad request."}, 400)
        idea = (data.get("idea") or "").strip()
        sets = split_sets(data.get("sets"))
        csv_text, csv_name = data.get("csv"), (data.get("csv_name") or "parts.csv")
        if not idea:
            return self.send_json({"error": "Say what to build, for example \"a cool sports car\"."}, 400)
        if not sets and not csv_text:
            return self.send_json({"error": "Pick a set, or upload a parts list."}, 400)
        log = []
        with BUILD_LOCK:
            try:
                con = catalog.connect()
                inv = catalog.Inventory()
                for s in sets:
                    catalog.load_set(con, inv, catalog.normalize_set_num(s))
                if csv_text:
                    catalog.load_parts_csv(con, inv, Path(csv_name).name, text=csv_text)
                if not inv.qty:
                    return self.send_json({"error": "No pieces found in that parts list."}, 400)
                label = "+".join(s["set_num"] for s in inv.sources)
                out = OUT / export.slug(f"{label} {idea}")[:80]
                index, d, req = run_build(inv, idea, out, con, offline=self.offline, log=log.append)
            except SystemExit as e:           # the catalog's friendly "set not found" etc.
                return self.send_json({"error": str(e.code), "log": log}, 400)
            except ValueError as e:
                return self.send_json({"error": str(e), "log": log}, 400)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                return self.send_json({"error": f"Something went wrong: {e}", "log": log}, 500)
        return self.send_json({"url": "/out/" + index.relative_to(OUT).as_posix(), "log": log,
                               "title": d.title, "count": d.count})


def serve(port=8765, open_browser=True, offline=False):
    OUT.mkdir(exist_ok=True)
    Handler.offline = offline
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"legoremix is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
