from __future__ import annotations

import unittest

from metacog.config import MetacogConfig
from metacog.protocol.messages import MessageEnvelope
from metacog.protocol.protocol import Protocol


class TestProtocolSchema(unittest.TestCase):
    def test_reject_non_string_text(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        env = MessageEnvelope(
            protocol_version=cfg.protocol_version,
            message_type="event",
            role="system",
            payload={"text": 123},
        )
        with self.assertRaises(Exception):
            p.encode(env)

    def test_allow_handshake(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        raw = p.encode(p.handshake())
        decoded = p.decode(raw)
        self.assertEqual(decoded.message_type, "handshake")

    def test_reject_too_many_payload_keys(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        payload = {"text": "ok", **{f"k{i}": i for i in range(300)}}
        env = MessageEnvelope(
            protocol_version=cfg.protocol_version,
            message_type="event",
            role="system",
            payload=payload,
        )
        with self.assertRaises(Exception):
            p.encode(env)

    def test_reject_handshake_capabilities_type(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        env = MessageEnvelope(
            protocol_version=cfg.protocol_version,
            message_type="handshake",
            role="system",
            payload={"capabilities": "bad"},
        )
        with self.assertRaises(Exception):
            p.encode(env)

    def test_reject_feedback_label_type(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        env = MessageEnvelope(
            protocol_version=cfg.protocol_version,
            message_type="feedback",
            role="user",
            payload={"text": "ok", "label": 123},
        )
        with self.assertRaises(Exception):
            p.encode(env)


if __name__ == "__main__":
    unittest.main()
