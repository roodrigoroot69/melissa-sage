# Advanced Examples

Patterns and recipes for real-world `melissa-sage` deployments. Each section is self-contained — jump to whichever you need.

## Multi-section config via YAML

For more than 2-3 sections, defining them in Python gets noisy. Use `Melissa.from_config()` instead:

```yaml title="melissa_sage.yaml"
assistant:
  provider: openrouter
  model: anthropic/claude-sonnet-4
  api_key: ${OPENROUTER_API_KEY}
  max_tokens: 1024

cache:
  backend: redis
  url: ${REDIS_URL}
  prefix: myapp
  ttl: 3600

prompt:
  system: |
    You are a financial assistant explaining payroll data.
    Always cite the exact values from the injected context.

sections:
  salarios:
    label: Base Salaries
    template: prompts/salarios_template.yaml
    examples: prompts/salarios_examples.yaml
    required_keys: [employees]

  comisiones:
    label: Period Commissions
    template: prompts/comisiones_template.yaml
    examples: prompts/comisiones_examples.yaml
    required_keys: [comisiones, meta_bono]

  totales:
    label: Total Compensation
    template: prompts/totales_template.yaml
    examples: prompts/totales_examples.yaml
    required_keys: [totales]
```

Load it with one line:

```python
from melissa_sage import Melissa

melissa = Melissa.from_config("melissa_sage.yaml")
```

`from_config()` flattens the nested structure into constructor kwargs, then iterates `sections:` and calls `register()` for each entry.

---

## Inline forms { #inline-forms }

For small configs you don't need sidecar files. `template:` and `examples:` both accept inline shapes.

### Inline template

```yaml
sections:
  salarios:
    label: Salaries
    # (a) inline Jinja string — auto-detected by the presence of {{
    template: "Total: {{ employees | length }} employees"

    # (b) inline dict with a `content` key (since 0.1.1) — equivalent
    # template: {content: "Total: {{ employees | length }} employees"}

    # (c) multi-line via YAML block scalar
    # template: |
    #   [Context — Salaries]
    #   {% for e in employees %}
    #   • {{ e.nombre }}: {{ e.salario | money }}
    #   {% endfor %}
```

### Inline examples

```yaml
sections:
  salarios:
    examples:
      - user: "[Context: Sofía | $15,800] Explain this"
        assistant: "💰 Sofía earns **$15,800 MXN** as base salary."
```

### Custom Jinja2 filters

Every compiled template has four custom filters available:

| Filter    | Input    | Output         |
|-----------|----------|----------------|
| `money`   | `145000` | `$145,000`     |
| `money2`  | `145000` | `$145,000.00`  |
| `pct`     | `5`      | `5%`           |
| `num`     | `145000` | `145,000`      |

---

## Required keys — schema validation at cache time

Every section can declare `required_keys`. `cache_data()` enforces them:

```python
melissa.register(
    section_id="salarios",
    label="Salaries",
    template=my_template,
    required_keys=["employees", "period"],
)

# This raises immediately, BEFORE the data hits the cache:
try:
    melissa.cache_data(
        "salarios",
        {"employees": []},  # missing "period"
        context_key="tenant_1",
    )
except ValueError as e:
    print(e)
    # cache_data: section 'salarios' is missing required keys: ['period'].
    # Required: ['employees', 'period']
```

This is the cheapest bug-catching step in the library — it lives at the cache boundary, not inside a production `explain()` call.

---

## Async usage in FastAPI

`aexplain()` is a drop-in async version that uses the provider's `acomplete()` under the hood. Doesn't block the event loop.

```python title="app.py"
from fastapi import FastAPI, HTTPException
from melissa_sage import Melissa
from melissa_sage.providers import ProviderError

app = FastAPI()
melissa = Melissa.from_config("melissa_sage.yaml")


@app.post("/cache/{section}/{tenant}")
async def cache_section(section: str, tenant: str, data: dict):
    melissa.cache_data(section, data, context_key=tenant)
    return {"ok": True}


@app.get("/explain/{section}/{tenant}")
async def explain(section: str, tenant: str, q: str | None = None):
    try:
        result = await melissa.aexplain(section, context_key=tenant, question=q)
    except ProviderError as e:
        raise HTTPException(
            status_code=503 if e.retryable else 500,
            detail=str(e),
        )
    return result
```

