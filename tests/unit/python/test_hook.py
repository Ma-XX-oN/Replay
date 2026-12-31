"""Unit tests for replay.hook: wrapping the functions a recording names, and the runner's import check."""

import sys
import unittest

from helpers import make_module
from replay import hook
from replay.__main__ import single_import


def module_for(test, name):
  """A module of code under test named `name`, removed from sys.modules when the test ends."""
  test.addCleanup(sys.modules.pop, name, None)
  return make_module(name)


class FakeEngine:
  """Stands in for the Engine: records each intercepted call and makes it."""

  def __init__(self):
    self.calls = []

  def intercept(self, fid, original, obj, args, kwargs):
    self.calls.append((fid, obj, args, kwargs))
    return original(*args, **kwargs) if obj is hook.FREE else original(obj, *args, **kwargs)


class WrapFunctionTest(unittest.TestCase):

  def setUp(self):
    self.module = module_for(self, 'shapes_hook')
    self.engine = FakeEngine()

  def test_a_class_function_routes_to_intercept(self):
    hook.wrap_function(self.module.Less, '__call__', 'Less.__call__', self.engine)
    less = self.module.Less()
    self.assertTrue(less(1, 2))
    self.assertEqual(self.engine.calls, [('Less.__call__', less, (1, 2), {})])

  def test_a_free_function_has_no_receiver(self):
    hook.wrap_function(self.module, 'less', 'less', self.engine, free=True)
    self.assertFalse(self.module.less(2, b=1))
    self.assertEqual(self.engine.calls, [('less', hook.FREE, (2,), {'b': 1})])

  def test_once_only_and_the_original_kept(self):
    original = self.module.less
    hook.wrap_function(self.module, 'less', 'less', self.engine, free=True)
    wrapper = self.module.less
    hook.wrap_function(self.module, 'less', 'less', self.engine, free=True)
    self.assertIs(self.module.less, wrapper)
    self.assertIs(wrapper.__replay_original__, original)
    self.assertEqual(wrapper.__name__, 'less')

  def test_nothing_to_wrap(self):
    hook.wrap_function(self.module, 'nothing', 'nothing', self.engine, free=True)
    self.assertFalse(hasattr(self.module, 'nothing'))


class WrapModuleTest(unittest.TestCase):

  def setUp(self):
    self.module = module_for(self, 'shapes_hook')
    self.engine = FakeEngine()

  def wrapped(self, name):
    return hasattr(vars(self.module)[name], '__replay_original__')

  def test_free_functions_by_themselves_or_after_their_module(self):
    hook.wrap_module(self.module, self.engine, {'less', 'shapes_hook.near'})
    self.assertTrue(self.wrapped('less'))
    self.assertTrue(self.wrapped('near'))
    self.assertFalse(self.wrapped('broken'))

  def test_a_class_function_by_its_class_name(self):
    hook.wrap_module(self.module, self.engine, {'Point.__eq__', 'pkg.shapes_hook.Less.__call__'})
    self.assertTrue(hasattr(vars(self.module.Point)['__eq__'], '__replay_original__'))
    self.assertTrue(hasattr(vars(self.module.Less)['__call__'], '__replay_original__'))

  def test_only_what_the_module_itself_defines(self):
    other = module_for(self, 'elsewhere')
    self.module.near = other.near  # a function another module defines, imported into this one
    hook.wrap_module(self.module, self.engine, {'near'})
    self.assertFalse(hasattr(self.module.near, '__replay_original__'))


class SingleImportTest(unittest.TestCase):

  def test_one_import_statement(self):
    for entry in ('import stack', 'from geo import Shape, area', 'import a.b as c'):
      self.assertTrue(single_import(entry), entry)

  def test_anything_else(self):
    for entry in ('import a; import b', 'x = 1', 'import (', 3, ''):
      self.assertFalse(single_import(entry), entry)


if __name__ == '__main__':
  unittest.main()
