"""What a recording's names mean after its imports.

A recording names functions, classes, constants and comparators as code
written after its `imports` would (REPLAY.md "Build and run protocol");
`Imports` looks them up in the namespace the runner ran those imports in,
then among Python's built-ins, and refuses, as a `RecordingError`, a name
that means nothing there.

## Overview

- `Imports(namespace=None)`

  Looks a recording's names up in `namespace`, the imports' own.

- `Imports.lookup(dotted)`

  What a dotted name means, or `MISSING`.

- `Imports.resolve(fid)`

  The (owner, attribute) a function identifier names.

- `Imports.class_named(name)`, `Imports.exception_class(form)`

  The class a name names; the exception class an `exception` names.

- `Imports.symbol(name)`, `Imports.comparer(name)`

  The constant a `symbol` names; the function or operator a `compare` names.
"""

import builtins
import inspect
import sys
import types

from replay.failures import RecordingError
from replay.recording import MISSING, OPERATORS


class Imports:
  """A recording's names, as its imports make them visible: `namespace` is what they bound."""

  def __init__(self, namespace=None):
    self.namespace = {} if namespace is None else namespace

  def lookup(self, dotted):
    """What a dotted name means after the recording's imports, or MISSING."""
    first, *rest = dotted.split('.')
    value = self.namespace.get(first, getattr(builtins, first, MISSING))
    for part in rest:
      if value is MISSING:
        break
      value = getattr(value, part, MISSING)
    return value

  def resolve(self, fid):
    """(owner, attribute) for an identifier: a class's function, such as Stack.push, or a free function,
    such as less or chooser.less, whose owner is its module; ERROR if unknown."""
    owner_name, _, attr = fid.rpartition('.')
    if owner_name:
      owner = self.lookup(owner_name)
      if isinstance(owner, type) and attr in vars(owner):
        return owner, attr
      if isinstance(owner, types.ModuleType) and inspect.isfunction(vars(owner).get(attr)):
        return owner, attr
    else:
      fn = self.lookup(attr)
      module = sys.modules.get(getattr(fn, '__module__', None) or '')
      if inspect.isfunction(fn) and module is not None and vars(module).get(fn.__name__) is fn:
        return module, fn.__name__
    raise RecordingError(f'{fid} is not a function the recording\'s imports make visible')

  def class_named(self, name):
    """A class the recording's imports make visible, or a built-in one; ERROR if unknown."""
    cls = self.lookup(name)
    if not isinstance(cls, type):
      raise RecordingError(f'{name} is not a class the recording\'s imports make visible')
    return cls

  def symbol(self, name):
    """The constant a `symbol` names after the recording's imports; ERROR if there is none."""
    value = self.lookup(name)
    if value is MISSING:
      raise RecordingError(f'{name} is not a name the recording\'s imports make visible')
    return value

  def comparer(self, name):
    """The function a `compare` names after the recording's imports, or its operator; ERROR if there is none."""
    if name in OPERATORS:
      return OPERATORS[name]
    fn = self.lookup(name)
    if not callable(fn):
      raise RecordingError(f'compare: {name} is not a function the recording\'s imports make visible')
    return fn

  def exception_class(self, form):
    """The class an `exception` names: a type, or a value of its type."""
    if isinstance(form, dict) and 'type' not in form:
      raise RecordingError(f'exception {form!r}: write it as its type, or as a value with "type" '
                           '(the constructor-call form is retired)')
    name = form['type'] if isinstance(form, dict) else form
    cls = self.class_named(name)
    if not issubclass(cls, BaseException):
      raise RecordingError(f'{name} is not an exception class')
    return cls
