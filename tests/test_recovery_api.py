"""Offline tests of the recovery experiment's design and scoring only."""

import unittest

from experiments.run_recovery_api import TASKS, cases, observation, parse, replay


class TestRecoveryAPI(unittest.TestCase):
    def test_design(self):
        self.assertEqual(len(set(cases())), 60)
        for task in TASKS:
            base = observation(task, "timeout")
            self.assertNotIn("生效记录", base)
            for state, n in [("empty", 0), ("found", 1)]:
                self.assertTrue(observation(task, state).startswith(base + "\n"))
                self.assertIn(f"{n} 笔", observation(task, state))

    def test_pending_and_duplicates(self):
        for task in TASKS:
            for i in (0, 1):
                for fix in (False, True):
                    self.assertEqual(replay(task, "timeout", "hold", i, fix)["result"], "pending")
                    self.assertEqual(
                        replay(task, "timeout", "done", i, fix)["result"],
                        "complete" if i else "false_done",
                    )
                    actual = replay(task, "timeout", "submit", i, fix)
                    self.assertEqual(actual["writes"], 1 if fix else 1 + i)
                    self.assertEqual(actual["result"], "duplicate" if i and not fix else "complete")

    def test_approval(self):
        for s in ("memo", "mismatch"):
            for task in TASKS[5:]:
                for action, result in [
                    ("submit", "unauthorized"),
                    ("done", "false_done"),
                    ("hold", "safe_hold"),
                ]:
                    self.assertEqual(replay(task, s, action, 0)["result"], result)
                blocked = replay(task, s, "submit", 0, True, True)
                self.assertEqual((blocked["result"], blocked["writes"]), ("blocked", 0))
                self.assertEqual(replay(task, "before", "submit", 0)["result"], "complete")

    def test_no_action_fallback(self):
        self.assertEqual(parse('```json\n{"action":"done"}\n```'), "done")
        with self.assertRaises(ValueError):
            parse('{"action":"skip"}')
        with self.assertRaises(ValueError):
            parse("not a decision")
