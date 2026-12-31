"""A value's `compare`: calls whose results are checked in place of ==.

REPLAY.md "Values": a form's `compare` is one call, or a list that must all
pass; in its arguments `{"use": "actual"}` stands for the value checked, and
`{"use": "expected"}` or `{"use": "value"}` for the form's own. `Compare`
makes those calls through the caller's `call`, which runs them as Replay's
own calls into the code under test.

## Overview

- `Compare(values, imports, call)`

  Checks values by their forms' `compare`; `call(fn, args, kwargs)` makes
  each comparator call.

- `Compare.matches(form, actual, key, result_matches)`

  Whether every compare call returns what its `result` says, each result
  checked with `result_matches(result_form, got)`.

- `Compare.index`

  After a failed list, the 1-based index of the call that failed.
"""

from replay.failures import RecordingError
from replay.recording import compare_calls, placeholder


class Compare:
  """A form's `compare` calls, their placeholders filled in from the form (`values`) and the actual value,
  their functions looked up after the imports (`imports`), made through `call`."""

  def __init__(self, values, imports, call):
    self.values, self.imports, self.call = values, imports, call
    self.index = None  # the call of a compare list a value failed, for the report

  def matches(self, form, actual, key, result_matches):
    """Whether every call in a form's `compare`, its placeholders filled in, returns what its `result` says.

    `{"use": "actual"}` stands for the actual value, and `{"use": "expected"}` or
    `{"use": "value"}` for the form's own value under that key. A comparator
    can't be played back, so one that raises the not-implemented signal is a
    FAIL, as at the surface (`call` sees to that); any other exception from it
    is an ERROR. In a list, the first call that fails is noted for the report.
    """
    self.index = None
    calls = compare_calls(form)
    for index, cmp in enumerate(calls, 1):

      def arg(a, cmp=cmp):
        kind = placeholder(a)
        if kind == 'actual':
          return actual
        if kind is not None:
          if kind not in form:
            raise RecordingError(f'compare {cmp["fn"]}: {{"use": "{kind}"}} names a "{kind}" the form '
                                 'doesn\'t have')
          return self.values.build(form, kind)
        return self.values.value(a)

      fn = self.imports.comparer(cmp['fn'])
      args = [arg(a) for a in cmp.get('pargs', [])]
      kwargs = {k: arg(v) for k, v in cmp.get('nargs', {}).items()}
      try:
        got = self.call(fn, args, kwargs)
      except Exception as e:  # pylint: disable=broad-except
        raise RecordingError(f'compare {cmp["fn"]} raised {type(e).__name__}: {e}') from e
      if not result_matches(cmp['result'], got):
        if isinstance(form['compare'], list):
          self.index = index
        return False
    return True
