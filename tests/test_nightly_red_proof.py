"""TEMPORARY: fails on purpose to prove the nightly check opens an issue."""
import unittest


class NightlyRedProof(unittest.TestCase):
    def test_fails_on_purpose(self):
        self.assertEqual(1, 2, "deliberate failure for the nightly red proof")
