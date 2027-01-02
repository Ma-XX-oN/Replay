"""Unit tests for cppgen.emit: the map's entries, and the header generated from a recording."""

import json
import os
import tempfile
import unittest

from cppgen import emit
from cppgen.identifiers import parse
from cppgen.recording import Invalid, Num

P = 'replay::Plain<int>'
MAKE3 = f'+[]() -> {P} {{ return replay::number<int>(3); }}'
EQ3 = (f'+[](const void* a) -> bool {{ return replay::equals<{P}>(*static_cast<const {P}*>(a), '
       f'[]() -> {P} {{ return replay::number<int>(3); }}()); }}')


class EntryTest(unittest.TestCase):

  def test_functions(self):
    push = parse('Stack::push(int)')
    self.assertEqual(emit.entry(push, False), 'replay::method<replay::sig<int>::of(&Stack::push)>("Stack::push(int)", "Stack")')
    self.assertEqual(emit.entry(push, True),
                     'replay::hooked_method<replay::sig<int>::of(&Stack::push)>("Stack::push(int)", "Stack")')

  def test_constructors(self):
    ctor = parse('Stack::Stack(int)')
    self.assertEqual(emit.entry(ctor, False), 'replay::constructor<Stack, int>("Stack::Stack(int)", "Stack")')
    self.assertEqual(emit.entry(ctor, True),
                     'replay::hooked_constructor<Stack, int>("Stack::Stack(int)", "Stack", "", true, "")')
    named = dict(ctor, plain_named=False, new_named='new Stack::Stack(int)', new_array_named='')
    self.assertEqual(emit.entry(named, True), 'replay::hooked_constructor<Stack, int>("Stack::Stack(int)", "Stack", '
                                              '"new Stack::Stack(int)", false, "")')


class ValueEntryTest(unittest.TestCase):

  def test_made(self):
    self.assertEqual(emit.value_entry('r0.a0', 'int', Num('3'), True, False),
                     f'replay::value<int>("r0.a0", {MAKE3}, nullptr, nullptr, nullptr)')

  def test_checked(self):
    self.assertEqual(emit.value_entry('r0.res', 'int', Num('3'), False, True),
                     f'replay::value<int>("r0.res", nullptr, {EQ3}, nullptr, nullptr)')

  def test_within_epsilon(self):
    self.assertEqual(emit.value_entry('r0.res', 'int', Num('3'), False, True, epsilon=Num('0.5')),
                     'replay::value<int>("r0.res", nullptr, +[](const void* a) -> bool { return replay::within('
                     f'*static_cast<const {P}*>(a), replay::number<int>(3), 0.5); }}, nullptr, nullptr)')

  def test_recorded_for_a_set_with_an_exact_expected(self):
    rec = (f'+[]() -> std::shared_ptr<const replay::TypedValue> {{ return replay::typed_made<{P}>('
           f'{MAKE3}); }}')
    self.assertEqual(emit.value_entry('r0c0.o0', 'int', Num('3'), True, True, recorded=True),
                     f'replay::value<int>("r0c0.o0", {MAKE3}, {EQ3}, nullptr, {rec})')

  def test_a_compare_made_and_checked_has_a_self_check(self):
    form = {'expected': Num('3'), 'compare': {'fn': '<=', 'pargs': [{'use': 'actual'}, {'use': 'expected'}],
                                              'result': True}}
    text = emit.value_entry('r0c0.res', 'int', form, True, True)
    self.assertTrue(text.startswith(f'replay::value<int>("r0c0.res", {MAKE3}, +[](const void* a) -> bool {{ '
                                    f'const {P}& a0 = *static_cast<const {P}*>(a); '))
    self.assertIn(f'+[]() -> bool {{ const {P} a0 = []() -> {P} {{ return replay::number<int>(3); }}(); ', text)
    self.assertTrue(text.endswith(', nullptr)'))


