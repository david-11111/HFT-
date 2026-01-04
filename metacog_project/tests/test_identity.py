from __future__ import annotations

import unittest

from metacog.selfdesc.identity import Identity
from metacog.errors import ValidationError


class TestIdentity(unittest.TestCase):
    def test_new_generates_instance_id_and_to_dict(self) -> None:
        i = Identity.new("agent", "1.0")
        d = i.to_dict()
        self.assertEqual(d["agent_name"], "agent")
        self.assertEqual(d["protocol_version"], "1.0")
        self.assertIsInstance(d["instance_id"], str)
        self.assertNotEqual(d["instance_id"], "")

    def test_validate_rejects_empty_fields(self) -> None:
        with self.assertRaises(ValidationError):
            Identity(agent_name="", instance_id="x", protocol_version="1.0").validate()
        with self.assertRaises(ValidationError):
            Identity(agent_name="a", instance_id="", protocol_version="1.0").validate()
        with self.assertRaises(ValidationError):
            Identity(agent_name="a", instance_id="x", protocol_version="").validate()

    def test_validate_rejects_too_long_fields(self) -> None:
        with self.assertRaises(ValidationError):
            Identity(agent_name="a", instance_id="x" * 129, protocol_version="1.0").validate()
        with self.assertRaises(ValidationError):
            Identity(agent_name="a", instance_id="x", protocol_version="p" * 65).validate()


if __name__ == "__main__":
    unittest.main()

