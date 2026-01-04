from __future__ import annotations

import unittest

from metacog.audit.redaction import Redactor, RedactionConfig


class TestAuditRedaction(unittest.TestCase):
    def test_redact_secret_like(self) -> None:
        r = Redactor(RedactionConfig())
        s = "token=sk-abcdefghijklmnopqrstuvwxyz123456"
        out = r.redact_str(s)
        self.assertIn("[REDACTED_SECRET]", out)

    def test_redact_email(self) -> None:
        r = Redactor(RedactionConfig())
        out = r.redact_str("contact me at test.user@example.com please")
        self.assertIn("@example.com", out)
        self.assertIn("***", out)

    def test_redact_dict(self) -> None:
        r = Redactor(RedactionConfig())
        obj = {"a": "sk-abcdefghijklmnopqrstuvwxyz123456", "b": ["test.user@example.com"]}
        out = r.redact(obj)
        self.assertEqual(out["a"], "[REDACTED_SECRET]")
        self.assertIn("***@example.com", out["b"][0])


if __name__ == "__main__":
    unittest.main()

