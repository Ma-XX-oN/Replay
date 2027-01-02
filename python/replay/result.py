"""A run's counts, and its result as the result protocol writes it.

REPLAY.md "Result protocol": a result's `status` is PASS, or FAIL with its
first failure's fields, and `verified` and `expected_interactions` say how
far it got. `Tally` keeps those counts, and the extra diagnostics
`played_back`, `real_calls`, `confirmed`, `checks_run` and `checks_skipped`.

## Overview

- `Tally`

  A run's counts, each starting at zero.

- `Tally.result(failure, expected_interactions)`

  The run's result: PASS, or FAIL with `failure`'s fields.

- `Tally.error(reason, message, expected_interactions, interaction)`

  An ERROR the run found, with the counts so far and the record it belongs
  to.
"""


class Tally:
  """A run's counts: interactions verified, calls played back and made for real, copies confirmed, and
  check calls run and skipped (the not-implemented signal came out of them)."""

  def __init__(self):
    self.verified = 0
    self.played_back = 0
    self.real_calls = 0
    self.confirmed = 0
    self.checks_run = 0
    self.checks_skipped = 0

  def result(self, failure, expected_interactions):
    """The run's result: PASS with the counts, or FAIL with them and the first failure's fields."""
    out = {'status': 'PASS' if failure is None else 'FAIL',
           'verified': self.verified,
           'expected_interactions': expected_interactions,
           'played_back': self.played_back, 'real_calls': self.real_calls,
           'confirmed': self.confirmed, 'checks_run': self.checks_run,
           'checks_skipped': self.checks_skipped}
    if failure is not None:
      out.update(failure)
    return out

  def error(self, reason, message, expected_interactions, interaction=None):
    """An ERROR the run found: the counts so far, `reason` and `message`, and `interaction`, the 1-based number of
    the top-level record it belongs to, when it belongs to one."""
    out = self.result(None, expected_interactions)
    out.update({'status': 'ERROR', 'reason': reason, 'message': message})
    if interaction is not None:
      out['interaction'] = interaction
    return out
