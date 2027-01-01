"""Array as a skeleton whose constructor isn't written either, which a constructor can't be."""

import replay


class Array:
  """A fixed-size array of numbers."""

  def __init__(self, n):
    raise replay.NotImplemented

  def set(self, i, v):
    raise replay.NotImplemented

  def get(self, i):
    raise replay.NotImplemented
