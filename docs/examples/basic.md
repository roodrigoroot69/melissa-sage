# Basic Example

This walkthrough builds a working `explain()` call **without any real API key or network access**. It uses Python-only section registration (no YAML) and a mock provider, so you can paste the whole thing into a REPL and watch it run.

## Goal

Register a single section called `"salarios"`, cache some employee data for it, and get back an explanation string that includes the real values.

## Step 1 — Build a minimal Melissa instance

`melissa-sage` lets you inject a pre-built provider and cache instead of reading them from config. This is the fastest way to get a working instance, and it's exactly what the test suite uses.

```python
from melissa_sage import Melissa
from melissa_sage.cache.memory import MemoryCache
from melissa_sage.providers import BaseProvider


class MockProvider(BaseProvider):
    """A stub provider that returns a fixed explanation."""

    def complete(self, system_prompt, messages, max_tokens=1024):
        # Inspect the last message — that's the real user query with the
        # rendered context injected by PromptBuilder.
        context = messages[-1]["content"]
        return {
            "text": f"Here is a fake explanation based on: {context[:60]}...",
            "usage": {"input_tokens": 42, "output_tokens": 12},
        }

    async def acomplete(self, system_prompt, messages, max_tokens=1024):
        return self.complete(system_prompt, messages, max_tokens)

    def stream(self, system_prompt, messages, max_tokens=1024):
        yield {"type": "text", "content": "Fake "}
        yield {"type": "text", "content": "streaming response"}
        yield {"type": "done", "usage": {"input_tokens": 42, "output_tokens": 12}}

    async def astream(self, system_prompt, messages, max_tokens=1024):
        yield {"type": "text", "content": "Fake "}
        yield {"type": "text", "content": "streaming response"}
        yield {"type": "done", "usage": {"input_tokens": 42, "output_tokens": 12}}


melissa = Melissa(
    provider_instance=MockProvider(),
    cache=MemoryCache(),
)
```

