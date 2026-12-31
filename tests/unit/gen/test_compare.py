"""Unit tests for cppgen.compare: a value's `compare` as a C++ condition."""

import unittest

from cppgen import compare as c
from cppgen.recording import Invalid, Num

ACTUAL = {'use': 'actual'}
EXPECTED = {'use': 'expected'}
TRUE = ('[&](const auto& a1) -> bool { using T1 = std::decay_t<decltype(a1)>; '
        'return replay::equals<T1>(a1, []() -> T1 { return true; }()); }(%s)')


def at_most(n):
  return {'expected': Num(n), 'compare': {'fn': '<=', 'pargs': [ACTUAL, EXPECTED], 'result': True}}


class CompareCheckTest(unittest.TestCase):

  def test_an_operator_with_the_actual_on_the_left(self):
    self.assertEqual(c.compare_check(at_most('3'), 'a0', 'e0', 'P', 0), TRUE % '(a0 <= e0)')

  def test_a_function_and_a_literal(self):
    form = {'expected': Num('1'), 'compare': {'fn': 'geo::close', 'pargs': [ACTUAL, Num('2')], 'result': True}}
    self.assertEqual(c.compare_check(form, 'a0', 'e0', 'P', 0), TRUE % 'geo::close(a0, 2)')

  def test_the_forms_other_value_is_made_at_its_type(self):
    form = {'expected': Num('5'), 'value': Num('1'), 'compare': {'fn': 'f', 'pargs': [{'use': 'value'}], 'result': True}}
    self.assertEqual(c.compare_check(form, 'a0', 'e0', 'P', 0),
                     TRUE % 'f([]() -> P { return replay::number<P>(1); }())')

  def test_a_list_notes_the_call_that_fails(self):
    form = {'expected': Num('5'), 'compare': [{'fn': '>=', 'pargs': [ACTUAL, Num('0')], 'result': True},
                                              {'fn': '<=', 'pargs': [ACTUAL, EXPECTED], 'result': True}]}
    self.assertEqual(c.compare_check(form, 'a0', 'e0', 'P', 0),
                     '[&]() -> bool { '
                     f'if (!({TRUE % "(a0 >= 0)"})) return replay::compare_failed(1); '
                     f'if (!({TRUE % "(a0 <= e0)"})) return replay::compare_failed(2); '
                     'return true; }()')

  def test_a_result_with_a_compare_of_its_own(self):
    inner = {'expected': Num('0'), 'compare': {'fn': '>', 'pargs': [ACTUAL, EXPECTED], 'result': True}}
    form = {'expected': Num('1'), 'compare': {'fn': 'f', 'pargs': [ACTUAL], 'result': inner}}
    text = c.compare_check(form, 'a0', 'e0', 'P', 0)
    self.assertTrue(text.startswith('[&](const auto& a1) -> bool { using T1 = std::decay_t<decltype(a1)>; '
                                    'const T1 e1 = []() -> T1 { return replay::number<T1>(0); }(); return '))
    self.assertIn('}((a1 > e1))', text)
    self.assertTrue(text.endswith('}(f(a0))'))

  def test_malformed_compares(self):
    cases = [
        ({'expected': 1, 'compare': {'fn': '+', 'pargs': [ACTUAL, 1], 'result': True}}, '"fn" must name'),
        ({'expected': 1, 'compare': {'fn': '<', 'pargs': [ACTUAL, 1]}}, 'its "result" says'),
        ({'expected': 1, 'compare': {'fn': '<', 'pargs': [ACTUAL], 'result': True}}, 'exactly two pargs'),
        ({'expected': 1, 'compare': {'fn': 'f', 'pargs': [{'use': 'value'}], 'result': True}},
         'names a "value" the form doesn\'t have'),
        ({'expected': 1, 'compare': []}, 'at least one call'),
        ({'expected': 1, 'compare': {'fn': 'f', 'pargs': [{'use': 'other'}], 'result': True}}, '"use" stands for'),
    ]
    for form, message in cases:
      with self.assertRaisesRegex(Invalid, message):
        c.compare_check(form, 'a0', 'e0', 'P', 0)


class ResultCheckTest(unittest.TestCase):

  def test_equal_to_a_value(self):
    self.assertEqual(c.result_check(Num('4'), 'g()', 2),
                     '[&](const auto& a2) -> bool { using T2 = std::decay_t<decltype(a2)>; '
                     'return replay::equals<T2>(a2, []() -> T2 { return replay::number<T2>(4); }()); }(g())')


class PlaceholderTest(unittest.TestCase):

  def test_placeholder(self):
    self.assertEqual(c.placeholder(ACTUAL), 'actual')
    self.assertIsNone(c.placeholder(Num('1')))
    with self.assertRaisesRegex(Invalid, '"use" stands for'):
      c.placeholder({'use': 'actual', 'x': 1})

  def test_compare_calls(self):
    one = {'fn': '<', 'pargs': [ACTUAL, 1], 'result': True}
    self.assertEqual(c.compare_calls({'compare': one}), [one])
    self.assertEqual(c.compare_calls({'compare': [one]}), [one])


if __name__ == '__main__':
  unittest.main()
