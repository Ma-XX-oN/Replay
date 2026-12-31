"""The C++ header generator's parts, which replay_gen.py runs.

## Overview

- `cppgen.recording`

  Reading a recording: its numbers kept as written; `Invalid`.

- `cppgen.identifiers`

  C++ function identifiers, and the types and pointers made from them.

- `cppgen.values`

  Recorded values as the C++ a program would write.

- `cppgen.compare`

  A value's `compare` as a C++ condition.

- `cppgen.emit`

  The map's entries, and the header generated from a recording.
"""
