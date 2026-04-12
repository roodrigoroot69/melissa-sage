"""Auto-detecting loaders for config, few-shot examples, and Jinja2 templates.

This module is the heart of melissa-sage's "bring your own format" design.
It supports YAML/JSON/TOML config files, inline lists, file paths, URLs,
and Jinja2 templates with 4 custom filters.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("melissa_sage")

_ENV_VAR_RE = re.compile(r"\$\{([^}]+)\}")

# Sentinel used to temporarily hide $${ sequences from the env-var regex.
# Two NUL bytes around a long unique string — NUL is invalid in YAML 1.2
# and does not appear in any realistic config text.
_ESCAPE_SENTINEL = "\x00MELISSA_SAGE_ESCAPED_DOLLAR_BRACE\x00"


# -----------------------------------------------------------------------------
# Environment variable resolution
# -----------------------------------------------------------------------------


def resolve_env_vars(value: str) -> str:
    """Substitute `${VAR_NAME}` tokens in a string with environment values.

    Since 0.1.1, the sequence `$${` is an escape for a literal `${`. This
    lets Jinja templates that need to emit a literal dollar sign followed
    by a Jinja expression (e.g. `$${{ price }}`) coexist with the env-var
    resolver without collision.

    Args:
        value: The string to process. Non-string values are returned as-is.

    Returns:
        The input string with every `${VAR}` replaced by `os.environ["VAR"]`
        and every `$${` unescaped to `${`.

    Raises:
        EnvironmentError: When a referenced variable is not set. The error
            message names the variable and hints at the `export` command.

    Example:
        >>> import os
        >>> os.environ["API_KEY"] = "sk-xxx"
        >>> resolve_env_vars("Bearer ${API_KEY}")
        'Bearer sk-xxx'
        >>> resolve_env_vars("Literal $${FOO}")
        'Literal ${FOO}'
    """
    if not isinstance(value, str):
        return value

    # Step 1: hide every $${ behind a sentinel so the env-var regex can't see it.
    escaped = value.replace("$${", _ESCAPE_SENTINEL)

    def _sub(match: re.Match) -> str:
        var_name = match.group(1)
        if var_name not in os.environ:
            raise EnvironmentError(
                f"Environment variable {var_name!r} not defined. "
                f"Set it with: export {var_name}=value"
            )
        return os.environ[var_name]

    # Step 2: resolve remaining ${VAR} sequences.
    resolved = _ENV_VAR_RE.sub(_sub, escaped)

    # Step 3: restore the escaped sequences as literal "${".
    return resolved.replace(_ESCAPE_SENTINEL, "${")


def _resolve_env_vars_recursive(obj: Any) -> Any:
    """Walk a nested dict/list and apply resolve_env_vars to every string."""
    if isinstance(obj, str):
        return resolve_env_vars(obj)
    if isinstance(obj, dict):
        return {k: _resolve_env_vars_recursive(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_resolve_env_vars_recursive(v) for v in obj]
    return obj


# -----------------------------------------------------------------------------
# Example loading
# -----------------------------------------------------------------------------


def load_examples(source: Any, base_dir: str | None = None) -> list[dict]:
    """Auto-detect the source type and return a list of few-shot examples.

    The loader dispatches based on the type of `source`:

    | `source` value                     | Behavior                                  |
    |------------------------------------|-------------------------------------------|
    | `None`                             | Returns `[]`                              |
    | `list[dict]`                       | Validated and returned as-is              |
    | `str` `http(s)://...`              | Fetched, parsed as JSON or YAML           |
    | `str` `.yaml` / `.yml`             | Read from disk, looks for `examples:` key |
    | `str` `.json`                      | Read from disk, looks for `examples:` key |
    | `str` `.txt`                       | Read as delimited format (see below)      |

    The TXT format uses `---` as block separators, with `USER:` and
    `ASSISTANT:` markers inside each block.

    Args:
        source: The input to interpret — see the table above.
        base_dir: Optional directory to resolve relative file paths against.
            Typically the directory of the main config file, set by
            `load_config_file`.

    Returns:
        A list of `{"user": str, "assistant": str}` dicts.

    Raises:
        TypeError: When `source` is not `None`, a list, or a string.
        ValueError: When a loaded example is missing the `user` or
            `assistant` key, or when a file path has an unsupported extension.
    """
    if source is None:
        return []

    if isinstance(source, list):
        return _validate_examples(source)

    if not isinstance(source, str):
        raise TypeError(
            f"load_examples: unsupported source type {type(source).__name__}. "
            "Expected None, list[dict], or str."
        )

    if source.startswith("http://") or source.startswith("https://"):
        raw = _fetch_url(source)
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            import yaml

            parsed = yaml.safe_load(raw)
        return _examples_from_parsed(parsed)

    path = _resolve_path(source, base_dir)
    lower = path.suffix.lower()

    if lower in (".yaml", ".yml"):
        import yaml

        with open(path, "r", encoding="utf-8") as f:
            parsed = yaml.safe_load(f)
        return _examples_from_parsed(parsed)

    if lower == ".json":
        with open(path, "r", encoding="utf-8") as f:
            parsed = json.load(f)
        return _examples_from_parsed(parsed)

    if lower == ".txt":
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
        return _parse_txt_examples(raw)

    raise ValueError(
        f"load_examples: unsupported file extension {lower!r} for {source!r}. "
        "Expected .yaml, .yml, .json, or .txt."
    )


def _examples_from_parsed(parsed: Any) -> list[dict]:
    if isinstance(parsed, dict) and "examples" in parsed:
        return _validate_examples(parsed["examples"])
    if isinstance(parsed, list):
        return _validate_examples(parsed)
    raise ValueError(
        "load_examples: expected a top-level list or a dict with an 'examples' key, "
        f"got {type(parsed).__name__}."
    )


def _validate_examples(examples: list) -> list[dict]:
    validated = []
    for i, ex in enumerate(examples):
        if not isinstance(ex, dict):
            raise ValueError(
                f"Example #{i} is not a dict (got {type(ex).__name__})."
            )
        if "user" not in ex:
            raise ValueError(f"Example #{i} is missing required key 'user'.")
        if "assistant" not in ex:
            raise ValueError(f"Example #{i} is missing required key 'assistant'.")
        validated.append(ex)
    return validated


def _parse_txt_examples(raw: str) -> list[dict]:
    """Parse the delimited TXT format.

    Format:
        ---
        USER:
        <user text>

        ASSISTANT:
        <assistant text>
        ---
    """
    blocks = [b.strip() for b in raw.split("---") if b.strip()]
    examples = []
    for block in blocks:
        if "ASSISTANT:" not in block:
            continue
        user_part, assistant_part = block.split("ASSISTANT:", 1)
        user_text = user_part.replace("USER:", "").strip()
        assistant_text = assistant_part.strip()
        if user_text and assistant_text:
            examples.append({"user": user_text, "assistant": assistant_text})
    return examples


# -----------------------------------------------------------------------------
# Template loading
# -----------------------------------------------------------------------------


def load_template(
    source: Any, base_dir: str | None = None
) -> Callable[[dict], str]:
    """Auto-detect the source type and return a template render function.

    The returned callable takes a data dict and produces a context string
    suitable for injecting into a prompt. Dispatches based on `source`:

    | `source` value                                   | Behavior                          |
    |--------------------------------------------------|-----------------------------------|
    | `None`                                           | Falls back to `json.dumps(data)`  |
    | `callable`                                       | Returned unchanged                |
    | `dict` with `content` key (since 0.1.1)          | Compiled as inline Jinja2         |
    | `str` `http(s)://...`                            | Fetched and compiled as Jinja2    |
    | `str` containing `{{` with no known extension    | Compiled as inline Jinja2         |
    | `str` `.yaml` / `.yml`                           | Loaded from disk, uses `content:` |
    | `str` `.json`                                    | Loaded from disk, uses `content:` |

    Compiled templates have four custom Jinja2 filters registered:
    `money`, `money2`, `pct`, and `num`.

    Args:
        source: The input to interpret — see the table above.
        base_dir: Optional directory for resolving relative file paths.

    Returns:
        A callable `(data: dict) -> str` that renders the template with the
        given data. Template render errors are logged and wrapped in a
        fallback string rather than raised, so `explain()` never fails due
        to a template bug.

    Raises:
        ValueError: When `source` is a dict without a `content` key, or a
            string with an unsupported file extension, or has an otherwise
            unrecognized shape.

    Example:
        >>> fn = load_template({"content": "Hello {{ name }}"})
        >>> fn({"name": "Sofía"})
        'Hello Sofía'
    """
    if source is None:
        return lambda data: json.dumps(data, ensure_ascii=False, indent=2)

    if callable(source):
        return source

    # Inline dict form: {"content": "Hello {{ name }}"}
    # Routed through the same _build_jinja_fn used by YAML/JSON file loading,
    # so behavior is identical.
    if isinstance(source, dict):
        return _build_jinja_fn(source)

    if not isinstance(source, str):
        raise ValueError(
            f"load_template: unsupported source type {type(source).__name__}. "
            "Supported forms: None, callable, dict with 'content' key, "
            "string path (.yaml/.yml/.json), inline Jinja string containing '{{', "
            "or http(s):// URL. See the README 'Section definition forms' section."
        )

    if source.startswith("http://") or source.startswith("https://"):
        raw = _fetch_url(source)
        try:
            template_def = json.loads(raw)
        except json.JSONDecodeError:
            import yaml

            template_def = yaml.safe_load(raw)
        return _build_jinja_fn(template_def)

    # Inline Jinja2 string heuristic: has {{ and no file-like extension.
    if "{{" in source and not any(
        source.endswith(ext) for ext in (".yaml", ".yml", ".json")
    ):
        return _build_jinja_fn({"content": source})

    path = _resolve_path(source, base_dir)
    lower = path.suffix.lower()

    if lower in (".yaml", ".yml"):
        import yaml

        with open(path, "r", encoding="utf-8") as f:
            template_def = yaml.safe_load(f)
        return _build_jinja_fn(template_def)

    if lower == ".json":
        with open(path, "r", encoding="utf-8") as f:
            template_def = json.load(f)
        return _build_jinja_fn(template_def)

    raise ValueError(
        f"load_template: unsupported file extension {lower!r} for {source!r}."
    )


def _build_jinja_fn(template_def: dict) -> Callable[[dict], str]:
    """Compile a Jinja2 template from a dict with a 'content' key."""
    from jinja2 import BaseLoader, Environment

    if not isinstance(template_def, dict) or "content" not in template_def:
        raise ValueError(
            "Template definition must be a dict with a 'content' key."
        )

    env = Environment(
        loader=BaseLoader(),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
    )

    # Custom filters for money/pct/num formatting.
    def _money(value) -> str:
        try:
            return f"${float(value):,.0f}"
        except (TypeError, ValueError):
            return str(value)

    def _money2(value) -> str:
        try:
            return f"${float(value):,.2f}"
        except (TypeError, ValueError):
            return str(value)

    def _pct(value) -> str:
        return f"{value}%"

    def _num(value) -> str:
        try:
            return f"{float(value):,.0f}"
        except (TypeError, ValueError):
            return str(value)

    env.filters["money"] = _money
    env.filters["money2"] = _money2
    env.filters["pct"] = _pct
    env.filters["num"] = _num

    content = template_def["content"]
    compiled = env.from_string(content)

    def render(data: dict) -> str:
        try:
            rendered = compiled.render(**data)
        except Exception as exc:  # pragma: no cover - exercised via tests
            logger.error(
                "Template render failed: %s. Falling back to JSON dump.", exc
            )
            return (
                f"[Template error: {exc}]\n"
                f"Data: {json.dumps(data, ensure_ascii=False, default=str)}"
            )
        # Collapse runs of blank lines to a single blank line, and strip.
        lines = rendered.splitlines()
        cleaned: list[str] = []
        previous_blank = False
        for line in lines:
            is_blank = not line.strip()
            if is_blank and previous_blank:
                continue
            cleaned.append(line)
            previous_blank = is_blank
        return "\n".join(cleaned).strip()

    return render


# -----------------------------------------------------------------------------
# Config file loading
# -----------------------------------------------------------------------------


def load_config_file(path: str) -> dict:
    """Load a melissa-sage YAML/JSON/TOML config file.

    The loader recursively resolves `${ENV_VAR}` substitutions in every
    string value of the loaded structure, and injects a `_base_dir` key
    so subsequent relative path resolution (e.g. for
    `template: prompts/foo.yaml`) works correctly.

    Args:
        path: Filesystem path to the config file. Supported extensions:
            `.yaml`, `.yml`, `.json`, `.toml`.

    Returns:
        A dict representing the parsed config, with environment variables
        resolved and a `_base_dir` key pointing at the parent directory
        of the config file.

    Raises:
        ValueError: When the file extension is not supported.
        EnvironmentError: When a `${VAR}` in the config references an
            unset environment variable.
        FileNotFoundError: When `path` does not exist.
    """
    resolved = Path(path).expanduser().resolve()
    lower = resolved.suffix.lower()

    if lower in (".yaml", ".yml"):
        import yaml

        with open(resolved, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    elif lower == ".json":
        with open(resolved, "r", encoding="utf-8") as f:
            data = json.load(f)
    elif lower == ".toml":
        if sys.version_info >= (3, 11):
            import tomllib

            with open(resolved, "rb") as f:
                data = tomllib.load(f)
        else:  # pragma: no cover - Python 3.10 fallback
            import tomli

            with open(resolved, "rb") as f:
                data = tomli.load(f)
    else:
        raise ValueError(
            f"load_config_file: unsupported extension {lower!r} for {path!r}."
        )

    data = _resolve_env_vars_recursive(data)
    if isinstance(data, dict):
        data["_base_dir"] = str(resolved.parent)
    return data


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------


def _resolve_path(source: str, base_dir: str | None) -> Path:
    p = Path(source)
    if not p.is_absolute() and base_dir:
        p = Path(base_dir) / p
    return p.expanduser()


def _fetch_url(url: str) -> str:
    import urllib.request

    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return response.read().decode("utf-8")
