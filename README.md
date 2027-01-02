# Replay

Replay tests an API against a recording of its calls: the calls a test makes
to it, and the calls it makes to the APIs it depends on. A function not
written yet is played back from the recording, so code can be written and
tested before what it depends on exists, and each layer is checked against
the same contract its neighbours were built on.

Replay is implemented for Python and C++. The specification,
[docs/REPLAY.md](docs/REPLAY.md), defines the recording format, the two views
of a recording, playback, and the results; this file says how a project uses
Replay. Recordings are written by hand for now: recording them from a run is
deferred, and so is JavaScript.

## How it works

A recording is a JSONL file: a configuration record, then one record per
call the test makes, each with the calls the API makes below it. Example,
a Stack built on an Array (configuration record omitted):

```jsonl
{"fn": "Stack.__init__", "pargs": [10], "ctor": {"set": "s"}, "calls": [{"fn": "Array.__init__", "pargs": [10], "ctor": {"set": "s.a"}}]}
{"obj": {"get": "s"}, "fn": "Stack.push", "pargs": [3], "calls": [{"obj": {"get": "s.a"}, "fn": "Array.set", "pargs": [0, 3]}]}
{"obj": {"get": "s"}, "fn": "Stack.pop", "result": {"obj": {"get": "s.a"}, "fn": "Array.get", "pargs": [0], "result": 3}}
```

Each recording runs in one of two views:

- **Surface:** Replay makes the top-level calls and checks their results,
  with the real code all the way down.
- **Implementation:** Replay also checks each call the API makes to the
  Array, and plays a call back when its function isn't written yet: the
  Stack can be finished and tested while the Array is still a skeleton.

A function not written yet says so with Replay's not-implemented signal:
`raise replay.NotImplemented` in Python, `replay_not_implemented();` in C++
(from `<Replay.hpp>`). At the surface that's a FAIL; below it, a call to be
played back. Production code carries nothing else of Replay's.

