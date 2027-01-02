"""Unit tests for replay.matching: whether an actual value matches its recorded form."""

import unittest

from helpers import fresh
from replay.compare import Compare
from replay.matching import Matcher, same_value
from replay.values import Values


class SameValueTest(unittest.TestCase):

  def test_types_must_agree(self):
    self.assertTrue(same_value(1, 1))
    self.assertFalse(same_value(1, 1.0))
    self.assertFalse(same_value(1, True))
    self.assertFalse(same_value(True, 1))
    self.assertTrue(same_value(True, True))

  def test_none_strings_and_lists(self):
    self.assertTrue(same_value(None, None))
    self.assertFalse(same_value(None, 0))
    self.assertTrue(same_value('a', 'a'))
    self.assertTrue(same_value([1, ['a']], [1, ['a']]))
    self.assertFalse(same_value([1], [1, 2]))
    self.assertFalse(same_value([1], (1,)))

  def test_an_object_is_a_dict_with_string_keys(self):  # REPLAY.md "Values": an object for a dict
    self.assertTrue(same_value({'a': 1, 'b': [2]}, {'b': [2], 'a': 1}))
    self.assertFalse(same_value({'a': 1}, {'a': 1.0}))
    self.assertFalse(same_value({'a': 1}, {'a': 1, 'b': 2}))
    self.assertFalse(same_value({'a': 1}, [('a', 1)]))


class MatcherTest(unittest.TestCase):

  def setUp(self):
    self.module, imports, self.names = fresh(self)
    values = Values(imports, self.names)
    self.matcher = Matcher(values, imports, self.names,
                           Compare(values, imports, lambda fn, args, kwargs: fn(*args, **kwargs)))

  def test_a_name_holding_an_object_is_that_object(self):
    p = self.module.Point(1, 2)
    self.names.bind('p', p)
    self.assertTrue(self.matcher.matches({'get': 'p'}, p))
    self.assertFalse(self.matcher.matches({'get': 'p'}, self.module.Point(1, 2)))

  def test_a_name_holding_a_value_is_that_value(self):
    self.names.bind('n', 3)
    self.assertTrue(self.matcher.matches({'get': 'n'}, 3))
    self.assertFalse(self.matcher.matches({'get': 'n'}, 3.0))

  def test_a_name_holding_a_list_or_dict_is_an_equal_one(self):
    # REPLAY.md "Names": a value is compared by equality, an object by identity.
    self.names.bind('m', {'j': True, 'k': [1, 2]})
    self.assertTrue(self.matcher.matches({'get': 'm'}, {'j': True, 'k': [1, 2]}))
    self.assertFalse(self.matcher.matches({'get': 'm'}, {'j': True, 'k': [1]}))
    self.names.bind('l', [1, 'a'])
    self.assertTrue(self.matcher.matches({'get': 'l'}, [1, 'a']))
    self.assertFalse(self.matcher.matches({'get': 'l'}, [1, 'a', None]))

  def test_copied_and_an_out_parameter_are_checked_elsewhere(self):
    self.assertTrue(self.matcher.matches({'copied': 'p'}, object()))
    self.assertTrue(self.matcher.matches({'set': 'o', 'expected': [1]}, []))

  def test_an_in_out_parameter_checks_what_goes_in(self):
    self.assertTrue(self.matcher.matches({'set': 'o', 'value': [1], 'expected': [1, 2]}, [1]))
    self.assertFalse(self.matcher.matches({'set': 'o', 'value': [1], 'expected': [1, 2]}, [2]))
    self.assertTrue(self.matcher.matches({'set': 'o', 'type': 'list', 'value': [1]}, [1]))

  def test_typed_needs_the_type_exactly(self):
    self.assertTrue(self.matcher.matches({'type': 'float', 'value': 2}, 2.0))
    self.assertFalse(self.matcher.matches({'type': 'float', 'value': 2}, 2))
    self.assertTrue(self.matcher.matches({'type': 'Point', 'pargs': [1, 2]}, self.module.Point(1, 2)))
    self.assertTrue(self.matcher.matches({'type': 'Point'}, self.module.Point(5, 5)))  # its type alone

  def test_nan_matches_nan(self):
    self.assertTrue(self.matcher.matches({'type': 'float', 'value': 'nan'}, float('nan')))

  def test_epsilon(self):
    self.assertTrue(self.matcher.matches({'value': 1.0, 'epsilon': 0.1}, 1.05))
    self.assertFalse(self.matcher.matches({'value': 1.0, 'epsilon': 0.1}, 1.2))
    self.assertFalse(self.matcher.matches({'value': 1, 'epsilon': 0.1}, True))

  def test_compare(self):
    form = {'type': 'int', 'value': 3, 'compare': {'fn': '<', 'pargs': [{'use': 'actual'}, {'use': 'value'}],
                                                   'result': True}}
    self.assertTrue(self.matcher.matches(form, 2))
    self.assertFalse(self.matcher.matches(form, 4))

  def test_a_function(self):
    self.assertTrue(self.matcher.matches({'type': 'function', 'value': 'less'}, self.module.less))
    self.assertFalse(self.matcher.matches({'type': 'function', 'value': 'less'}, self.module.near))
    self.assertTrue(self.matcher.matches({'type': 'function'}, len))

  def test_plain_forms(self):
    b = object()
    self.names.bind('b', b)
    self.assertTrue(self.matcher.matches([{'get': 'b'}, 3], [b, 3]))
    self.assertFalse(self.matcher.matches([{'get': 'b'}, 3], [b, 4]))
    self.assertTrue(self.matcher.matches({'symbol': 'shapes.ORIGIN'}, self.module.Point(0, 0)))
    self.assertTrue(self.matcher.matches('a', 'a'))

  def test_an_object_whose_values_are_positions_of_their_own(self):
    b = object()
    self.names.bind('b', b)
    self.assertTrue(self.matcher.matches({'x': {'get': 'b'}, 'n': 3}, {'n': 3, 'x': b}))
    self.assertFalse(self.matcher.matches({'x': {'get': 'b'}, 'n': 3}, {'x': b}))
    self.assertFalse(self.matcher.matches({'n': 3}, [3]))

  def test_out_matches(self):
    self.assertTrue(self.matcher.out_matches({'set': 'o', 'expected': [1, 2]}, [1, 2]))
    self.assertFalse(self.matcher.out_matches({'set': 'o', 'expected': [1, 2]}, [1]))
    self.assertTrue(self.matcher.out_matches({'set': 'o', 'type': 'float', 'expected': 1}, 1.0))

  def test_result_matches(self):
    self.assertTrue(self.matcher.result_matches(True, True))
    self.assertTrue(self.matcher.result_matches({'type': 'float', 'expected': 1}, 1.0))


if __name__ == '__main__':
  unittest.main()
