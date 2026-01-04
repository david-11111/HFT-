from __future__ import annotations

import unittest
from unittest.mock import patch

from metacog.reflection.reflection import SelfReflector
from metacog.reflection.session import ProcessingSession
from metacog.errors import ValidationError


class TestSelfReflector(unittest.TestCase):
    def test_self_reflect_requires_processing_session(self) -> None:
        r = SelfReflector()
        with self.assertRaises(ValidationError):
            r.self_reflect("nope")  # type: ignore[arg-type]

    def test_reflect_validation(self) -> None:
        r = SelfReflector()
        with self.assertRaises(ValidationError):
            r.reflect(
                intent_type="instruction",
                intent_summary="x",
                context_stats={},
                output_text=123,  # type: ignore[arg-type]
                quality_overall=0.9,
                quality_warnings=[],
            )
        with self.assertRaises(ValidationError):
            r.reflect(
                intent_type="instruction",
                intent_summary="x",
                context_stats={},
                output_text="ok",
                quality_overall="bad",  # type: ignore[arg-type]
                quality_warnings=[],
            )

    def test_reflect_adds_issues_and_session_reflection(self) -> None:
        r = SelfReflector()
        sess = ProcessingSession(session_id="s1", created_at_ms=1)
        sess.add_decision("d1", "why", confidence=0.2)
        try:
            with sess.step("step1"):
                raise RuntimeError("boom")
        except RuntimeError:
            pass

        out = r.reflect(
            intent_type="instruction",
            intent_summary="不要这样做",
            context_stats={"summarized": True, "total_chars": 10},
            output_text="可以这样做。",  # contradiction
            quality_overall=0.4,
            quality_warnings=["w1"],
            risks={"has_secret_like": True, "has_pii_like": False, "has_dangerous_commands": False},
            session=sess,
        )
        self.assertFalse(out.ok)
        self.assertIn("session_reflection", out.metadata)
        self.assertTrue(any("整体质量" in s for s in out.issues))

    def test_reflect_session_reflection_failure_is_captured(self) -> None:
        r = SelfReflector()
        sess = ProcessingSession(session_id="s1", created_at_ms=1)
        with patch.object(r, "self_reflect", side_effect=RuntimeError("nope")):
            out = r.reflect(
                intent_type="instruction",
                intent_summary="x",
                context_stats={},
                output_text="ok but short",
                quality_overall=0.9,
                quality_warnings=[],
                session=sess,
            )
        self.assertTrue(any("session" in s for s in out.issues))


if __name__ == "__main__":
    unittest.main()

