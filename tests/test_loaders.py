"""Tests for melissa_sage.loaders."""

from __future__ import annotations

import json

import pytest

from melissa_sage.loaders import (
    _build_jinja_fn,
    load_config_file,
    load_examples,
    load_template,
    resolve_env_vars,
)


# -----------------------------------------------------------------------------
# resolve_env_vars
# -----------------------------------------------------------------------------


def test_resolve_env_vars_single(monkeypatch):
    monkeypatch.setenv("API_KEY", "sk-xxx")
    assert resolve_env_vars("Bearer ${API_KEY}") == "Bearer sk-xxx"


def test_resolve_env_vars_multiple(monkeypatch):
    monkeypatch.setenv("HOST", "example.com")
    monkeypatch.setenv("PORT", "8080")
    assert resolve_env_vars("http://${HOST}:${PORT}") == "http://example.com:8080"


def test_resolve_env_vars_missing_raises(monkeypatch):
    monkeypatch.delenv("MELISSA_MISSING", raising=False)
    with pytest.raises(EnvironmentError) as excinfo:
        resolve_env_vars("${MELISSA_MISSING}")
    assert "MELISSA_MISSING" in str(excinfo.value)
    assert "export" in str(excinfo.value).lower()


def test_resolve_env_vars_no_tokens():
    assert resolve_env_vars("plain string") == "plain string"


def test_resolve_env_vars_escape_with_double_dollar(monkeypatch):
    # $${VAR} should render as the literal string "${VAR}" — the escape
    # prevents collision with Jinja templates that want a literal $ followed
    # by a Jinja expression like `${{ price }}`.
    monkeypatch.delenv("SHOULD_NOT_BE_READ", raising=False)
    assert resolve_env_vars("$${SHOULD_NOT_BE_READ}") == "${SHOULD_NOT_BE_READ}"


def test_resolve_env_vars_escape_coexists_with_real_env_var(monkeypatch):
    # Real ${VAR} still resolves, and $${OTHER} stays literal in the same string.
    monkeypatch.setenv("REAL_VAR", "real_value")
    result = resolve_env_vars("real: ${REAL_VAR}, literal: $${OTHER}")
    assert result == "real: real_value, literal: ${OTHER}"


def test_resolve_env_vars_escape_for_jinja_template():
    # The documented workaround: $${{ price }} renders as ${{ price }} so
    # Jinja can later interpret it as a literal $ followed by a Jinja expr.
    assert resolve_env_vars("Total: $${{ price }}") == "Total: ${{ price }}"


# -----------------------------------------------------------------------------
# load_examples
# -----------------------------------------------------------------------------


def test_load_examples_none_returns_empty_list():
    assert load_examples(None) == []


def test_load_examples_inline_list_validated():
    examples = [{"user": "hi", "assistant": "hello"}]
    assert load_examples(examples) == examples


def test_load_examples_missing_user_raises():
    with pytest.raises(ValueError) as excinfo:
        load_examples([{"assistant": "hello"}])
    assert "user" in str(excinfo.value)


def test_load_examples_missing_assistant_raises():
    with pytest.raises(ValueError) as excinfo:
        load_examples([{"user": "hi"}])
    assert "assistant" in str(excinfo.value)


def test_load_examples_from_yaml_file(tmp_path):
    path = tmp_path / "examples.yaml"
    path.write_text(
        "examples:\n"
        "  - user: hi\n"
        "    assistant: hello\n"
        "  - user: bye\n"
        "    assistant: goodbye\n",
        encoding="utf-8",
    )
    result = load_examples(str(path))
    assert len(result) == 2
    assert result[0] == {"user": "hi", "assistant": "hello"}


def test_load_examples_from_yaml_with_relative_base_dir(tmp_path):
    path = tmp_path / "ex.yaml"
    path.write_text(
        "- user: hi\n  assistant: hello\n",
        encoding="utf-8",
    )
    result = load_examples("ex.yaml", base_dir=str(tmp_path))
    assert result == [{"user": "hi", "assistant": "hello"}]


def test_load_examples_from_json_file(tmp_path):
    path = tmp_path / "examples.json"
    path.write_text(
        json.dumps({"examples": [{"user": "hi", "assistant": "hello"}]}),
        encoding="utf-8",
    )
    assert load_examples(str(path)) == [{"user": "hi", "assistant": "hello"}]


def test_load_examples_from_txt_delimited(tmp_path):
    path = tmp_path / "examples.txt"
    path.write_text(
        "---\n"
        "USER:\nhi\n\nASSISTANT:\nhello\n"
        "---\n"
        "USER:\nbye\n\nASSISTANT:\ngoodbye\n"
        "---\n",
        encoding="utf-8",
    )
    result = load_examples(str(path))
    assert len(result) == 2
    assert result[0]["user"] == "hi"
    assert result[0]["assistant"] == "hello"
    assert result[1]["user"] == "bye"
    assert result[1]["assistant"] == "goodbye"


