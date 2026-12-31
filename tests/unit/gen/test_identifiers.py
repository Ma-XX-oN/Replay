"""Unit tests for cppgen.identifiers: C++ function identifiers, and the types and pointers made from them."""

import unittest

from cppgen import identifiers as ids
from cppgen.recording import Invalid


class SplitTest(unittest.TestCase):

  def test_split_params_at_top_level_commas(self):
    self.assertEqual(ids.split_params('int, std::pair<int, int>, bool (*)(int, int)'),
                     ['int', 'std::pair<int, int>', 'bool (*)(int, int)'])
    self.assertEqual(ids.split_params(''), [])

  def test_split_call_takes_the_last_top_level_parentheses(self):
    self.assertEqual(ids.split_call('pick(bool (*)(int, int))'), ('pick', 'bool (*)(int, int)'))
    self.assertEqual(ids.split_call('f()'), ('f', ''))
    self.assertIsNone(ids.split_call('f'))
    self.assertIsNone(ids.split_call('f)'))

  def test_templated(self):
    for text in ('Box', 'Box<std::pair<int, int>>', '_x9'):
      self.assertTrue(ids.templated(text), text)
    for text in ('Box<int', '9x', 'Box<int>>', 'Box int'):
      self.assertFalse(ids.templated(text), text)

  def test_scopes_outside_template_arguments(self):
    self.assertEqual(ids.scopes('ns::Box<a::b>::f'), ['ns', 'Box<a::b>', 'f'])
    self.assertEqual(ids.scopes('f'), ['f'])


class SplitNameTest(unittest.TestCase):

  def test_names(self):
    self.assertEqual(ids.split_name('C::operator[]'), ('C', 'operator[]'))
    self.assertEqual(ids.split_name('operator bool'), ('', 'operator bool'))
    self.assertEqual(ids.split_name('Box<int>::operator()'), ('Box<int>', 'operator()'))
    self.assertEqual(ids.split_name('C::~C'), ('C', '~C'))
    self.assertEqual(ids.split_name('max<int>'), ('', 'max<int>'))
    self.assertEqual(ids.split_name('ns::Box<int>::get'), ('ns::Box<int>', 'get'))

  def test_not_names(self):
    for text in ('C::9f', 'operator@', 'a b::f', 'C::~9'):
      self.assertIsNone(ids.split_name(text), text)


class ParseTest(unittest.TestCase):

  def test_a_member(self):
    self.assertEqual(ids.parse('Stack::push(int)'), {
        'id': 'Stack::push(int)', 'cls': 'Stack', 'name': 'push', 'params': ['int'], 'const': False,
        'ctor': False})

  def test_a_const_member_of_a_class_template(self):
    f = ids.parse('Box<int>::get() const')
    self.assertEqual((f['cls'], f['name'], f['params'], f['const'], f['ctor']), ('Box<int>', 'get', [], True, False))

  def test_a_constructor_is_named_after_its_class_without_template_arguments(self):
    self.assertTrue(ids.parse('Box<int>::Box(int)')['ctor'])
    self.assertTrue(ids.parse('geo::Vec3::Vec3(double, double, double)')['ctor'])

  def test_a_free_function_and_one_in_a_namespace(self):
    f = ids.parse('ns::f(int, int)')
    self.assertEqual((f['cls'], f['name'], f['params'], f['ctor']), ('ns', 'f', ['int', 'int'], False))
    self.assertEqual(ids.parse('less(int, int)')['cls'], '')

  def test_new_expressions(self):
    f = ids.parse('new Stack::Stack(int)')
    self.assertEqual((f['id'], f['new_id'], f['ctor']), ('Stack::Stack(int)', 'new Stack::Stack(int)', True))
    self.assertEqual(ids.parse('new[] Stack::Stack()')['new_array_id'], 'new[] Stack::Stack()')

  def test_only_a_constructor_is_a_new_expression(self):
    with self.assertRaisesRegex(Invalid, 'only a constructor can be a new expression'):
      ids.parse('new Stack::push(int)')

  def test_not_an_identifier(self):
    for text in ('push', 'Stack::push', 'Stack::9(int)'):
      with self.assertRaisesRegex(Invalid, 'is not a C\\+\\+ function identifier'):
        ids.parse(text)


class TypesTest(unittest.TestCase):

  def test_pointer_chooses_the_overload_by_its_parameters(self):
    self.assertEqual(ids.pointer(ids.parse('C::f(int) const')), 'replay::csig<int>::of(&C::f)')
    self.assertEqual(ids.pointer(ids.parse('less(int, int)')), 'replay::sig<int, int>::of(&less)')

  def test_arg_type(self):
    self.assertEqual(ids.arg_type(ids.parse('Box::Box(std::string)'), 0), 'std::string')
    self.assertEqual(ids.arg_type(ids.parse('Stack::push(int)'), 0),
                     'replay::ArgT<replay::sig<int>::of(&Stack::push), 0>')
    with self.assertRaisesRegex(Invalid, 'takes 1 arguments, the recording gives more'):
      ids.arg_type(ids.parse('Stack::push(int)'), 1)

  def test_ret_type(self):
    self.assertEqual(ids.ret_type(ids.parse('Stack::pop()')), 'replay::RetT<replay::sig<>::of(&Stack::pop)>')


if __name__ == '__main__':
  unittest.main()
