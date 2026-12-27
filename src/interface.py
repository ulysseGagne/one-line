# src/interface.py
"""
The map where the streets get edited by hand: build the page, and serve it.
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
from src import edits
from src.geo import edge_coords

FIRST_PORT = 8042


def _to_js(value):
    """JSON that can sit inside a <script> tag."""
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def build_page(graph, made, slug, unsaved=False):
    """Fill the page's template with the streets and the edits made so far."""
    graph, matched, lost = edits.match(graph, made)
    streets = [
        {"key": key, "u": u, "v": v, "coords": edge_coords(graph, u, v, k)}
        for key, (u, v, k) in edits.edge_keys(graph).items()
    ]
    corners = [
        {"id": n, "lat": data["y"], "lon": data["x"], "deg": graph.degree(n),
         "is_main": data["is_main"], "neighborhood": data["neighborhood"]}
        for n, data in graph.nodes(data=True)
    ]
    with open(os.path.join(os.path.dirname(__file__), "map-template.html"), encoding="utf-8") as f:
        page = f.read()
    for name, value in {
        "EDGES": streets,
        "NODES": corners,
        "SLUG": slug,
        "PROXIMITY_DISTANCE": config.PROXIMITY_DISTANCE,
        "INITIAL": {"edits": matched, "lost": lost, "unsaved": unsaved},
    }.items():
        page = page.replace(f"%%{name}%%", _to_js(value))
    return page


def make_server(graph, slug):
    """
    A server for the map, on this computer only. It gives the page and saves
    the edits in edits/{slug}.json.
    """
    edits_path = f"edits/{slug}.json"
    imported = []  # a file the page just sent, to show instead of the saved edits

    class Handler(BaseHTTPRequestHandler):
        def _answer(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/":
                return self._answer(404, "text/plain", b"")
            if imported:
                page = build_page(graph, imported.pop(), slug, unsaved=True)
            else:
                saved = edits.load(edits_path) if os.path.exists(edits_path) else edits.empty()
                page = build_page(graph, saved, slug)
            self._answer(200, "text/html; charset=utf-8", page.encode())

        def do_POST(self):
            try:
                # Only the page itself can send this type: a browser stops other sites
                if self.headers.get("Content-Type") != "application/json":
                    raise ValueError("expected JSON")
                sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                edits.check(sent)
                if self.path == "/import":
                    imported[:] = [sent]
                else:
                    edits.save(edits_path, sent)
                    print(f"  Edits saved to: {edits_path}")
                self._answer(200, "application/json", b"{}")
            except ValueError as e:
                self._answer(400, "application/json", json.dumps({"error": str(e)}).encode())

        def log_message(self, *args):
            pass

    for port in range(FIRST_PORT, FIRST_PORT + 20):
        try:
            return ThreadingHTTPServer(("localhost", port), Handler)
        except OSError:
            continue  # taken, by another map still open for instance
    raise SystemExit(f"No free port between {FIRST_PORT} and {FIRST_PORT + 19}.")
