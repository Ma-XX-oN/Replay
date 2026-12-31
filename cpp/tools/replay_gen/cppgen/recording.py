"""Reading a recording for the generator: its numbers kept as the text it writes them in.

## Overview

- `Invalid`

  Raised when a recording can't be turned into a map.

- `Num`

  A JSON number, kept as its text, so the header writes it as written.

- `load(path)`

  The configuration record and the top-level records, `note` dropped.
"""

import json


class Invalid(Exception):
  """The recording can't be turned into a map."""


class Num(str):
  """A JSON number, kept as the text the recording writes it in."""


def without_notes(value):
  """A recording value with every `note` removed: free text Replay ignores."""
  if isinstance(value, dict):
    return {k: without_notes(v) for k, v in value.items() if k != 'note'}
  if isinstance(value, list):
    return [without_notes(v) for v in value]
  return value


def load(path):
  """(configuration record, top-level records) from a JSONL file, numbers as Num; Invalid for a line that
  isn't JSON."""
  lines = []
  with open(path, encoding='utf-8') as fh:
    for number_, line in enumerate(fh, 1):
      if line.strip():
        try:
          lines.append(without_notes(json.loads(line, parse_int=Num, parse_float=Num)))
        except json.JSONDecodeError as e:
          raise Invalid(f'recording line {number_}, column {e.colno}: {e.msg}') from e
  return lines[0], lines[1:]
