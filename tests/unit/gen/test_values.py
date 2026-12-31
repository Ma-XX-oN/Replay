"""Unit tests for cppgen.values: recorded values as the C++ a program would write."""

import unittest

from cppgen import values as v
from cppgen.recording import Invalid, Num


class LiteralTest(unittest.TestCase):

  def test_c_string(self):
    self.assertEqual(v.c_string('ab'), '"ab"')
    self.assertEqual(v.c_string('a"b\\'), r'"a\"b\\"')
    self.assertEqual(v.c_string('?'), r'"\077"')  # no trigraphs
    self.assertEqual(v.c_string('\n'), r'"\012"')
    self.assertEqual(v.c_string('é'), r'"\303\251"')

  def test_number(self):
    self.assertEqual(v.number('-5'), '-5')
    self.assertEqual(v.number('1.5'), '1.5')
    self.assertEqual(v.number('9223372036854775807'), '9223372036854775807')
    self.assertEqual(v.number('9223372036854775808'), '9223372036854775808ULL')

  def test_literal(self):
    self.assertEqual(v.literal(Num('1.5'), 'double'), 'replay::real<double>(1.5, 1.5L)')
    self.assertEqual(v.literal(Num('2e3'), 'long double'), 'replay::real<long double>(2e3, 2e3L)')
    self.assertEqual(v.literal(Num('3'), 'int'), '3')
    self.assertEqual(v.literal(Num('1.5')), '1.5')


class RenderTest(unittest.TestCase):

  def test_literals(self):
    self.assertEqual(v.render(True), 'true')
    self.assertEqual(v.render(False), 'false')
    self.assertEqual(v.render(None), 'nullptr')
    self.assertEqual(v.render(Num('3')), '3')
    self.assertEqual(v.render('ab'), '"ab"')

  def test_at_a_typed_position(self):
    self.assertEqual(v.render(Num('3'), 'int'), 'replay::number<int>(3)')
    self.assertEqual(v.render(Num('2.5'), 'double'), 'replay::number<double>(replay::real<double>(2.5, 2.5L))')
    self.assertEqual(v.render('ab', 'std::string'), 'replay::text<std::string>("ab")')

  def test_arrays_and_objects(self):
    self.assertEqual(v.render([Num('1'), Num('2')], 'V'),
                     '{replay::number<replay::Elem<V>>(1), replay::number<replay::Elem<V>>(2)}')
    self.assertEqual(v.render([Num('1')]), '{1}')
    self.assertEqual(v.render({'a': Num('1')}), '{{"a", 1}}')

  def test_names_and_symbols(self):
    self.assertEqual(v.render({'get': 'x'}, 'int'), 'replay::bound<int>("x")')
    self.assertEqual(v.render({'get': 'x'}), 'replay::bound_any("x")')
    self.assertEqual(v.render({'symbol': 'std::nullopt'}), 'std::nullopt')
    for form in ({'symbol': 'a b'}, {'symbol': 'x', 'type': 'int'}):
      with self.assertRaisesRegex(Invalid, 'a symbol is a qualified name'):
        v.render(form)

  def test_forms_that_arent_values(self):
    with self.assertRaisesRegex(Invalid, 'is not a value the generated code can make'):
      v.render({'set': 'x'})
    with self.assertRaisesRegex(Invalid, 'is not a value'):
      v.render(3.5)  # numbers come as Num

  def test_typed(self):
    self.assertEqual(v.render({'type': 'Point', 'pargs': [Num('1'), Num('2')]}), 'Point(1, 2)')
    self.assertEqual(v.render({'type': 'char', 'value': Num('97')}), 'char{97}')
    self.assertEqual(v.render({'type': 'double', 'value': Num('0.5')}), 'double{replay::real<double>(0.5, 0.5L)}')
    self.assertEqual(v.render({'type': 'char', 'value': 'a'}), 'char{replay::typed_text<char>("a")}')
    self.assertEqual(v.render({'type': 'Box', 'expected': True}), 'Box{true}')
    self.assertEqual(v.render({'type': 'std::vector<int>', 'value': [Num('1')]}),
                     'std::vector<int>{replay::number<replay::Elem<std::vector<int>>>(1)}')

  def test_non_finite_floats(self):
    self.assertEqual(v.render({'type': 'double', 'value': 'NaN'}), 'std::numeric_limits<double>::quiet_NaN()')
    self.assertEqual(v.render({'type': 'float', 'value': 'Infinity'}), 'std::numeric_limits<float>::infinity()')
    self.assertEqual(v.render({'type': 'long double', 'value': '-Infinity'}),
                     '-std::numeric_limits<long double>::infinity()')

  def test_a_function(self):
    self.assertEqual(v.render({'type': 'bool(int, int)', 'value': 'less(int, int)'}),
                     'static_cast<std::add_pointer_t<bool(int, int)>>(&less)')
    with self.assertRaisesRegex(Invalid, 'parameters and the type\'s differ'):
      v.render({'type': 'bool(int, int)', 'value': 'less(int)'})
    with self.assertRaisesRegex(Invalid, 'a function is written as its type'):
      v.render({'type': 'bool(int)', 'value': 'not a call'})

  def test_epsilon_and_compare_forms_are_their_values(self):
    self.assertEqual(v.render({'expected': Num('1'), 'epsilon': Num('0.1')}, 'int'), 'replay::number<int>(1)')
    self.assertEqual(v.render({'type': 'int', 'expected': Num('3'), 'compare': {}}), 'int{3}')


