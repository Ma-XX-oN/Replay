"""What a played-back call returns, raises and writes into its parameters.

REPLAY.md "Playback": when a function named in `calls` raises the
not-implemented signal, Replay plays the call back from its record.
`Playback` makes the record's result (REPLAY.md "Returned objects"), its
exception ("Played-back exceptions"), or writes its out parameters'
`expected` into what was passed; `self_check` sees each value first.

## Overview

- `Playback(values, imports, names, self_check)`

  Plays calls back; `self_check(form, value, call)` checks a value against
  its form's own `compare` before the code under test gets it.

- `Playback.value(form, original, call)`

  What a played-back call returns for its result form.

- `Playback.exception(rec)`

  The exception a played-back call raises.

- `Playback.write_outs(rec, args, call)`

  Each out or in/out parameter's `expected`, written into what was passed.

- `return_class(original)`

  The class a function's return annotation names, or None.
"""

import inspect
import typing

from replay.failures import RecordingError
from replay.recording import MISSING, is_typed


def return_class(original):
  """The class a function's return annotation names, or None."""
  try:
    hint = typing.get_type_hints(original).get('return')
  except Exception:  # pylint: disable=broad-except
    return None
  return hint if isinstance(hint, type) else None


class Playback:
  """Played-back calls' results, exceptions and out parameters, made with `values` after the imports
  (`imports`), bound in `names`, each value checked with `self_check` before the code under test gets it."""

  def __init__(self, values, imports, names, self_check):
    self.values, self.imports, self.names, self.self_check = values, imports, names, self_check

  def value(self, form, original, call):
    """What a played-back call returns for its result form."""
    if form is MISSING:
      return None
    if isinstance(form, dict) and 'get' in form:
      return self.names.get(form['get'])
    if is_typed(form):
      value = self.values.build(form, 'expected')
      self.self_check(form, value, call)
      return value
    if isinstance(form, dict) and ('set' in form or 'copied' in form):
      if 'expected' in form:
        value = self.values.build(form, 'expected')
        self.self_check(form, value, call)
      else:
        cls = self.imports.class_named(form['type']) if 'type' in form else return_class(original)
        if cls is None:
          raise RecordingError(f'{original.__qualname__}: a played-back object needs a "type", '
                               'since the function has no return annotation')
        if inspect.isabstract(cls):
          raise RecordingError(f'{original.__qualname__}: a played-back {cls.__name__} is abstract; its '
                               '"type" must name a class that can be built')
        value = object.__new__(cls)  # no particular state: REPLAY.md "Returned objects"
      if 'set' in form:
        self.names.bind(form['set'], value)
      else:
        self.names.copied(form['copied'], value, call)
      return value
    return self.values.value(form)

  def exception(self, rec):
    """The exception a played-back call raises (REPLAY.md "Played-back exceptions")."""
    form = rec['exception']
    cls = self.imports.exception_class(form)
    if isinstance(form, dict):  # a value of its type: the real constructor
      return self.values.build(form, 'value')
    if 'msg' in rec:
      return BaseException.__new__(cls, rec['msg'])
    return BaseException.__new__(cls)

  def write_outs(self, rec, args, call):
    """After a played-back call: each out or in/out parameter's `expected` written into what was passed."""
    for k, form in enumerate(rec.get('pargs', [])):
      if isinstance(form, dict) and 'set' in form and 'expected' in form:
        target, value = args[k], self.values.build(form, 'expected')
        self.self_check(form, value, call)
        if isinstance(target, list):
          target[:] = value
        elif isinstance(target, (dict, set)):
          target.clear()
          target.update(value)
        else:
          raise RecordingError(f'parameter {k + 1}: an out value can be written only into a list, '
                               'dict or set')
        self.names.assign(form['set'], target)
