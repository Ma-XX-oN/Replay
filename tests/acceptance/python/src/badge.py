"""Badge: what a Desk keeps and a Gate holds, whose constructor and copies can raise."""


class BadBadge(Exception):
  """A Badge that can't be made or copied."""


class Badge:
  """A badge for one holder; a visitor's badge can't be copied."""

  _holder = ''  # none until __init__ gives it one

  def __init__(self, holder):
    if not holder:
      raise BadBadge('a badge needs a holder')
    self._holder = holder

  def __copy__(self):
    if self._holder == 'visitor':
      raise BadBadge("a visitor's badge can't be copied")
    made = Badge.__new__(Badge)  # a copy: no construction of its own
    made._holder = self._holder
    return made

  def holder(self):
    """Whose it is."""
    return self._holder
