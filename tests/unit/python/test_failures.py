"""Unit tests for replay.failures: the first failure, stack frames, thread exceptions."""

import os
import sys
import threading
import unittest

import replay
from replay import failures

HERE = os.path.dirname(os.path.abspath(__file__))


class StopAndRecordingErrorTest(unittest.TestCase):

  def test_neither_is_an_exception_the_code_under_test_can_catch(self):
    self.assertFalse(issubclass(failures.Stop, Exception))
    self.assertFalse(issubclass(failures.RecordingError, Exception))
    self.assertTrue(issubclass(failures.Stop, BaseException))
    self.assertTrue(issubclass(failures.RecordingError, BaseException))


class FailuresTest(unittest.TestCase):

  def test_no_failure_at_first(self):
    self.assertIsNone(failures.Failures().first)

  def test_record_keeps_only_the_fields_given(self):
    log = failures.Failures()
    log.record('result_mismatch', 'expected 1, got 2', interaction=3, call=2, expected=1, actual={'result': 2},
               stack=[])
    self.assertEqual(log.first, {'reason': 'result_mismatch', 'message': 'expected 1, got 2', 'interaction': 3,
                                 'call': 2, 'expected': 1, 'actual': {'result': 2}, 'stack': []})

  def test_check_and_compare_are_reported_when_given(self):
    log = failures.Failures()
    log.record('result_mismatch', 'm', check=1, compare=2, stack=[])
    self.assertEqual(log.first['check'], 1)
    self.assertEqual(log.first['compare'], 2)

  def test_the_first_failure_is_kept(self):
    log = failures.Failures()
    log.record('not_implemented', 'first', stack=[])
    log.record('argument_mismatch', 'second', stack=[])
    self.assertEqual(log.first['reason'], 'not_implemented')
    self.assertEqual(log.first['message'], 'first')

  def test_fail_records_and_raises_stop(self):
    log = failures.Failures()
    with self.assertRaises(failures.Stop):
      log.fail('missing_call', 'Array.get was never called', call=1, stack=[])
    self.assertEqual(log.first['reason'], 'missing_call')


class JsonableTest(unittest.TestCase):

  def test_a_json_value_is_itself(self):
    for value in (None, True, 3, 2.5, 'a', [1, [2]], {'a': [1]}):
      self.assertEqual(failures.jsonable(value), value)

  def test_any_other_value_is_named_by_its_type(self):
    self.assertRegex(failures.jsonable(object()), r'^<object at 0x[0-9a-f]+>$')


def _raise_two_deep():
  def inner():
    raise ValueError('here')
  inner()


class RaiseSiteTest(unittest.TestCase):

  def test_the_innermost_frame_of_the_traceback(self):
    try:
      _raise_two_deep()
    except ValueError as e:
      self.assertEqual(failures.raise_site(e).f_code.co_qualname, '_raise_two_deep.<locals>.inner')


class FrameListTest(unittest.TestCase):

  def test_frames_under_the_root_innermost_first(self):
    def callee():
      return failures.frame_list(sys._getframe(), root=HERE)
    frames = callee()
    self.assertEqual(frames[0]['function'], 'FrameListTest.test_frames_under_the_root_innermost_first.<locals>.callee')
    self.assertEqual(frames[0]['file'], os.path.abspath(__file__))
    self.assertIsNone(frames[0]['column'])
    self.assertEqual(frames[1]['function'], 'FrameListTest.test_frames_under_the_root_innermost_first')

  def test_no_frames_outside_the_root(self):
    self.assertEqual(failures.frame_list(sys._getframe(), root=os.path.join(HERE, 'elsewhere')), [])

  def test_none_of_replays_own(self):
    repo = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
    try:
      failures.Failures().fail('missing_call', 'm', stack=[])  # raised in Replay's own code
    except failures.Stop as e:
      site = failures.raise_site(e)
    self.assertEqual(os.path.dirname(os.path.abspath(site.f_code.co_filename)), os.path.dirname(failures.__file__))
    frames = failures.frame_list(site, root=repo)
    self.assertEqual(frames[0]['function'], 'FrameListTest.test_none_of_replays_own')


class ThreadHookTest(unittest.TestCase):

  def run_thread(self, exc):
    def body():
      raise exc
    t = threading.Thread(target=body)
    t.start()
    t.join()

  def test_stop_ends_a_thread_quietly(self):
    seen, signals = [], []
    previous = threading.excepthook
    threading.excepthook = lambda args: seen.append(args.exc_type)
    try:
      with failures.ThreadHook(signals.append):
        self.run_thread(failures.Stop())
    finally:
      threading.excepthook = previous
    self.assertEqual((seen, signals), ([], []))

  def test_the_signal_goes_to_on_signal(self):
    signals = []
    with failures.ThreadHook(signals.append):
      self.run_thread(replay.NotImplemented())
    self.assertEqual(len(signals), 1)
    self.assertIsInstance(signals[0], replay.NotImplemented)

  def test_anything_else_goes_to_the_hook_before(self):
    seen, signals = [], []
    previous = threading.excepthook
    threading.excepthook = lambda args: seen.append(args.exc_type)
    try:
      with failures.ThreadHook(signals.append):
        self.run_thread(ValueError('x'))
    finally:
      threading.excepthook = previous
    self.assertEqual((seen, signals), ([ValueError], []))

  def test_the_hook_before_is_back_afterwards(self):
    previous = threading.excepthook
    with failures.ThreadHook(lambda exc: None):
      self.assertIsNot(threading.excepthook, previous)
    self.assertIs(threading.excepthook, previous)


if __name__ == '__main__':
  unittest.main()
