"""Gate: the API under test, built on a Desk and its Badges. Each of its calls can let a Badge's
exception through: from its constructor or a copy."""

import copy

from badge import Badge


class Gate:
  """Lets holders through with Badges from a Desk."""

  def __init__(self, desk):
    self.desk = desk
    self.badge = Badge('visitor')

  def admit(self, holder):
    """The holder, from a Badge made for them."""
    return Badge(holder).holder()

  def adopt(self, staff):
    """Takes a copy of one of the Desk's badges."""
    self.badge = copy.copy(self.desk.badge(staff))

  def file(self):
    """Files a copy of its badge with the Desk."""
    self.desk.file(copy.copy(self.badge))