class ExceptionEntryTest(unittest.TestCase):

  def test_by_type(self):
    self.assertEqual(emit.exception_entry('r0.exc', 'std::runtime_error', True),
                     'replay::exception<std::runtime_error>("r0.exc", "std::runtime_error", '
                     '+[] { throw std::runtime_error(); })')
    self.assertEqual(emit.exception_entry('r0.exc', 'std::runtime_error', False),
                     'replay::exception<std::runtime_error>("r0.exc", "std::runtime_error", nullptr)')

  def test_as_a_value(self):
    form = {'type': 'std::out_of_range', 'pargs': ['bad']}
    self.assertEqual(emit.exception_entry('r1c0.exc', form, True),
                     'replay::exception<std::out_of_range>("r1c0.exc", "std::out_of_range", '
                     '+[] { throw std::out_of_range("bad"); })')

  def test_the_constructor_call_form_is_retired(self):
    with self.assertRaisesRegex(Invalid, 'constructor-call form is retired'):
      emit.exception_entry('r0.exc', {'fn': 'std::runtime_error'}, True)


class GenerateTest(unittest.TestCase):

  def generate(self, lines, view):
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'tiny.jsonl')
    with open(path, 'w', encoding='utf-8') as f:
      f.write('\n'.join(json.dumps(line) for line in lines) + '\n')
    self.addCleanup(os.remove, path)
    return emit.generate(path, view)

  def test_a_whole_header(self):
    a = 'replay::ArgT<replay::sig<int>::of(&f), 0>'
    r = 'replay::RetT<replay::sig<int>::of(&f)>'
    pa, pr = f'replay::Plain<{a}>', f'replay::Plain<{r}>'
    self.assertEqual(self.generate([{'imports': ['#include "f.h"']}, {'fn': 'f(int)', 'pargs': [1], 'result': 2}],
                                   'surface'), '\n'.join([
        '// Generated by replay_gen.py from tiny.jsonl for the surface view; do not edit.',
        '#pragma once',
        '',
        '#include "f.h"',
        '',
        '#include <replay_detail.hpp>',
        '',
        '#define SETUP_CALL (void)0',
        '#define TEARDOWN_CALL (void)0',
        '',
        '',
        'static const replay::SymbolMap symbol_map = replay::make_map(',
        '    {',
        '        replay::method<replay::sig<int>::of(&f)>("f(int)", ""),',
        '    },',
        '    {',
        '    },',
        '    {',
        f'        replay::value<{a}>("r0.a0", +[]() -> {pa} {{ return replay::number<{a}>(1); }}, nullptr, nullptr, '
        'nullptr),',
        f'        replay::value<{r}>("r0.res", nullptr, +[](const void* a) -> bool {{ return replay::equals<{pr}>('
        f'*static_cast<const {pr}*>(a), []() -> {pr} {{ return replay::number<{r}>(2); }}()); }}, nullptr, nullptr),',
        '    },',
        '    {',
        '    },',
        '    {',
        '    });',
        '']))

  def test_the_implementation_view_hooks_the_calls(self):
    lines = [{'init': {'setup': 'start()', 'teardown': 'stop()'}},
             {'fn': 'Stack::Stack(int)', 'pargs': [3], 'ctor': {'set': 's'}},
             {'fn': 'Stack::push(int)', 'obj': {'get': 's'}, 'pargs': [5],
              'calls': [{'fn': 'Array::set(int, int)', 'obj': {'get': 's.a'}, 'pargs': [0, 5]}]}]
    surface = self.generate(lines, 'surface')
    header = self.generate(lines, 'implementation')
    self.assertIn('#define SETUP_CALL start()', header)
    self.assertIn('#define TEARDOWN_CALL stop()', header)
    self.assertIn('replay::constructor<Stack, int>("Stack::Stack(int)", "Stack"),', header)
    self.assertIn('replay::hooked_method<replay::sig<int, int>::of(&Array::set)>("Array::set(int, int)", "Array"),',
                  header)
    self.assertNotIn('Array::set', surface)
    self.assertIn('("r1c0.a1", nullptr, +[](const void* a)', header)  # checked, not made: the code passes it

  def test_a_constructors_exception_in_calls_is_never_thrown_by_replay(self):
    # REPLAY.md: constructors are never played back, so the exception a
    # constructor in calls throws needs no code to throw it, nor a default
    # constructor for one written as its type; a function's does.
    lines = [{}, {'fn': 'Gate::Gate()', 'ctor': {'set': 'g'}},
             {'fn': 'Gate::admit(const std::string&)', 'obj': {'get': 'g'}, 'pargs': [''],
              'calls': [{'fn': 'Badge::Badge(const std::string&)', 'pargs': [''], 'exception': 'BadBadge'},
                        {'fn': 'Desk::badge(bool) const', 'obj': {'get': 'g.d'}, 'pargs': [False],
                         'exception': 'BadBadge'}],
              'exception': 'BadBadge'}]
    header = self.generate(lines, 'implementation')
    self.assertIn('replay::exception<BadBadge>("r1c0.exc", "BadBadge", nullptr)', header)
    self.assertIn('replay::exception<BadBadge>("r1c1.exc", "BadBadge", +[] { throw BadBadge(); })', header)

  def test_the_surface_view_makes_the_names_calls_bind_with_a_value(self):
    # REPLAY.md: the surface view ignores calls, except that a name bound there
    # with an expected value has that value, as a result or an out parameter.
    lines = [{}, {'fn': 'Stack::Stack(int)', 'pargs': [3], 'ctor': {'set': 's'}},
             {'fn': 'Stack::pop()', 'obj': {'get': 's'}, 'result': {'get': 'r'},
              'calls': [{'fn': 'Array::get(int) const', 'obj': {'get': 's.a'}, 'pargs': [1],
                         'result': {'set': 'r', 'expected': 5}},
                        {'fn': 'Array::fill(std::vector<int>&)', 'obj': {'get': 's.a'},
                         'pargs': [{'set': 'v', 'expected': [1, 2]}]},
                        {'fn': 'Array::set(int, int)', 'obj': {'get': 's.a'}, 'pargs': [1, 0]}]}]
    surface = self.generate(lines, 'surface')
    r = 'replay::RetT<replay::csig<int>::of(&Array::get)>'  # csig: a const member function
    self.assertIn(f'replay::value<{r}>("r1c0.res", nullptr, nullptr, nullptr, +[]() -> '
                  'std::shared_ptr<const replay::TypedValue>', surface)  # recorded, for its name alone
    self.assertIn('("r1c1.o0", nullptr, nullptr, nullptr, +[]()', surface)
    self.assertNotIn('"r1c2.', surface)   # nothing else of calls
    self.assertNotIn('Array::get', surface.split('replay::make_map(')[1].split('{')[1])  # no entry for it

  def test_a_check_with_no_result_is_unchecked(self):
    lines = [{}, {'fn': 'Pool::Pool(int)', 'pargs': [0], 'ctor': {'set': 'p'}},
             {'fn': 'Pool::current()', 'obj': {'get': 'p'}, 'check': [{'obj': {'get': 'p'}, 'fn': 'Pool::take()'}],
              'result': {'set': 'c', 'check': [{'obj': {'get': 'c'}, 'fn': 'Connection::name() const'}]}}]
    header = self.generate(lines, 'surface')
    self.assertIn('replay::method<replay::sig<>::of(&Pool::take)>("Pool::take()", "Pool"),', header)
    self.assertNotIn('"r1Rk0.res"', header)  # the record's own check
    self.assertNotIn('"r1k0.res"', header)   # the check on what the call returned

  def test_symbol_table_names(self):
    lines = [{'symbol-table': {'push': 'Stack::push(int)'}}, {'fn': 'push', 'obj': {'get': 's'}, 'pargs': [1]}]
    self.assertIn('replay::method<replay::sig<int>::of(&Stack::push)>("Stack::push(int)", "Stack"),',
                  self.generate(lines, 'surface'))

  def test_invalid_recordings(self):
    cases = [
        ([{'imports': ['#include "a.h" // and more']}, {'fn': 'f()'}], 'is not a single #include line'),
        ([{'init': {'file': 'a.h'}}, {'fn': 'f()'}], 'init.file is replaced by imports'),
        ([{}, {'fn': 'new Stack::Stack()'}], 'a top-level record is a plain construction'),
        ([{}, {'fn': 'Stack::Stack()', 'ctor': {'set': 's'}},
          {'fn': 'Stack::top()', 'obj': {'get': 's'}, 'calls': [{'fn': 'Box::Box()', 'ctor': {'set': 't.b'}}]}],
         't is not bound by a top-level constructor'),
    ]
    for lines, message in cases:
      with self.assertRaisesRegex(Invalid, message):
        self.generate(lines, 'implementation')

  def test_a_line_that_isnt_json(self):
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'bad.jsonl')
    with open(path, 'w', encoding='utf-8') as f:
      f.write('{}\n{"fn": \n')
    self.addCleanup(os.remove, path)
    with self.assertRaisesRegex(Invalid, r'^recording line 2, column \d+: '):
      emit.generate(path, 'surface')


if __name__ == '__main__':
  unittest.main()
