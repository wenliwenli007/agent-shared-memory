"""Identity: stable, frozen, permission-checked."""

import unittest

from agent_shared_memory.identity import AgentIdentity


class TestIdentity(unittest.TestCase):
    def test_valid_identity(self):
        ident = AgentIdentity("ap-clerk@agents.local", "alice", {"draft", "send"})
        self.assertEqual(ident.address, "ap-clerk@agents.local")
        self.assertTrue(ident.can("send"))
        self.assertTrue(ident.can("draft"))
        self.assertFalse(ident.can("pay"))

    def test_permissions_are_case_insensitive(self):
        ident = AgentIdentity("a@x.local", "alice", {"SEND"})
        self.assertTrue(ident.can("send"))

    def test_address_must_look_like_an_address(self):
        with self.assertRaises(ValueError):
            AgentIdentity("not-an-address", "alice", set())

    def test_owner_must_not_be_empty(self):
        with self.assertRaises(ValueError):
            AgentIdentity("a@x.local", "   ", set())

    def test_identity_is_frozen(self):
        ident = AgentIdentity("a@x.local", "alice", {"draft"})
        with self.assertRaises(Exception):
            ident.address = "b@x.local"  # type: ignore[misc]

    def test_same_address_owner_permissions_are_equal(self):
        a = AgentIdentity("a@x.local", "alice", {"draft", "send"})
        b = AgentIdentity("a@x.local", "alice", {"send", "draft"})
        self.assertEqual(a, b)
        c = AgentIdentity("a@x.local", "alice", {"draft"})
        self.assertNotEqual(a, c)


if __name__ == "__main__":
    unittest.main()
