"""Unit tests for replay.values: what recorded values stand for, and what the harness passes."""

import unittest

from helpers import fresh
from replay.failures import RecordingError
from replay.values import Values


class ValueTest(unittest.TestCase):

  def setUp(self):
    self.module, imports, self.names = fresh(self)
    self.values = Values(imports, self.names)

  def test_json_is_itself_and_nests(self):
    self.assertEqual(self.values.value(3), 3)
    self.assertEqual(self.values.value([1, {'a': [None, 'x']}]), [1, {'a': [None, 'x']}])

  def test_a_name(self):
    obj = object()
    self.names.bind('p', obj)
    self.assertEqual(self.values.value([{'get': 'p'}, 2]), [obj, 2])

  def test_a_symbol(self):
    self.assertIs(self.values.value({'symbol': 'shapes.ORIGIN'}), self.module.ORIGIN)

  def test_typed_from_value_or_expected(self):
    self.assertEqual(self.values.value({'type': 'float', 'value': 2}), 2.0)
    self.assertIsInstance(self.values.value({'type': 'float', 'value': 2}), float)
    self.assertEqual(self.values.value({'type': 'int', 'expected': 4.0}), 4)

  def test_typed_from_pargs(self):
    self.assertEqual(self.values.value({'type': 'Point', 'pargs': [1, 2]}), self.module.Point(1, 2))

  def test_an_epsilon_form_is_its_number(self):
    self.assertEqual(self.values.value({'expected': 1.5, 'epsilon': 0.1}), 1.5)


class BuildTest(unittest.TestCase):

  def setUp(self):
    self.module, imports, names = fresh(self)
    self.values = Values(imports, names)

  def test_a_function_as_a_value(self):
    self.assertIs(self.values.build({'type': 'function', 'value': 'less'}, 'value'), self.module.less)
    self.assertIs(self.values.build({'type': 'function', 'value': 'shapes.near'}, 'value'), self.module.near)

  def test_a_function_that_isnt_one(self):
    for form in ({'type': 'function', 'value': 'nothing'}, {'type': 'function', 'value': 3}):
      with self.assertRaisesRegex(RecordingError, 'must name a function'):
        self.values.build(form, 'value')

  def test_a_type_with_nothing_under_the_key(self):
    self.assertIsNone(self.values.build({'type': 'Point'}, 'expected'))

  def test_an_unknown_type(self):
    with self.assertRaisesRegex(RecordingError, 'is not a class'):
      self.values.build({'type': 'Circle', 'value': 1}, 'value')


class ArgumentTest(unittest.TestCase):

  def setUp(self):
    self.module, imports, self.names = fresh(self)
    self.values = Values(imports, self.names)

  def test_a_name_is_the_object(self):
    obj = object()
    self.names.bind('p', obj)
    self.assertIs(self.values.argument({'get': 'p'}), obj)

  def test_copied_is_a_copy_noted_for_the_record(self):
    p = self.module.Point(1, 2)
    self.names.bind('p', p)
    made = self.values.argument({'copied': 'p'})
    self.assertIsNot(made, p)
    self.assertEqual(made, p)
    self.assertIs(self.names.copy_made('p'), made)

  def test_an_out_container_is_empty(self):
    self.assertEqual(self.values.argument({'set': 'o', 'expected': [1, 2]}), [])
    self.assertEqual(self.values.argument({'set': 'o', 'expected': {'a': 1}}), {})
    self.assertEqual(self.values.argument({'set': 'o', 'type': 'set', 'expected': [1]}), set())
    self.assertIsNone(self.values.argument({'set': 'o', 'expected': 5}))

  def test_an_in_out_value_goes_in(self):
    self.assertEqual(self.values.argument({'set': 'o', 'value': [1], 'expected': [1, 2]}), [1])

  def test_a_typed_out_parameter_is_built_with_no_arguments(self):
    # As C++ default-constructs an out parameter with nothing to start from.
    self.assertIsInstance(self.values.argument({'set': 'o', 'type': 'shapes.Token'}), self.module.Token)
    self.assertIsInstance(self.values.argument({'set': 'o', 'type': 'shapes.Less', 'expected': {}}), self.module.Less)

  def test_a_typed_out_parameter_that_needs_arguments(self):
    with self.assertRaisesRegex(RecordingError, r'Point can\'t be built with no arguments.*"value" or "pargs"'):
      self.values.argument({'set': 'o', 'type': 'Point'})

  def test_a_type_alone_is_built_with_no_arguments(self):
    self.assertIsInstance(self.values.argument({'type': 'shapes.Less'}), self.module.Less)

  def test_a_type_alone_that_needs_arguments(self):
    with self.assertRaisesRegex(RecordingError, r'Point can\'t be built with no arguments'):
      self.values.argument({'type': 'Point'})

  def test_anything_else_is_its_value(self):
    self.assertEqual(self.values.argument({'type': 'Point', 'pargs': [3, 4]}), self.module.Point(3, 4))
    self.assertEqual(self.values.argument([1, 2]), [1, 2])


if __name__ == '__main__':
  unittest.main()