---

## Streaming

Both sync and async streaming are supported. Chunks are dicts — not raw strings — so you can distinguish text deltas from the final "done" event.

### Sync streaming (scripts, Django views)

```python
for chunk in melissa.explain_stream("comisiones", context_key="tenant_1"):
    if chunk["type"] == "text":
        print(chunk["content"], end="", flush=True)
    elif chunk["type"] == "done":
        print(f"\n[tokens: {chunk['usage']}]")
```

### Async streaming (FastAPI)

```python
from fastapi.responses import StreamingResponse

@app.get("/stream/{section}/{tenant}")
async def stream_explanation(section: str, tenant: str):
    async def gen():
        async for chunk in melissa.aexplain_stream(section, context_key=tenant):
            if chunk["type"] == "text":
                yield chunk["content"]
    return StreamingResponse(gen(), media_type="text/plain")
```

!!! warning "Streams are not retried"

    The `@with_retries()` decorator is only applied to `complete()` and
    `acomplete()`, never to `stream()` or `astream()`. A partial stream
    cannot be cleanly resumed, so retrying it mid-flight would produce
    corrupted output. If streaming fails, catch the `ProviderError` and
    either fall back to `explain()` or retry the whole stream yourself.

---

## Custom provider

Subclass [`BaseProvider`][melissa_sage.providers.BaseProvider] and implement the four-method matrix:

```python
from melissa_sage import Melissa
from melissa_sage.providers import BaseProvider, ProviderError

class MyProvider(BaseProvider):
    def complete(self, system_prompt, messages, max_tokens=1024):
        try:
            response = my_sdk.call(
                system=system_prompt,
                messages=messages,
                max_tokens=max_tokens,
            )
        except my_sdk.RateLimitError as e:
            raise ProviderError(str(e), provider="myprovider", retryable=True) from e
        return {
            "text": response.text,
            "usage": {
                "input_tokens": response.prompt_tokens,
                "output_tokens": response.completion_tokens,
            },
        }

    async def acomplete(self, system_prompt, messages, max_tokens=1024):
        # async version using my_sdk.aio...
        ...

    def stream(self, system_prompt, messages, max_tokens=1024):
        for chunk in my_sdk.stream(system=system_prompt, messages=messages):
            yield {"type": "text", "content": chunk.text}
        yield {"type": "done", "usage": {"input_tokens": 0, "output_tokens": 0}}

    async def astream(self, system_prompt, messages, max_tokens=1024):
        async for chunk in my_sdk.astream(...):
            yield {"type": "text", "content": chunk.text}
        yield {"type": "done", "usage": {"input_tokens": 0, "output_tokens": 0}}


# Register so you can use it by name in YAML configs:
Melissa.register_provider("myprovider", "my_package.providers.MyProvider")
```

Now `provider: myprovider` in `melissa_sage.yaml` works like a built-in.

---

## Custom cache backend

Subclass [`BaseCache`][melissa_sage.cache.BaseCache] and implement the abstract trio:

```python
from melissa_sage import Melissa
from melissa_sage.cache.base import BaseCache

class DiskCache(BaseCache):
    def __init__(self, path: str, prefix: str = "msa", default_ttl: int = 3600):
        super().__init__(prefix=prefix, default_ttl=default_ttl)
        self._path = path
        # ...open or create the on-disk store...

    def get(self, key: str) -> dict | None:
        # ...return data or None...
        ...

    def set(self, key: str, data: dict, ttl: int | None = None) -> None:
        # ...write data with TTL...
        ...

    def delete(self, key: str) -> None:
        # ...remove from store...
        ...

# Register so you can use it by name in YAML configs:
Melissa.register_cache_backend("disk", DiskCache)
```

The convenience methods `get_context`, `set_context`, `delete_context`, and `make_key` all live on `BaseCache` and work for free.

---

## Error handling

`melissa-sage` raises three distinct exception types:

