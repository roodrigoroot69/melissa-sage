# melissa-sage

[![PyPI version](https://img.shields.io/pypi/v/melissa-sage?style=flat-square&logo=pypi&logoColor=white&label=pypi&color=blue)](https://pypi.org/project/melissa-sage/)
[![Python versions](https://img.shields.io/pypi/pyversions/melissa-sage?style=flat-square&logo=python&logoColor=white&color=blue)](https://pypi.org/project/melissa-sage/)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg?style=flat-square)](https://opensource.org/licenses/MIT)

**AI contextual assistant with few-shot learning and context injection. Provider-agnostic. Framework-agnostic. Pure Python.**

---

## What problem does it solve?

Most "explain this data" features in web apps fall into one of two traps:

1. **Generic explanations** — the LLM says "this is a salary, which represents compensation..." without ever looking at the real numbers on the user's screen.
2. **Brittle prompts** — the app's template spaghetti tries to stuff raw JSON into a system prompt and hope the model figures it out.

`melissa-sage` fixes both. It combines two techniques into one small library:

=== "Few-shot learning"

    YAML example pairs that teach the model **HOW** to respond — tone, formatting, structure, emoji use, whether to bold numbers, everything that makes an explanation sound like your product.

=== "Context injection"

    Jinja2 templates that take cached data and render it as **WHAT** to explain — real employee names, real salaries, real trends — inside the prompt. The model sees the actual values, not `{{placeholder}}`.

The result: explanations that reference the user's exact numbers in your product's exact voice, with a few lines of code.

---

## Key features

- :material-language-python: **Pure Python.** No framework dependencies — works with Django, FastAPI, Flask, Celery, or plain scripts.
- :material-swap-horizontal: **Provider-agnostic.** Ships with Anthropic, OpenAI, OpenRouter, and a Custom provider for Ollama / vLLM / LM Studio — all behind one abstraction.
- :material-flash: **Full sync + async matrix.** `explain()`, `aexplain()`, `explain_stream()`, `aexplain_stream()` — four ways to call the model depending on your framework.
- :material-database-cog: **Pluggable cache.** Built-in `MemoryCache` (dev) and `RedisCache` (prod), or subclass `BaseCache` for anything else.
- :material-shield-check: **Automatic retries.** Transient 429 / 5xx errors are retried with exponential backoff via `tenacity`. Streams are intentionally not retried.
- :material-check-circle: **Upfront schema validation.** `required_keys` on `SectionConfig` catches data-shape bugs at cache time, not mid-render in production.
- :material-translate: **YAML-first config.** One file describes the provider, cache, system prompt, and every section.

---

## 30-second example

```python title="main.py"
from melissa_sage import Melissa

melissa = Melissa.from_config("melissa_sage.yaml")

melissa.cache_data(
    "salarios",
    {"employees": [{"nombre": "Sofía", "salario": 15800}]},
    context_key="tenant_1",
)

result = melissa.explain("salarios", context_key="tenant_1")
print(result["reply"])
# "💰 Sofía Mendoza tiene un salario base mensual de $15,800 MXN..."
```

---

## Where to go next

<div class="grid cards" markdown>

- :material-rocket-launch: **Getting Started**

    ---

    Install `melissa-sage`, set up your first YAML config, and make the first call.

    [:octicons-arrow-right-24: Install and configure](getting-started.md)

- :material-school: **Basic Example**

    ---

    A minimal, working walkthrough from zero to your first `explain()` call.

    [:octicons-arrow-right-24: Follow the tutorial](examples/basic.md)

- :material-cog-transfer: **Advanced Patterns**

    ---

    Multi-section configs, streaming, async, custom providers, custom cache backends.

    [:octicons-arrow-right-24: Read the recipes](examples/advanced.md)

- :material-api: **API Reference**

    ---

    Auto-generated from docstrings. Every public class, function, and method.

    [:octicons-arrow-right-24: Browse the API](api/reference.md)

</div>

---

## Links

- **PyPI**: [pypi.org/project/melissa-sage](https://pypi.org/project/melissa-sage/)
- **GitHub**: [github.com/roodrigoroot69/melissa-sage](https://github.com/roodrigoroot69/melissa-sage)
- **Issues**: [github.com/roodrigoroot69/melissa-sage/issues](https://github.com/roodrigoroot69/melissa-sage/issues)
- **License**: MIT