A run writes its result as JSON to the file `REPLAY_RESULT` names: `PASS`,
`FAIL` (the code doesn't keep the contract), `INCOMPLETE` (it doesn't
compile or parse) or `ERROR` (the recording or the harness is at fault), with
a reason and where it happened (see
[Result protocol](docs/REPLAY.md#result-protocol)).

## Requirements

- Python 3.11 or later, for both languages: Replay for Python, and the tools
  Replay for C++ runs. Standard library only. The commands below call it
  `python`; where a system has only `python3`, use that, or a virtual
  environment, which gives `python`. A recording's own commands name it as
  the machines that run them do.
- C++: C++17, CMake 3.21 or later, and one of GCC 9 or later, Clang,
  AppleClang, MSVC, or MinGW's GCC or Clang (which also need MSVC installed,
  to build a DLL of frida-gum's functions they can link). frida-gum's devkit,
  version 17.31.1, is downloaded the first time it's needed.

Add Replay to a project as a Git submodule, pinned to a commit on `main`:

```text
git submodule add https://github.com/Ma-XX-oN/Replay external/replay
```

The examples below assume it's there.

## Python

Python code needs nothing of Replay's but the signal, for a function not
written yet:

```python
import replay

class Array:
  def get(self, i):
    raise replay.NotImplemented
```

The recording's configuration record names the runner for each view, and
the imports that bring in the code under test, on one line:

```json
{"surface": {"run": ["python", "-m", "replay", "--surface"]}, "implementation": {"run": ["python", "-m", "replay", "--implementation"]}, "imports": ["from stack import Stack"]}
```

Run a view from the project's root, with Replay on `PYTHONPATH` and the
recording and result files named:

```text
PYTHONPATH=external/replay/python REPLAY_RECORDING=recordings/stack.jsonl \
  REPLAY_RESULT=build/stack.json python -m replay --implementation
```

It exits 0 for PASS, 1 FAIL, 2 ERROR and 3 INCOMPLETE. The implementation
view installs an import hook, so the code under test carries no Replay code
of its own.

A recording with `check` calls is run a second time, with `REPLAY_CHECKS=0`,
and runs that end differently are FAIL `check_side_effect` (see
[Returned objects](docs/REPLAY.md#returned-objects)); the controller running
the recording does that. Replay's `cpp/tools/replay_run.py` does it for any
runner, and checks the result against the exit status, as a controller
would:

```text
PYTHONPATH=external/replay/python python external/replay/cpp/tools/replay_run.py \
  --recording recordings/stack.jsonl --result build/stack.json --checks \
  -- python -m replay --implementation
```

`--checks` makes the second run; give it for a recording with `check`
calls. It prints the result and exits 0 only for a PASS. The result goes to
`--result`, or to `REPLAY_RESULT` when a controller running the command
names one.

## C++

C++ code under test includes `<Replay.hpp>` for the signal:

```cpp
#include <Replay.hpp>

int Array::get(int) const { replay_not_implemented(); }
```

In the project's CMake build, Replay's module adds each recording:

```cmake
include(external/replay/cpp/cmake/Replay.cmake)
enable_testing()

add_library(stack STATIC stack.cpp array.cpp)
target_include_directories(stack PUBLIC include)
target_link_libraries(stack PUBLIC Replay::signal)  # <Replay.hpp>, in any build

replay_add_recording(recordings/stack.jsonl VIEW surface CODE stack)
replay_add_recording(recordings/stack.jsonl VIEW implementation CODE stack)
```

`replay_add_recording(<recording> VIEW surface|implementation CODE <target>... [NAME <name>])`
adds a test program for the recording's view, built against the project's
own code targets, and a CTest test that runs it as a controller would, a
second time without check calls included. The program's target and the
test are both named `<name>`, by default `replay_<file>_<view>`, where
`<file>` is the recording's file name without its extension, as in
`replay_stack_implementation`; a recording used in several code states, or
twice in one view, needs a `NAME` for each. Build first, since `ctest` runs
the tests but builds nothing:

```text
cmake -S . -B build-test -G Ninja
cmake --build build-test
ctest --test-dir build-test --output-on-failure
```

A test prints its result, which it also writes to
`build-test/replay/results/<name>.json`.

- **A test build of its own.** Replay adds its flags to the code targets:
  optimisation and inlining off (`-O0 -fno-inline`, `/Od /Ob0`), and with
  GCC `-fno-ipa-stack-alignment`, so every call can be hooked and matched.
  With MSVC it also gives them the static C runtime (`/MT`), which
  frida-gum is built against, so a library they link must use it too.
  Configure a build directory for the tests, apart from the production
  build. The code is compiled once, whatever the number of recordings.
- **Code targets** are static, object or interface libraries: the
  implementation view links the code under test into the test program,
  never as a shared library. A project that ships a shared library builds
  the same sources as a static one in its test build.
- **The configuration record.** The CTest test uses its `imports`, and the
  view's `cwd`, the folder the test runs in (the project's root by
  default); a view's `build` and `run` are only for a controller that runs
  the recording through its own commands (below). The `imports` are the
  includes the generated test program needs, one statement each, such as
  `"#include \"stack.h\""`, with the code targets' include directories. In
  the surface view too, they must declare the functions a name is bound by
  in `calls`, as the implementation view's need them anyway.
- **Calibration.** The first build of a view measures what Replay's hooks
  need to know about the toolchain, such as where a class returned by value
  arrives, in a few tens of seconds. The facts are kept in the project's
  `.replay/calibration/`, with a `.gitignore` of its own, so each toolchain
  is measured once. `python external/replay/cpp/calibrate/calibrate.py prune`
  deletes facts no build can use any more.
- **frida-gum.** The implementation view hooks functions with frida-gum,
  whose devkit is downloaded into the project's `.replay/devkit/`, unless
  the environment variable `FRIDA_DEVKIT` names one when the build is
  configured. MinGW's build makes a DLL of its C functions there with the
  MSVC that Visual Studio's installer (`vswhere`) finds, unless
  `FRIDA_SHIM` names a folder that holds `fridashim.dll` and
  `fridashim.lib` already.

The project is the top of the Git work tree that holds the build's source
directory, so with Replay a submodule, the outer repository;
`REPLAY_PROJECT_DIR` names another.

A controller that runs one recording at a time through its own commands,
as [Build and run protocol](docs/REPLAY.md#build-and-run-protocol)
describes, names Replay's build helper as the view's `build` and the test
program as its `run`, with the build directory already configured. On one
line:

```json
{"implementation": {"build": ["python", "external/replay/cpp/tools/replay_build.py", "build-test", "replay_stack_implementation"], "run": ["./build-test/replay_stack_implementation"]}, "imports": ["#include \"stack.h\""]}
```

The helper's second argument is the recording's `NAME`, the test program's
target. Paths in a command are written with `/` on every system, and a
relative program starts with `./`, without which Windows doesn't find it.
With a multi-config generator, add `"--config", "<config>"` to `build`, and
the configuration's folder to `run`. The helper builds the recording's
stages in order, and when one fails writes why: the code under test or an
import doesn't compile (INCOMPLETE), the recording isn't valid, the
toolchain's calibration fails, or the test program doesn't compile against
the code (ERROR).

## Tested with

Every change to `main` passes Replay's acceptance suite on all of these, in
GitHub Actions:

| System | C++ | Python |
| --- | --- | --- |
| Ubuntu 24.04, x86-64 | GCC 13.3, Clang 18.1 | 3.11, 3.12, 3.13, 3.14, 3.15 |
| macOS 15, arm64 | AppleClang 17.0, GCC 14.4 | 3.13 |
| Windows, x64 | MSVC 19.52, also with Control Flow Guard and a CET shadow stack; MSYS2's MinGW GCC 16.2 and Clang 23.1 | 3.13 |
| Windows, arm64 | MSVC 19.52, also with Control Flow Guard | 3.13 |

Replay's limits are in
[Behavioural boundaries](docs/REPLAY.md#behavioural-boundaries), such as
concurrency whose order isn't deterministic; and in C++, a function defined
in a shared library can't be hooked (see
[C++ objects and constructors](docs/REPLAY.md#c-objects-and-constructors)).

## Replay's own tests

From the repository's root:

```text
cmake -S tests/acceptance -B build -G Ninja [-DREPLAY_LANGS=cpp|python]
cmake --build build --target check
```

runs the acceptance suite, the cases of the proof of Replay's design
([tests/acceptance/](tests/acceptance/README.md)), and

```text
PYTHONPATH=python python -m unittest discover -s tests/unit/python -t tests/unit/python
PYTHONPATH=cpp/tools/replay_gen python -m unittest discover -s tests/unit/gen -t tests/unit/gen
PYTHONPATH=cpp/calibrate python -m unittest discover -s tests/unit/calibrate -t tests/unit/calibrate
PYTHONPATH=cpp/tools python -m unittest discover -s tests/unit/tools -t tests/unit/tools
```

the unit tests. [docs/REPLAY_testing.md](docs/REPLAY_testing.md) records how
each part of the design was tested.

## Layout

```text
python/replay/        Replay for Python: the runner, the import hook, the engine
cpp/include/          <Replay.hpp>, the signal; replay/, the harness's headers
cpp/src/              the engine, the runner, interception and symbols
cpp/calibrate/        calibration: the probes, calibrate.py, the self-check
cpp/cmake/            Replay.cmake, the CMake module
cpp/tools/            the header generator, the build helper, the test runner
docs/                 the specification and the testing record
tests/                the unit tests and the acceptance suite
```