def test_load_examples_bad_type_raises():
    with pytest.raises(TypeError):
        load_examples(12345)  # type: ignore[arg-type]


# -----------------------------------------------------------------------------
# load_template
# -----------------------------------------------------------------------------


def test_load_template_none_returns_json_dump():
    fn = load_template(None)
    out = fn({"x": 1, "y": "hello"})
    assert '"x": 1' in out
    assert '"y": "hello"' in out


def test_load_template_callable_returned_asis():
    def fn(data: dict) -> str:
        return "custom"

    assert load_template(fn) is fn


def test_load_template_inline_jinja():
    fn = load_template("Total: {{ value | money }}")
    assert fn({"value": 145000}) == "Total: $145,000"


def test_load_template_yaml_with_filters(tmp_path):
    path = tmp_path / "tpl.yaml"
    path.write_text(
        "content: |\n"
        "  Name: {{ name }}\n"
        "  Salary: {{ salary | money }}\n"
        "  Rate: {{ rate | pct }}\n"
        "  Count: {{ count | num }}\n"
        "  Detailed: {{ salary | money2 }}\n",
        encoding="utf-8",
    )
    fn = load_template(str(path))
    result = fn(
        {
            "name": "Sofía",
            "salary": 15800,
            "rate": 5,
            "count": 145000,
        }
    )
    assert "Name: Sofía" in result
    assert "Salary: $15,800" in result
    assert "Rate: 5%" in result
    assert "Count: 145,000" in result
    assert "Detailed: $15,800.00" in result


def test_load_template_json_file(tmp_path):
    path = tmp_path / "tpl.json"
    path.write_text(
        json.dumps({"content": "Hello {{ name }}"}),
        encoding="utf-8",
    )
    fn = load_template(str(path))
    assert fn({"name": "Sofía"}) == "Hello Sofía"


def test_load_template_bad_extension_raises(tmp_path):
    path = tmp_path / "tpl.unknown"
    path.write_text("whatever", encoding="utf-8")
    with pytest.raises(ValueError):
        load_template(str(path))


def test_load_template_accepts_inline_dict():
    # Since 0.1.1, load_template accepts {"content": "..."} directly.
    fn = load_template({"content": "Hello {{ name }}"})
    assert fn({"name": "Sofía"}) == "Hello Sofía"


def test_load_template_dict_with_filters():
    # The inline dict path goes through the same _build_jinja_fn, so custom
    # filters like `money` work identically to file-based templates.
    fn = load_template({"content": "Total: {{ amount | money }}"})
    assert fn({"amount": 15800}) == "Total: $15,800"


def test_load_template_error_message_lists_supported_forms():
    with pytest.raises(ValueError) as excinfo:
        load_template(12345)  # type: ignore[arg-type]
    msg = str(excinfo.value)
    # The error must guide the user to the supported forms.
    assert "dict" in msg
    assert "path" in msg.lower()
    assert "inline" in msg.lower()


def test_build_jinja_fn_missing_content_raises():
    with pytest.raises(ValueError):
        _build_jinja_fn({"not_content": "x"})


def test_build_jinja_fn_render_error_returns_fallback(caplog):
    # Template references an undefined variable that WILL raise at render time.
    fn = _build_jinja_fn({"content": "{{ missing.attribute }}"})
    result = fn({"other": "value"})
    assert result.startswith("[Template error:")
    assert "Data:" in result


def test_build_jinja_fn_collapses_blank_lines():
    fn = _build_jinja_fn({"content": "a\n\n\n\nb"})
    assert fn({}) == "a\n\nb"


# -----------------------------------------------------------------------------
# load_config_file
# -----------------------------------------------------------------------------


def test_load_config_file_yaml_with_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    path = tmp_path / "config.yaml"
    path.write_text(
        "assistant:\n"
        "  provider: anthropic\n"
        "  api_key: ${ANTHROPIC_API_KEY}\n",
        encoding="utf-8",
    )
    data = load_config_file(str(path))
    assert data["assistant"]["api_key"] == "sk-test"
    assert data["assistant"]["provider"] == "anthropic"
    assert data["_base_dir"] == str(tmp_path)


def test_load_config_file_json(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"a": 1, "nested": {"b": 2}}), encoding="utf-8")
    data = load_config_file(str(path))
    assert data["a"] == 1
    assert data["nested"]["b"] == 2
    assert "_base_dir" in data


def test_load_config_file_unknown_extension_raises(tmp_path):
    path = tmp_path / "config.xyz"
    path.write_text("irrelevant", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config_file(str(path))
