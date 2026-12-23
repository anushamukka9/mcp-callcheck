"""Check historical MCP calls against two local tools/list snapshots."""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry


def _unique(pairs):
    data = dict(pairs)
    if len(pairs) != len(data):
        raise ValueError("duplicate JSON key")
    return data


def _reject(_):
    raise ValueError("non-finite number")


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("number outside supported range")
    return number


def _parse(text):
    return json.loads(
        text, object_pairs_hook=_unique, parse_constant=_reject, parse_float=_finite
    )


def _validators(manifest):
    if not isinstance(manifest, dict) or not isinstance(manifest.get("tools"), list):
        raise ValueError("missing tools")
    if manifest.get("nextCursor") is not None:
        raise ValueError("incomplete listing")
    result = {}
    for tool in manifest["tools"]:
        name = tool.get("name") if isinstance(tool, dict) else None
        if not isinstance(name, str) or not name.strip() or name in result:
            raise ValueError("invalid or duplicate name")
        schema = tool.get("inputSchema")
        if not isinstance(schema, dict) or schema.get("type") != "object":
            raise ValueError("object inputSchema required")
        dialect = schema.get("$schema", Draft202012Validator.META_SCHEMA["$id"])
        if dialect != Draft202012Validator.META_SCHEMA["$id"]:
            raise ValueError("expected JSON Schema 2020-12")
        Draft202012Validator.check_schema(schema)
        # Empty registry: jsonschema must never retrieve schemas over the network.
        result[name] = Draft202012Validator(schema, registry=Registry())
    return result


def _rows(text):
    for line, value in enumerate(text.split("\n"), 1):
        if value.strip():
            yield line, _parse(value)


def compare(before, after, calls):
    """Accept tools/list results and JSONL text. Return a value-free report."""
    old, new = _validators(before), _validators(after)
    counts = Counter()
    findings = []
    for line, row in _rows(calls):
        if not isinstance(row, dict):
            raise ValueError("invalid call")
        if "method" in row:
            if row["method"] != "tools/call" or not isinstance(row.get("params"), dict):
                raise ValueError("expected tools/call")
            row = row["params"]
        if not set(row).issubset({"name", "arguments", "_meta", "task"}):
            raise ValueError("unexpected tools/call fields")
        name, args = row.get("name"), row.get("arguments", {})
        if not isinstance(name, str) or not name.strip() or not isinstance(args, dict):
            raise ValueError("invalid call fields")
        reason = None
        if name not in old:
            status = "unknown_baseline"
        elif not old[name].is_valid(args):
            status = "invalid_baseline"
        elif name not in new:
            status = "removed"
        else:
            error = next(new[name].iter_errors(args), None)
            status = "accepted" if error is None else "rejected"
            if error is not None:
                reason = error.validator or "false_schema"
        counts[status] += 1
        if status != "accepted":
            item = {"line": line, "status": status}
            if reason:
                item["keyword"] = reason
            findings.append(item)
    if not counts:
        raise ValueError("no calls")
    return {"total": sum(counts.values()), "counts": dict(counts), "findings": findings}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("before", "after", "calls"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args(argv)
    try:
        report = compare(
            _parse(args.before.read_text(encoding="utf8")),
            _parse(args.after.read_text(encoding="utf8")),
            args.calls.read_text(encoding="utf8"),
        )
    except Exception:
        # Validation exceptions may embed entire inputs, including credentials.
        print(
            "Cannot compare. Check files, JSONL records, schema dialect and local references.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(report, sort_keys=True, indent=2))
    counts = report["counts"]
    if "unknown_baseline" in counts or "invalid_baseline" in counts:
        return 2
    return int("removed" in counts or "rejected" in counts)


if __name__ == "__main__":
    sys.exit(main())
