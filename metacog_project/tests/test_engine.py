from __future__ import annotations

import unittest
from unittest.mock import patch

from metacog.config import AuditConfig, MetacogConfig, StorageConfig
from metacog.engine import MetacogEngine


class TestEngine(unittest.TestCase):
    def _make_engine(self) -> MetacogEngine:
        cfg = MetacogConfig(
            storage=StorageConfig(enabled=False),
            audit=AuditConfig(enabled=False),
        )
        return MetacogEngine(cfg)

    def test_handshake_roundtrip(self) -> None:
        e = self._make_engine()
        try:
            raw = e.handshake()
            env = e._protocol.decode(raw)
            self.assertEqual(env.message_type, "handshake")
            self.assertEqual(env.role, "system")
            self.assertEqual(env.payload.get("agent_name"), "metacog")
            self.assertEqual(env.payload.get("protocol_version"), e._config.protocol_version)
        finally:
            e.close()

    def test_describe_self_has_capabilities(self) -> None:
        e = self._make_engine()
        try:
            desc = e.describe_self()
            self.assertIsInstance(desc, dict)
            self.assertIn("capabilities", desc)
            self.assertIs(desc["capabilities"].get("self_description"), True)
        finally:
            e.close()

    def test_solve_math(self) -> None:
        e = self._make_engine()
        try:
            sol = e.solve_math("2+2")
            self.assertTrue(sol.get("ok"))
            self.assertEqual(sol.get("kind"), "arithmetic")
            self.assertEqual(sol.get("exact"), "4")
        finally:
            e.close()

    def test_submit_feedback(self) -> None:
        e = self._make_engine()
        try:
            out = e.submit_feedback("good", note="nice")
            self.assertIn("weights", out)
            self.assertIn("total_feedback", out)
            self.assertGreaterEqual(int(out["total_feedback"]), 1)
        finally:
            e.close()

    def test_process_input(self) -> None:
        e = self._make_engine()
        try:
            out = e.process_input("请写一个最小示例。要求规范。")
            self.assertEqual(out.envelope.message_type, "output")
            self.assertIn("元认知", out.envelope.payload.get("text", ""))
            self.assertGreaterEqual(out.quality_full.score, 0.0)
            self.assertGreaterEqual(out.quality_full.confidence, 0.0)
            self.assertIn("intent", out.intent)
        finally:
            e.close()

    def test_process_input_safe_returns_output_envelope_on_success(self) -> None:
        e = self._make_engine()
        try:
            env = e.process_input_safe("请写一个最小示例。要求规范。")
            self.assertEqual(env.message_type, "output")
        finally:
            e.close()

    def test_process_input_safe_returns_error_envelope_when_processing_raises(self) -> None:
        e = self._make_engine()
        try:
            with patch.object(MetacogEngine, "process_input", side_effect=RuntimeError("boom")):
                env = e.process_input_safe("anything")
            self.assertEqual(env.message_type, "error")
            self.assertIn("RuntimeError: boom", env.payload.get("text", ""))
        finally:
            e.close()

    def test_process_input_safe_falls_back_when_envelope_validation_fails(self) -> None:
        e = self._make_engine()
        try:
            with patch.object(MetacogEngine, "process_input", side_effect=RuntimeError("boom")):
                with patch("metacog.engine.MessageEnvelope.validate", side_effect=Exception("invalid")):
                    env = e.process_input_safe("anything")
            self.assertEqual(env.message_type, "error")
            self.assertEqual(env.payload.get("text"), "internal error")
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
