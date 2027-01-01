"""What a recording's values stand for, and what the harness passes.

REPLAY.md "Values": a plain JSON value is itself; `get`, `symbol` and the
typed forms (`type` with `value`, `expected` or `pargs`) stand for objects
the code makes. `Values` builds them through `Imports` and `Names`, and
`Values.argument` makes what Replay passes for a parameter's form.

## Overview

- `Values(imports, names)`

  Builds the values a recording writes, after its imports and names.

- `Values.value(form)`

  The Python value a recorded value stands for; forms nest.

- `Values.build(form, key)`

  A typed form's value from `key` or `pargs`; a function, for
  `{"type": "function", "value": ...}`.

- `Values.argument(form)`

  What the harness passes: a value, a copy, or an out or in/out container.

- `Values.construct(form)`

  An object of the form's `type`, built with no arguments.
"""

import copy
import inspect
import json

from replay.failures import RecordingError
from replay.recording import MISSING, is_symbol, is_typed, type_only


class Values:
  """The values a recording writes, made after its imports (`imports`) and with its names (`names`)."""

  def __init__(self, imports, names):
    self.imports, self.names = imports, names

  def value(self, form):
    """The Python value a recorded value stands for; forms nest (REPLAY.md "Values")."""
    if is_symbol(form):
      return self.imports.symbol(form['symbol'])
    if is_typed(form):
      return self.build(form, 'value' if 'value' in form else 'expected')
    if isinstance(form, dict) and 'get' in form:
      return self.names.get(form['get'])
    if isinstance(form, list):
      return [self.value(e) for e in form]
    if isinstance(form, dict):
      return {k: self.value(v) for k, v in form.items()}
    return form

  def build(self, form, key):
    """A typed form's value: T(v) from `key`, or T(*pargs); an `epsilon` form's number; a function, for
    {"type": "function", "value": "less"}."""
    if 'type' not in form:
      return self.value(form.get(key))
    if form['type'] == 'function':  # a function passed as a value (REPLAY.md "Arguments")
      fn = self.imports.lookup(form[key]) if isinstance(form.get(key), str) else MISSING
      if not callable(fn):
        raise RecordingError(f'{json.dumps(form)}: "{key}" must name a function the recording\'s imports '
                             'make visible')
      return fn
    cls = self.imports.class_named(form['type'])
    if 'pargs' in form:
      return cls(*[self.value(a) for a in form['pargs']])
    if key not in form:
      return None
    return cls(self.value(form[key]))

  def argument(self, form):
    """The value the harness passes: in, typed, or an out or in/out container it checks afterwards."""
    if isinstance(form, dict) and 'get' in form:
      return self.names.get(form['get'])
    if isinstance(form, dict) and 'copied' in form:  # a copy of a bound object, the harness's own
      made = copy.copy(self.names.get(form['copied']))
      self.names.note_copy_made(form['copied'], made)  # calls on it are listed under the name (REPLAY.md "Names")
      return made
    if isinstance(form, dict) and 'set' in form:  # out or in/out: a container the function fills
      if 'value' in form:
        return self.build(form, 'value')
      if 'type' in form:  # nothing to start from: built with no arguments, as C++ default-constructs it
        return self.construct(form)
      empty = form.get('expected')
      return type(empty)() if isinstance(empty, (list, dict, set)) else None
    if type_only(form):  # a value of its type, such as a callable object, built with no arguments
      return self.construct(form)
    return self.value(form)

  def construct(self, form):
    """An object of the form's `type` built with no arguments, as C++ default-constructs one; a function, for
    {"type": "function", ...}. A class that can't be built with no arguments is an error in the recording."""
    if form['type'] == 'function':
      return self.build(form, 'value')
    cls = self.imports.class_named(form['type'])
    try:
      inspect.signature(cls).bind()
    except TypeError:
      raise RecordingError(f'{json.dumps(form)}: a {form["type"]} can\'t be built with no arguments, so it needs '
                           '"value" or "pargs"') from None
    except ValueError:  # a built-in type with no signature to check, such as set
      pass
    return cls()
