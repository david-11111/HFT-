from __future__ import annotations

import unittest

from metacog.evolution.verifiers import JsonSchemaLiteVerifier


class TestJsonSchemaLiteVerifier(unittest.TestCase):
    def test_no_json_object(self) -> None:
        v = JsonSchemaLiteVerifier(root_keys=("answer",))
        r = v.verify(prompt="x", output_text="no json here", metadata={})
        self.assertFalse(r.ok)
        self.assertIn("no_json_object", r.failures)

    def test_json_parse_failed(self) -> None:
        v = JsonSchemaLiteVerifier(root_keys=("answer",))
        r = v.verify(prompt="x", output_text="{not json}", metadata={})
        self.assertFalse(r.ok)
        self.assertIn("json_parse_failed", r.failures)
        self.assertIn("error", r.details)

    def test_json_not_object(self) -> None:
        v = JsonSchemaLiteVerifier(root_keys=("answer",))
        r = v.verify(prompt="x", output_text="[1,2,3]", metadata={})
        self.assertFalse(r.ok)
        self.assertIn("no_json_object", r.failures)

        r2 = v.verify(prompt="x", output_text='{"a":1} [1]', metadata={})
        # heuristic extracts first {...} which is an object; keep as separate case
        self.assertIn("missing_key:answer", r2.failures)

    def test_missing_key(self) -> None:
        v = JsonSchemaLiteVerifier(root_keys=("answer", "safety"))
        r = v.verify(prompt="x", output_text='{"answer":"ok"}', metadata={})
        self.assertFalse(r.ok)
        self.assertIn("missing_key:safety", r.failures)

    def test_ok_when_all_keys_present(self) -> None:
        v = JsonSchemaLiteVerifier(root_keys=("answer", "safety"))
        r = v.verify(prompt="x", output_text='prefix {"answer":"ok","safety":["budgets"]} suffix', metadata={})
        self.assertTrue(r.ok)
        self.assertEqual(r.failures, [])


if __name__ == "__main__":
    unittest.main()

