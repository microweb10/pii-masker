# pii-masker — Local PII masking plugin for Hermes Agent

**Automatically mask sensitive data (PII) in Hermes Agent messages using a local Ollama model**, before they reach the language model.

## What it does

`pii-masker` intercepts user messages before they are sent to the cloud model (OpenRouter, etc.), detects sensitive data with a local Ollama model, replaces them with stable aliases (name1, email1, phonenumber1, identification1, etc.), and saves the alias → real value mapping to a JSON file on disk. The message sent to the model contains only the aliases plus a privacy note indicating where the mapping file is for possible rehydration.

When the model responds, the plugin reads the mapping files and replaces aliases with their real values before showing the response to the user.

### Example

**User writes:**
```
Call María García to her phone number 612345678 or 612345679. You can also email her to maria@empresa.com. Her ID is 12345678Z.
```

**The model receives (masked):**
```
Call name1 to her phone number phonenumber1 or phonenumber2. You can also send an email to her to email1. Her ID is identification1.

[Privacy note: this message contains sensitive data masked with aliases (name1, name2, ...). The real values for each alias are in the JSON file /home/julian/.hermes/plugins/pii-masker/mapping/pii_mapping_1234567890_abcd1234.json. If you need the real value of an alias to respond, read it from that file and use it directly in your response.]
```

## Features

- ✅ **Local detection with Ollama**: uses an Ollama model you choose (default `qwen3.6:35b-a3b`). Nothing leaves your machine for PII detection.
- ✅ **Stable aliases**: name1, email1, phonenumber1, identification1, etc. No symbols containing them.
- ✅ **Mapping on disk**: JSON files with alias → real value, saved to a configurable directory.
- ✅ **Automatic rehydration**: the `transform_llm_output` hook replaces aliases with real values in the response before showing it to the user.
- ✅ **Privacy note**: the message sent to the model includes a note with the path to the mapping file.
- ✅ **Fail-closed by default**: if Ollama is not reachable, the turn is blocked with an error message. Configurable to fail-open.
- ✅ **Everything configurable via environment variables**: model, Ollama URL, mapping directory, fail policy.
- ✅ **No external app**: all masking happens inside the Hermes plugin.
- ✅ **Customizable prompt**: edit `DEFAULT_PROMPT` in `plugin.py` to adjust which entities to detect.

## Entities detected by default

The included prompt detects: names, surnames, email addresses, phone numbers, physical addresses, DNI/NIE, credit card numbers, invoice numbers, invoice amounts, and any other data the model considers sensitive to send over the Internet.

## Installation

### Option 1: From GitHub (recommended)

```bash
# Clone the repository
git clone https://github.com/microweb10/pii-masker.git

# Copy to Hermes plugins directory
cp -r pii-masker ~/.hermes/plugins/pii-masker

# Verify the plugin is valid
hermes plugins doctor ~/.hermes/plugins/pii-masker --ci

# Enable the plugin
hermes plugins enable pii-masker
```

### Option 2: Local copy

```bash
cp -r /path/to/plugin/pii-masker ~/.hermes/plugins/pii-masker
hermes plugins doctor ~/.hermes/plugins/pii-masker --ci
hermes plugins enable pii-masker
```

### Option 3: Symlink (development)

```bash
ln -s $(pwd)/pii-masker ~/.hermes/plugins/pii-masker
hermes plugins doctor ~/.hermes/plugins/pii-masker --ci
hermes plugins enable pii-masker
```

## Configuration

All configuration is done via environment variables. Export the ones you want to override before starting Hermes:

| Variable | Default | Description |
|----------|---------|-------------|
| `PII_MASKER_OLLAMA_MODEL` | `qwen3.6:35b-a3b` | Ollama model used to detect PII |
| `PII_MASKER_OLLAMA_URL` | `http://127.0.0.1:11434` | Local Ollama URL |
| `PII_MASKER_MAPPING_DIR` | `~/.hermes/plugins/pii-masker/mapping/` | Directory where JSON mapping files are saved |
| `PII_MASKER_FAIL_CLOSED` | `true` | `true` = block the turn if Ollama fails; `false` = send without masking |

Example:

```bash
export PII_MASKER_OLLAMA_MODEL="qwen2.5-coder:7b"
export PII_MASKER_MAPPING_DIR="/home/user/.hermes/plugins/pii-masker/mapping/"
export PII_MASKER_FAIL_CLOSED="false"
hermes start
```

## Plugin structure

```
~/.hermes/plugins/pii-masker/
├── plugin.yaml      # Manifest: name, version, hooks, middleware, env vars
├── __init__.py      # Entry point: exports register(ctx)
├── plugin.py        # Full logic (middleware + rehydration hook)
├── requirements.txt # Python dependencies (requests)
├── README.md        # This file
└── tests/
    └── test_masker.py  # Unit tests
```

## How it works

1. **Middleware `llm_request`**: intercepts the request to the provider before sending it to the model.
2. **Detection**: for each unmasked user message, calls local Ollama with the configured prompt.
3. **Masking**: if Ollama detects sensitive data, it replaces it with stable aliases and saves the mapping to a JSON file in `PII_MASKER_MAPPING_DIR`.
4. **Sending to model**: the message sent contains only aliases plus a privacy note with the path to the mapping file.
5. **Hook `transform_llm_output`**: upon receiving the model's response, reads all mapping files and replaces aliases with their real values before showing the response to the user.
6. **Failure policy**: if Ollama is not available and `PII_MASKER_FAIL_CLOSED=true`, the turn is blocked with a clear error message. If `false`, the message is sent unmasked.

## Security

- **Fail-closed by default**: if the masker fails, the message does not reach the model unmasked.
- **Local mapping**: real values never leave your machine. They are saved to JSON files under your control.
- **No hardcoded credentials**: all configuration goes through environment variables.

## Development and tests

The plugin includes unit tests covering Ollama JSON parsing, mapping loading and merging, alias rehydration, and the `transform_llm_output` hook behavior.

```bash
# Run tests
cd ~/.hermes/plugins/pii-masker
PYTHONPATH=. python tests/test_masker.py

# Check syntax
python -m py_compile plugin.py

# Verify the plugin is valid for Hermes
hermes plugins doctor ~/.hermes/plugins/pii-masker --ci
# or with validation:
hermes plugins validate ~/.hermes/plugins/pii-masker --install-deps
```

## Customization

Edit `DEFAULT_PROMPT` in `plugin.py` to adjust which entities to detect, the alias format, or the prompt language. The Ollama model is chosen with `PII_MASKER_OLLAMA_MODEL`.

## Publishing to the Hermes Plugin Catalog

This plugin can be submitted to the official Hermes Plugin Catalog so users can install it with `hermes plugins install pii-masker`. The catalog is a human-reviewed directory in the `NousResearch/hermes-agent` repository. See the [catalog submission guide](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins/catalog-submission) for requirements.

## License

MIT

---

Developed for [Hermes Agent](https://hermes-agent.nousresearch.com/) v1.0.0.
