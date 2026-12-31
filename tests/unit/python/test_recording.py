"""Unit tests for replay.recording: loading a recording, its forms, and checking them."""

import json
import os
import tempfile
import unittest

from replay import recording
from replay.failures import RecordingError


def write_jsonl(lines):
  """A temporary recording file holding `lines`, each a JSON value or raw text; its path."""
  fd, path = tempfile.mkstemp(suffix='.jsonl')
  with os.fdopen(fd, 'w', encoding='utf-8') as f:
    for line in lines:
      f.write((line if isinstance(line, str) else json.dumps(line)) + '\n')
  return path


class LoadTest(unittest.TestCase):

  def load(self, lines):
    path = write_jsonl(lines)
    self.addCleanup(os.remove, path)
    return recording.load_recording(path)

  def test_the_configuration_record_then_the_records(self):
    config, records = self.load([{'imports': ['import stack']}, {'fn': 'Stack.push', 'pargs': [1]}])
    self.assertEqual(config, {'imports': ['import stack']})
    self.assertEqual(records, [{'fn': 'Stack.push', 'pargs': [1]}])

  def test_blank_lines_are_skipped(self):
    config, records = self.load([{}, '', '   ', {'fn': 'f'}])
    self.assertEqual((config, records), ({}, [{'fn': 'f'}]))

  def test_notes_are_dropped_at_any_depth(self):
    _, records = self.load([{}, {'fn': 'f', 'note': 'a', 'pargs': [{'type': 'int', 'value': 1, 'note': 'b'}]}])
    self.assertEqual(records, [{'fn': 'f', 'pargs': [{'type': 'int', 'value': 1}]}])

  def test_bad_json_names_its_line_and_column(self):
    with self.assertRaisesRegex(RecordingError, r'^recording line 2, column \d+: '):
      self.load([{}, '{"fn": '])

  def test_an_empty_recording_is_an_error(self):
    with self.assertRaisesRegex(RecordingError, 'empty'):
      self.load([''])


class FormTest(unittest.TestCase):

  def test_is_call(self):
    self.assertTrue(recording.is_call({'fn': 'Array.get'}))
    self.assertFalse(recording.is_call({'set': 'r'}))
    self.assertFalse(recording.is_call(5))

  def test_uses_move_anywhere(self):
    self.assertTrue(recording.uses_move({'calls': [{'pargs': [{'moved': 'x'}]}]}))
    self.assertFalse(recording.uses_move({'pargs': [{'copied': 'x'}]}))

  def test_is_typed(self):
    self.assertTrue(recording.is_typed({'type': 'int', 'value': 1}))
    self.assertTrue(recording.is_typed({'expected': 1.0, 'epsilon': 0.1}))
    self.assertFalse(recording.is_typed({'set': 'r', 'type': 'Stack'}))  # a name, with a type
    self.assertFalse(recording.is_typed([1]))

  def test_type_only(self):
    self.assertTrue(recording.type_only({'type': 'Less'}))
    self.assertFalse(recording.type_only({'type': 'Less', 'pargs': []}))
    self.assertFalse(recording.type_only({'type': 'int', 'value': 1}))
    self.assertFalse(recording.type_only({'set': 'c', 'type': 'Less'}))

  def test_is_symbol(self):
    self.assertTrue(recording.is_symbol({'symbol': 'kinds.NONE'}))
    self.assertFalse(recording.is_symbol({'get': 'x'}))

  def test_placeholder(self):
    for use in ('actual', 'expected', 'value'):
      self.assertEqual(recording.placeholder({'use': use}), use)
    self.assertIsNone(recording.placeholder({'get': 'x'}))
    self.assertIsNone(recording.placeholder(3))

  def test_a_placeholder_for_anything_else_is_an_error(self):
    for form in ({'use': 'other'}, {'use': 'actual', 'get': 'x'}):
      with self.assertRaisesRegex(RecordingError, '"use" stands for'):
        recording.placeholder(form)

  def test_dicts_outermost_first(self):
    inner = {'get': 'b'}
    outer = {'pargs': [inner, 3], 'result': {'set': 'r'}}
    self.assertEqual(list(recording.dicts(outer)), [outer, inner, {'set': 'r'}])

  def test_compare_calls_is_always_a_list(self):
    one = {'fn': '<', 'pargs': [{'use': 'actual'}, 5], 'result': True}
    self.assertEqual(recording.compare_calls({'compare': one}), [one])
    self.assertEqual(recording.compare_calls({'compare': [one, one]}), [one, one])


