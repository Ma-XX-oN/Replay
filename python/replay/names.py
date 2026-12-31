"""The names a recording binds with `set` and refers to with `get`.

REPLAY.md "Names": a name stands for what a call returned or built, and a
dotted name such as `k.a` for a member of a bound object. `Names` holds them
for a run, and, for the record running, the dotted names and copies whose
members are checked when the record ends.

## Overview

- `Names`

  A run's bound names, and the running record's checks of members.

- `Names.get`, `Names.bind`, `Names.assign`

  What a name refers to; bind it, a dotted one to be checked; bind it
  with no check.

- `Names.wrong_member`, `Names.copy_results`

  At the record's end: a dotted name whose member is another object;
  whether each member declared a copy holds one.

- `Names.copied`, `Names.note_copy_made`, `Names.copy_made`

  Note a copy to check; the copy a `{"copied": name}` argument made.

- `Names.begin_record()`

  Forget the last record's checks and copies, keeping its names.
"""

from replay.failures import RecordingError
from replay.recording import MISSING


class Names:
  """Plain and dotted names bound in a run, and the running record's member and copy checks."""

  def __init__(self):
    self.bound = {}         # plain and dotted names -> bound object or value
    self.members = []       # (dotted name, how it was bound) bound in this record, checked when it ends
    self.copies = []        # (dotted name, source, call label) copied in this record
    self.copies_made = {}   # name -> the copy a top-level {"copied": name} argument made in this record

  def begin_record(self):
    """A new top-level record: no member, copy or copy made to check yet."""
    self.members = []
    self.copies = []
    self.copies_made = {}

  def get(self, name):
    """What a name refers to. A dotted name reads the member as it is now."""
    owner, dot, member = name.partition('.')
    if dot and owner in self.bound:
      held = getattr(self.bound[owner], member, MISSING)
      if held is not MISSING:
        return held
    if name not in self.bound:
      raise RecordingError(f'{name} is used before it is bound')
    return self.bound[name]

  def bind(self, name, value, how='the call returned'):
    """Bind a name; a dotted one is checked when the record ends."""
    self.bound[name] = value
    if '.' in name:
      self.members.append((name, how))

  def assign(self, name, value):
    """Bind a name, with no check when the record ends."""
    self.bound[name] = value

  def copied(self, name, source, call):
    """Note a copy, which is checked when the record ends (REPLAY.md "Names")."""
    if '.' not in name:
      raise RecordingError(f'{name}: a Python copy needs a dotted name, which Replay can read back')
    self.copies.append((name, source, call))

  def note_copy_made(self, name, made):
    """The copy a top-level {"copied": name} argument made: calls on it are listed under the name."""
    self.copies_made[name] = made

  def copy_made(self, name):
    """The copy made of `name` in this record, or None."""
    return self.copies_made.get(name)

  def wrong_member(self):
    """The first dotted name bound in this record whose member is now another object, as (name, how it was
    bound), or None; ERROR if the owner has no such member."""
    for name, how in self.members:
      owner, _, member = name.partition('.')
      held = getattr(self.bound[owner], member, MISSING) if owner in self.bound else MISSING
      if held is MISSING:
        raise RecordingError(f'{name}: {owner} has no member {member}')
      if held is not self.bound[name]:
        return name, how
    return None

  def copy_results(self):
    """Each copy noted in this record, in order, as (dotted name, call label, whether its member holds a
    copy rather than the object the call returned); ERROR if the owner has no such member."""
    for name, source, label in self.copies:
      owner, _, member = name.partition('.')
      held = getattr(self.get(owner), member, MISSING)
      if held is MISSING:
        raise RecordingError(f'{name}: {owner} has no member {member}')
      yield name, label, held is not source
