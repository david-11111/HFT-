from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from metacog.config import AuditConfig, MetacogConfig, StorageConfig
from metacog.errors import ValidationError


class TestMetacogConfigLoadJson(unittest.TestCase):
    def _write(self, path: Path, data) -> None:
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def _write_raw(self, path: Path, raw: str) -> None:
        path.write_text(raw, encoding="utf-8")

    def test_load_json_accepts_empty_object(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, {})
            cfg = MetacogConfig.load_json(path)
            self.assertEqual(cfg.protocol_version, "1.0")
            self.assertEqual(cfg.agent_name, "metacog")

    def test_load_json_treats_null_sections_as_empty_objects(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, {"budgets": None, "safety": None, "weights": None, "memory": None})
            cfg = MetacogConfig.load_json(path)
            self.assertIsInstance(cfg, MetacogConfig)

    def test_load_json_rejects_non_object_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, [])
            with self.assertRaises(ValidationError):
                _ = MetacogConfig.load_json(path)

    def test_load_json_rejects_null_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write_raw(path, "null")
            with self.assertRaises(ValidationError):
                _ = MetacogConfig.load_json(path)

    def test_load_json_raises_on_invalid_json_syntax(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write_raw(path, '{"budgets":')
            with self.assertRaises(json.JSONDecodeError):
                _ = MetacogConfig.load_json(path)

    def test_load_json_rejects_non_object_sections(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, {"budgets": 123})
            with self.assertRaises(ValidationError):
                _ = MetacogConfig.load_json(path)

    def test_load_json_allows_missing_sections_and_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, {"budgets": {"max_messages": 10}})
            cfg = MetacogConfig.load_json(path)
            self.assertEqual(cfg.budgets.max_messages, 10)
            self.assertEqual(cfg.budgets.max_chars_total, 24_000)

    def test_load_json_rejects_type_mismatch_in_nested_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, {"budgets": {"max_messages": "nope"}})
            with self.assertRaises(ValidationError):
                _ = MetacogConfig.load_json(path)

    def test_load_json_rejects_unknown_keys_in_nested_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, {"budgets": {"does_not_exist": 1}})
            with self.assertRaises(TypeError):
                _ = MetacogConfig.load_json(path)

    def test_load_json_applies_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(
                path,
                {
                    "budgets": {"max_messages": 10},
                    "protocol_version": "2.0",
                    "agent_name": "agent-x",
                },
            )
            cfg = MetacogConfig.load_json(path)
            self.assertEqual(cfg.budgets.max_messages, 10)
            self.assertEqual(cfg.protocol_version, "2.0")
            self.assertEqual(cfg.agent_name, "agent-x")

    def test_load_json_rejects_empty_protocol_version(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, {"protocol_version": ""})
            with self.assertRaises(ValidationError):
                _ = MetacogConfig.load_json(path)

    def test_load_json_rejects_empty_agent_name(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cfg.json"
            self._write(path, {"agent_name": ""})
            with self.assertRaises(ValidationError):
                _ = MetacogConfig.load_json(path)


class TestConfigValidate(unittest.TestCase):
    def test_storage_validate_rejects_non_bool_enabled(self) -> None:
        with self.assertRaises(ValidationError):
            StorageConfig(enabled="yes").validate()  # type: ignore[arg-type]

    def test_storage_validate_rejects_empty_path(self) -> None:
        with self.assertRaises(ValidationError):
            StorageConfig(path="").validate()

    def test_storage_validate_rejects_invalid_path_chars(self) -> None:
        for bad in ["a\x00b", "a\nb", "a\rb"]:
            with self.assertRaises(ValidationError):
                StorageConfig(path=bad).validate()

    def test_audit_validate_rejects_non_bool_enabled(self) -> None:
        with self.assertRaises(ValidationError):
            AuditConfig(enabled=1).validate()  # type: ignore[arg-type]

    def test_audit_validate_rejects_empty_directory_or_filename(self) -> None:
        with self.assertRaises(ValidationError):
            AuditConfig(directory="").validate()
        with self.assertRaises(ValidationError):
            AuditConfig(filename="").validate()

    def test_audit_validate_rejects_invalid_directory_chars(self) -> None:
        for bad in ["a\x00b", "a\nb", "a\rb"]:
            with self.assertRaises(ValidationError):
                AuditConfig(directory=bad).validate()

    def test_audit_validate_rejects_invalid_filename_chars(self) -> None:
        for bad in ["a\x00b", "a\nb", "a\rb", "a/b", r"a\b"]:
            with self.assertRaises(ValidationError):
                AuditConfig(filename=bad).validate()

    def test_audit_validate_enforces_numeric_ranges(self) -> None:
        with self.assertRaises(ValidationError):
            AuditConfig(max_bytes=9999).validate()
        with self.assertRaises(ValidationError):
            AuditConfig(max_bytes=200_000_001).validate()
        with self.assertRaises(ValidationError):
            AuditConfig(backups=-1).validate()
        with self.assertRaises(ValidationError):
            AuditConfig(backups=101).validate()