class CheckFormsTest(unittest.TestCase):

  def check(self, form):
    recording.check_forms({'fn': 'f', 'result': form}, 2)

  def compare(self, *calls):
    return {'expected': 3, 'compare': calls[0] if len(calls) == 1 else list(calls)}

  def test_well_formed_forms_pass(self):
    self.check({'symbol': 'kinds.NONE'})
    self.check(self.compare({'fn': '<=', 'pargs': [{'use': 'actual'}, {'use': 'expected'}], 'result': True}))
    self.check(self.compare({'fn': 'geo.close', 'pargs': [{'use': 'actual'}], 'nargs': {'d': 1}, 'result': True}))

  def test_a_symbol_is_a_qualified_name_alone(self):
    for form in ({'symbol': 'not a name'}, {'symbol': 'a.b', 'type': 'int'}, {'symbol': 3}):
      with self.assertRaisesRegex(RecordingError, r'^recording line 2: .*a symbol is a qualified name'):
        self.check(form)

  def test_an_empty_compare_list(self):
    with self.assertRaisesRegex(RecordingError, 'at least one call'):
      self.check({'expected': 3, 'compare': []})

  def test_compare_names_a_function_or_an_operator(self):
    with self.assertRaisesRegex(RecordingError, '"fn" must name a function'):
      self.check(self.compare({'fn': '+', 'pargs': [1, 2], 'result': 3}))

  def test_an_operator_takes_two_pargs(self):
    with self.assertRaisesRegex(RecordingError, 'exactly two pargs'):
      self.check(self.compare({'fn': '<', 'pargs': [{'use': 'actual'}], 'result': True}))

  def test_a_compare_call_needs_its_result(self):
    with self.assertRaisesRegex(RecordingError, 'its "result" says'):
      self.check(self.compare({'fn': '<', 'pargs': [{'use': 'actual'}, 5]}))

  def test_a_bad_placeholder_is_an_error_before_the_run(self):
    with self.assertRaisesRegex(RecordingError, r'^recording line 2: .*"use" stands for'):
      self.check(self.compare({'fn': '<', 'pargs': [{'use': 'nothing'}, 5], 'result': True}))

  def test_a_compare_result_is_a_value(self):
    with self.assertRaisesRegex(RecordingError, 'as its result'):
      self.check(self.compare({'fn': 'f', 'pargs': [], 'result': {'set': 'r'}}))


class RecordingTest(unittest.TestCase):

  def load(self, lines):
    path = write_jsonl(lines)
    self.addCleanup(os.remove, path)
    return recording.Recording.load(path)

  def test_load(self):
    rec = self.load([{'imports': []}, {'fn': 'f'}])
    self.assertEqual(rec.config, {'imports': []})
    self.assertEqual(rec.records, [{'fn': 'f'}])

  def test_moved_is_an_error_in_python(self):
    with self.assertRaisesRegex(RecordingError, r'^recording line 3: "moved" needs a language'):
      self.load([{}, {'fn': 'f'}, {'fn': 'g', 'pargs': [{'moved': 'x'}]}])

  def test_forms_are_checked_with_their_line(self):
    with self.assertRaisesRegex(RecordingError, r'^recording line 2: '):
      self.load([{}, {'fn': 'f', 'result': {'symbol': 'bad name'}}])

  def test_intercepted_names_calls_and_results_written_as_calls(self):
    rec = recording.Recording({}, [
        {'fn': 'Stack.push', 'calls': [{'fn': 'Array.set'}, {'fn': 'Array.get'}]},
        {'fn': 'Stack.peek', 'result': {'fn': 'Array.get', 'result': 3}},
        {'fn': 'Stack.size', 'result': 1}])
    self.assertEqual(rec.intercepted(), {'Array.set', 'Array.get'})

  def test_expected_interactions(self):
    rec = recording.Recording({}, [
        {'fn': 'Stack.push', 'calls': [{'fn': 'Array.set'}]},
        {'fn': 'Stack.peek', 'result': {'fn': 'Array.get', 'result': 3}},
        {'fn': 'Stack.size', 'result': 1}])
    self.assertEqual(rec.expected_interactions(implementation=False), 3)
    self.assertEqual(rec.expected_interactions(implementation=True), 5)


if __name__ == '__main__':
  unittest.main()
