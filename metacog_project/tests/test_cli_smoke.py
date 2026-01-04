from __future__ import annotations

import io
import json
import tempfile
import unittest
from dataclasses import dataclass
from contextlib import redirect_stdout
from pathlib import Path

from metacog.cli import main


class TestCliSmoke(unittest.TestCase):
    @dataclass(frozen=True, slots=True)
    class _TmpCfg:
        td: tempfile.TemporaryDirectory
        path: Path

        def close(self) -> None:
            self.td.cleanup()

    def _make_cfg(self, *, storage_enabled: bool) -> "_TmpCfg":
        td = tempfile.TemporaryDirectory()
        cfg_path = Path(td.name) / "cfg.json"
        cfg = {
            "storage": {"enabled": bool(storage_enabled), "path": str(Path(td.name) / "state.sqlite3")},
            "audit": {"enabled": False, "directory": "metacog_logs", "filename": "metacog_audit.log"},
        }
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        return TestCliSmoke._TmpCfg(td=td, path=cfg_path)

    def test_handshake(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "handshake"])
            self.assertEqual(rc, 0)
            raw = buf.getvalue().strip()
            msg = json.loads(raw)
            self.assertEqual(msg.get("message_type"), "handshake")
        finally:
            cfg.close()

    def test_describe(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "describe"])
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertEqual(obj.get("identity", {}).get("agent_name"), "metacog")
        finally:
            cfg.close()

    def test_state_and_regress(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            for cmd in ["state", "regress"]:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["--config", str(cfg.path), cmd])
                self.assertEqual(rc, 0)
                obj = json.loads(buf.getvalue())
                self.assertIsInstance(obj, dict)
        finally:
            cfg.close()

    def test_run_math_feedback(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "run", "hello"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertIn("message", payload)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "math", "2*(3+4)"])
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertIsInstance(obj, dict)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "feedback", "good", "--note", "ok"])
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertIsInstance(obj, dict)
        finally:
            cfg.close()

    def test_repl_empty_input(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            buf = io.StringIO()
            stdin = io.StringIO("")
            orig_stdin = None
            try:
                import sys

                orig_stdin = sys.stdin
                sys.stdin = stdin
                with redirect_stdout(buf):
                    rc = main(["--config", str(cfg.path), "repl"])
            finally:
                if orig_stdin is not None:
                    sys.stdin = orig_stdin
            self.assertEqual(rc, 0)
        finally:
            cfg.close()

    def test_repl_help_and_exit(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            buf = io.StringIO()
            stdin = io.StringIO("/help\n/handshake\n/describe\n/feedback good ok\n/exit\n")
            orig_stdin = None
            try:
                import sys

                orig_stdin = sys.stdin
                sys.stdin = stdin
                with redirect_stdout(buf):
                    rc = main(["--config", str(cfg.path), "repl"])
            finally:
                if orig_stdin is not None:
                    sys.stdin = orig_stdin
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("commands:", out)
        finally:
            cfg.close()

    def test_default_cmd_enters_repl(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            buf = io.StringIO()
            stdin = io.StringIO("")
            orig_stdin = None
            try:
                import sys

                orig_stdin = sys.stdin
                sys.stdin = stdin
                with redirect_stdout(buf):
                    rc = main(["--config", str(cfg.path)])
            finally:
                if orig_stdin is not None:
                    sys.stdin = orig_stdin
            self.assertEqual(rc, 0)
            self.assertIn("metacog repl", buf.getvalue())
        finally:
            cfg.close()

    def test_queue_and_daemon(self) -> None:
        cfg = self._make_cfg(storage_enabled=True)
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "queue", "add", "hello", "--tag", "t1"])
            self.assertEqual(rc, 0)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "queue", "list"])
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertIn("tasks", obj)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "queue", "clear"])
            self.assertEqual(rc, 0)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(
                    [
                        "--config",
                        str(cfg.path),
                        "daemon",
                        "--max-iters",
                        "1",
                        "--tasks",
                        "1",
                        "--bundles",
                        "1",
                        "--no-file-reports",
                    ]
                )
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertIsInstance(obj, dict)
        finally:
            cfg.close()

    def test_validate_and_analyze_commands(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            empty_dir = Path(cfg.path.parent) / "ticks"
            empty_dir.mkdir(parents=True, exist_ok=True)

            fee_cfg = Path(cfg.path.parent) / "fee.json"
            fee_cfg.write_text("{}", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "validate-tick", str(empty_dir)])
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertEqual(obj.get("files_scanned"), 0)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(
                    ["--config", str(cfg.path), "validate-fee", str(empty_dir), "--fee-config", str(fee_cfg)]
                )
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertEqual(obj.get("files_scanned"), 0)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "analyze-edge", str(empty_dir)])
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertEqual(obj.get("files_scanned"), 0)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "backtest-mm", str(empty_dir), "--max-files", "1"])
            self.assertEqual(rc, 2)
            obj = json.loads(buf.getvalue())
            self.assertFalse(obj.get("ok", True))
        finally:
            cfg.close()

    def test_evolve_command(self) -> None:
        cfg = self._make_cfg(storage_enabled=False)
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(cfg.path), "evolve", "请输出 安全 和 测试 两个小节"])
            self.assertEqual(rc, 0)
            obj = json.loads(buf.getvalue())
            self.assertIn("report", obj)
        finally:
            cfg.close()


if __name__ == "__main__":
    unittest.main()
