"""Writes the header the C++ runner includes as REPLAY_GENERATED.

Usage: python replay_gen.py <recording.jsonl> <surface|implementation> <output.h>

The header holds, in order:

- the recording's `imports`, each checked to be one #include line and nothing
  else (REPLAY.md "JSONL recording format");
- SETUP_CALL and TEARDOWN_CALL, from `init`;
- pointers to the private members that dotted names reach, taken in explicit
  instantiations, which access checking doesn't apply to;
- the map: one entry per function the recording names (replay::method or
  replay::constructor for top-level calls and checks; in the implementation
  view, replay::hooked_method or replay::hooked_constructor for each function
  in `calls` or a result written as a call);
- one replay::value per value the recording writes, at its place: "r3" is the
  fourth top-level record, "r3c1" its second matched call, "r3k0" the first
  check on its result, and ".a2", ".o2", ".res" and ".val" a value passed in,
  an out parameter's value, a result and a played-back object. Each holds a
  function returning the value, compiled from the JSON as the program would
  write it (REPLAY.md "C++ objects and constructors", Values): a string,
  number, boolean or null as its literal, an array as a braced list, an
  object as a braced list of key-value pairs, {"type": T, "value": v} as
  T{...}, {"type": T, "pargs": [...]} as T(...) and {"symbol": name} as that
  name; and, where the value is checked, a function comparing it with
  operator==, or by the call, operator or list of calls its `compare` gives,
  {"use": "actual"} standing for the actual value and {"use": "expected"} or
  {"use": "value"} for the recorded one, with a second function checking that
  the recorded value passes its own compare;
- one replay::exception per exception, with code that throws it (where it can
  be played back) and catches that type;
- in the implementation view, replay::assignments and replay::copy_constructors
  for results and arguments copied or moved into a name.

Numbers keep the text the recording writes them in. `note` is ignored.
Exits 2 with a message on stderr if the recording is invalid.

The work is done by the package beside this script, cppgen: reading the
recording (cppgen.recording), parsing identifiers (cppgen.identifiers),
rendering values (cppgen.values) and compares (cppgen.compare), and writing
the header (cppgen.emit).
"""

import sys

from cppgen.emit import generate
from cppgen.recording import Invalid


def main():
  recording, view, output = sys.argv[1:4]
  try:
    text = generate(recording, view)
  except (Invalid, ValueError, KeyError, IndexError, TypeError) as e:
    print(f'replay_gen: {e}', file=sys.stderr)
    return 2
  with open(output, 'w', encoding='utf-8') as fh:
    fh.write(text)
  return 0


if __name__ == '__main__':
  sys.exit(main())
