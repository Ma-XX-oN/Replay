"""Desk as a skeleton: the constructor written, the rest not yet."""

import replay

from badge import Badge


class Desk:
  """Keeps a visitor's badge and a staff badge, and files badges."""

  def __init__(self):
    self.visitor = Badge('visitor')
    self.staff = Badge('staff')
    self._filed = []

  def badge(self, staff) -> Badge:
    raise replay.NotImplemented

  def file(self, b):
    raise replay.NotImplemented

  def filed(self):
    raise replay.NotImplemented
