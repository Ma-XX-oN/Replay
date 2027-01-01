"""Store as a skeleton: the constructor written, the rest not yet; Entry, Report, Ledger and the free
functions written."""

import replay


def double(x):
  """A free function: 2 * x."""
  return 2 * x


def at_most(value, limit):
  """A comparator a recording can name in a `compare`: whether value is at most limit."""
  return value <= limit


class Entry:
  """A keyed entry."""

  def __init__(self, key):
    self.key = key


class Report:
  """What a Ledger reports: of the Store's layer, below the Ledger."""

  def __init__(self):
    self.entries = 0


class Store:
  """Keeps entries by key: the dependency, below the Ledger."""

  def __init__(self):
    self._entries = {}

  def put(self, entry):
    raise replay.NotImplemented

  def get(self, key):
    raise replay.NotImplemented

  def size(self):
    raise replay.NotImplemented

  def load(self, key):
    raise replay.NotImplemented

  def keys_into(self, out):
    raise replay.NotImplemented

  def tags_into(self, out):
    raise replay.NotImplemented

  def apply(self, fn, x):
    raise replay.NotImplemented

  def describe(self):
    raise replay.NotImplemented


class Ledger:
  """Records entries in a Store."""

  def __init__(self, store):
    self.store = store

  def add_entry(self, entry):
    """Keeps entry in the store."""
    self.store.put(entry)

  def add(self, key):
    """Makes an Entry for key, and keeps it in the store."""
    self.store.put(Entry(key))

  def lookup(self, key):
    """The key of the store's entry under key."""
    return self.store.get(key).key

  def count(self):
    """How many entries the store keeps."""
    return self.store.size()

  def missing(self, key):
    """'missing' when the store doesn't keep key, else 'kept'."""
    try:
      self.store.load(key)
    except KeyError:
      return 'missing'
    return 'kept'

  def key_map(self):
    """The store's keys, each mapped to True."""
    out = {}
    self.store.keys_into(out)
    return out

  def tag_list(self):
    """The store's keys, sorted."""
    out = set()
    self.store.tags_into(out)
    return sorted(out)

  def doubled(self, x):
    """double(x), through the store."""
    return self.store.apply(double, x)

  def summary(self):
    """The store's description."""
    return self.store.describe()

  def report(self, out):
    """Gives the Report out how many entries the store keeps, and returns that count, as out holds it."""
    out.entries = self.store.size()
    return out.entries

  def fresh(self):
    """A new Report's count of entries, 0."""
    return Report().entries
