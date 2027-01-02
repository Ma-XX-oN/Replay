"""Runs one recording in one view, and checks every call it makes.

In the surface view `Engine.run_record` makes each top-level call on the
real API and checks its result; `calls` are ignored, except that a result
written as a call stands for that call's result. In the implementation view
the import hook (replay.hook) also routes every call into a function named
in `calls`, or a result written as a call, to `Engine.intercept`, which
checks its receiver, arguments and order, calls the real function, and
plays the call back (replay.playback) when it raises the not-implemented
signal. The first failure ends the run (replay.failures).

## Overview

- `Engine(recording_path, view)`

  A run of the recording at `recording_path` in `view`.

- `Engine.check_names()`, `Engine.wrap(ids)`

  Before the run: refuse names the imports don't make visible; wrap the
  functions in `ids` the import hook didn't reach.

- `Engine.run()`, `Engine.result()`

  Run every top-level record; the result, as the result protocol says.

- `Engine.intercept(fid, original, obj, args, kwargs)`

  One call into a function the recording names in `calls`.

## Call shape

python -m replay (replay.__main__) -> Engine.run -> Engine.run_record ->
the code under test -> the import hook's wrapper -> Engine.intercept
"""

import json
import os
import sys
import types

from replay import NotImplemented as ReplayNotImplemented
from replay.compare import Compare
from replay.failures import Failures, RecordingError, Stop, ThreadHook, frame_list, jsonable, raise_site
from replay.hook import FREE
from replay.imports import Imports
from replay.matching import Matcher, same_value
from replay.names import Names
from replay.playback import Playback
from replay.recording import MISSING, Recording, compare_calls, dicts, is_call, is_typed
from replay.result import Tally
from replay.values import Values


