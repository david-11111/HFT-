from __future__ import annotations

import unittest
from unittest import mock

from metacog.evolution.sources.http_source import HttpSourceConfig, HttpTaskSource
from metacog.errors import ValidationError


class _FakeResp:
    def __init__(self, body: bytes, headers: dict[str, str] | None = None) -> None:
        self._body = body
        self.headers = headers or {}

    def read(self, n: int) -> bytes:
        return self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return None


class TestHttpSource(unittest.TestCase):
    def test_config_validation_errors(self) -> None:
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="", allow_hosts=["x"]).validate()
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="ftp://example.com/x", allow_hosts=["example.com"]).validate()
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="https://example.com/x", allow_hosts=[]).validate()
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="https://example.com/x", allow_hosts=["user@x"]).validate()
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="https://example.com/x", allow_hosts=["x:80"]).validate()
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="https://example.com/x", allow_hosts=["example.com"], timeout_s=0).validate()
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="https://example.com/x", allow_hosts=["example.com"], max_bytes=0).validate()
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="https://example.com/x", allow_hosts=["example.com"], max_tasks=0).validate()
        with self.assertRaises(ValidationError):
            HttpSourceConfig(url="https://example.com/x", allow_hosts=["example.com"], bearer_token="x" * 5000).validate()

    def test_reject_host_not_allowed(self) -> None:
        cfg = HttpSourceConfig(url="https://example.com/tasks.json", allow_hosts=["good.com"])
        src = HttpTaskSource(cfg)
        r = src.fetch_tasks()
        self.assertFalse(r.ok)
        self.assertEqual(r.notes, "host_not_allowed")

    def test_accept_valid_payload(self) -> None:
        body = '{"tasks":[{"prompt":"求解2x+5=11中的x","tags":["math"]},{"prompt":"  ","tags":[]},{"prompt":"A"}]}'.encode(
            "utf-8"
        )
        cfg = HttpSourceConfig(url="https://example.com/tasks.json", allow_hosts=["example.com"])
        src = HttpTaskSource(cfg)
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(body, headers={"Content-Length": str(len(body))})):
            r = src.fetch_tasks()
        self.assertTrue(r.ok)
        self.assertEqual(r.accepted, 2)
        self.assertEqual(r.rejected, 1)
        self.assertEqual(r.tasks[0]["prompt"], "求解2x+5=11中的x")

    def test_enforce_max_bytes(self) -> None:
        body = b'{"tasks":[{"prompt":"A"}]}' + b"x" * 50
        cfg = HttpSourceConfig(url="https://example.com/tasks.json", allow_hosts=["example.com"], max_bytes=10)
        src = HttpTaskSource(cfg)
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(body, headers={"Content-Length": str(len(body))})):
            r = src.fetch_tasks()
        self.assertFalse(r.ok)
        self.assertEqual(r.notes, "http_response_too_large")

    def test_accept_demo_title_as_prompt(self) -> None:
        body = '{"userId":1,"id":1,"title":"demo task title","completed":false}'.encode("utf-8")
        cfg = HttpSourceConfig(url="https://example.com/todos/1", allow_hosts=["example.com"])
        src = HttpTaskSource(cfg)
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(body, headers={"Content-Length": str(len(body))})):
            r = src.fetch_tasks()
        self.assertTrue(r.ok)
        self.assertEqual(r.accepted, 1)
        self.assertEqual(r.tasks[0]["prompt"], "demo task title")

    def test_fetch_failed_and_decode_failed_and_schema_mismatch(self) -> None:
        cfg = HttpSourceConfig(url="https://example.com/tasks.json", allow_hosts=["example.com"])
        src = HttpTaskSource(cfg)

        with mock.patch("urllib.request.urlopen", side_effect=RuntimeError("boom")):
            r = src.fetch_tasks()
        self.assertFalse(r.ok)
        self.assertTrue(r.notes.startswith("fetch_failed:"))

        body = b"\xff\xfe\xfd"
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(body)):
            r2 = src.fetch_tasks()
        self.assertFalse(r2.ok)
        self.assertEqual(r2.notes, "decode_failed")

        body2 = '{"x":1}'.encode("utf-8")
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(body2)):
            r3 = src.fetch_tasks()
        self.assertFalse(r3.ok)
        self.assertEqual(r3.notes, "json_schema_mismatch")

    def test_accept_list_schema_and_task_title_fallback(self) -> None:
        body = '[{"title":"t1"},{"prompt":"ok","tags":null},"bad"]'.encode("utf-8")
        cfg = HttpSourceConfig(url="https://example.com/tasks.json", allow_hosts=["example.com"], max_tasks=10)
        src = HttpTaskSource(cfg)
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(body)):
            r = src.fetch_tasks()
        self.assertTrue(r.ok)
        self.assertEqual(r.accepted, 2)
        self.assertEqual(r.rejected, 1)


if __name__ == "__main__":
    unittest.main()
