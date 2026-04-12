# Getting Started

This guide takes you from zero to a working `explain()` call. Plan for about 5 minutes.

## Prerequisites

- **Python 3.10 or newer.** `melissa-sage` uses modern type hints (`list[dict]`, `str | None`).
- **An LLM API key** (or a local inference server). The library supports Anthropic, OpenAI, OpenRouter, and self-hosted via the Custom provider — pick whichever fits.
- **Optional: Redis**, if you want the Redis cache backend for production. Not required for development.

## Installation

Install `melissa-sage` from PyPI with the extra that matches your provider:

=== "Anthropic"

    ```bash
    pip install melissa-sage[anthropic]
    ```

    Then set your API key:
    ```bash
    export ANTHROPIC_API_KEY=sk-ant-...
    ```

=== "OpenAI"

    ```bash
    pip install melissa-sage[openai]
    ```

    Then set your API key:
    ```bash
    export OPENAI_API_KEY=sk-...
    ```

=== "OpenRouter"

    ```bash
    pip install melissa-sage[openai]
    ```

    OpenRouter uses the `[openai]` extra because the provider piggybacks on the `openai` SDK underneath. Then set your API key:
    ```bash
    export OPENROUTER_API_KEY=sk-or-...
    ```

=== "Self-hosted (Ollama, vLLM, LM Studio)"

    ```bash
    pip install melissa-sage[openai]
    ```

    No API key needed for most self-hosted servers. Defaults point at a local Ollama instance at `http://localhost:11434/v1`.

=== "All providers"

    ```bash
    pip install melissa-sage[all]
    ```

### Pip extras reference

| Extra          | Pulls in          | Use when                                            |
|----------------|-------------------|-----------------------------------------------------|
| `[anthropic]`  | `anthropic>=0.30` | You want to use Claude directly.                    |
| `[openai]`     | `openai>=1.0`     | OpenAI, OpenRouter, or any self-hosted OpenAI-compatible server. |
| `[redis]`      | `redis>=5.0`      | You want to use `RedisCache` in production.         |
| `[all]`        | All of the above  | Development / trying multiple providers.            |
| `[dev]`        | pytest, ruff      | You're contributing to `melissa-sage` itself.       |

## Configuration

`melissa-sage` is configured from a single YAML file. The simplest config looks like this:

```yaml title="melissa_sage.yaml"
assistant:
  provider: anthropic
  model: claude-sonnet-4-20250514
  api_key: ${ANTHROPIC_API_KEY}
  max_tokens: 1024

cache:
  backend: memory          # use "redis" + url: ... in production
  prefix: myapp
  ttl: 3600

prompt:
  system: |
    You are an assistant that explains data the user is viewing on screen.
    Always use the exact values from the injected context.

sections:
  salarios:
    label: Salarios Base
    template: prompts/salarios_template.yaml
    examples: prompts/salarios_examples.yaml
    required_keys:
      - employees
```

!!! warning "The top-level key must be `assistant:`"

    `Melissa.from_config()` looks for the literal key `assistant:`. Naming it
    `provider:` or `llm:` will raise a [`ConfigError`][melissa_sage.ConfigError]
    at load time (since 0.1.1) — or, in 0.1.0, silently fall back to an
    `AnthropicProvider` with no API key.

### Section files

Each section references two sidecar files. For `salarios`:

```yaml title="prompts/salarios_template.yaml"
content: |
  [Context — Salaries]

  {% for e in employees %}
  • {{ e.nombre }}: {{ e.salario | money }} MXN
  {% endfor %}
```

```yaml title="prompts/salarios_examples.yaml"
examples:
  - user: |
      [Context: Sofía Mendoza | Sr. Executive | $15,800]
      Explain this
    assistant: |
      💰 **Salary for Sofía Mendoza**

      Sofía earns a base monthly salary of **$15,800 MXN**.
```

!!! tip "Inline forms are also supported"

    If you only have 1-2 examples or a short template, you can skip the
    sidecar files and inline them directly in `melissa_sage.yaml`.
    See the [Advanced Examples](examples/advanced.md#inline-forms) page.

### Environment variables

Any `${VAR_NAME}` in the YAML is replaced with the corresponding environment
variable at load time. Common ones:

| Variable                 | Purpose                                  |
|--------------------------|------------------------------------------|
| `ANTHROPIC_API_KEY`      | Authenticates the `anthropic` provider.  |
| `OPENAI_API_KEY`         | Authenticates the `openai` provider.     |
| `OPENROUTER_API_KEY`     | Authenticates the `openrouter` provider. |
| `REDIS_URL`              | Connection URL for the Redis cache.      |
| `OPENROUTER_REFERRER`    | Optional HTTP-Referer header (attribution). |
| `OPENROUTER_APP_TITLE`   | Optional X-Title header (attribution).   |

!!! warning "`${` and Jinja templates"

    The env-var substitution runs on **every** string in the config, which
    means a literal `${` inside a Jinja template (e.g. `${{ price }}`) collides
    with the env-var regex. Since 0.1.1 you can escape with `$${` to produce a
    literal `${`. Full details in
    [Advanced Examples → Config gotchas](examples/advanced.md#config-gotchas).

## Your first call

With the YAML and sidecar files in place:

```python
from melissa_sage import Melissa

melissa = Melissa.from_config("melissa_sage.yaml")

melissa.cache_data(
    "salarios",
    {"employees": [{"nombre": "Sofía", "salario": 15800}]},
    context_key="tenant_1",
)

result = melissa.explain("salarios", context_key="tenant_1")
print(result["reply"])
```

That's it. For a step-by-step walkthrough with more context, see
[Basic Example](examples/basic.md). For patterns like streaming, async,
and custom providers, see [Advanced Examples](examples/advanced.md).