class FormTest(unittest.TestCase):

  def test_function_type(self):
    self.assertTrue(v.function_type('bool(int, int)'))
    for text in ('Less', '(int)', 'std::function<bool(int)>', 'void (*)(int)', 3):
      self.assertFalse(v.function_type(text), text)

  def test_is_value_form(self):
    for form in (Num('3'), None, [1], {'a': 1}, {'type': 'T', 'value': 1}, {'expected': 1, 'epsilon': 0.1}):
      self.assertTrue(v.is_value_form(form), form)
    for form in ({'set': 'x'}, {'get': 'x'}, {'type': 'T'}, {'epsilon': 0.1}):
      self.assertFalse(v.is_value_form(form), form)

  def test_type_only(self):
    self.assertTrue(v.type_only({'type': 'Less'}))
    self.assertFalse(v.type_only({'type': 'Less', 'pargs': []}))
    self.assertFalse(v.type_only({'set': 'c', 'type': 'Less'}))

  def test_written(self):
    cmp = {'fn': '<', 'pargs': [{'use': 'actual'}, 1], 'result': True}
    self.assertEqual(v.written({'set': 'x', 'expected': 5}, 'expected'), 5)
    self.assertEqual(v.written({'set': 'x', 'type': 'int', 'expected': 5}, 'expected'), {'type': 'int', 'expected': 5})
    both = {'set': 'x', 'value': 1, 'expected': 2, 'compare': cmp}
    self.assertEqual(v.written(both, 'expected'), {'compare': cmp, 'value': 1, 'expected': 2})
    self.assertEqual(v.written(both, 'value'), 1)  # what goes in is compared by equality

  def test_part_key_and_value_part(self):
    self.assertEqual(v.part_key({'expected': 1, 'compare': {}}), 'expected')
    self.assertEqual(v.part_key({'value': 1, 'compare': {}}), 'value')
    with self.assertRaisesRegex(Invalid, 'a compare needs the expected value'):
      v.part_key({'compare': {}})
    self.assertEqual(v.value_part({'type': 'int', 'expected': 3, 'compare': {}}), {'type': 'int', 'expected': 3})
    self.assertEqual(v.value_part({'value': 3, 'compare': {}}), 3)

  def test_exact(self):
    self.assertTrue(v.exact({'set': 'x', 'expected': 1}))
    self.assertFalse(v.exact({'set': 'x', 'expected': 1, 'compare': {}}))
    self.assertFalse(v.exact({'set': 'x', 'expected': 1, 'epsilon': 0.1}))
    self.assertFalse(v.exact(5))


if __name__ == '__main__':
  unittest.main()