The `Melissa()` constructor accepts either a config dict (and it'll build a real provider from it) or pre-built `cache` / `provider_instance` objects. For this walkthrough we inject both.

## Step 2 — Register a section

A section describes **one thing the assistant can explain**. Each section has an id, a label, a template (what data to inject into the prompt), and optional few-shot examples (what the response should sound like).

```python
def salarios_template(data: dict) -> str:
    """Render the cached salary data as a context string."""
    lines = ["[Context — Salaries]", ""]
    for employee in data["employees"]:
        lines.append(f"• {employee['nombre']}: ${employee['salario']:,} MXN")
    return "\n".join(lines)


melissa.register(
    section_id="salarios",
    label="Salaries",
    template=salarios_template,
    examples=[
        {
            "user": "[Context: Carlos | $12,000] Explain this",
            "assistant": "💰 **Carlos** earns **$12,000 MXN** as base salary.",
        },
    ],
    required_keys=["employees"],
)
```

A few things worth noticing:

1. `template` is just a **callable**. You can pass any `(data: dict) -> str` function — a lambda, a closure, a Jinja2 template, whatever. `melissa_sage.loaders.load_template()` supports file paths and inline strings too, but a plain Python function is the simplest path.
2. `examples` is an inline list. `load_examples()` also accepts file paths, URLs, and the delimited TXT format — see [Advanced Examples](advanced.md) for those.
3. `required_keys=["employees"]` means any subsequent `cache_data()` call for this section must include an `employees` key. Missing it raises `ValueError` at cache time, not at `explain()` time.

## Step 3 — Cache some data

Before you can call `explain()` on a section, you cache the real values for it:

```python
melissa.cache_data(
    "salarios",
    data={
        "employees": [
            {"nombre": "Sofía Mendoza", "salario": 15800},
            {"nombre": "Diego Herrera", "salario": 11200},
        ]
    },
    context_key="tenant_1",
)
```

- **`section_id`** — must match a registered section.
- **`data`** — any dict the section's template can consume. `required_keys` is checked here.
- **`context_key`** — your scope key. Use it to isolate data per tenant, per user, per page, or per session. `melissa-sage` does not prescribe what it means — you decide. The full cache key becomes `"{prefix}:{context_key}:{section_id}"`.

!!! tip "What happens if I forget a required key?"

    ```python
    melissa.cache_data("salarios", {"other_key": 1}, context_key="tenant_1")
    # ValueError: cache_data: section 'salarios' is missing required keys:
    # ['employees']. Required: ['employees']
    ```

    The error fires at cache time, not inside a production request. That's
    the whole point of `required_keys`.

## Step 4 — Call `explain()`

Now the interesting bit:

```python
result = melissa.explain(
    "salarios",
    context_key="tenant_1",
    question="Who earns more?",
)

print(result["reply"])
# → "Here is a fake explanation based on: [Context — Salaries]
#    • Sofía Mendoza: $15,800 MXN..."

print(result["usage"])
# → {'input_tokens': 42, 'output_tokens': 12}

print(result["cached"])
# → True
```

### The return dict

`explain()` always returns the same shape:

| Key              | Type  | Meaning                                                      |
|------------------|-------|--------------------------------------------------------------|
| `reply`          | str   | The generated explanation text.                              |
| `section_id`     | str   | Echoed from the argument.                                    |
| `section_label`  | str   | From the registered `SectionConfig`.                         |
| `provider`       | str   | `repr` of the provider instance.                             |
| `cached`         | bool  | Whether the cache had data for this call.                    |
| `usage`          | dict  | `{"input_tokens": int, "output_tokens": int}`.               |

## Step 5 — Try a real provider

Replace the `MockProvider` with a real one by passing provider config:

```python
melissa = Melissa(
    provider="anthropic",                 # "openai", "openrouter", "custom" also work
    model="claude-sonnet-4-20250514",
    api_key="sk-ant-...",                 # or read from ANTHROPIC_API_KEY
    cache_backend="memory",
)

# ...register, cache_data, explain exactly the same as above...
```

Under the hood, `Melissa()` calls `get_provider("anthropic", ...)` which resolves the provider lazily via its dotted path. The `anthropic` SDK is only imported when the provider is actually used — no extra baggage for users on other providers.

## Full runnable example

Put everything together:

```python title="basic_example.py"
from melissa_sage import Melissa
from melissa_sage.cache.memory import MemoryCache
from melissa_sage.providers import BaseProvider


class MockProvider(BaseProvider):
    def complete(self, s, m, max_tokens=1024):
        return {
            "text": f"Explanation based on: {m[-1]['content'][:80]}...",
            "usage": {"input_tokens": 42, "output_tokens": 12},
        }

    async def acomplete(self, s, m, max_tokens=1024):
        return self.complete(s, m, max_tokens)

    def stream(self, s, m, max_tokens=1024):
        yield {"type": "done", "usage": {"input_tokens": 0, "output_tokens": 0}}

    async def astream(self, s, m, max_tokens=1024):
        yield {"type": "done", "usage": {"input_tokens": 0, "output_tokens": 0}}


def render_salarios(data):
    lines = ["[Context — Salaries]"]
    for e in data["employees"]:
        lines.append(f"• {e['nombre']}: ${e['salario']:,} MXN")
    return "\n".join(lines)


melissa = Melissa(provider_instance=MockProvider(), cache=MemoryCache())

melissa.register(
    section_id="salarios",
    label="Salaries",
    template=render_salarios,
    required_keys=["employees"],
)

melissa.cache_data(
    "salarios",
    {"employees": [{"nombre": "Sofía", "salario": 15800}]},
    context_key="tenant_1",
)

result = melissa.explain("salarios", context_key="tenant_1")
print("Reply:", result["reply"])
print("Usage:", result["usage"])
print("Cached:", result["cached"])
```

Run it:

```bash
python basic_example.py
```

Output:

```
Reply: Explanation based on: [Context — Salaries]
• Sofía: $15,800 MXN...
Usage: {'input_tokens': 42, 'output_tokens': 12}
Cached: True
```

## What's next

- [Advanced Examples](advanced.md) — streaming, async, multi-section configs, custom providers, error handling patterns.
- [API Reference](../api/reference.md) — every public class and method documented in detail.
