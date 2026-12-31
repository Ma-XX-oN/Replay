"""How a run records its first failure and unwinds the code under test.

A run stops at its first failure (REPLAY.md "Result protocol"): `Failures`
keeps it, and `Stop` unwinds the code under test. `RecordingError` is an
ERROR, a recording Replay can't run.

## Overview

- `Stop`

  Raised to unwind the code under test once `Failures` holds a failure.

- `RecordingError`

  Raised for an invalid recording, or one naming what the code lacks.

- `Failures`

  The run's first failure, as the result protocol reports it.

- `ThreadHook`

  While a run lasts, `threading.excepthook` for the code's own threads.

- `frame_list(frame, root=ROOT)`

  The code under test's frames, innermost first, for a failure's `stack`.

- `raise_site(exc)`

  The frame an exception was raised in.

- `jsonable(value)`

  A value as a result file can hold it.
"""

import json
import os
import threading

from replay import NotImplemented as ReplayNotImplemented

ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.getcwd())  # the repository root, where the runner runs


class Stop(BaseException):
  """Unwinds the code under test after the first failure.

  A BaseException, so the code under test's own `except Exception` can't
  catch it.
  """


class RecordingError(BaseException):
  """The recording is invalid, or names something the code doesn't have: ERROR.

  A BaseException too, since it can be raised while the code under test runs.
  """


class Failures:
  """The run's first failure: `first` is None until one is recorded."""

  def __init__(self):
    self.first = None

  def record(self, reason, message, *, interaction=None, call=None, check=None, compare=None, expected=None,
             actual=None, stack=()):
    """Record a failure, unless one came first. On a thread the code under test started, a failure
    unwinds only that thread (REPLAY.md "Behavioural boundaries"), and the call waiting for it may then
    fail some other way, which mustn't replace it."""
    if self.first is not None:
      return
    failure = {'reason': reason, 'message': message}
    for key, value in (('interaction', interaction), ('call', call), ('check', check), ('compare', compare),
                       ('expected', expected), ('actual', actual)):
      if value is not None:
        failure[key] = value
    failure['stack'] = list(stack)
    self.first = failure

  def fail(self, reason, message, **fields):
    """Record the failure, unless one came first, and unwind the code under test."""
    self.record(reason, message, **fields)
    raise Stop()


class ThreadHook:
  """`threading.excepthook` while a run lasts, for exceptions that end a thread the code under test
  started: Stop ends it quietly, its failure already recorded; the not-implemented signal goes to
  `on_signal`, there being no wrapper there to play the call back; anything else goes to the hook that
  was there before."""

  def __init__(self, on_signal):
    self.on_signal = on_signal
    self.before = None

  def __enter__(self):
    self.before = threading.excepthook
    threading.excepthook = self.hook
    return self

  def __exit__(self, *exc):
    threading.excepthook = self.before
    return False

  def hook(self, args):
    if issubclass(args.exc_type, Stop):
      return
    if issubclass(args.exc_type, ReplayNotImplemented):
      self.on_signal(args.exc_value)
      return
    self.before(args)


def jsonable(value):
  """A value as it can appear in a result file."""
  try:
    json.dumps(value)
    return value
  except TypeError:
    return f'<{type(value).__name__} at {id(value):#x}>'


def frame_list(frame, root=ROOT):
  """Frames of the code under test, innermost first, from a frame object.

  Only those under `root` and outside Replay: a failure found by the
  harness's own checks has none, rather than the standard library's.
  """
  frames = []
  while frame is not None:
    name = frame.f_code.co_filename  # "<frozen runpy>" for a frozen module: no file
    path = os.path.abspath(name)
    if not name.startswith('<') and path.startswith(root) and not path.startswith(ENGINE_DIR):
      frames.append({'file': path, 'line': frame.f_lineno, 'column': None,
                     'function': frame.f_code.co_qualname})
    frame = frame.f_back
  return frames


def raise_site(exc):
  """The innermost frame of an exception's traceback."""
  tb = exc.__traceback__
  while tb.tb_next is not None:
    tb = tb.tb_next
  return tb.tb_frame
