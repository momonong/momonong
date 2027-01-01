"""Self-contained tests for hosted mode, separate from the local opener."""
import base64
from contextlib import closing
import http.client
import json
from pathlib import Path
import socket
import tempfile
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from hosted import WebServer
from workspace import Workspace, seed_demo
from portfolio import catalogue, resume_base, SNAPSHOT


class HostedTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.addr = str(self.path / "test.sock")
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(self.addr)
        listener.listen(4)
        self.store = Workspace(self.path / "state")
        seed_demo(self.store)
        srv = WebServer(self.store, listener)
        thread = Thread(target=srv.serve_forever, kwargs=dict(poll_interval=0.02))
        thread.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(srv.shutdown)

    def request(self, data=None, path=None, **extra):
        headers = {"Host":"career.momonong.me", "Origin":"https://career.momonong.me",
                   "X-Workspace":"web-v1", "X-Career-Account":"morris",
                   "Content-Type":"application/json", "X-Forwarded-Proto":"https"} | extra
        with closing(http.client.HTTPConnection("localhost")) as conn:
            conn.sock = socket.socket(socket.AF_UNIX)
            conn.sock.settimeout(5)
            conn.sock.connect(self.addr)
            conn.request("POST" if data else "GET", path or ("/api" if data else "/"),
                         json.dumps(data) if data else None, headers=headers)
            res = conn.getresponse()
            self.assertIn("no-store", res.getheader("Cache-Control"))
            return res.status, res.read()

    def test_socket_scope(self):
        self.assertEqual(self.request()[0], 200)
        self.assertEqual(self.request(path="/favicon.svg")[0],200)
        for path in ("/app.py", "/excerpts.json", "/templates/main.tex", "/workspace.sqlite3", "/exports/"):
            self.assertEqual(self.request(path=path)[0],404)
        for bad in ({"Host":"momonong.me"},{"X-Career-Account":"guest"},{"X-Forwarded-Proto":"http"},
                    {"Origin":"https://momonong.me"}, {"X-Workspace":"bad"}):
            self.assertEqual(self.request({"action":"list"}, **bad)[0], 403)
        self.assertEqual(self.request({"action":"list"})[0], 200)

    def test_confirmed_download_only(self):
        record = self.store.summary()[0]
        key = record["id"]
        def send(action,**kw):
            rev = self.store.view(key)["job"]["rev"]
            return self.request(dict(action=action, id=key, rev=rev, **kw))
        self.assertEqual(send("export", template="agentic-systems")[0],409)
        preview = self.store.view(key)["analysis"]["preview"]
        for a in ("draft","confirm"):
            self.assertEqual(send(a,form=dict(preview=preview,confirmed=a=="confirm"))[0],200)
        self.assertEqual(send("export", template="../state")[0],409)
        status, body = send("export", template="agentic-systems")
        self.assertEqual(status,200)
        self.assertNotIn(str(self.path).encode(), body)
        entry=json.loads(body)["downloads"][0]
        self.assertEqual(entry["name"],"selection.tex")
        self.assertTrue(base64.b64decode(entry["data"]).startswith(b"\\SelectedEntry"))
        self.assertFalse(self.store.view(key)["job"]["application"])

    def test_public_snapshot_matches_reviewed_text(self):
        original = catalogue()
        with patch("portfolio.STANDALONE", True):
            self.assertEqual(original, catalogue())
            for c in catalogue().values():
                if c.get("bullet"):
                    self.assertTrue(resume_base(c,"engineering")["before"])
                    self.assertFalse(resume_base(c,"product")["before"])
            revoked = self.path / "changed.json"
            revoked.write_text(SNAPSHOT.read_text().replace("Neo4j", "other"))
            with patch("portfolio.SNAPSHOT",revoked):
                self.assertNotIn("corning",catalogue())
