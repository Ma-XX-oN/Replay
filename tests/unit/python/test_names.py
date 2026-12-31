"""Unit tests for replay.names: the names a recording binds and refers to."""

import types
import unittest

from replay import names
from replay.failures import RecordingError


class NamesTest(unittest.TestCase):

  def setUp(self):
    self.names = names.Names()

  def test_an_unbound_name_is_an_error(self):
    with self.assertRaisesRegex(RecordingError, '^s is used before it is bound$'):
      self.names.get('s')

  def test_bind_then_get(self):
    obj = object()
    self.names.bind('s', obj)
    self.assertIs(self.names.get('s'), obj)

  def test_a_dotted_name_reads_the_member_as_it_is_now(self):
    owner = types.SimpleNamespace(a=1)
    self.names.bind('k', owner)
    self.names.bind('k.a', 1)
    owner.a = 2
    self.assertEqual(self.names.get('k.a'), 2)

  def test_a_dotted_name_with_no_owner_bound_is_its_own_binding(self):
    self.names.bind('k.a', 5)
    self.assertEqual(self.names.get('k.a'), 5)
    with self.assertRaisesRegex(RecordingError, 'used before it is bound'):
      self.names.get('k.b')

  def test_a_member_still_the_object_is_fine(self):
    member = object()
    self.names.bind('k', types.SimpleNamespace(a=member))
    self.names.bind('k.a', member, 'its constructor built')
    self.assertIsNone(self.names.wrong_member())

  def test_a_member_that_is_another_object_is_reported_with_how_it_was_bound(self):
    owner = types.SimpleNamespace(a=object())
    self.names.bind('k', owner)
    self.names.bind('k.a', object(), 'the call returned')
    self.assertEqual(self.names.wrong_member(), ('k.a', 'the call returned'))

  def test_a_member_the_owner_does_not_have_is_an_error(self):
    self.names.bind('k', types.SimpleNamespace())
    self.names.bind('k.a', object())
    with self.assertRaisesRegex(RecordingError, '^k.a: k has no member a$'):
      self.names.wrong_member()

  def test_assign_binds_without_a_member_check(self):
    self.names.bind('k', types.SimpleNamespace())
    self.names.assign('k.a', 1)
    self.assertIsNone(self.names.wrong_member())
    self.assertEqual(self.names.get('k.a'), 1)

  def test_a_copy_needs_a_dotted_name(self):
    with self.assertRaisesRegex(RecordingError, 'needs a dotted name'):
      self.names.copied('c', object(), 1)

  def test_copy_results_in_order(self):
    source = object()
    self.names.bind('a', types.SimpleNamespace(x=object()))  # a copy: another object
    self.names.bind('b', types.SimpleNamespace(y=source))    # the object itself
    self.names.copied('a.x', source, 1)
    self.names.copied('b.y', source, 'result')
    self.assertEqual(list(self.names.copy_results()), [('a.x', 1, True), ('b.y', 'result', False)])

  def test_a_copy_into_a_member_the_owner_lacks_is_an_error(self):
    self.names.bind('a', types.SimpleNamespace())
    self.names.copied('a.x', object(), 1)
    with self.assertRaisesRegex(RecordingError, '^a.x: a has no member x$'):
      list(self.names.copy_results())

  def test_copies_made_for_a_record(self):
    made = object()
    self.names.note_copy_made('s', made)
    self.assertIs(self.names.copy_made('s'), made)
    self.assertIsNone(self.names.copy_made('t'))

  def test_begin_record_forgets_the_last_records_checks_but_not_its_names(self):
    owner = types.SimpleNamespace(a=object())
    self.names.bind('k', owner)
    self.names.bind('k.a', object())
    self.names.copied('k.a', owner.a, 1)
    self.names.note_copy_made('k', object())
    self.names.begin_record()
    self.assertIsNone(self.names.wrong_member())
    self.assertEqual(list(self.names.copy_results()), [])
    self.assertIsNone(self.names.copy_made('k'))
    self.assertIs(self.names.get('k'), owner)


if __name__ == '__main__':
  unittest.main()
