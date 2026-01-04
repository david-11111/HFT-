from __future__ import annotations

import threading
import unittest

from metacog.config import MetacogConfig
from metacog.protocol.channel import InProcessChannel
from metacog.protocol.messages import MessageEnvelope
from metacog.protocol.protocol import Protocol


class TestInProcessChannel(unittest.TestCase):
    def test_send_recv_roundtrip(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        ch = InProcessChannel(p, max_queue=10)

        env = MessageEnvelope(protocol_version=cfg.protocol_version, message_type="event", role="user", payload={})
        env.validate()
        ch.send(env)

        got = ch.recv(timeout_s=0.1)
        self.assertIsNotNone(got)
        assert got is not None
        self.assertEqual(got.message_type, "event")

        stats = ch.stats()
        self.assertEqual(stats.sent, 1)
        self.assertEqual(stats.received, 1)

    def test_request_reply_success(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        ch = InProcessChannel(p, max_queue=50)

        req = MessageEnvelope(
            protocol_version=cfg.protocol_version,
            message_type="event",
            role="user",
            payload={"text": "req"},
            trace_id="t1",
        )
        rep = MessageEnvelope(
            protocol_version=cfg.protocol_version,
            message_type="event",
            role="agent",
            payload={"text": "rep"},
            trace_id="t1",
        )
        req.validate()
        rep.validate()

        def _responder() -> None:
            got = ch.recv(timeout_s=1.0)
            if got is None:
                return
            ch.send(rep)

        t = threading.Thread(target=_responder, daemon=True)
        t.start()
        got = ch.request_reply(req, timeout_s=1.0)
        self.assertEqual(got.trace_id, "t1")
        self.assertEqual(got.payload.get("text"), "rep")

    def test_request_reply_timeout(self) -> None:
        cfg = MetacogConfig()
        p = Protocol(cfg)
        ch = InProcessChannel(p, max_queue=10)

        req = MessageEnvelope(
            protocol_version=cfg.protocol_version,
            message_type="event",
            role="user",
            payload={"text": "req"},
            trace_id="t-timeout",
        )
        req.validate()
        with self.assertRaises(Exception):
            ch.request_reply(req, timeout_s=0.05)


if __name__ == "__main__":
    unittest.main()
