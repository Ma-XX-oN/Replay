"""Unit tests for replay.result: a run's counts, and its result as the result protocol writes it."""

import unittest

from replay.result import Tally


class TallyTest(unittest.TestCase):

  def test_counts_start_at_zero(self):
    tally = Tally()
    self.assertEqual((tally.verified, tally.played_back, tally.real_calls, tally.confirmed, tally.checks_run,
                      tally.checks_skipped), (0, 0, 0, 0, 0, 0))

  def test_a_pass(self):
    tally = Tally()
    tally.verified, tally.played_back, tally.real_calls = 4, 1, 2
    tally.confirmed, tally.checks_run, tally.checks_skipped = 1, 3, 1
    self.assertEqual(tally.result(None, 5), {
        'status': 'PASS', 'verified': 4, 'expected_interactions': 5, 'played_back': 1, 'real_calls': 2,
        'confirmed': 1, 'checks_run': 3, 'checks_skipped': 1})

  def test_a_fail_carries_its_failure(self):
    failure = {'reason': 'not_implemented', 'message': 'Array.get is not implemented', 'stack': []}
    result = Tally().result(failure, 2)
    self.assertEqual(result['status'], 'FAIL')
    self.assertEqual(result['reason'], 'not_implemented')
    self.assertEqual(result['stack'], [])
    self.assertEqual(result['expected_interactions'], 2)

  def test_an_error_mid_run_gives_its_record_and_the_counts(self):
    tally = Tally()
    tally.verified = 8
    result = tally.error('invalid_recording', 'n is used before it is bound', 10, interaction=9)
    self.assertEqual((result['status'], result['reason'], result['message']),
                     ('ERROR', 'invalid_recording', 'n is used before it is bound'))
    self.assertEqual((result['interaction'], result['verified'], result['expected_interactions']), (9, 8, 10))

  def test_an_error_before_any_record_gives_none(self):
    self.assertNotIn('interaction', Tally().error('invalid_recording', 'x', 3))


if __name__ == '__main__':
  unittest.main()
