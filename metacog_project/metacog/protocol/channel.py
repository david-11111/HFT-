from __future__ import annotations

from dataclasses import dataclass
from queue import Queue, Empty
from threading import RLock
from typing import Any
import time

from ..errors import ProtocolError, ValidationError
from .messages import MessageEnvelope
from .protocol import Protocol


@dataclass(frozen=True, slots=True)
class ChannelStats:
    sent: int
    received: int
    dropped: int

    def to_dict(self) -> dict[str, Any]:
        return {"sent": self.sent, "received": self.received, "dropped": self.dropped}


class InProcessChannel:
    """In-process message channel to connect 'cognitive' and 'metacognitive' layers.

    - Uses a bounded Queue to prevent unbounded memory growth.
    - Messages are protocol-encoded JSON strings.
    """

    def __init__(self, protocol: Protocol, *, max_queue: int = 2000) -> None:
        if not isinstance(max_queue, int) or max_queue <= 0 or max_queue > 1_000_000:
            raise ValidationError("max_queue out of range")
        self._p = protocol
        self._q: "Queue[str]" = Queue(maxsize=max_queue)
        self._lock = RLock()
        self._sent = 0
        self._recv = 0
        self._drop = 0

    def stats(self) -> ChannelStats:
        with self._lock:
            return ChannelStats(sent=self._sent, received=self._recv, dropped=self._drop)

    def send(self, env: MessageEnvelope) -> None:
        """Encode and enqueue a message. Drops if queue is full."""
        raw = self._p.encode(env)
        with self._lock:
            try:
                self._q.put_nowait(raw)
                self._sent += 1
            except Exception:
                self._drop += 1

    def recv(self, *, timeout_s: float = 0.0) -> MessageEnvelope | None:
        """Receive and decode a message; returns None on timeout."""
        if not isinstance(timeout_s, (float, int)) or float(timeout_s) < 0:
            raise ValidationError("timeout_s must be >= 0")
        try:
            raw = self._q.get(timeout=float(timeout_s)) if timeout_s > 0 else self._q.get_nowait()
        except Empty:
            return None
        env = self._p.decode(raw)
        with self._lock:
            self._recv += 1
        return env

    def request_reply(
        self,
        request: MessageEnvelope,
        *,
        timeout_s: float = 2.0,
        match_trace_id: bool = True,
    ) -> MessageEnvelope:
        """Send request and wait for reply with same trace_id."""
        request.validate()
        self.send(request)
        deadline = time.monotonic() + float(timeout_s)
        while time.monotonic() < deadline:
            try:
                raw = self._q.get(timeout=0.05)
            except Empty:
                continue
            msg = self._p.decode(raw)
            with self._lock:
                self._recv += 1

            if msg.message_id == request.message_id:
                try:
                    self._q.put_nowait(raw)
                except Exception:
                    with self._lock:
                        self._drop += 1
                time.sleep(0.01)
                continue

            if match_trace_id and msg.trace_id != request.trace_id:
                try:
                    self._q.put_nowait(raw)
                except Exception:
                    with self._lock:
                        self._drop += 1
                continue
            return msg
        raise ProtocolError("request_reply timeout")
