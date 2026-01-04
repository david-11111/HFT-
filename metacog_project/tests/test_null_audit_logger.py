from __future__ import annotations

import os
import tempfile
import unittest

from metacog.audit.logger import NullAuditLogger
from metacog.errors import ValidationError


class TestNullAuditLogger(unittest.TestCase):
    def test_noop_does_not_create_log_dir(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            old = os.getcwd()
            os.chdir(d)
            try:
                a = NullAuditLogger()
                a.log_event("handshake", trace_id="t1", data={"x": 1})
                a.log_event("feedback", level="warning", data={"label": "good"})
                a.log_event("err", level="error", data={"e": "x"})
                # When disabled, it must not create the default directory.
                self.assertFalse(os.path.exists("metacog_logs"))
            finally:
                os.chdir(old)

    def test_validation_still_applies(self) -> None:
        a = NullAuditLogger()
        with self.assertRaises(ValidationError):
            a.log_event("")  # invalid event_type
        with self.assertRaises(ValidationError):
            a.log_event("x" * 200)  # too long
        with self.assertRaises(ValidationError):
            a.log_event("ok", level="fatal")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            a.log_event("ok", data="nope")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()

