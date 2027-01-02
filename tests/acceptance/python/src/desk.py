"""Desk: keeps Badges and files those handed to it, the API below the Gate."""

from badge import Badge


class Desk:
  """Keeps a visitor's badge and a staff badge, and files badges."""

  def __init__(self):
    self.visitor = Badge('visitor')
    self.staff = Badge('staff')
    self._filed = []

  def badge(self, staff) -> Badge:
    """Its staff badge, or its visitor's badge, which it keeps."""
    return self.staff if staff else self.visitor

  def file(self, b):
    """Files a badge handed to it: the caller's copy."""
    self._filed.append(b)

  def filed(self):
    """How many badges were filed."""
    return len(self._filed)
