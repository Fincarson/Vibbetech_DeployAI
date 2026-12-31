import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from campaign_bridge import Bridge

import open_dashboard as dashboard
from types import SimpleNamespace


class OfflineDashboard(unittest.TestCase):
    def test_server_only_serves_bundled_assets_and_blocks_external_connections(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "index.html").write_text("<script>console.log('theme')</script><p>Dashboard</p>")
            (root / "private-link").symlink_to(Path(folder).parent / "secret")
            with patch.object(dashboard, "ROOT", root), dashboard.http.server.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Dashboard) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    c = http.client.HTTPConnection("127.0.0.1", server.server_port)
                    c.request("GET", "/")
                    r = c.getresponse()
                    self.assertEqual(r.status, 200)
                    self.assertIn("connect-src 'self'", r.getheader("Content-Security-Policy"))
                    r.read()
                    for path in ("/%2e%2e/secret", "/private-link", "/missing", "/.portfolio.sqlite3"):
                        c.request("GET", path)
                        r = c.getresponse()
                        self.assertEqual(r.status, 404)
                        r.read()
                    c.request("GET", "/", headers={"Host": "attacker.example"})
                    r = c.getresponse()
                    self.assertEqual(r.status, 403)
                    r.read()
                    c.request("POST", "/", body="untrusted")
                    r = c.getresponse()
                    self.assertEqual(r.status, 403)
                    r.read()
                    server.bridge = Bridge(state=root / "state")
                    token = server.bridge.token
                    origin = "http://127.0.0.1:%d" % server.server_port
                    c.request("GET", "/api/engine/status")
                    r = c.getresponse()
                    self.assertEqual(json.loads(r.read())["token"], token)
                    headers = {"Content-Type": "application/json", "Origin": origin, "X-Campaign-Token": token}
                    with patch.object(server.bridge, "run", return_value={"files": [], "verdict": "blocked"}) as run:
                        for changes in ({"Origin": "https://attacker.example"}, {"X-Campaign-Token": "wrong"}):
                            c.request("POST", "/api/engine/brief", body="{}", headers={**headers, **changes})
                            r = c.getresponse()
                            self.assertEqual(r.status, 403)
                            r.read()
                        run.assert_not_called()
                        c.request("POST", "/api/engine/brief", body="{}", headers=headers)
                        r = c.getresponse()
                        self.assertEqual(r.status, 200)
                        self.assertEqual(json.loads(r.read())["verdict"], "blocked")
                        run.assert_called_once_with({})
                        c.request("POST", "/api/engine/brief", body="x" * 4097, headers=headers)
                        r = c.getresponse()
                        self.assertEqual(r.status, 400)
                        r.read()
                        self.assertEqual(run.call_count, 1)
                    c.close()
                finally:
                    server.shutdown()
                    thread.join()


class HostedDashboard(unittest.TestCase):
    def test_hosted_mode_rejects_insecure_or_incomplete_setup(self):
        for origin, token in (("http://campaign.example", "x" * 43), ("https://campaign.example/path", "x" * 43), ("https://campaign.example", "short")):
            with self.assertRaises(ValueError):
                dashboard.configure_hosted(SimpleNamespace(), origin, token)

    def test_hosted_requests_require_gateway_origin_and_session_token(self):
        with dashboard.http.server.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Dashboard) as server:
            dashboard.configure_hosted(server, "https://campaign.example", "x" * 43)
            server.bridge = Bridge()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                c = http.client.HTTPConnection("127.0.0.1", server.server_port)
                base = {"Host": "campaign.example", "X-Engine-Proxy": "x" * 43}
                for headers in ({"Host": "campaign.example"}, {**base, "Host": "wrong.example"}):
                    c.request("GET", "/api/engine/status", headers=headers)
                    r = c.getresponse()
                    self.assertEqual(r.status, 403)
                    r.read()
                c.request("GET", "/api/engine/status", headers=base)
                r = c.getresponse()
                self.assertEqual(r.status, 200)
                token = json.loads(r.read())["token"]
                with patch.object(server.bridge, "run", return_value={"files": []}) as run:
                    headers = {**base, "Origin": "https://campaign.example", "X-Campaign-Token": token, "Content-Type": "application/json"}
                    c.request("POST", "/api/engine/brief", body="{}", headers={**headers, "Origin": "https://evil.example"})
                    r = c.getresponse()
                    self.assertEqual(r.status, 403)
                    r.read()
                    run.assert_not_called()
                    c.request("POST", "/api/engine/brief", body="{}", headers=headers)
                    r = c.getresponse()
                    self.assertEqual(r.status, 200)
                    r.read()
                    run.assert_called_once_with({})
                c.close()
            finally:
                server.shutdown()
                thread.join()
