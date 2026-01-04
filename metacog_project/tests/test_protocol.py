from __future__ import annotations

import unittest

from metacog.config import MetacogConfig
from metacog.protocol.messages import MessageEnvelope
from metacog.protocol.protocol import Protocol


class TestProtocol(unittest.TestCase):
    def test_handshake_roundtrip(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        hs = p.handshake()
        raw = p.encode(hs)
        decoded = p.decode(raw)
        self.assertEqual(decoded.message_type, "handshake")
        self.assertEqual(decoded.protocol_version, cfg.protocol_version)

    def test_reject_wrong_version(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        env = MessageEnvelope(protocol_version="9.9", message_type="event", role="system", payload={})
        with self.assertRaises(Exception):
            p.encode(env)


if __name__ == "__main__":
    unittest.main()

