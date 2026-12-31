"""Password-protected, stateless campaign demo for the Vercel preview."""
import base64
import hmac
import json
import logging
import os
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "campaign_engine/handin/2_code")]

from campaign_bridge import validate_brief


class handler(BaseHTTPRequestHandler):
    def respond(self, status, payload):
        body = json.dumps(payload, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        password = os.environ.get("CAMPAIGN_PREVIEW_PASSWORD")
        if not password:
            self.respond(503, {"error": "Preview access is not configured."})
            return False
        expected = b"Basic " + base64.b64encode(("team:" + password).encode())
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), expected):
            self.respond(401, {"error": "Sign in to the team preview first."})
            return False
        return True

    def gateway_credential(self):
        return (self.headers.get("x-vercel-oidc-token") or os.environ.get("VERCEL_OIDC_TOKEN", "")).strip()

    def model_configured(self):
        return bool(self.gateway_credential() or any(os.environ.get(key, "").strip()
                    for key in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY")))

    def do_GET(self):
        if self.authorized():
            self.respond(200, {"ready": True, "token": "demo", "savedAI": False,
                               "aiAvailable": self.model_configured(),
                               "aiProvider": "DeepSeek via OpenRouter" if os.environ.get("OPENROUTER_API_KEY", "").strip() else "",
                               "message": "The online engine is ready. Use a made-up brief."})

    def do_POST(self):
        if not self.authorized():
            return
        host = self.headers.get("Host")
        if not host or self.headers.get("Origin") != f"https://{host}" or self.headers.get("X-Campaign-Token") != "demo":
            self.respond(403, {"error": "Open the demo form on this preview."})
            return
        if self.headers.get_content_type() != "application/json":
            self.respond(415, {"error": "Send demo inputs as JSON."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 0 < size <= 8192:
            self.respond(413, {"error": "Keep the demo input under 8 KB."})
            return

        from demo_ai import demo_text_allowed, label_demo_note, model_setup
        from demo_campaign import CHANNELS, generate_demo
        from formosa.ai.llm import LLMCallFailed
        from formosa.core.errors import InputError

        try:
            values = json.loads(self.rfile.read(size))
            if isinstance(values, dict) and "note" in values and set(values) <= {"note", "connection"}:
                note = values["note"]
                if not isinstance(note, str) or not 1 <= len(note.strip()) <= 600 or not demo_text_allowed(note):
                    raise InputError("Use a fictional note under 600 characters with no contact details or links.")
                credential = self.gateway_credential()
                connection = values.get("connection")
                if connection is None and not self.model_configured():
                    self.respond(503, {"error": "Live AI is unavailable in this preview."})
                    return
                record = label_demo_note(note.strip(), credential, connection)
                self.respond(200, {"record": record})
                return

            options = values if isinstance(values, dict) and "brief" in values else {"brief": values, "ai": False}
            if set(options) - {"brief", "ai", "noteLabel", "noteLabels", "connection"} or not isinstance(options.get("ai"), bool):
                raise InputError("Choose whether to draft with AI.")
            brief = options["brief"]
            validate_brief(brief)
            if len(brief["brief_id"]) > 95 or CHANNELS.get(brief["objective"]) != brief["channel"]:
                raise InputError("Use a short demo ID and choose the demo channel for this goal.")
            cfg, call = None, None
            if options["ai"]:
                if not demo_text_allowed(brief["single_minded_idea"]):
                    raise InputError("Use a made-up campaign idea with no contact details or links.")
                credential = self.gateway_credential()
                connection = options.get("connection")
                if connection is None and not self.model_configured():
                    self.respond(503, {"error": "Live AI is unavailable in this preview."})
                    return
                cfg, call = model_setup(credential, connection)
            with TemporaryDirectory(prefix="vibbetech-demo-") as folder:
                result = generate_demo(brief, Path(folder), cfg, call, options.get("noteLabel"), options.get("noteLabels", []))
        except (ValueError, UnicodeError):
            self.respond(400, {"error": "Fill in the demo form fields."})
            return
        except InputError as exc:
            self.respond(422, {"error": str(exc)})
            return
        except LLMCallFailed as exc:
            if exc.provider_code in ("openrouter_401", "openrouter_403"):
                message = "OpenRouter refused access. Check the API key and its permissions."
            elif exc.provider_code == "openrouter_402":
                message = "OpenRouter needs credits to run this draft."
            elif exc.provider_code == "openrouter_429":
                message = "OpenRouter is rate-limiting requests. Try again shortly."
            elif exc.provider_code.startswith("openrouter_"):
                message = "DeepSeek did not return a usable result. Try again or create a campaign with template wording."
            elif exc.provider_code == "customer_verification_required":
                message = "Vercel AI Gateway needs account verification. Verify the team payment method in Vercel to enable live AI."
            elif exc.provider_code == "insufficient_funds":
                message = "The team’s AI Gateway credits are exhausted."
            else:
                message = "The model request failed. Check the preview’s AI access and try again."
            self.respond(503, {"error": message})
            return
        except Exception:
            logging.exception("Demo request failed")
            self.respond(500, {"error": "The demo could not finish this request."})
            return
        self.respond(200, result)
