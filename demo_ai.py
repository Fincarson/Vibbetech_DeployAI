"""Live AI for fictional preview inputs."""
import json
import os
import re
from functools import partial
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pandas as pd

from formosa import config
from formosa.ai import llm
from formosa.ai.codebook import Codebook
from formosa.ai.live import label_one
from formosa.ai.outputs import STATUS_VALID
from formosa.cleaning.notes import scan_flags
from formosa.core.errors import InputError
from formosa.core.hashing import sha256_text


def call_openrouter(system_text, user_text, cfg, *, key):
    model = cfg["llm"]["model"]
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system_text}, {"role": "user", "content": user_text}],
        "max_tokens": cfg["llm"]["max_tokens"],
        "response_format": {"type": "json_object"},
        "reasoning": {"enabled": False},
    }
    request = Request("https://openrouter.ai/api/v1/chat/completions", json.dumps(body).encode(),
                      {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=cfg["llm"]["timeout_seconds"]) as response:
            payload = json.loads(response.read(262144))
        text = payload["choices"][0]["message"]["content"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("empty model response")
        usage = payload.get("usage") or {}
        return llm.Reply(text, payload.get("model") or model, int(usage.get("prompt_tokens") or 0),
                         int(usage.get("completion_tokens") or 0))
    except HTTPError as exc:
        raise llm.LLMCallFailed("OpenRouter could not complete the request.", f"openrouter_{exc.code}") from None
    except (URLError, OSError, ValueError, KeyError, IndexError, TypeError):
        raise llm.LLMCallFailed("OpenRouter did not return usable wording.", "openrouter_response") from None


def model_setup(credential, connection=None):
    cfg = config.load_settings()
    cfg["llm"]["timeout_seconds"] = 22
    if connection is not None:
        if not isinstance(connection, dict) or set(connection) != {"key", "model"}:
            raise InputError("Choose an OpenRouter key and model in Connectors.")
        key, model = connection["key"], connection["model"]
        if not isinstance(key, str) or not re.fullmatch(r"sk-or-v1-[A-Za-z0-9]{32,128}", key):
            raise InputError("Enter a valid OpenRouter key in Connectors.")
        if not isinstance(model, str) or len(model) > 120 or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._:-]*", model):
            raise InputError("Enter an OpenRouter model ID in Connectors.")
        cfg["llm"]["model"] = model
        return cfg, partial(call_openrouter, key=key)
    if key := os.environ.get("OPENROUTER_API_KEY", "").strip():
        cfg["llm"]["model"] = os.environ.get("FORMOSA_OPENROUTER_MODEL") or "deepseek/deepseek-v4.1-flash-1017"
        return cfg, partial(call_openrouter, key=key)
    if llm.key_available(cfg):
        return cfg, llm.call_messages
    cfg["llm"].update(endpoint="https://ai-gateway.vercel.sh/v1/messages", model="anthropic/claude-haiku-5.5",
                      temperature=None)
    return cfg, partial(llm.call_messages, bearer=credential)


def demo_text_allowed(value):
    return not scan_flags(pd.Series([value])).iloc[0]


def label_demo_note(note, credential, connection=None):
    cfg, call = model_setup(credential, connection)
    cfg["llm"]["max_tokens"] = 600
    def classify(system, text, settings):
        return call(system + "\n\nUse a leave signal only for current intent about the customer's Formosa service. "
                    "A complaint alone, a withdrawn threat, or cancelling a different product is not a leave signal. "
                    "Include conditions or negations in the supporting quote.", text, settings)

    result = label_one(note, sha256_text(note), cfg, Codebook(cfg["ai"]["note_prompt_version"]), classify)
    return result.record if result is not None and result.status == STATUS_VALID else None
