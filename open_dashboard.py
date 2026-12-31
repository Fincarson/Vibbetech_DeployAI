"""Open the optional offline dashboard: python open_dashboard.py."""
import base64
import argparse
import hashlib
import http.server
import json
import mimetypes
import os
import re
import threading
import urllib.parse
import webbrowser
from pathlib import Path
import secrets
import sqlite3
import subprocess

from analysis_bridge import AnalysisBridge
from campaign_bridge import Bridge
from case_paths import REPO_ROOT

ROOT = Path(__file__).resolve().parent / "frontend" / "dist"


def configure_hosted(server, origin, token):
    url = urllib.parse.urlsplit(origin)
    if url.scheme != "https" or not url.hostname or url.username or url.password or origin != "https://" + url.netloc or not re.fullmatch(r"[A-Za-z0-9_-]{43,}", token):
        raise ValueError("Hosting requires an exact HTTPS origin and a random proxy token of at least 43 characters.")
    server.public_origin, server.proxy_token = origin, token


class Dashboard(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def allowed(self):
        expected_host = urllib.parse.urlsplit(self.origin()).netloc
        if self.headers.get("Host") != expected_host:
            self.send_error(403)
            return False
        if hasattr(self.server, "proxy_token") and not secrets.compare_digest(self.headers.get("X-Engine-Proxy", "").encode(), self.server.proxy_token.encode()):
            self.send_error(403)
            return False
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.send_error(403)
            return False
        return True

    def origin(self):
        return getattr(self.server, "public_origin", "http://127.0.0.1:%d" % self.server.server_port)

    def json(self, value, status=200):
        body = json.dumps(value, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        bridge = getattr(self.server, "bridge", None)
        return bridge is not None and secrets.compare_digest(self.headers.get("X-Campaign-Token", "").encode(), bridge.token.encode())

    def do_POST(self):
        if not self.allowed():
            return
        if self.headers.get("Origin") != self.origin() or not self.authorized():
            self.send_error(403)
            return
        analysis = getattr(self.server, "analysis", None)
        campaign = self.path == "/api/engine/brief"
        if not campaign and (analysis is None or self.path not in ("/api/analysis/notes", "/api/analysis/reset-notes", "/api/analysis/refresh", "/api/analysis/label-note")):
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            limit = {"/api/analysis/notes": 24 * 1024 * 1024, "/api/analysis/label-note": 1024 * 1024}.get(self.path, 4096)
            if not 0 < size <= limit or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Type") != "application/json":
                self.json({"error": "Send a JSON request within the size limit."}, 400)
                return
            values = json.loads(self.rfile.read(size))
            if campaign:
                result = self.server.bridge.run(values)
            elif self.path == "/api/analysis/notes":
                result = analysis.save_notes(values)
            elif self.path == "/api/analysis/label-note":
                result = analysis.label_note(values)
            else:
                if values != {}:
                    raise ValueError("Send an empty object for a reset or rebuild.")
                result = analysis.reset_notes() if self.path == "/api/analysis/reset-notes" else analysis.rebuild()
            self.json(result, 422 if "error" in result else 200)
        except (ValueError, UnicodeError) as exc:
            self.json({"error": str(exc)}, 400)
        except ImportError:
            self.json({"error": "Install the Python app dependencies before using live AI."}, 503)
        except (subprocess.SubprocessError, OSError, sqlite3.Error):
            message = ("The local engine could not finish. Check the setup and private engine logs. A reservation may remain; inspect the packs before retrying."
                       if campaign else "The local analysis could not finish. Check the case inputs and access to Output/refresh.")
            self.json({"error": message}, 500)

    def do_GET(self):
        if not self.allowed():
            return
        bridge = getattr(self.server, "bridge", None)
        analysis = getattr(self.server, "analysis", None)
        local_notes = analysis is not None and (analysis.data / "support_tickets.csv").is_file()
        if analysis is not None and self.path == "/api/analysis/status":
            self.json({"ready": analysis.ready(), "token": bridge.token, "localNotes": local_notes,
                       "deepseekReady": bool(os.environ.get("DEEPSEEK_API_KEY", "").strip()),
                       "openrouterReady": bool(os.environ.get("OPENROUTER_API_KEY", "").strip())})
            return
        if analysis is not None and self.path == "/api/analysis/notes":
            if not self.authorized():
                self.send_error(403)
                return
            try:
                self.json(analysis.notes())
            except sqlite3.Error:
                self.json({"error": "The saved SQLite notes could not be loaded."}, 500)
            return
        if analysis is not None and self.path == "/api/analysis/demo-labels":
            if not self.authorized():
                self.send_error(403)
                return
            try:
                self.json(analysis.demo_labels())
            except (OSError, ValueError, ImportError):
                self.json({"error": "The saved demo labels could not be loaded."}, 422)
            return
        if self.path == "/api/engine/status":
            status = bridge.status() if bridge else {"ready": False, "message": "Open the combined app with Python."}
            status["localNotes"] = local_notes
            self.json(status)
            return
        if self.path == "/api/local/support-notes":
            if analysis is None or not self.authorized():
                self.send_error(403)
                return
            from dashboard_notes import load_notes

            try:
                self.json(load_notes(analysis.data, bridge.ai, use_engine=bridge.status()["ready"]))
            except (OSError, ValueError, ImportError):
                self.json({"error": "Could not open the local support notes."}, 422)
            return
        if self.path.startswith("/api/engine/files/"):
            if not self.authorized():
                self.send_error(403)
                return
            path = self.server.bridge.files.get(self.path.removeprefix("/api/engine/files/"))
            if path is None or not path.is_file():
                self.send_error(404)
                return
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % path.name)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        path = (ROOT / urllib.parse.unquote(urllib.parse.urlsplit(self.path).path).lstrip("/")).resolve()
        if path == ROOT:
            path /= "index.html"
        if not path.is_relative_to(ROOT) or not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        # Permit the bundled theme script and requests to this local server only.
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        theme = html.split("<script>", 1)[1].split("</script>", 1)[0]
        digest = base64.b64encode(hashlib.sha256(theme.encode()).digest()).decode()
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'sha256-%s'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'" % digest)
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, help="Private case Data folder")
    parser.add_argument("--ai", type=Path, help="Private saved AI outputs folder")
    parser.add_argument("--hosted", action="store_true", help="Private backend behind the supplied authenticated HTTPS proxy")
    parser.add_argument("--state", type=Path, help="Private persistent engine output folder")
    args = parser.parse_args()
    if not (ROOT / "index.html").is_file():
        raise SystemExit("Download the built offline dashboard, or build frontend/ first.")
    token = None
    if args.hosted:
        try:
            token = Path(os.environ["ENGINE_PROXY_TOKEN_FILE"]).read_text().strip()
            configure_hosted(type("Settings", (), {})(), os.environ["ENGINE_PUBLIC_ORIGIN"], token)
        except (KeyError, OSError, ValueError) as exc:
            raise SystemExit("Hosted setup is incomplete. Use the supplied deployment guide.") from exc
    address = ("0.0.0.0", 8000) if args.hosted else ("127.0.0.1", 0)
    with http.server.ThreadingHTTPServer(address, Dashboard) as server:
        if args.hosted:
            configure_hosted(server, os.environ["ENGINE_PUBLIC_ORIGIN"], token)
        server.bridge = Bridge(args.data, args.ai, args.state)
        if not args.hosted:
            checkout_data = REPO_ROOT / "campaign_engine/handin/2_code/Data"
            if args.data is None and not server.bridge.data.is_dir() and checkout_data.is_dir():
                server.bridge.data = checkout_data
            server.analysis = AnalysisBridge(server.bridge.data)
        url = "http://127.0.0.1:%d" % server.server_port
        print("Campaign app: " + (server.public_origin if args.hosted else url))
        if not args.hosted:
            print(f"Campaign outputs: {server.bridge.state / 'campaign_packs'}")
            threading.Timer(0.3, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
