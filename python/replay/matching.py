"""Whether an actual value matches the form a recording writes it in.

REPLAY.md "Arguments", "Results" and "Values": a name holding an object
matches only that object; a typed form needs its type exactly, then its
`compare`, its `epsilon` or ==; a plain JSON value must be the same value,
types included. `Matcher` applies these to arguments, results and out
parameters.

## Overview

- `same_value(expected, actual)`

  Exact comparison of a JSON value with a Python value, types included.

- `Matcher(values, imports, names, compare)`

  Checks actual values against their forms.

- `Matcher.matches(form, actual)`, `Matcher.out_matches(form, actual)`

  Whether an argument matches its form; an out parameter its `expected`.

- `Matcher.typed_matches(form, actual, key)`, `Matcher.plain_matches(...)`

  Whether a value matches a typed form's `key`; a plain form.

- `Matcher.result_matches(form, actual)`, `Matcher.compare_matches(...)`

  Whether a compare call's result matches; whether a form's `compare`
  calls all pass.
"""

import math

from replay.recording import QUALIFIERS, is_symbol, is_typed


def same_value(expected, actual):
  """Exact comparison of a JSON value with a Python value."""
  if isinstance(expected, bool) or isinstance(actual, bool):
    return type(expected) is type(actual) and expected == actual
  if isinstance(expected, (int, float)):
    return type(actual) is type(expected) and expected == actual
  if expected is None:
    return actual is None
  if isinstance(expected, str):
    return isinstance(actual, str) and expected == actual
  if isinstance(expected, list):
    return (isinstance(actual, list) and len(actual) == len(expected)
            and all(same_value(e, a) for e, a in zip(expected, actual)))
  if isinstance(expected, dict):  # an object: a dict with string keys (REPLAY.md "Values")
    return (isinstance(actual, dict) and actual.keys() == expected.keys()
            and all(same_value(v, actual[k]) for k, v in expected.items()))
  return False


class Matcher:
  """Actual values against their forms, built with `values`, looked up with `imports` and `names`, and
  compared with `compare`."""

  def __init__(self, values, imports, names, compare):
    self.values, self.imports, self.names, self.compare = values, imports, names, compare

  def matches(self, form, actual):
    """Whether an actual argument matches its recorded form."""
    if isinstance(form, dict) and 'get' in form:
      # REPLAY.md "Names": a value is compared by equality, an object by identity.
      want = self.names.get(form['get'])
      if want is actual:
        return True
      return isinstance(want, (int, float, str, bool, type(None), list, dict)) and same_value(want, actual)
    if isinstance(form, dict) and 'copied' in form:  # checked by check_copies, as copy_mismatch
      return True
    if isinstance(form, dict) and 'set' in form:  # out or in/out: only what goes in is checked here
      if 'value' not in form:
        return True
      if any(k in form for k in QUALIFIERS):
        return self.typed_matches(form, actual, 'value')
      return self.matches(form['value'], actual)  # a form of its own, such as one with a compare
    if is_typed(form):
      return self.typed_matches(form, actual, 'value')
    return self.plain_matches(form, actual)

  def out_matches(self, form, actual):
    """Whether an out parameter's value afterwards matches its `expected`."""
    if any(k in form for k in QUALIFIERS):
      return self.typed_matches(form, actual, 'expected')
    return self.plain_matches(form['expected'], actual)

  def typed_matches(self, form, actual, key):
    """Whether a value matches a typed form's `key`: its type exactly, then by `compare`, within
    `epsilon`, or by value; a function, by being that function."""
    if form.get('type') == 'function':
      return actual is self.values.build(form, key) if key in form else callable(actual)
    cls = self.imports.class_named(form['type']) if 'type' in form else None
    if cls is not None and type(actual) is not cls:
      return False
    if 'compare' in form and (key == 'expected' or 'expected' not in form):
      return self.compare_matches(form, actual, key)
    if 'epsilon' in form:
      return (isinstance(actual, (int, float)) and not isinstance(actual, bool)
              and abs(actual - form[key]) <= form['epsilon'])
    if cls is None:  # an in/out parameter's value going in, beside a compare of its expected: equality,
      return self.matches(form[key], actual)  # or the compare of its own, when `value` is written with one
    if key not in form and 'pargs' not in form:
      return True
    want = self.values.build(form, key)
    if cls is float and math.isnan(want):
      return math.isnan(actual)
    return actual == want

  def compare_matches(self, form, actual, key):
    """Whether every call in a form's `compare` passes (replay.compare)."""
    return self.compare.matches(form, actual, key, self.result_matches)

  def result_matches(self, form, actual):
    """Whether a compare call's result matches its `result`: a value, or a compare of its own."""
    if is_typed(form):
      return self.typed_matches(form, actual, 'expected')
    return self.plain_matches(form, actual)

  def plain_matches(self, form, actual):
    """Whether a value matches a plain form: the constant a `symbol` names, an array or object whose
    elements or values are each a position of their own, as `[{"get": "b1"}, 3]` (REPLAY.md "Result"), or
    a JSON value, exactly."""
    if is_symbol(form):
      want = self.imports.symbol(form['symbol'])
      return type(actual) is type(want) and actual == want
    if isinstance(form, list):
      return (isinstance(actual, list) and len(actual) == len(form)
              and all(self.matches(e, a) for e, a in zip(form, actual)))
    if isinstance(form, dict):  # an object: a dict with string keys (REPLAY.md "Values")
      return (isinstance(actual, dict) and actual.keys() == form.keys()
              and all(self.matches(v, actual[k]) for k, v in form.items()))
    return same_value(form, actual)
