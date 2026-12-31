"""Unit tests for replay.imports: what a recording's names mean after its imports."""

import operator
import sys
import types
import unittest

from replay import imports
from replay.failures import RecordingError
from replay.recording import MISSING


def make_module():
  """A module `shapes`, registered in sys.modules, with a class, a free function and a constant."""
  module = types.ModuleType('shapes')
  exec('class Square:\n'  # pylint: disable=exec-used
       '  side = 2\n'
       '  def area(self):\n'
       '    return self.side ** 2\n'
       'class Tile(Square):\n'
       '  pass\n'
       'def less(a, b):\n'
       '  return a < b\n'
       'class Broken(Exception):\n'
       '  pass\n'
       'LIMIT = 10\n', vars(module))
  sys.modules['shapes'] = module
  return module


class ImportsTest(unittest.TestCase):

  def setUp(self):
    self.module = make_module()
    self.addCleanup(sys.modules.pop, 'shapes', None)
    # as `import shapes` and `from shapes import Square, less` would bind them
    self.names = imports.Imports({'shapes': self.module, 'Square': self.module.Square,
                                  'less': self.module.less})

  def test_lookup(self):
    self.assertIs(self.names.lookup('shapes'), self.module)
    self.assertIs(self.names.lookup('shapes.Square.area'), self.module.Square.area)
    self.assertIs(self.names.lookup('int'), int)  # a built-in
    self.assertIs(self.names.lookup('nothing'), MISSING)
    self.assertIs(self.names.lookup('shapes.nothing.deeper'), MISSING)

  def test_namespace_defaults_to_empty(self):
    self.assertIs(imports.Imports().lookup('shapes'), MISSING)

  def test_resolve_a_class_function(self):
    self.assertEqual(self.names.resolve('Square.area'), (self.module.Square, 'area'))
    self.assertEqual(self.names.resolve('shapes.Square.area'), (self.module.Square, 'area'))

  def test_resolve_a_free_function_after_its_module_or_by_itself(self):
    self.assertEqual(self.names.resolve('shapes.less'), (self.module, 'less'))
    self.assertEqual(self.names.resolve('less'), (self.module, 'less'))

  def test_resolve_refuses_what_the_class_or_module_does_not_define(self):
    for fid in ('Square.perimeter', 'shapes.Tile.area', 'shapes.LIMIT', 'nothing', 'nothing.f'):
      with self.assertRaisesRegex(RecordingError, 'is not a function the recording\'s imports make visible'):
        self.names.resolve(fid)

  def test_class_named(self):
    self.assertIs(self.names.class_named('shapes.Tile'), self.module.Tile)
    self.assertIs(self.names.class_named('int'), int)
    with self.assertRaisesRegex(RecordingError, 'is not a class'):
      self.names.class_named('less')

  def test_symbol(self):
    self.assertEqual(self.names.symbol('shapes.LIMIT'), 10)
    with self.assertRaisesRegex(RecordingError, 'is not a name'):
      self.names.symbol('shapes.LIMITS')

  def test_comparer(self):
    self.assertIs(self.names.comparer('<='), operator.le)
    self.assertIs(self.names.comparer('less'), self.module.less)
    with self.assertRaisesRegex(RecordingError, r'^compare: shapes.LIMIT is not a function'):
      self.names.comparer('shapes.LIMIT')

  def test_exception_class(self):
    self.assertIs(self.names.exception_class('ValueError'), ValueError)
    self.assertIs(self.names.exception_class('shapes.Broken'), self.module.Broken)
    self.assertIs(self.names.exception_class({'type': 'KeyError', 'value': 'k'}), KeyError)

  def test_an_exception_is_a_type_or_a_value_of_its_type(self):
    with self.assertRaisesRegex(RecordingError, 'constructor-call form is retired'):
      self.names.exception_class({'fn': 'ValueError', 'pargs': ['x']})
    with self.assertRaisesRegex(RecordingError, 'is not an exception class'):
      self.names.exception_class('shapes.Square')


if __name__ == '__main__':
  unittest.main()
