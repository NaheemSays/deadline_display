"""A stand-in for Home Assistant, for tests/test_1_3_app.py: it answers what the app asks of Home Assistant
and prints what the app tells it, which the test then reads from its log.

Run by the test as:  python3 tests/fake_ha.py FOLDER     (a card the app sends is written into FOLDER)
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

FOLDER = sys.argv[1] if len(sys.argv) > 1 else "."


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body=b"{}"):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply(json.dumps({"time_zone": "Europe/London"}).encode())

    def do_DELETE(self):
        print("DELETE", self.path, flush=True)
        self.reply()

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
        if self.path.startswith("/api/states/"):
            entity = self.path.split("/")[-1]
            print("STATE", entity, "=", d["state"], flush=True)
            if "card" in d["attributes"]:
                with open(os.path.join(FOLDER, "card_%s.md" % entity), "w", encoding="utf-8") as f:
                    f.write(d["attributes"]["card"])
        else:
            print("SERVICE", self.path, json.dumps(d)[:200], flush=True)
        self.reply()


HTTPServer(("127.0.0.1", 18123), Handler).serve_forever()
