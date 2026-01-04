from __future__ import annotations

import os
import tempfile
import unittest

from metacog.errors import ValidationError
from metacog.evolution.assets import AssetRegistry, CapabilityAsset, _sha256_file
from metacog.storage.sqlite_store import SQLiteStore
from metacog.util.safe_json import dumps_canonical


class TestEvolutionAssets(unittest.TestCase):
    def test_capability_asset_validate_errors(self) -> None:
        with self.assertRaises(ValidationError):
            CapabilityAsset(kind="bad", name="x", version="1", paths=[]).validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            CapabilityAsset(kind="parser", name="", version="1", paths=[]).validate()
        with self.assertRaises(ValidationError):
            CapabilityAsset(kind="parser", name="x", version="", paths=[]).validate()
        with self.assertRaises(ValidationError):
            CapabilityAsset(kind="parser", name="x", version="1", paths="x").validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            CapabilityAsset(kind="parser", name="x", version="1", paths=["p"] * 101).validate()
        with self.assertRaises(ValidationError):
            CapabilityAsset(kind="parser", name="x", version="1", paths=["p"], enabled=1).validate()  # type: ignore[arg-type]

    def test_capability_asset_from_dict_sanitizes_and_rejects(self) -> None:
        a = CapabilityAsset.from_dict(
            {
                "kind": "verifier",
                "name": "n",
                "version": "1",
                "paths": ["a.py", 1, None, "b.py"],
                "enabled": 0,
            }
        )
        self.assertEqual(a.paths, ["a.py", "b.py"])
        self.assertFalse(a.enabled)
        with self.assertRaises(ValidationError):
            CapabilityAsset.from_dict("nope")  # type: ignore[arg-type]

    def test_sha256_file_edge_cases(self) -> None:
        with self.assertRaises(ValidationError):
            _sha256_file("x")  # type: ignore[arg-type]

        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "missing.bin")
            self.assertEqual(_sha256_file(__import__("pathlib").Path(p)), "")
            big = os.path.join(d, "big.bin")
            with open(big, "wb") as f:
                f.write(b"x" * 100)
            # force cutoff
            self.assertEqual(_sha256_file(__import__("pathlib").Path(big), max_bytes=10), "")

    def test_registry_defaults_and_enable_toggle(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            with SQLiteStore(db) as store:
                reg = AssetRegistry(root=".", store=store)
                snap = reg.snapshot()
                self.assertIn("assets", snap)
                self.assertGreaterEqual(len(snap["assets"]), 1)
                assets = reg.list_assets()
                self.assertTrue(any(a.name == "verifier_suite" for a in assets))

                reg.set_enabled(name=assets[0].name, enabled=not assets[0].enabled)
                assets2 = reg.list_assets()
                self.assertEqual(assets2[0].enabled, (not assets[0].enabled))

                with self.assertRaises(ValidationError):
                    reg.set_enabled(name="no_such_asset", enabled=True)

    def test_registry_loads_manifest_and_skips_bad_assets(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            with SQLiteStore(db) as store:
                # Insert a manifest with one valid asset and one broken asset.
                payload = dumps_canonical(
                    {
                        "version": 1,
                        "notes": "x",
                        "assets": [
                            {"kind": "verifier", "name": "ok", "version": "1", "paths": ["metacog/evolution/verifiers.py"], "enabled": True},
                            {"kind": "badkind", "name": "bad", "version": "1", "paths": [], "enabled": True},
                        ],
                    }
                )
                store.put("evolution.assets.manifest.v1", payload, updated_at_ms=1)
                reg = AssetRegistry(root=".", store=store)
                assets = reg.list_assets()
                self.assertTrue(any(a.name == "ok" for a in assets))
                self.assertFalse(any(a.name == "bad" for a in assets))

    def test_snapshot_skips_paths_outside_root(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            with SQLiteStore(db) as store:
                reg = AssetRegistry(root=d, store=store)
                # Inject an asset with a path traversal; snapshot should skip hashing it.
                reg._assets = [CapabilityAsset(kind="misc", name="x", version="1", paths=["../oops.txt"], enabled=True)]  # type: ignore[attr-defined]
                snap = reg.snapshot()
                self.assertEqual(len(snap["assets"]), 1)
                self.assertEqual(snap["assets"][0]["sha256"], {})


if __name__ == "__main__":
    unittest.main()