| Exception                                          | When                                                                 |
|----------------------------------------------------|----------------------------------------------------------------------|
| [`ConfigError`][melissa_sage.ConfigError]          | `from_config()` couldn't find the required `assistant:` block.       |
| `KeyError`                                         | `explain()` or `cache_data()` called on an unknown section.          |
| `ValueError`                                       | `cache_data()` was missing a `required_keys` entry.                  |
| [`ProviderError`][melissa_sage.providers.ProviderError] | The LLM call failed after retries were exhausted.             |

Typical handler:

```python
from melissa_sage import ConfigError
from melissa_sage.providers import ProviderError

try:
    result = melissa.explain("salarios", context_key="tenant_1")
except ProviderError as e:
    if e.retryable:
        # 429 rate limit or 5xx — already retried 3 times with backoff.
        # If you see this, even retries failed. Fall back to cached text,
        # queue the request, or show a "service degraded" message.
        logger.warning("LLM unavailable after retries: %s", e)
    else:
        # Auth error, bad request, etc. Not retryable. Don't retry.
        logger.error("Permanent LLM error: %s", e)
    raise
```

---

## Automatic retries

Every `complete()` and `acomplete()` method is decorated with `@with_retries()`, which uses `tenacity` to retry transient failures (HTTP 429 / 5xx) with exponential backoff — 1s, 2s, 4s, capped at 30s — up to 3 attempts.

The decorator only retries `ProviderError` instances where `retryable=True`. Permanent errors (401 auth, 400 bad request) are raised immediately.

Streams are intentionally **not** retried — see the streaming section above.

You can customize the retry policy for your own providers:

```python
from melissa_sage.providers.retry import with_retries

class MyProvider(BaseProvider):
    @with_retries(max_attempts=5, min_wait=2, max_wait=60)
    def complete(self, system_prompt, messages, max_tokens=1024):
        ...
```

---

## Switching providers with one line { #config-gotchas }

`melissa-sage` is provider-agnostic by design. To change provider, change one value in `assistant.provider`:

```yaml
assistant:
  provider: openrouter   # was "anthropic"
  model: anthropic/claude-sonnet-4
  api_key: ${OPENROUTER_API_KEY}
```

or in Python:

```python
melissa = Melissa(
    provider="openai",
    model="gpt-4o",
    api_key="sk-...",
)
```

Every provider honors the same `complete()` / `acomplete()` / `stream()` / `astream()` contract, so the rest of your code is unchanged.

### The three config gotchas

These are the three rough edges you'll hit if you're writing your first `melissa_sage.yaml`. All three are documented in more detail in the project README, but summarized here for convenience:

1. **The top-level LLM block MUST be named `assistant:`**. Any other name is silently ignored (in 0.1.0) or raises `ConfigError` (since 0.1.1).

2. **`${VAR}` env-var substitution runs on the entire config tree, including Jinja template content.** If a template needs a literal `${`, escape with `$${` (since 0.1.1) or use `{{ "$" }}{{ var }}`.

3. **`template:` and `examples:` accept several forms.** File paths, inline strings, inline dicts (for `template`), and inline lists (for `examples`). See [Section definition forms](../getting-started.md#configuration) for the full table.

---

## Cookbook: all four providers side by side

=== "Anthropic (direct)"

    ```yaml
    assistant:
      provider: anthropic
      model: claude-sonnet-4-20250514
      api_key: ${ANTHROPIC_API_KEY}
    ```

=== "OpenAI (direct)"

    ```yaml
    assistant:
      provider: openai
      model: gpt-4o
      api_key: ${OPENAI_API_KEY}
    ```

=== "OpenRouter"

    ```yaml
    assistant:
      provider: openrouter
      model: anthropic/claude-sonnet-4    # or openai/gpt-4o, google/gemini-2.5-pro, ...
      api_key: ${OPENROUTER_API_KEY}
    ```

    `api_base` is auto-set to `https://openrouter.ai/api/v1` — you don't need to configure it.

=== "Self-hosted (Ollama / vLLM / LM Studio)"

    ```yaml
    assistant:
      provider: custom
      model: llama3.2
      api_base: http://localhost:11434/v1
      api_key: not-needed
    ```

---

## What's next

- [API Reference](../api/reference.md) — every public class, function, and method documented with full signatures, parameters, and return types.
