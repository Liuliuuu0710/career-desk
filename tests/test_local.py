import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

import server


class LocalAPI(TestCase):
    def setUp(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        self.host = "127.0.0.1:" + str(httpd.server_port)
        mocked = patch.object(server, "HOST", self.host)
        mocked.start()
        self.addCleanup(mocked.stop)
        Thread(
            target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        ).start()
        self.conn = HTTPConnection(self.host, timeout=2)
        self.addCleanup(self.conn.close)

    def test_host(self):
        self.conn.request("GET", "/state", headers={"Host": "untrusted.invalid"})
        self.assertEqual(self.conn.getresponse().status, 403)

    def test_cross_origin(self):
        self.conn.request(
            "POST",
            "/action",
            json.dumps({"op": "backup"}),
            {"Content-Type": "application/json", "Origin": "https://untrusted.invalid"},
        )
        self.assertEqual(self.conn.getresponse().status, 403)

    def test_assets(self):
        self.conn.request("GET", "/")
        response = self.conn.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        self.assertIn(b"/app.js", response.read())
