"""Calibration's store: the facts measured per toolchain and view, and the self-checks run on them.

The store is the project's `.replay/calibration/` (replay_project.py). Facts
are kept by a fingerprint of what they depend on: the toolchain (compiler,
version, target, architecture, flags and frida-gum's version, not where the
compiler is or what its executable is called), the view, the calibration's
switches, and calibration's own sources. A self-check is kept beside the facts
it ran on, by a hash of Replay's sources it was built from, so a change to the
engine runs it again without measuring the facts again.

## Overview

- `fingerprint(view, toolchain, jumps, fake, sources)`, `KEY`

  The facts' key; `KEY` the toolchain's fields in it.

- `sources_hash(home, names)`

  A hash of files, by name and content.

- `Store(directory)`

  The facts and self-checks kept; `previous` the calibration a new one is
  compared with; `prune` what no build can match again.

- `stored(facts)`, `loaded(facts)`, `changes(old, new)`

  The facts as JSON holds them and back; what differs between two.
"""

import datetime
import glob
import hashlib
import json
import os

# The toolchain's fields a calibration depends on, as its build's toolchain file names them.
KEY = ('compiler', 'version', 'target', 'arch', 'processor', 'flags', 'frida')
# What identifies the same compiler installed again, as after an update: its calibrations are compared.
SAME_COMPILER = ('compiler', 'target', 'arch', 'processor', 'executable')
SELFCHECK = '.selfcheck-'


def fingerprint(view, toolchain, jumps, fake, sources):
  """The key of the facts a view's calibration measures: `toolchain`'s KEY fields, the view, the ways back for the
  signal tried (`jumps`), the facts faked (`fake`), and the hash of calibration's own `sources`."""
  key = {'view': view, 'toolchain': {k: toolchain.get(k, '') for k in KEY}, 'jumps': jumps, 'fake': fake,
         'sources': sources}
  return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]


def sources_hash(home, names):
  """A hash of the files `names`, relative to `home`, by name and content."""
  h = hashlib.sha256()
  for name in names:
    with open(os.path.join(home, name), 'rb') as f:
      h.update(name.encode() + b'\0' + f.read() + b'\0')
  return h.hexdigest()[:16]


class Store:
  """The facts and self-checks kept in `directory`: `<fingerprint>.json`, and
  `<fingerprint>.selfcheck-<engine>.json`."""

  def __init__(self, directory):
    self.directory = directory

  def _read(self, name):
    try:
      with open(os.path.join(self.directory, name), encoding='utf-8') as f:
        data = json.load(f)
    except (OSError, ValueError):
      return None
    return data if isinstance(data, dict) else None

  def _write(self, name, data):
    # Written whole, then renamed into place: another build reading the store
    # at the same time never sees a file half written.
    path = os.path.join(self.directory, name)
    partial = f'{path}.{os.getpid()}.partial'
    with open(partial, 'w', encoding='utf-8') as f:
      json.dump(data, f, indent=1)
    os.replace(partial, path)

  def _facts_names(self):
    return [os.path.basename(p) for p in glob.glob(os.path.join(self.directory, '*.json'))
            if SELFCHECK not in os.path.basename(p)]

  def facts(self, fp):
    """The facts entry kept for fingerprint `fp`, or None."""
    return self._read(f'{fp}.json')

  def save_facts(self, data):
    """Keeps a facts entry, by its `fingerprint`."""
    self._write(f'{data["fingerprint"]}.json', data)

  def selfcheck(self, fp, engine):
    """The self-check kept for the facts `fp` and Replay's sources `engine`, or None."""
    return self._read(f'{fp}{SELFCHECK}{engine}.json')

  def save_selfcheck(self, fp, engine, result):
    """Keeps the result of a self-check on the facts `fp`, built from Replay's sources `engine`."""
    self._write(f'{fp}{SELFCHECK}{engine}.json',
                {'fingerprint': fp, 'engine': engine, 'result': result,
                 'checked': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')})

  def previous(self, data):
    """The latest other calibration of the same compiler and target, view and switches as the entry `data`, whose
    facts a new calibration is compared with, or None."""
    toolchain = data.get('toolchain', {})
    same = []
    for name in self._facts_names():
      other = self._read(name)
      if not other or other.get('fingerprint') == data['fingerprint']:
        continue
      t = other.get('toolchain', {})
      if (other.get('view') == data['view'] and other.get('jumps') == data['jumps']
          and other.get('fake', '') == data.get('fake', '')
          and all(t.get(k) == toolchain.get(k) for k in SAME_COMPILER)):
        same.append(other)
    return max(same, key=lambda d: d.get('measured', ''), default=None)

  def prune(self, sources, engine):
    """Removes what no build can match again: facts measured by calibration sources other than `sources`, and
    self-checks built from Replay's sources other than `engine`, or whose facts aren't kept. Returns the files'
    names."""
    removed = []
    for name in self._facts_names():
      data = self._read(name)
      if not data or data.get('sources') != sources:
        os.remove(os.path.join(self.directory, name))
        removed.append(name)
    for path in glob.glob(os.path.join(self.directory, f'*{SELFCHECK}*.json')):
      name = os.path.basename(path)
      fp, _, rest = name.partition(SELFCHECK)
      if rest[:-len('.json')] != engine or not os.path.exists(os.path.join(self.directory, f'{fp}.json')):
        os.remove(path)
        removed.append(name)
    return removed


def flatten(facts):
  """The facts as name -> value, for comparing two calibrations."""
  out = {}
  for name, value in facts.items():
    if name in ('result', 'by_address'):
      for k, v in value.items():
        out[f'{name} {" ".join(str(x) for x in k)}'] = v
    else:
      out[name] = value
  return out


def stored(facts):
  """The facts as JSON can hold them: the tables' tuple keys joined with spaces."""
  out = dict(facts)
  for name in ('result', 'by_address'):
    if name in out:
      out[name] = {' '.join(str(x) for x in k): v for k, v in out[name].items()}
  return out


def loaded(facts):
  """The facts as stored() wrote them, with the tables' tuple keys again."""
  out = dict(facts)
  for name in ('result', 'by_address'):
    if name in out:
      table = {}
      for k, v in out[name].items():
        parts = k.split(' ')
        table[tuple(p if not p.isdigit() else int(p) for p in parts)] = v
      out[name] = table
  return out


def changes(old, new):
  """What differs between two calibrations' facts, in words: `name: old -> new`, sorted by name."""
  a, b = flatten(old), flatten(new)
  return [f'{k}: {a.get(k)} -> {b.get(k)}' for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
