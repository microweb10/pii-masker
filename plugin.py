import json
import os
import re
import uuid
from datetime import datetime

try:
    import requests
except ImportError:  # pragma: no cover - requests is a declared dependency
    requests = None


class PiiMaskerError(Exception):
    """Error raised when the PII masker fails."""


def register(ctx):
    """Plugin entry point. Registers hooks and middleware with Hermes."""
    ctx.register_middleware("llm_request", on_llm_request)
    ctx.register_hook("transform_llm_output", on_transform_llm_output)


def _env(key, default):
    """Reads an environment variable with a default value."""
    return os.environ.get(key, default)


DEFAULT_PROMPT = """You are a privacy assistant. Detect sensitive data (names, surnames, email addresses, phone numbers, physical addresses, DNI/NIE, credit card numbers, invoice numbers, invoice amounts, and any other data you consider sensitive to send over the Internet) in the following text and replace them with numbered English placeholders without using any symbols to contain them (e.g. name1, name2, identification1, phonenumber1).
Return a JSON containing:
- the original text
- the masked text
- all key/value combinations for easy future reference.
The JSON format will be:
{
  "original": value,
  "masked": value,
  "mapping": {
    "key1": "value1",
    ...
    "key10": "value10"
  }
}

Text:
{content}"""


def _ollama_call(model, url, prompt, timeout=300):
    """Calls local Ollama and returns the raw response text."""
    if requests is None:
        raise PiiMaskerError("The 'requests' library is not installed.")
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "stream": False,
    }
    try:
        resp = requests.post(f"{url}/v1/chat/completions", json=payload, timeout=timeout)
        resp.raise_for_status()
    except requests.exceptions.RequestException as exc:
        raise PiiMaskerError(f"Could not connect to Ollama: {exc}") from exc
    data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


def _parse_mask_json(raw):
    """Tolerant parsing of the JSON returned by Ollama (same as the Rails app)."""
    if not raw or not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        cleaned = re.sub(r"^\s*```(?:json)?\s*", "", raw.strip())
        cleaned = re.sub(r"\s*```\s*$", "", cleaned)
        cleaned = re.sub(r"^[^{]*", "", cleaned)
        cleaned = re.sub(r"[^}]*$", "", cleaned)
        cleaned = re.sub(r"([a-zA-Z_][a-zA-Z0-9_]*):", r'"\1":', cleaned)
        try:
            return json.loads(cleaned)
        except (json.JSONDecodeError, ValueError):
            return {}


def _save_mapping(mapping, mapping_dir):
    """Saves the mapping to a JSON file on disk and returns the path."""
    os.makedirs(mapping_dir, exist_ok=True)
    filename = f"pii_mapping_{int(datetime.now().timestamp())}_{uuid.uuid4().hex[:4]}.json"
    path = os.path.join(mapping_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False)
    return path


def _mask_text(content, model, url, mapping_dir):
    """Masks PII in a text using local Ollama."""
    prompt = DEFAULT_PROMPT.replace("{content}", content)
    raw = _ollama_call(model, url, prompt)
    parsed = _parse_mask_json(raw)
    original = parsed.get("original", content)
    masked = parsed.get("masked", content)
    mapping = parsed.get("mapping", {})
    pii_file_path = None
    if mapping:
        pii_file_path = _save_mapping(mapping, mapping_dir)
    return original, masked, mapping, pii_file_path


def _build_privacy_note(pii_file_path):
    """Builds the privacy note added to the masked message."""
    return (
        f"\n\n[Privacy note: this message contains sensitive data masked "
        f"with aliases (name1, name2, ...). The real values for each alias "
        f"are in the JSON file {pii_file_path}. "
        f"If you need the real value of an alias to respond, read it from "
        f"that file and use it directly in your response.]"
    )


def on_llm_request(**kwargs):
    """Middleware: intercepts the request to the provider and masks PII in user messages."""
    request = dict(kwargs.get("request", {}))
    model = _env("PII_MASKER_OLLAMA_MODEL", "qwen3.6:35b-a3b")
    url = _env("PII_MASKER_OLLAMA_URL", "http://127.0.0.1:11434")
    mapping_dir = _env("PII_MASKER_MAPPING_DIR", os.path.expanduser("~/.hermes/plugins/pii-masker/mapping/"))
    fail_closed = _env("PII_MASKER_FAIL_CLOSED", "true").lower() == "true"

    messages = request.get("messages", [])
    if not messages:
        return None

    new_messages = []
    any_masked = False
    for msg in messages:
        role = msg.get("role", "")
        content = msg.get("content", "")
        if role == "user" and content and "[Privacy note:" not in content:
            try:
                _original, masked, mapping, pii_file_path = _mask_text(
                    content, model, url, mapping_dir
                )
                if mapping:
                    any_masked = True
                    msg = dict(msg)
                    msg["content"] = masked + _build_privacy_note(pii_file_path)
            except PiiMaskerError as exc:
                if fail_closed:
                    return {
                        "request": {
                            **request,
                            "messages": [
                                {
                                    "role": "assistant",
                                    "content": (
                                        "[Privacy error] Could not connect to the sensitive data "
                                        f"detection service: {exc}"
                                    ),
                                }
                            ],
                        }
                    }
                # fail-open: leave the message as is
        new_messages.append(msg)

    if not any_masked:
        return None

    return {"request": {**request, "messages": new_messages}}


def _load_all_mappings(mapping_dir):
    """Loads and merges all JSON mapping files into a single dict."""
    merged = {}
    if not os.path.isdir(mapping_dir):
        return merged
    for filename in sorted(os.listdir(mapping_dir)):
        if not filename.endswith(".json"):
            continue
        filepath = os.path.join(mapping_dir, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                merged.update(data)
        except (OSError, json.JSONDecodeError):
            continue
    return merged


def _rehydrate_text(text, mapping_dir):
    """Replaces aliases with their real values in a text."""
    if not text:
        return text
    mapping = _load_all_mappings(mapping_dir)
    if not mapping:
        return text
    # Sort keys by descending length to avoid name1 matching inside name10,
    # phonenumber1 inside phonenumber10, etc.
    ordered_keys = sorted(mapping.keys(), key=len, reverse=True)
    for key in ordered_keys:
        value = mapping[key]
        # Use word boundary to replace only the whole alias word
        pattern = r"\b" + re.escape(key) + r"\b"
        text = re.sub(pattern, value, text)
    return text


def on_transform_llm_output(**kwargs):
    """Hook: rehydrates aliases in the final response before showing it to the user.

    Reads all mapping files from the configured directory and replaces
    aliases (name1, email1, ...) with their real values in the model's
    response text.
    """
    response = kwargs.get("response", "")
    if not response:
        return response
    mapping_dir = _env(
        "PII_MASKER_MAPPING_DIR",
        os.path.expanduser("~/.hermes/plugins/pii-masker/mapping/"),
    )
    return _rehydrate_text(response, mapping_dir)
