"""Shared by the unit tests: a module of code under test, and the recording's names after importing it."""

import sys
import types

from replay.imports import Imports
from replay.names import Names

SOURCE = '''
import math

class Point:
  def __init__(self, x, y):
    self.x, self.y = x, y
  def __eq__(self, other):
    return isinstance(other, Point) and (self.x, self.y) == (other.x, other.y)

class Less:
  def __call__(self, a, b):
    return a < b

class Token:
  pass

def less(a, b):
  return a < b

def near(a, b):
  return abs(a - b) < 0.5

def broken(a, b):
  raise ValueError('no')

ORIGIN = Point(0, 0)
'''


def make_module(name='shapes'):
  """A module of code under test, registered in sys.modules; the caller removes it."""
  module = types.ModuleType(name)
  exec(SOURCE, vars(module))  # pylint: disable=exec-used
  sys.modules[name] = module
  return module


def imports_of(module):
  """The recording's names after `import shapes` and `from shapes import Point, less`."""
  return Imports({'shapes': module, 'Point': module.Point, 'less': module.less})


def fresh(test):
  """(module, Imports, Names) for a test case, the module removed when it ends."""
  module = make_module()
  test.addCleanup(sys.modules.pop, module.__name__, None)
  return module, imports_of(module), Names()
