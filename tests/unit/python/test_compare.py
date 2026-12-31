"""Unit tests for replay.compare: a value's `compare`, calls whose results are checked in place of ==."""

import unittest

from helpers import fresh
from replay.compare import Compare
from replay.failures import RecordingError
from replay.values import Values


def plain(a, b):
  """A stand-in for a Matcher's result_matches: equality of the JSON value."""
  return a == b


class CompareTest(unittest.TestCase):

  def setUp(self):
    self.module, imports, names = fresh(self)
    self.calls = []

    def call(fn, args, kwargs):
      self.calls.append(fn)
      return fn(*args, **kwargs)

    self.compare = Compare(Values(imports, names), imports, call)

  def at_most(self, expected):
    return {'expected': expected, 'compare': {'fn': '<=', 'pargs': [{'use': 'actual'}, {'use': 'expected'}],
                                              'result': True}}

  def test_an_operator(self):
    self.assertTrue(self.compare.matches(self.at_most(3), 2, 'expected', plain))
    self.assertFalse(self.compare.matches(self.at_most(3), 4, 'expected', plain))

  def test_a_function_of_the_codes_own_through_the_call_given(self):
    form = {'expected': 1.0, 'compare': {'fn': 'shapes.near', 'pargs': [{'use': 'actual'}, {'use': 'expected'}],
                                         'result': True}}
    self.assertTrue(self.compare.matches(form, 1.2, 'expected', plain))
    self.assertEqual(self.calls, [self.module.near])

  def test_value_and_nargs(self):
    form = {'value': 5, 'compare': {'fn': 'shapes.less', 'pargs': [{'use': 'value'}], 'nargs': {'b': {'use': 'actual'}},
                                    'result': True}}
    self.assertTrue(self.compare.matches(form, 6, 'value', plain))

  def test_a_list_must_all_pass_and_the_failing_call_is_noted(self):
    form = {'expected': 5, 'compare': [
        {'fn': '>=', 'pargs': [{'use': 'actual'}, 0], 'result': True},
        {'fn': '<=', 'pargs': [{'use': 'actual'}, {'use': 'expected'}], 'result': True}]}
    self.assertTrue(self.compare.matches(form, 3, 'expected', plain))
    self.assertIsNone(self.compare.index)
    self.assertFalse(self.compare.matches(form, 7, 'expected', plain))
    self.assertEqual(self.compare.index, 2)

  def test_a_single_call_notes_no_index(self):
    self.assertFalse(self.compare.matches(self.at_most(3), 4, 'expected', plain))
    self.assertIsNone(self.compare.index)

  def test_a_placeholder_for_what_the_form_lacks(self):
    form = {'value': 5, 'compare': {'fn': '<', 'pargs': [{'use': 'actual'}, {'use': 'expected'}], 'result': True}}
    with self.assertRaisesRegex(RecordingError, r'names a "expected" the form doesn\'t have'):
      self.compare.matches(form, 1, 'value', plain)

  def test_a_comparator_that_raises_is_an_error(self):
    form = {'expected': 1, 'compare': {'fn': 'shapes.broken', 'pargs': [{'use': 'actual'}, 1], 'result': True}}
    with self.assertRaisesRegex(RecordingError, '^compare shapes.broken raised ValueError: no$'):
      self.compare.matches(form, 1, 'expected', plain)

  def test_the_result_goes_through_result_matches(self):
    seen = []
    form = {'expected': 1, 'compare': {'fn': '==', 'pargs': [{'use': 'actual'}, 1], 'result': True}}
    self.compare.matches(form, 1, 'expected', lambda want, got: seen.append((want, got)) or True)
    self.assertEqual(seen, [(True, True)])


if __name__ == '__main__':
  unittest.main()
