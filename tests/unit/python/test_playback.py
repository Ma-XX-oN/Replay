"""Unit tests for replay.playback: what a played-back call returns, raises and writes."""

import abc
import unittest

from helpers import fresh
from replay.failures import RecordingError
from replay.playback import Playback, return_class
from replay.recording import MISSING
from replay.values import Values


class Shape(abc.ABC):
  """An abstract class: a played-back object can't be one."""

  @abc.abstractmethod
  def area(self):
    """Its area."""


def made(n) -> 'Shape':  # a return annotation naming an abstract class
  return n


def unannotated(n):
  return n


class PlaybackTest(unittest.TestCase):

  def setUp(self):
    self.module, imports, self.names = fresh(self)
    self.checked = []
    self.playback = Playback(Values(imports, self.names), imports, self.names,
                             lambda form, value, call: self.checked.append((form, value, call)))

  def point_maker(self):
    """A function whose return annotation names shapes.Point."""
    def point_of(n) -> self.module.Point:
      return n
    return point_of

  def test_no_result_is_none(self):
    self.assertIsNone(self.playback.value(MISSING, unannotated, 1))

  def test_a_name_and_a_plain_value(self):
    obj = object()
    self.names.bind('p', obj)
    self.assertIs(self.playback.value({'get': 'p'}, unannotated, 1), obj)
    self.assertEqual(self.playback.value([1, 2], unannotated, 1), [1, 2])

  def test_a_typed_value_is_self_checked(self):
    form = {'type': 'Point', 'pargs': [1, 2]}
    value = self.playback.value(form, unannotated, 'result')
    self.assertEqual(value, self.module.Point(1, 2))
    self.assertEqual(self.checked, [(form, value, 'result')])

  def test_set_with_expected_binds_the_value(self):
    form = {'set': 'r', 'expected': 5}
    self.assertEqual(self.playback.value(form, unannotated, 2), 5)
    self.assertEqual(self.names.get('r'), 5)
    self.assertEqual(self.checked, [(form, 5, 2)])

  def test_set_with_a_type_is_an_object_of_it_with_no_state(self):
    value = self.playback.value({'set': 'r', 'type': 'Point'}, unannotated, 1)
    self.assertIs(type(value), self.module.Point)
    self.assertFalse(hasattr(value, 'x'))  # made with object.__new__, its __init__ never run
    self.assertIs(self.names.get('r'), value)

  def test_set_alone_takes_the_return_annotation(self):
    value = self.playback.value({'set': 'r'}, self.point_maker(), 1)
    self.assertIs(type(value), self.module.Point)

  def test_set_alone_needs_an_annotation_or_a_type(self):
    with self.assertRaisesRegex(RecordingError, 'needs a "type"'):
      self.playback.value({'set': 'r'}, unannotated, 1)

  def test_an_abstract_class_cant_be_played_back(self):
    with self.assertRaisesRegex(RecordingError, 'is abstract'):
      self.playback.value({'set': 'r'}, made, 1)

  def test_copied_is_noted(self):
    value = self.playback.value({'copied': 'k.a', 'type': 'Point'}, unannotated, 3)
    self.assertEqual(self.names.copies, [('k.a', value, 3)])


class ExceptionTest(unittest.TestCase):

  def setUp(self):
    self.module, imports, names = fresh(self)
    self.playback = Playback(Values(imports, names), imports, names, lambda form, value, call: None)

  def test_by_its_type_with_a_message(self):
    exc = self.playback.exception({'fn': 'f', 'exception': 'ValueError', 'msg': 'bad'})
    self.assertIs(type(exc), ValueError)
    self.assertEqual(str(exc), 'bad')

  def test_by_its_type_alone(self):
    exc = self.playback.exception({'fn': 'f', 'exception': 'ValueError'})
    self.assertEqual(exc.args, ())

  def test_as_a_value_of_its_type(self):
    exc = self.playback.exception({'fn': 'f', 'exception': {'type': 'KeyError', 'value': 'k'}})
    self.assertIs(type(exc), KeyError)
    self.assertEqual(exc.args, ('k',))


class WriteOutsTest(unittest.TestCase):

  def setUp(self):
    self.module, imports, self.names = fresh(self)
    self.checked = []
    self.playback = Playback(Values(imports, self.names), imports, self.names,
                             lambda form, value, call: self.checked.append(call))

  def test_into_the_containers_passed(self):
    out_list, out_dict, out_set = [9], {'z': 0}, {9}
    rec = {'fn': 'f', 'pargs': [{'set': 'l', 'expected': [1, 2]}, {'set': 'd', 'expected': {'a': 1}},
                                {'set': 's', 'type': 'set', 'expected': [3]}, 4]}
    self.playback.write_outs(rec, [out_list, out_dict, out_set, 4], 2)
    self.assertEqual((out_list, out_dict, out_set), ([1, 2], {'a': 1}, {3}))
    self.assertIs(self.names.get('l'), out_list)
    self.assertIs(self.names.get('s'), out_set)
    self.assertEqual(self.checked, [2, 2, 2])

  def test_an_out_parameter_with_no_expected_is_left_alone(self):
    out = [9]
    self.playback.write_outs({'fn': 'f', 'pargs': [{'set': 'l'}]}, [out], 1)
    self.assertEqual(out, [9])

  def test_only_into_a_list_dict_or_set(self):
    with self.assertRaisesRegex(RecordingError, '^parameter 1: an out value can be written only into'):
      self.playback.write_outs({'fn': 'f', 'pargs': [{'set': 'n', 'expected': 5}]}, [None], 1)


class ReturnClassTest(unittest.TestCase):

  def test_an_annotation_naming_a_class(self):
    self.assertIs(return_class(made), Shape)

  def test_no_annotation_or_one_that_isnt_a_class(self):
    def listed(n) -> list[int]:
      return n

    def unresolvable(n) -> 'Nowhere':  # noqa: F821
      return n
    self.assertIsNone(return_class(unannotated))
    self.assertIsNone(return_class(listed))
    self.assertIsNone(return_class(unresolvable))


if __name__ == '__main__':
  unittest.main()
