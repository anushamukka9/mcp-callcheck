import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from mcp_callcheck import compare, main


def manifest(**schema):
    return {"tools": [{"name": "lookup", "inputSchema": {"type": "object", **schema}}]}


CALL = '{"name":"lookup","arguments":{"q":"private-123"}}'


class Calls(unittest.TestCase):
    def test_demo(self):
        args = ["examples/before.json", "examples/after.json", "examples/calls.jsonl"]
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main(args), 1)
            self.assertEqual(
                json.loads(out.getvalue())["counts"],
                {"accepted": 1, "rejected": 1, "removed": 1},
            )
        with redirect_stdout(StringIO()):
            self.assertEqual(main([args[0], args[0], args[2]]), 0)

    def test_nested_ref(self):
        schema = manifest(
            properties={"q": {"$ref": "#/$defs/key"}},
            **{"$defs": {"key": {"type": "integer"}}},
        )
        result = compare(manifest(), schema, CALL)
        self.assertEqual(result["findings"][0]["keyword"], "type")
        self.assertNotIn("private", str(result))

    def test_baseline_and_line_numbers(self):
        result = compare(
            manifest(required=["id"]), manifest(), CALL + '\n\n{"name":"unexpected"}'
        )
        self.assertEqual(
            result["findings"],
            [
                {"line": 1, "status": "invalid_baseline"},
                {"line": 3, "status": "unknown_baseline"},
            ],
        )

    def test_invalid(self):
        for text in (
            "",
            "[]",
            '{"method":"ping"}',
            '{"name":"lookup","arguments":42}',
            '{"name":"lookup","name":"other"}',
            '{"name":"lookup","id":NaN}',
        ):
            with self.assertRaises(ValueError):
                compare(manifest(), manifest(), text)

    def test_bad_listing(self):
        for bad in (
            {"tools": [], "nextCursor": "more"},
            {"tools": manifest()["tools"] * 2},
            manifest(**{"$schema": "other"}),
        ):
            with self.assertRaises(ValueError):
                compare(bad, manifest(), CALL)

    def test_cli_invalid_and_offline(self):
        with tempfile.TemporaryDirectory() as temp, patch("socket.socket") as sock:
            path = Path(temp) / "input"
            trace = Path(temp) / "calls"
            trace.write_text(CALL)
            for data in (
                manifest(required=["missing"]),
                manifest(**{"$ref": "https://example.invalid/private-123"}),
                manifest(type="private-123"),
            ):
                path.write_text(json.dumps(data))
                with (
                    redirect_stdout(StringIO()) as out,
                    redirect_stderr(StringIO()) as err,
                ):
                    self.assertEqual(main([str(path), str(path), str(trace)]), 2)
                    self.assertNotIn("private", out.getvalue() + err.getvalue())
            sock.assert_not_called()

    def test_optional_change(self):
        self.assertEqual(
            compare(
                manifest(), manifest(properties={"page": {"type": "number"}}), CALL
            )["counts"],
            {"accepted": 1},
        )

    def test_additional_properties(self):
        result = compare(manifest(), manifest(additionalProperties=False), CALL)
        self.assertEqual(result["findings"][0]["keyword"], "additionalProperties")

    def test_overflow_and_typo(self):
        for trace in (
            '{"name":"lookup","arguments":{"n":1e999}}',
            '{"name":"lookup","argument":{}}',
        ):
            with self.assertRaises(ValueError):
                compare(manifest(), manifest(), trace)

    def test_unicode_line_separator_in_argument(self):
        result = compare(manifest(), manifest(), CALL.replace("private", "x\u2028y"))
        self.assertEqual(result["total"], 1)

    def test_mixed_results_do_not_hide_regression(self):
        cases = CALL + '\n{"name":"other"}'
        report = compare(manifest(), manifest(required=["page"]), cases)
        self.assertEqual(report["counts"], {"rejected": 1, "unknown_baseline": 1})
