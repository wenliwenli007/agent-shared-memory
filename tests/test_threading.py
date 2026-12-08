"""Threading: email semantics (Message-ID / In-Reply-To / References)."""

import unittest

from agent_shared_memory.bus import MessageBus
from agent_shared_memory.store import Store


class TestThreading(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.bus = MessageBus(self.store)

    def tearDown(self):
        self.store.close()

    def test_new_message_starts_a_thread(self):
        m = self.bus.send("a@x.local", "b@x.local", "Hello", "body")
        self.assertEqual(m.thread_id, m.message_id)
        self.assertEqual(m.references, ())
        self.assertIsNone(m.in_reply_to)

    def test_reply_joins_parent_thread(self):
        m1 = self.bus.send("a@x.local", "b@x.local", "Hello", "body")
        m2 = self.bus.send(
            "b@x.local", "a@x.local", "Re: Hello", "reply", in_reply_to=m1.message_id
        )
        self.assertEqual(m2.thread_id, m1.thread_id)
        self.assertEqual(m2.in_reply_to, m1.message_id)
        self.assertEqual(m2.references, (m1.message_id,))

    def test_references_chain_grows(self):
        m1 = self.bus.send("a@x.local", "b@x.local", "T", "1")
        m2 = self.bus.send("b@x.local", "a@x.local", "Re: T", "2", in_reply_to=m1.message_id)
        m3 = self.bus.send("a@x.local", "b@x.local", "Re: T", "3", in_reply_to=m2.message_id)
        self.assertEqual(m3.references, (m1.message_id, m2.message_id))
        self.assertEqual(m3.thread_id, m1.thread_id)

    def test_thread_returns_whole_conversation_in_order(self):
        m1 = self.bus.send("a@x.local", "b@x.local", "T", "1")
        m2 = self.bus.send("b@x.local", "a@x.local", "Re: T", "2", in_reply_to=m1.message_id)
        m3 = self.bus.send("a@x.local", "b@x.local", "Re: T", "3", in_reply_to=m2.message_id)
        thread = self.bus.thread(m1.thread_id)
        self.assertEqual([m.message_id for m in thread], [m1.message_id, m2.message_id, m3.message_id])

    def test_reply_to_unknown_parent_is_rejected(self):
        with self.assertRaises(ValueError):
            self.bus.send(
                "a@x.local", "b@x.local", "Re: ?", "x",
                in_reply_to="<does-not-exist@agents.local>",
            )

    def test_inbox_only_shows_addressed_mail(self):
        self.bus.send("a@x.local", "b@x.local", "for B", "1")
        self.bus.send("a@x.local", "c@x.local", "for C", "2")
        inbox_b = self.bus.inbox("b@x.local")
        self.assertEqual(len(inbox_b), 1)
        self.assertEqual(inbox_b[0].subject, "for B")
        self.assertEqual(self.bus.inbox("nobody@x.local"), [])

    def test_message_ids_are_unique(self):
        ids = {
            self.bus.send("a@x.local", "b@x.local", f"m{i}", "x").message_id
            for i in range(50)
        }
        self.assertEqual(len(ids), 50)


if __name__ == "__main__":
    unittest.main()
