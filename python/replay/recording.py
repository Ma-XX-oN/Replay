"""A recording: its JSONL lines, the forms they're written in, and their checks.

`Recording.load` reads a recording (REPLAY.md "JSONL recording format") and
refuses, as a `RecordingError`, one whose forms are malformed. The predicates
here tell the forms apart; what they stand for is replay.values' business.

## Overview

- `Recording`

  A recording's configuration record and its top-level records, checked.

- `load_recording(path)`

  The configuration record and the top-level records, unchecked.

- `check_forms(rec, number)`

  Refuses a malformed `symbol` or `compare` anywhere in record `rec`.

- `is_call(form)`, `is_typed(form)`, `type_only(form)`, `is_symbol(form)`

  Whether a form is a result written as a call, a typed value, a type
  alone, or a constant written by its name.

- `placeholder(form)`

  What a compare's `{"use": ...}` stands for, or None for another form.

- `compare_calls(form)`, `dicts(value)`, `uses_move(value)`

  A form's compare calls as a list; every dict in a value; whether a
  value declares a move.

- `OPERATORS`

  The comparison operators a `compare` may name, with their functions.

- `MISSING`

  What a form the record doesn't have, or a name that means nothing, is.
"""

import json
import operator
import re

from replay.failures import RecordingError

FORM_KEYS = ('set', 'get', 'copied', 'moved', 'fn', 'obj')
QUALIFIERS = ('type', 'epsilon', 'compare')
QUALIFIED = re.compile(r'^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$')
PLACEHOLDERS = ('actual', 'expected', 'value')
OPERATORS = {'<': operator.lt, '<=': operator.le, '>': operator.gt, '>=': operator.ge,
             '==': operator.eq, '!=': operator.ne}
MISSING = object()  # a form the record doesn't have, such as an absent `result`


class Recording:
  """A recording's configuration record (`config`) and top-level records (`records`)."""

  def __init__(self, config, records):
    self.config, self.records = config, records

  @classmethod
  def load(cls, path):
    """The recording at `path`, its forms checked: a RecordingError if it can't be run."""
    config, records = load_recording(path)
    for number, rec in enumerate(records, 2):
      check_forms(rec, number)
      if uses_move(rec):
        raise RecordingError(f'recording line {number}: "moved" needs a language with a standard way '
                             'to move objects, and Python has none')
    return cls(config, records)

  def intercepted(self):
    """Identifiers of the functions the implementation view intercepts: those in `calls`, and results
    written as calls."""
    ids = set()
    for rec in self.records:
      entries = list(rec.get('calls', []))
      if is_call(rec.get('result')):
        entries.append(rec['result'])
      ids.update(e['fn'] for e in entries)
    return ids

  def expected_interactions(self, implementation):
    """The interactions a run in a view checks: each top-level record, and in the implementation view
    each of its calls and a result written as a call."""
    count = len(self.records)
    if implementation:
      for rec in self.records:
        count += len(rec.get('calls', [])) + (1 if is_call(rec.get('result')) else 0)
    return count


def without_notes(value):
  """A recording value with every `note` removed: free text Replay ignores."""
  if isinstance(value, dict):
    return {k: without_notes(v) for k, v in value.items() if k != 'note'}
  if isinstance(value, list):
    return [without_notes(v) for v in value]
  return value


def load_recording(path):
  """Return (configuration record, top-level records) from a JSONL file."""
  records = []
  with open(path, encoding='utf-8') as f:
    for number, line in enumerate(f, 1):
      if line.strip():
        try:
          records.append(without_notes(json.loads(line)))
        except json.JSONDecodeError as e:
          raise RecordingError(f'recording line {number}, column {e.colno}: {e.msg}') from e
  if not records:
    raise RecordingError('the recording is empty')
  return records[0], records[1:]


def is_call(form):
  """Whether a result form is a result written as a call."""
  return isinstance(form, dict) and 'fn' in form


def uses_move(value):
  """Whether a recording value declares a move anywhere."""
  if isinstance(value, dict):
    return 'moved' in value or any(uses_move(v) for v in value.values())
  if isinstance(value, list):
    return any(uses_move(v) for v in value)
  return False


def is_typed(form):
  """Whether a form is a value written with `type`, `epsilon` or `compare` (REPLAY.md "Values")."""
  return (isinstance(form, dict) and any(k in form for k in QUALIFIERS)
          and not any(k in form for k in FORM_KEYS))


def type_only(form):
  """Whether a form is a type alone, such as {"type": "Less"}: unchecked where Replay checks, built with no
  arguments where Replay passes one (REPLAY.md "Arguments")."""
  return (isinstance(form, dict) and 'type' in form and not any(
      k in form for k in ('value', 'expected', 'pargs', 'epsilon', 'compare') + FORM_KEYS))


def is_symbol(form):
  """Whether a form is a constant written by its name, {"symbol": ...}."""
  return isinstance(form, dict) and 'symbol' in form


def placeholder(form):
  """'actual', 'expected' or 'value' for a placeholder such as {"use": "actual"}, else None."""
  if not (isinstance(form, dict) and 'use' in form):
    return None
  if len(form) != 1 or form['use'] not in PLACEHOLDERS:
    raise RecordingError(f'{json.dumps(form)}: "use" stands for "actual", "expected" or "value", and nothing '
                         'else')
  return form['use']


def dicts(value):
  """Every dict in a recording value, outermost first."""
  if isinstance(value, dict):
    yield value
    for v in value.values():
      yield from dicts(v)
  elif isinstance(value, list):
    for v in value:
      yield from dicts(v)


def compare_calls(form):
  """A form's `compare` as a list: its one call, or its list of calls."""
  cmp = form['compare']
  return cmp if isinstance(cmp, list) else [cmp]


def check_forms(rec, number):
  """A `symbol` or `compare` anywhere in a record must be well formed: ERROR otherwise."""
  for form in dicts(rec):
    if 'symbol' in form and (len(form) != 1 or not isinstance(form['symbol'], str)
                             or not QUALIFIED.match(form['symbol'])):
      raise RecordingError(f'recording line {number}: {json.dumps(form)}: a symbol is a qualified '
                           'name and nothing else')
    if 'compare' not in form:
      continue
    if not compare_calls(form):
      raise RecordingError(f'recording line {number}: {json.dumps(form)}: a compare list needs at '
                           'least one call')
    for cmp in compare_calls(form):
      fn = cmp.get('fn') if isinstance(cmp, dict) else None
      if not isinstance(fn, str) or not (fn in OPERATORS or QUALIFIED.match(fn)):
        raise RecordingError(f'recording line {number}: compare {json.dumps(cmp)}: "fn" must name a '
                             'function or a comparison operator, and nothing else')
      if fn in OPERATORS and (len(cmp.get('pargs', [])) != 2 or cmp.get('nargs')):
        raise RecordingError(f'recording line {number}: compare {fn}: an operator takes exactly two '
                             'pargs, the left-hand side first')
      if 'result' not in cmp:
        raise RecordingError(f'recording line {number}: compare {json.dumps(cmp)}: its "result" says '
                             'what the call must return')
      for a in cmp.get('pargs', []):
        try:
          placeholder(a)  # a "use" standing for anything else is an ERROR before the run
        except RecordingError as e:
          raise RecordingError(f'recording line {number}: {e}') from None
      if isinstance(cmp['result'], dict) and any(k in cmp['result'] for k in FORM_KEYS):
        raise RecordingError(f'recording line {number}: compare {json.dumps(cmp)}: the proof handles a '
                             'value, or a compare of its own, as its result')
