"""Client as a skeleton: connect() not written yet."""

import copy

import replay


class Client:
  """Sends text through a Connection from a Pool."""

  def __init__(self, pool):
    self.pool = pool
    self.conn = None

  def connect(self):
    raise replay.NotImplemented

  def attach(self):
    """Uses its own copy of the pool's shared Connection."""
    self.conn = copy.copy(self.pool.current())

  def say(self, text):
    return self.conn.send(text)

  def once(self, text):
    """Sends text through a Connection taken for this call only."""
    c = self.pool.take()
    return c.send(text)

  def retry(self):
    """Connects, once more if the pool was empty; returns '' or why the second try couldn't either."""
    why = self.connect()
    return self.connect() if why else why
