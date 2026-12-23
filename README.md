# mcp-callcheck

Yesterday, `search({"q":"runbook"})` worked. Today the schema requires a `limit`, even though it still advertises a default of 10. Which callers would break?

Callcheck validates saved MCP calls against two local tool listings. It reports affected line numbers and the first failing schema keyword. It never invokes tools, so you can check calls that would otherwise write data.

## Reproduce a regression

From the repository root with Python 3.10+:

```sh
python -m pip install .
mcp-callcheck examples/before.json examples/after.json examples/calls.jsonl
```

The example intentionally exits with **1**. Line 1 fails the new required-field rule, line 2 still passes, and line 3 targets a removed tool. Compare the baseline to itself for a passing check:

```sh
mcp-callcheck examples/before.json examples/before.json examples/calls.jsonl
```

## Bring your own fixtures

1. Export each version's complete `tools/list` result as `{"tools":[...]}`. Combine paginated results first. Use one server per comparison.
2. Save one synthetic or sanitized call per line. Both forms below work. Missing `arguments` means an empty object.
3. Run the command with those three files in CI. Read the indicated lines locally to diagnose failures.

```jsonl
{"name":"search","arguments":{"q":"design notes"}}
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search","arguments":{"q":"runbook","limit":5}}}
```

| Exit | Meaning |
| --- | --- |
| 0 | All sampled calls passed both versions. |
| 1 | A previously valid call is now rejected or its tool disappeared. |
| 2 | Input error, empty sample, unresolved reference during validation, or a call already invalid or unknown in the baseline. Inspect the report for any additional regressions. |

## Python API

```python
import json
from pathlib import Path
from mcp_callcheck import compare

folder = Path("examples")
report = compare(json.loads((folder / "before.json").read_text()),
                 json.loads((folder / "after.json").read_text()),
                 (folder / "calls.jsonl").read_text())
assert report["counts"] == {"accepted": 1, "rejected": 1, "removed": 1}
```

## Scope and privacy

Use trusted JSON Schema 2020-12 object schemas. Local references are supported. Remote retrieval is disabled. Formats are annotations and defaults are never inserted. Validation follows Python numeric precision. Files are loaded into memory. Large or complex schemas and regular expressions can be expensive.

The CLI omits tool names, argument values and raw validation errors. Library exceptions can include input data. Keep private fixtures in the ignored `local-data/` directory and avoid logging exceptions. Synthetic examples are preferable.

Coverage depends on your sample. Include omitted optional fields, boundary values and one call per tool. A passing run says nothing about unobserved calls, response schemas, runtime behavior or permissions. Pair it with a schema diff for broader coverage.

## Development

Run `python -m unittest discover -s tests -v`. Include a minimal synthetic before/after pair and a single call when reporting a problem.

MIT licensed. Code and examples developed with AI assistance.