class Engine:
  """Playback and verification state for one recording in one view."""

  def __init__(self, recording_path, view):
    if view not in ('surface', 'implementation'):
      raise RecordingError(f'unknown view {view!r}')
    self.recording = Recording.load(recording_path)
    self.config, self.records = self.recording.config, self.recording.records
    self.view = view
    self.names = Names()      # the names the recording binds, and this record's member checks
    self.failures = Failures()
    self.tally = Tally()      # the counts the result reports
    self.depth = 0            # > 0 while an intercepted function's own code runs
    self.internal = False     # True while Replay itself calls the code (check calls)
    self.own = None           # (owner, attribute) of the top-level call Replay is making, until its wrapper
    self.top = None           # index of the running top-level record
    self.expected = []        # its calls, then a result written as a call
    self.cursor = 0           # next entry of self.expected
    self.result_call = None   # index in self.expected of the result written as a call
    self.result_value = MISSING
    self.imports = Imports()  # the recording's names, as its imports make them visible
    self.values = Values(self.imports, self.names)
    self.compare = Compare(self.values, self.imports, self.call_as_replay)
    self.matcher = Matcher(self.values, self.imports, self.names, self.compare)
    self.playback = Playback(self.values, self.imports, self.names, self.self_check)

  # -- set-up -----------------------------------------------------------------

  def implementation(self):
    return self.view == 'implementation'

  def intercepted(self):
    """Identifiers of the functions the implementation view intercepts."""
    return self.recording.intercepted()

  def expected_interactions(self):
    return self.recording.expected_interactions(self.implementation())

  @property
  def namespace(self):
    """What the recording's imports bound: its names resolve here."""
    return self.imports.namespace

  @namespace.setter
  def namespace(self, namespace):
    self.imports.namespace = namespace

  def wrap(self, ids):
    """Wrap, through their names, intercepted functions the import hook didn't reach. A free function the
    imports bound by name before it was wrapped is rebound to the wrapper."""
    from replay import hook  # pylint: disable=import-outside-toplevel
    for fid in ids:
      owner, attr = self.imports.resolve(fid)
      free = isinstance(owner, types.ModuleType)
      original = vars(owner)[attr]
      hook.wrap_function(owner, attr, fid, self, free)
      if free:
        for name, bound in list(self.namespace.items()):
          if bound is original:
            self.namespace[name] = vars(owner)[attr]

  def call_as_replay(self, fn, args, kwargs):
    """Replay's own call into the code under test, such as a comparator: its calls go unmatched. A
    comparator can't be played back, so the not-implemented signal from one is a FAIL, as at the surface."""
    was, self.internal = self.internal, True
    try:
      return fn(*args, **kwargs)
    except ReplayNotImplemented as e:
      self.internal = was
      site = raise_site(e)
      name = site.f_code.co_qualname
      self.fail('not_implemented', f'{name} is not implemented', None, None, {'fn': name},
                frame_list(site))
    finally:
      self.internal = was

  @property
  def compare_index(self):
    """The call of a compare list a value failed, for the report."""
    return self.compare.index

  def self_check(self, form, value, call):
    """Before a played-back value goes to the code under test: it must pass its form's own `compare`, or the
    recording contradicts itself (REPLAY.md "Values"). A real value is checked by the `compare` itself."""
    if not isinstance(form, dict) or 'compare' not in form or 'expected' not in form:
      return
    if not self.matcher.compare_matches(form, value, 'expected'):
      where = '' if self.compare_index is None else f' (call {self.compare_index} of the list)'
      raise RecordingError(f'recording line {self.top + 2}, call {call}: {json.dumps(form["expected"])} fails '
                           f'its own compare{where}')

  def check_names(self):
    """Every function, class and constant a record names must exist: ERROR otherwise."""
    def check_entry(entry):
      self.imports.resolve(entry['fn'])
      result = entry.get('result')
      if is_call(result):
        check_entry(result)
      if isinstance(result, dict):
        for chk in result.get('check', []):
          self.imports.resolve(chk['fn'])
        if 'type' in result:
          self.imports.class_named(result['type'])
      if 'exception' in entry:
        self.imports.exception_class(entry['exception'])
      for call in entry.get('calls', []):
        check_entry(call)
    for rec in self.records:
      check_entry(rec)
      for form in dicts(rec):
        if 'symbol' in form:
          self.imports.symbol(form['symbol'])
        if 'compare' in form:
          for cmp in compare_calls(form):
            self.imports.comparer(cmp['fn'])

  # -- failures and results -----------------------------------------------------

  @property
  def failure(self):
    """The run's first failure, or None."""
    return self.failures.first

  def fail(self, reason, message, call=None, expected=None, actual=None, frames=None, check=None):
    """Record the failure, unless one came first, and unwind the code under test."""
    self.record_failure(reason, message, call, expected, actual,
                        frames if frames is not None else frame_list(sys._getframe(1)), check)
    raise Stop()

  def record_failure(self, reason, message, call, expected, actual, frames, check=None):
    """Record a failure, unless one came first, in the record running and the compare call it failed."""
    self.failures.record(reason, message, interaction=None if self.top is None else self.top + 1, call=call,
                         check=check, compare=self.compare_index, expected=expected, actual=actual, stack=frames)

  def thread_signal(self, exc):
    """The not-implemented signal ended a thread the code under test started: with no wrapper there to
    play the call back, the run's FAIL, as at the surface."""
    site = raise_site(exc)
    fn = site.f_code.co_qualname
    self.record_failure('not_implemented', f'{fn} is not implemented', None, None, {'fn': fn},
                        frame_list(site))

  def result(self):
    """The run's result, as the result protocol writes it."""
    return self.tally.result(self.failure, self.expected_interactions())

  def error(self, reason, message):
    """An ERROR the run found, as the result protocol writes it: with the counts so far and the record running."""
    return self.tally.error(reason, message, self.expected_interactions(),
                            None if self.top is None else self.top + 1)

  # -- checks of a call -----------------------------------------------------------

  def check_copies(self, rec, args, call, actual):
    """Each argument recorded as a copy must not be the named object (REPLAY.md "Names")."""
    for k, form in enumerate(rec.get('pargs', [])):
      if isinstance(form, dict) and 'copied' in form and k < len(args):
        source = self.names.get(form['copied'])
        if args[k] is source or type(args[k]) is not type(source):
          what = 'is the named object itself' if args[k] is source else f'is a {type(args[k]).__name__}'
          self.fail('copy_mismatch', f'{rec["fn"]}: argument {k + 1} {what}, but the recording declares a '
                    f'copy of {form["copied"]}', call, {'copied': form['copied']}, actual)
        self.tally.confirmed += 1

  def check_outs(self, rec, args, call):
    """After a real call: each out or in/out parameter against its `expected`; its name bound to it."""
    for k, form in enumerate(rec.get('pargs', [])):
      if isinstance(form, dict) and 'set' in form:
        if 'expected' in form and not self.matcher.out_matches(form, args[k]):
          self.fail('out_mismatch', f'parameter {k + 1}: expected {form["expected"]!r}, got '
                    f'{jsonable(args[k])!r}', call, form,
                    {'parameter': k + 1, 'value': jsonable(args[k])})
        self.names.assign(form['set'], args[k])

  def check_result(self, form, actual, call, check=None):
    """Check what a real call returned against its result form; bind, copy, check."""
    if form is MISSING:
      return
    got = {'result': jsonable(actual)}
    if isinstance(form, dict) and 'get' in form:
      if not self.matcher.matches(form, actual):
        self.fail('result_mismatch', f'expected the value bound to {form["get"]}, '
                  f'got {jsonable(actual)!r}', call, form, got, check=check)
      return
    if isinstance(form, dict) and ('set' in form or 'copied' in form):
      if 'expected' in form and not self.matcher.out_matches(form, actual):
        self.fail('result_mismatch', f'expected {form["expected"]!r}, got {jsonable(actual)!r}',
                  call, form, got, check=check)
      if 'type' in form and 'expected' not in form and type(actual) is not self.imports.class_named(form['type']):
        self.fail('result_mismatch', f'expected a {form["type"]}, got a {type(actual).__name__}',
                  call, form, got, check=check)
      if 'set' in form:
        self.names.bind(form['set'], actual)
      else:
        self.names.copied(form['copied'], actual, call)
      self.run_checks(form, actual, call)
      return
    if not (self.matcher.typed_matches(form, actual, 'expected') if is_typed(form) else self.matcher.plain_matches(form, actual)):
      self.fail('result_mismatch', f'expected {form!r}, got {jsonable(actual)!r}',
                call, form, got, check=check)

  def run_checks(self, form, subject, call):
    """`check` calls: a real result's, on the object it returned (REPLAY.md "Returned objects"), or a
    top-level record's own, on any bound name, with no subject.

    In Python the returned object is the named one (`set`), or the one the
    code copies afterwards (`copied`), so calls on the name go to it.
    """
    if os.environ.get('REPLAY_CHECKS') == '0':
      return  # the controller's second run, which shows whether a check changed what the code sees
    name = form.get('set', form.get('copied'))
    for k, chk in enumerate(form.get('check', []), 1):
      obj_name = chk.get('obj', {}).get('get')
      target = subject if obj_name == name else self.names.get(obj_name)
      _, attr = self.imports.resolve(chk['fn'])
      args = [self.values.argument(a) for a in chk.get('pargs', [])]
      kwargs = {key: self.values.argument(v) for key, v in chk.get('nargs', {}).items()}
      self.internal = True
      try:
        got = getattr(target, attr)(*args, **kwargs)
      except ReplayNotImplemented:
        self.tally.checks_skipped += 1
        continue
      except Exception as e:  # pylint: disable=broad-except
        self.internal = False
        self.fail('unexpected_exception', f'check {k}: {chk["fn"]} raised {type(e).__name__}: {e}',
                  call, chk, {'exception': type(e).__name__}, check=k)
      finally:
        self.internal = False
      self.tally.checks_run += 1
      self.check_result(chk.get('result', MISSING), got, call, check=k)

  # -- exceptions -----------------------------------------------------------------

  def check_exception(self, rec, exc, call):
    """A real call raised: is it the expected exception, exactly?"""
    cls = self.imports.exception_class(rec['exception'])
    actual = {'exception': type(exc).__name__, 'msg': str(exc)}
    if type(exc) is not cls:
      self.fail('exception_mismatch', f'expected {cls.__name__}, got {type(exc).__name__}: {exc}',
                call, {'exception': rec['exception']}, actual)
    if 'msg' in rec and str(exc) != rec['msg']:
      self.fail('exception_mismatch', f'expected the message {rec["msg"]!r}, got {str(exc)!r}',
                call, {'exception': rec['exception'], 'msg': rec['msg']}, actual)

  # -- the implementation view's interception -----------------------------------

  def intercept(self, fid, original, obj, args, kwargs):
    """One call into a function the recording names in `calls`; `obj` is FREE for a free function."""
    def invoke():
      return original(*args, **kwargs) if obj is FREE else original(obj, *args, **kwargs)
    if self.depth > 0 or self.top is None or self.internal:
      return invoke()   # an API's inside, init's calls, or a check
    if self.own is not None and self.imports.resolve(fid) == self.own:
      self.own = None   # Replay's own top-level call: the calls made inside it are matched as usual
      return invoke()
    index = self.cursor
    label = 'result' if index == self.result_call else index + 1
    actual = {'fn': fid, 'pargs': [jsonable(a) for a in args]}
    if index >= len(self.expected):
      self.fail('unexpected_call', f'{fid} was called, but the recording expects no '
                'further call in this record', label, None, actual)
    exp = self.expected[index]
    ctor = fid.endswith('.__init__')
    if exp['fn'] != fid:
      self.fail('call_mismatch', f'expected {exp["fn"]}, got {fid}', label, exp, actual)
    if obj is FREE:
      if 'obj' in exp:
        raise RecordingError(f'{fid} is a free function: it takes no obj')
    elif not ctor and not self.matcher.matches(exp.get('obj', {}), obj) \
        and self.names.copy_made(exp.get('obj', {}).get('get')) is not obj:  # or the copy made of it
      self.fail('receiver_mismatch', f'{fid} was called on another object', label,
                exp, actual)
    want = exp.get('pargs', [])
    self.check_copies(exp, args, label, actual)
    if len(want) != len(args) or not all(self.matcher.matches(w, a) for w, a in zip(want, args)) \
        or exp.get('nargs', {}) != kwargs:
      self.fail('argument_mismatch', f'{fid} expected {want}, got {actual["pargs"]}',
                label, {'fn': exp['fn'], 'pargs': want}, actual)
    self.cursor += 1
    self.depth += 1
    try:
      result = invoke()
    except ReplayNotImplemented:
      self.depth -= 1
      if ctor:
        self.fail('not_implemented', f'constructor {fid} raised the not-implemented '
                  'signal', label, exp, actual)
      self.tally.played_back += 1
      self.tally.verified += 1
      if 'exception' in exp:
        raise self.playback.exception(exp) from None
      self.playback.write_outs(exp, args, label)
      value = self.playback.value(exp.get('result', MISSING), original, label)
      if index == self.result_call:
        self.result_value = value
      return value
    except (Stop, RecordingError):
      self.depth -= 1
      raise
    except Exception as e:  # pylint: disable=broad-except
      self.depth -= 1
      if 'exception' not in exp:
        self.fail('unexpected_exception', f'{fid} raised {type(e).__name__}: {e}', label,
                  exp, dict(actual, exception=type(e).__name__))
      self.check_exception(exp, e, label)
      self.tally.real_calls += 1
      self.tally.verified += 1
      raise
    self.depth -= 1
    self.tally.real_calls += 1
    if 'exception' in exp:
      self.fail('missing_exception', f'{fid} returned {jsonable(result)!r} instead of raising',
                label, {'exception': exp['exception']}, {'result': jsonable(result)})
    self.check_outs(exp, args, label)
    if ctor:
      self.names.bind(exp['ctor']['set'], obj, 'its constructor built')
    else:
      self.check_result(exp.get('result', MISSING), result, label)
    if index == self.result_call:
      self.result_value = result
    self.tally.verified += 1
    return result

  # -- top-level records ----------------------------------------------------------

  def bind_recorded_names(self, rec):
    """The surface view's names from a record's `calls`, which it otherwise ignores: each bound with an `expected`
    value, by a call's result or an out parameter, has that value (REPLAY.md "Surface and implementation views")."""
    for call in rec.get('calls', []):
      for form in [call.get('result', MISSING)] + list(call.get('pargs', [])) + list(call.get('nargs', {}).values()):
        if isinstance(form, dict) and 'set' in form and 'expected' in form:
          self.names.assign(form['set'], self.values.build(form, 'expected'))

  def run_record(self, index, rec):
    """Make one top-level call and check it."""
    self.top = index
    result_form = rec.get('result', MISSING)
    self.expected = list(rec.get('calls', [])) if self.implementation() else []
    self.result_call = None
    self.result_value = MISSING
    if self.implementation() and is_call(result_form):
      self.result_call = len(self.expected)
      self.expected.append(result_form)
    self.cursor = 0
    self.names.begin_record()
    owner, attr = self.imports.resolve(rec['fn'])
    free = isinstance(owner, types.ModuleType)
    if free and 'obj' in rec:
      raise RecordingError(f'{rec["fn"]} is a free function: it takes no obj')
    # The arguments are Replay's own: building one, such as an out parameter's
    # object of a class whose constructor the recording hooks, goes unmatched.
    was, self.internal = self.internal, True
    try:
      args = [self.values.argument(a) for a in rec.get('pargs', [])]
      kwargs = {k: self.values.argument(v) for k, v in rec.get('nargs', {}).items()}
    finally:
      self.internal = was
    raised = None
    actual = None
    self.own = (owner, attr)
    try:
      if attr == '__init__':
        obj = owner(*args, **kwargs)
      elif free:
        actual = getattr(owner, attr)(*args, **kwargs)
      else:
        actual = getattr(self.names.get(rec['obj']['get']), attr)(*args, **kwargs)
    except (Stop, RecordingError):
      raise
    except ReplayNotImplemented as e:
      site = raise_site(e)
      fn = site.f_code.co_qualname
      self.fail('not_implemented', f'{fn} is not implemented', None, None, {'fn': fn},
                frame_list(site))
    except Exception as e:  # pylint: disable=broad-except
      if 'exception' not in rec:
        self.fail('unexpected_exception', f'{rec["fn"]} raised {type(e).__name__}: {e}',
                  None, rec, {'exception': type(e).__name__})
      raised = e
    finally:
      self.own = None
    if self.failure is not None:
      raise Stop()  # recorded on a thread the call started and waited for
    if not self.implementation():
      self.bind_recorded_names(rec)
    if self.cursor < len(self.expected):
      missing = self.expected[self.cursor]
      label = 'result' if self.cursor == self.result_call else self.cursor + 1
      self.fail('missing_call', f'{missing["fn"]} was never called', label, missing,
                None, [])
    if raised is None:
      self.check_outs(rec, args, None)
    if 'exception' in rec:
      if raised is None:
        self.fail('missing_exception', f'{rec["fn"]} returned {jsonable(actual)!r} instead '
                  'of raising', None, {'exception': rec['exception']},
                  {'result': jsonable(actual)}, [])
      self.check_exception(rec, raised, None)
    elif attr == '__init__':
      self.names.assign(rec['ctor']['set'], obj)
    elif is_call(result_form):
      if self.implementation():
        if not same_value(self.result_value, actual) and self.result_value is not actual:
          self.fail('result_mismatch', f'{rec["fn"]} returned {jsonable(actual)!r}, not '
                    f'what {result_form["fn"]} returned', None, result_form,
                    {'result': jsonable(actual)})
      else:
        self.check_result(result_form.get('result', MISSING), actual, None)
    else:
      self.check_result(result_form, actual, None)
    wrong = self.names.wrong_member()
    if wrong is not None:
      name, how = wrong
      self.fail('member_mismatch', f'{name} is not the object {how}',
                None, {'member': name}, None, [])
    for name, label, is_copy in self.names.copy_results():
      if not is_copy:
        self.fail('copy_mismatch', f'{name} is the object the call returned, not a copy of it',
                  label, {'copied': name}, None, [])
      self.tally.confirmed += 1
    self.run_checks(rec, None, None)  # the record's own checks, on any bound name, now the call has returned
    self.tally.verified += 1
    self.top = None

  def run(self):
    """Run every top-level record, stopping at the first failure."""
    with ThreadHook(self.thread_signal):
      try:
        for index, rec in enumerate(self.records):
          self.run_record(index, rec)
      except Stop:
        pass
