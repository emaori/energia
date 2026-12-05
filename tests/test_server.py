"""Exercise the scaffold through real HTTP requests on an ephemeral port."""

from http.client import HTTPConnection
import json
from threading import Thread
import unittest

from energia import __version__
from energia.server import create_server


class DevelopmentServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(port=0)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, path, method="GET"):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_health_returns_application_status(self):
        status, headers, body = self.request("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"status": "ok", "service": "energia", "version": __version__})
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_ui_and_assets_are_available(self):
        for path, content_type in [("/", "text/html"), ("/assets/app.js", "text/javascript"), ("/assets/styles.css", "text/css")]:
            with self.subTest(path=path):
                status, headers, body = self.request(path)
                self.assertEqual(status, 200)
                self.assertTrue(headers["Content-Type"].startswith(content_type))
                self.assertEqual(int(headers["Content-Length"]), len(body))
                self.assertTrue(body)

    def test_head_matches_get_without_response_body(self):
        for path in ["/", "/api/health"]:
            with self.subTest(path=path):
                status, headers, body = self.request(path, "HEAD")
                _, get_headers, get_body = self.request(path)
                self.assertEqual(status, 200)
                self.assertEqual(body, b"")
                self.assertEqual(headers["Content-Length"], get_headers["Content-Length"])
                self.assertEqual(int(headers["Content-Length"]), len(get_body))

    def test_only_public_routes_are_served(self):
        for path in ["/missing", "/assets/", "/.git/config", "/data/archive.sqlite", "/originals/invoice.pdf", "/../LICENSE", "/%2e%2e/LICENSE"]:
            with self.subTest(path=path):
                status, _, _ = self.request(path)
                self.assertEqual(status, 404)

    def test_query_string_does_not_change_the_resource(self):
        self.assertEqual(self.request("/?reload=1")[2], self.request("/")[2])
