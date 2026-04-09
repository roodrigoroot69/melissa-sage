# Changelog

## 0.1.1 — 2026-04-09

Documentation and small polish based on real-user feedback from a downstream consumer who burned three debugging rounds on the 0.1.0 config surface. No breaking changes — 0.1.1 is fully backward compatible with 0.1.0.

### Added

- **`ConfigError`** exception class, exported from the top-level `melissa_sage` package. Raised by `Melissa.from_config()` when the `assistant:` block is missing from the config file. Replaces the previous silent fallback that instantiated an `AnthropicProvider` with no API key and then failed with a confusing authentication error at request time.
- **`load_template()` inline dict form**: you can now pass `{"content": "Hello {{ name }}"}` directly as the `template:` value in a section definition. Routes through the same `_build_jinja_fn` used by YAML/JSON file loading, so behavior is identical.
- **`resolve_env_vars()` `$${` escape sequence**: `$${VAR}` now renders as the literal string `${VAR}`. This lets Jinja templates emit a literal dollar sign followed by a Jinja expression (e.g. `$${{ price }}` → `${{ price }}` at env-var resolution time, then `$1234.56` after Jinja renders) without colliding with the env-var regex.
- **README: new "⚠️ Config gotchas" section** covering the three critical rough edges (hardcoded `assistant:` key, `${VAR}`/Jinja collision, `template`/`examples` accepting multiple forms).
- **README: new "Provider cookbook" section** with complete YAML examples for Anthropic, OpenAI, OpenRouter, and Custom (self-hosted).
- **README: new "Section definition forms" reference table** enumerating every supported shape for `template:` and `examples:`.
- **README: pip-extras table** in Quickstart mapping each provider to its install command and env var.
- **README: expanded "Few-shot examples" and "Jinja2 templates" sections** showing both external-file and inline forms side by side.

### Improved

- **`load_template()` error message** on unsupported source types now lists every supported form (None, callable, dict with `content` key, string path, inline Jinja string, URL) instead of just the type name of the offending value.

### Notes

- Fully backward compatible with 0.1.0. No public API removals, no behavioral changes for existing working configs.
- The silent-fallback-to-AnthropicProvider bug is now a loud failure, which is technically a behavioral change — but any caller relying on the silent fallback was already broken, since that fallback had no API key and could not actually make a successful LLM call.
- Deferred to 0.2: scoping `_resolve_env_vars_recursive` to specific config keys, unified inline `section:` blocks, and a `melissa-sage validate` CLI command. See the README Roadmap section.

## 0.1.0 — 2026-04-08

Initial release.

### Added

- `Melissa` facade with `from_config()`, `register()`, `cache_data()`, `explain()`, `aexplain()`, `explain_stream()`, `aexplain_stream()`, and static extension methods.
- Four providers: `anthropic`, `openai`, `openrouter`, `custom` (Ollama/vLLM/LM Studio).
- Two cache backends: `memory` and `redis` (lazy-imported).
- Jinja2-based context injection with four custom filters: `money`, `money2`, `pct`, `num`.
- YAML/JSON/TOML config loading with `${VAR}` environment-variable interpolation.
- Automatic retries via `tenacity` for transient `ProviderError(retryable=True)` failures.
- `required_keys` schema validation on `cache_data()`.
- Examples folder with a Mexican payroll use case (fictitious data).
