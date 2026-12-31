"""The only module that can call an LLM. Standard library only (urllib, json); the key comes from the environment.

key_available(cfg) -> bool: the [llm] key_env_var is set and not blank.
call_messages(system_text, user_text, cfg, timeout=None) -> Reply(text, model, input_tokens, output_tokens):
    one POST to the [llm] endpoint (the Anthropic Messages API) with the headers x-api-key (from the
    environment), anthropic-version and content-type, the system text, one user message, max_tokens and
    temperature from [llm]. Never logs, prints or saves the key, the headers or the raw HTTP. A missing key
    raises LLMNotConfigured with a plain-English message; an HTTP or network problem raises LLMCallFailed with
    the status and the reason (no key material).
Nothing in the pipeline's run path imports this module: tests/test_live_mocked.py checks that.
"""
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from formosa.core.errors import FormosaError


class LLMNotConfigured(FormosaError):
    exit_code = 2


class LLMCallFailed(FormosaError):
    exit_code = 2

    def __init__(self, message, provider_code=""):
        super().__init__(message)
        self.provider_code = provider_code


@dataclass
class Reply:
    text: str
    model: str
    input_tokens: int
    output_tokens: int


def key_available(cfg: dict) -> bool:
    return bool(os.environ.get(cfg["llm"]["key_env_var"], "").strip())


def build_request(system_text: str, user_text: str, cfg: dict) -> dict:
    """The JSON body (no key inside); kept apart so a test can check it without any network."""
    llm = cfg["llm"]
    body = {"model": llm["model"], "max_tokens": int(llm["max_tokens"]), "system": system_text,
            "messages": [{"role": "user", "content": user_text}]}
    if llm.get("temperature") is not None and llm["model"] != "claude-sonnet-5-5":
        body["temperature"] = float(llm["temperature"])
    return body


def call_messages(system_text: str, user_text: str, cfg: dict, timeout=None, opener=None, *, bearer=None) -> Reply:
    llm = cfg["llm"]
    key = bearer or os.environ.get(llm["key_env_var"], "").strip()
    if not key:
        raise LLMNotConfigured("Set %s to use the live model, or run without --live to get template copy." % llm["key_env_var"])
    body = json.dumps(build_request(system_text, user_text, cfg)).encode("utf-8")
    headers = {"anthropic-version": llm["api_version"], "content-type": "application/json"}
    if bearer:
        headers["Authorization"] = "Bearer " + key
    else:
        headers["x-api-key"] = key
    req = urllib.request.Request(llm["endpoint"], data=body, headers=headers, method="POST")
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=timeout or int(llm["timeout_seconds"])) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        provider_code = ""
        if bearer and exc.fp is not None:
            try:
                details = json.loads(exc.read(8192)).get("error", {})
                provider_code = details.get("code") or details.get("type") or ""
            except (ValueError, OSError, AttributeError):
                pass
        raise LLMCallFailed("The model's API answered HTTP %s (%s). Check the key and the model id in settings.toml; nothing was saved."
                            % (exc.code, exc.reason), provider_code) from None
    except (urllib.error.URLError, OSError) as exc:
        raise LLMCallFailed("Could not reach the model's API (%s). Check the network; nothing was saved." % getattr(exc, "reason", exc)) from None
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise LLMCallFailed("The model's API returned something that is not JSON; nothing was saved.") from None
    parts = obj.get("content", []) if isinstance(obj, dict) else []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text")
    usage = obj.get("usage", {}) if isinstance(obj, dict) else {}
    return Reply(text=text, model=str(obj.get("model", "")), input_tokens=int(usage.get("input_tokens", 0) or 0), output_tokens=int(usage.get("output_tokens", 0) or 0))
