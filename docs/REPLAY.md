# Replay — Executable API Contracts <!-- omit from toc -->

- [Purpose](#purpose)
- [Surface and implementation views](#surface-and-implementation-views)
- [Playback](#playback)
- [JSONL recording format](#jsonl-recording-format)
  - [Arguments](#arguments)
  - [Names](#names)
  - [Results](#results)
  - [Returned objects](#returned-objects)
  - [Played-back exceptions](#played-back-exceptions)
  - [Values](#values)
  - [Examples](#examples)
- [Build and run protocol](#build-and-run-protocol)
- [Result protocol](#result-protocol)
- [Python interface and unimplemented functions](#python-interface-and-unimplemented-functions)
- [C++ objects and constructors](#c-objects-and-constructors)
- [Behavioural boundaries](#behavioural-boundaries)
- [Open questions](#open-questions)

Status: implemented for Python and C++; JavaScript, and recording a
contract from a run, are not yet. The [README](../README.md) says how a
project uses Replay and lists the toolchains it's tested with. Unresolved
requirements appear under Open questions.

Scope: Replay owns API interaction recording, playback and
verification. A contract's surface view is black-box; its implementation
view is white-box one level below the surface, and never deeper.

## Purpose

Replay checks interactions at a callable API boundary: functions, object
methods, libraries, services or other APIs. It verifies observable calls,
arguments, results, exceptions, object identity and ordering. It never
sets private implementation state, and inspects it only for the members
an implementation view names (see
[Surface and implementation views](#surface-and-implementation-views)).

A recording can be defined before implementation or captured from an
existing API for migration and regression testing. Recorded behaviour
is not automatically a correct contract and must be reviewed.

## Surface and implementation views

A **provider** implements an API; a **consumer** uses it. A contract is
a recording of the calls made on one API, the API under test, with
their results. One contract is run in two views, so the two can't drift
apart:

- The **surface view** reads only the top-level calls and what a user of
  the API observes. It ignores `calls`, except that a name bound there with
  an `expected` value has that value, and it takes a result written as a
  call as that call's result. It is black-box: it never refers to how the
  API is implemented.
- The **implementation view** also reads, for each call, the calls the
  implementation makes directly into other APIs (`calls` and a result
  written as a call) and the members it keeps them in. A contract without
  them has no implementation view. Its `calls` are kept in step with the
  implementation, which they also document. Code written before a
  dependency exists needs them: only they hold the answers to play back
  for the dependency.

Every API has an outside and an inside:

- **Outside:** the API as its callers see it. The promised functions
  exist, take the given parameters and return the expected values.
- **Inside:** the API as its code sees it. The code gets the expected
  inputs and gives the expected outputs.

The surface view tests its API's outside. The implementation view tests
its API's outside and inside: the inside's inputs are the top-level
arguments and the answers of the APIs directly below, and its outputs are
the results and the calls into those APIs. Through `calls` and `result`,
the same run tests the outside of each API directly below, never their
inside; each of those is tested by its own contract. An API with nothing
below it, such as the Array here, needs no `calls`: its surface view tests
both its outside and its inside.

```text
                           ↓ Calling direction ↓
Undo interface              __init__, undo, redo              Undo's outside
Undo code                       joining code                  Undo's inside
Stack interface   __init__, push, pop, peek, size, is_empty   Stack's outside
Stack code                      joining code                  Stack's inside
Array interface              __init__, set, get               Array's outside
Array code                        base code                   Array's inside
```

Here the Undo feature's implementation view tests Undo's outside and
inside, and the Stack's outside. The Stack's implementation view tests the
Stack's outside and inside, and the Array's outside. The Array's contract
tests the Array's outside and inside.

Both views run the same way: the harness makes each top-level call on the
real API under test and compares the result or exception with the
recording. In the implementation view, Replay also intercepts the
calls the code under test makes into the APIs named in `calls` and
`result`, and checks each one's receiver, arguments and order. It then
calls the real function: while that still raises the not-implemented
signal, Replay answers from the recording; once it's written, its result
is checked as well.
The same contract thus first checks the consumer against recorded answers,
and later checks those answers against the real provider. At the end,
every recorded call must have happened; unexpected, mismatched or missing
calls are FAIL.

Each language runs that end check where the run's scope ends:

- **Python:** a `with` block, checking in `__exit__`. Not `__del__`: an
  exception raised there is ignored, so the failure would be lost.
- **C++:** the destructor of the object that holds the run, which reports a
  failure rather than throwing, as gMock does.
- **JavaScript:** `using` with `Symbol.dispose` where the runtime supports
  it, otherwise `try`/`finally`.

Each function is in one of three states, depending on where it's called:

| Where | Valid | Invalid | Not yet real |
| --- | --- | --- | --- |
| **Surface:** the API under test, driven by the top-level records | Real code; results match: PASS. | Real code; wrong result or exception: FAIL. | **Unimplemented:** it raises the not-implemented signal: FAIL. |
| **Directly below:** the APIs in `calls` and `result` | Real code; calls and results match. | A wrong call from above, or a wrong answer from the real code: FAIL. | **Played back:** it raises the not-implemented signal, so Replay answers from the recording. |

The surface is never played back.

The surface view exists because the order in which a consumer calls its
dependencies is the consumer's implementation detail, which a surface test
must not fix. For example, a Stack that buffers pushes and writes them to
its Array only on `peek` is correct and passes its contract's surface
view, but fails an implementation view that places each `set` inside its
`push`. Changing the Stack that way means updating its `calls`, or
disabling the implementation view until someone does.

## Playback

Replay works from the recording alone, kept outside the code under test:
the calls in order, with their arguments and their results or exceptions,
plus the build and run configuration (one recording per contract). It
tells whether a function is written by calling it:

- **A function not yet written** does nothing but raise the
  not-implemented signal (see
  [Python interface and unimplemented functions](#python-interface-and-unimplemented-functions)),
  so calling it has no effect.
- **Directly below the surface,** Replay calls the real function. If it
  raises the not-implemented signal, Replay plays the call back: it
  returns the recorded result or raises the recorded exception. Otherwise
  the function is written, and its result is checked against the
  recording.
- **At the surface,** a function that raises the not-implemented signal
  is unimplemented: FAIL.
- **Constructors and destructors are never played back,** and never raise
  the not-implemented signal: they're written with the rest of the class's
  interface, before anything uses the class. A constructor call in `calls`
  is always checked against the real constructor. A custom deleter and the
  function that makes objects for it are a pair like a constructor and
  destructor, written and treated the same way (see
  [Returned objects](#returned-objects)).
- **A run intercepts only the APIs its recording names, and of those, only
  the functions it names.** All other code runs untouched.
- Every function or member named by a recording must exist in the code;
  otherwise the result is ERROR.

Replay's map from names to functions and members is extracted from the
recording: from its `symbol-table` when it has one, otherwise from the
names its records use. In C++ it's a header generated from the recording,
of names and pointers to members, not reflection (see
[Build and run protocol](#build-and-run-protocol)).
Constructors have no address in C++: Replay calls them through a template
and hooks them by symbol name (see
[C++ objects and constructors](#c-objects-and-constructors)). The harness
installs interception when it loads the code under test; the source
carries no Replay markers. Python uses an import hook, JavaScript
(Node) a module loader hook, and C++ trampolines in the implementation
view's build. Both views' C++ builds have optimisation and inlining turned
off (`-O0 -fno-inline`, `/Od /Ob0`): functions defined in headers keep one
shared, hookable copy, every call in the source stays a separate call that
can be hooked and matched, and a skeleton's call to the not-implemented
signal stays a call, rather than becoming a jump that would hide the
function that raised it. With GCC, the implementation view also needs
`-fno-ipa-stack-alignment`: otherwise GCC calls a function it has compiled
in the same file with only the stack alignment that function needs, and the
hook that replaces it needs the ABI's. GCC before 9, which has no such flag,
isn't supported. Replay's calibration checks the alignment, and where such a
call still arrives misaligned, the hooks realign their stack (see
[C++ objects and constructors](#c-objects-and-constructors)). Production
code therefore contains no Replay code, apart from the not-implemented
signal in functions not yet written.

## JSONL recording format

A recording file contains **one test configuration record** followed by
**the contract's top-level calls in order**. Each record is one JSON
object on its own line. No test configuration fields belong to a call,
including the constructor.

The first record contains the execution configurations of the views it's
run in and, optionally, the files the run brings in, the test's setup and a
symbol table:

- `surface`: how to build and run the surface view.
- `implementation`: how to build and run the implementation view; for
  C++, the build that installs the trampolines. Both views' C++ builds have
  optimisation and inlining turned off (see [Playback](#playback)).
- A view the recording isn't run in may be left out. A recording of the
  base layer, an API that calls nothing below it, has no `calls`, so its
  implementation view checks exactly what its surface view does, and it
  needs only `surface`; run in the implementation view anyway, it ends as
  the surface view does.
- Each configuration has an optional `cwd`, an optional `build` and a
  required `run` command, each command an argument array such as
  `["make", "replay-surface"]`. The controller runs them directly, without
  a shell, from the repository root, or from `cwd`, relative to the root,
  when it's given. The two views do not build or run one another. Replay
  does not decide whether compiled outputs are up to date; the configured
  build tool does.
- Paths in a command are written with `/`, on every system. A program given
  by a relative path starts with `./`, as in
  `["./build/replay-surface"]`: Windows searches for a relative program
  written without it as for a bare name, and doesn't find it. A controller
  may also convert the program's path to the system's separators, as
  Replay's `replay_run.py` does.
- A command names its program as the machines that run it do: `python`
  must be a Python 3.11 or later there, as in a virtual environment, where
  a system has only `python3`.
- `imports` (optional): the files the run brings in, each written as one
  include or import statement in the code under test's language: in C and
  C++, `"#include \"stack.h\""` (searched in the including file's directory
  first, then in the include paths) or `"#include <rt/string_view.h>"`
  (the include paths only), the include paths being the build's `-I`
  directories, then the system's; in Python, `"from stack import Stack"` or
  `"import stack"`; in JavaScript, `"import { Stack } from './stack.js'"`.
  They're found as the program would find them: through the build's include
  paths in C and C++, and from the run's directory in Python and JavaScript.
  Names in `fn`, `type` and `init` resolve as code written after these lines
  would see them, so `from pool import Pool` makes `Pool.take` valid, and
  `import pool` makes it `pool.Pool.take`. The list covers every file the
  run needs: the surface's own, any whose functions or types the recording
  names, and the one that holds `setup` and `teardown`. The build and run
  commands name none. An entry that isn't a single include or import
  statement, such as a `#define` or a call, is an ERROR; a file that can't be
  compiled or parsed is INCOMPLETE, as for any code.
- `init` (optional): setup shared by both views,
  `{"setup": "<expression>", "teardown": "<expression>"}`. `setup` and the
  optional `teardown` are strings, each holding one expression in the code
  under test's language, typically a call to a function from one of the
  `imports`, such as `"setup(10)"`. The runner evaluates `setup` before the
  first recorded call, and `teardown` after the end check, only when the
  test passes: a FAIL leaves the code under test in as unknown a state as
  an ERROR. Calls made during either go straight to the real code and aren't
  matched against the recording. If `setup` or `teardown` fails when it
  runs, the result is ERROR.
- `symbol-table` (optional): the names the records use in `fn`, each
  mapped to a full function identifier, as in
  `{"Stack": "Stack::Stack(int)", "push": "Stack::push(int)", "new Array": "new Array::Array(int)"}`.
  Each name is unique within the recording, so overloads, or functions of
  the same name in different classes, get names of their own. When the
  table is given, every `fn` is one of its names; otherwise every `fn` is
  a full identifier.

A full function identifier names the function as its language does:

| Language | Examples |
| --- | --- |
| Python | `Stack.__init__`, `Stack.push`, `Stack.create` (static), `Stack.size.fget` and `Stack.size.fset` (a property's getter and setter) |
| JavaScript | `Stack.constructor`, `Stack.push`, `Stack.create` (static), `Stack.size.get` and `Stack.size.set` (an accessor's getter and setter) |
| C++ | `Stack::Stack(int)`, `new Stack::Stack(int)` and `new[] Stack::Stack()` (see [C++ objects and constructors](#c-objects-and-constructors)), `Stack::push(int)`, `Stack::create(int)` (static), `Stack::operator[](int)`, `Stack<int>::push(int)` |

In `calls`, where the code under test calls through a base class or
interface, the call is named by the override that actually runs, such as
`TlsConnection::send(const std::string&)` rather than
`IConnection::send(const std::string&)`, even though the code under test's
source names only the interface. A virtual call jumps straight to the
override, so the base's code never runs, and a pure virtual function has no
code at all; interception patches the code that runs.

Each subsequent record describes one call the harness makes:

- `fn`: required; the function's full identifier, or its name in
  `symbol-table`. It must name a function in the code.
- `obj`: receiver, a name such as `{"get": "s"}`, for an instance call;
  omitted for free and static functions and constructors, whose `fn`
  already names the class.
- `pargs` and `nargs`: positional and named arguments, in the forms under
  [**Arguments**](#arguments) below. `nargs` in a language without named
  arguments, such as C++ or JavaScript, is an ERROR.
- `result`: expected returned value, in one of the forms below. When
  `result` is omitted, the result isn't checked, and a played-back call
  returns its type's default: nothing for a function with no return value
  (`void` in C++); `None` in Python; in C++, `T{}` of the declared return
  type, so 0, `false`, a null pointer or smart pointer, or an object its
  default constructor builds. A class with no default constructor has
  nothing to build it from, and is an ERROR. The proof is weaker for it:
  what the code under test does with that value is checked only through
  what it returns and the calls it makes. `null`
  checks for `None`, or in C++ for a null pointer or smart pointer, and a
  played-back call then returns that.
- `exception`: expected exception: its type, such as `"OutOfBounds"`, or
  the exception itself, written as a value of its type (see
  [**Values**](#values)), such as
  `{"type": "OutOfBounds", "pargs": [10], "set": "e"}`, which also binds it
  to a name. The type must match exactly; a subclass doesn't. A real
  exception is checked by its type and, when given, its `msg`; the value's
  `pargs` or `value` build a played-back exception, and aren't compared with
  a real one, so its type needs no `operator==`.
- `msg`: the expected exception's message, compared exactly with `str(e)`
  in Python, `e.message` in JavaScript and `e.what()` in C++. A played-back
  exception carries it.
- `ctor`: `{"set": "<name>"}` binds the newly constructed instance to a
  name.
- `calls`: read by the implementation view. The calls this call makes
  directly into other APIs, in order, each with the same fields as a
  top-level record. It never lists those APIs' own internal calls.
- `check` (optional): calls Replay makes once this call has returned, each
  with the fields of a top-level record except `calls`, on any bound name:
  assertions through the public interface, such as
  `{"obj": {"get": "s"}, "fn": "Stack::size() const", "result": 1}` after a
  `push`. They follow the rules of a returned object's `check` (see
  [**Returned objects**](#returned-objects)): they aren't counted or
  matched against `calls`, one is skipped when the not-implemented signal
  comes out of it, whether its own function raises it or a function that
  one calls does, and the controller runs the recording again
  without them. Unlike a top-level record, a check asks only for the answer,
  so the recording doesn't list the calls the checked function makes into
  other APIs, and doesn't fix how it works.
- `note` (optional): free text, which Replay ignores, allowed in any
  record and in any object within one, like a comment: what a call is for,
  what a function passed as an argument should do, or the statement a
  record stands for, as in `"note": "s.push(3);"`.

### Arguments

A parameter can be in, out or in/out:

| Parameter | Written as |
| --- | --- |
| in | The value, such as `5`, or `{"get": "x"}` for an object or value bound earlier. |
| in, copied or moved from an object bound earlier | `{"copied": "x"}` or `{"moved": "x"}`: the parameter is copied or moved from `x` (see [**Names**](#names)). |
| in, a callable object | `{"type": "Comparator"}`: an object of a class with a call operator, built as a value of its type (see [**Values**](#values)). |
| in, a function | `{"type": "bool(int, int)", "value": "less(int, int)"}`: the function `value` names; in Python, `{"type": "function", "value": "less"}`. |
| out | `{"set": "x", "expected": [3, 5]}` |
| in/out | `{"set": "x", "value": [], "expected": [3, 5]}` |

`value` is the value going in and `expected` the value coming out. Either
can be any value, not only an object: in C++ an out-parameter such as
`int&` is written with a plain number. Only a language that needs a boxed
type to pass a value by reference needs a mutable object there.

- **In a top-level record,** the harness passes the argument: `value` is
  what it passes, and `expected` is checked after the call. With `copied`
  or `moved`, it copies or moves its own object into the parameter. An out
  parameter with nothing to start from starts as an object built with no
  arguments: in C++ its declared type, default-constructed; in Python the
  class `type` names, as in `{"set": "r", "type": "Report"}`, or otherwise
  an empty list, dict or set like its `expected`, or `None`. A class that
  can't be built that way needs a `value`. Building it is the harness's own
  call, so a hooked constructor, such as one of the next layer's classes,
  passes it through unmatched.
- **In `calls`,** the code under test passes the argument: `value` is
  checked against what it passed. `expected` is checked after a real call,
  and written into the argument when the call is played back, since the
  code under test reads it afterwards.

A function or callable object passed in runs for real when it's called; a
lambda's place is taken by a named function or an object of a named class.
The calls the API under test makes to it are calls into another API: listed
in `calls`, they're checked, and when it raises the not-implemented signal,
they're played back from there. So a function not yet written serves as a
callback whose answers the recording gives, and its `note` can say what the
real one should do. A callable object passed by value, `{"copied": "cmp"}`,
is called through the API's own copy, and those calls are listed under
`cmp` (see [**Names**](#names)).

### Names

`{"set": "<name>"}` declares that the object or value in that position *is*
the named one:

- **A plain name,** such as `c`, is bound to it; binding a name again
  replaces it.
- **A dotted name,** such as `s.a`, names member `a` of the object bound to
  `s`, and only the implementation view uses them. `set` on it means the
  object in that position is the member itself: one a `ctor` constructed, or
  a by-value result that initialises the member in place, as in
  `: conn_(pool.acquire())`. When the enclosing top-level call returns,
  Replay checks that the member exists and is that object.

`{"copied": "<name>"}` and `{"moved": "<name>"}` declare that state passes by
a copy or a move between the object in that position and the named one, which
stay separate objects. `moved` needs a language with a standard way to move
objects, such as C++; in one without, such as Python, it's an ERROR in the
recording.

- **In a result,** the returned object is copied or moved into the named
  object, which must already be bound and keeps its own identity, as in
  C++'s `conn_ = pool_.acquire();` (a move) or `conn_ = pool_.current();`
  where `current()` returns a reference (a copy). Where assignment rebinds
  the name instead, as in Python, the name comes to refer to a new object
  holding the copy, as in `self.conn = copy.copy(self.pool.current())`.
- **In an argument,** the parameter (in C++, a by-value one) is copied or
  moved from the named object. In a top-level record, the calls the code
  under test makes on that parameter, such as a comparator passed by value,
  are listed under the name: the copy only keeps the caller's object out of
  the API's reach. In C++ the copy's address isn't known before its first
  call, since a type copied byte for byte has no constructor to hook, so
  Replay takes the receiver of the first such call as the copy, for the
  rest of the record.

Replay confirms a declared copy or move as the language allows:

- **C++:** by hooking the type's copy or move assignment or constructor
  whose source is the object copied or moved. A trivially copyable type is
  copied byte for byte, with no call to hook, and isn't confirmed.
- **Python:** a copy into a dotted name is checked when the enclosing
  top-level call returns: the member must exist and must *not* be the
  object it was copied from, the opposite of `set`'s check. So
  `self.conn = self.pool.current()`, which shares the pool's object instead
  of copying it, is a FAIL. A copied argument in `calls` must not be the
  named object.

Beyond these checks, `set`, `copied` and `moved` are declarations: Replay
relies on them to resolve later references to the name, and the calls made
on it afterwards confirm them.

`{"get": "<name>"}` refers to the bound object or value, or to the member;
using a name before it is bound is an ERROR in the recording. A value is
compared by equality, an object by identity. Names are objects, not magic
string prefixes, so they never collide with real strings.

Example, in C++: a `Client` whose constructor leaves its member `conn_`
unconnected, whose `connect()` does `conn_ = pool_.acquire();` and whose
`say()` sends through `conn_`. `acquire()` returns a `Connection` by value,
so the code moves it into `conn_`, and later calls go to `conn_` itself:

```jsonl
{"fn": "Pool::Pool()", "ctor": {"set": "p"}}
{"fn": "Client::Client(Pool&)", "pargs": [{"get": "p"}], "ctor": {"set": "cl"}, "calls": [{"fn": "Connection::Connection()", "ctor": {"set": "cl.conn_"}}]}
{"obj": {"get": "cl"}, "fn": "Client::connect()", "calls": [{"obj": {"get": "p"}, "fn": "Pool::acquire()", "result": {"moved": "cl.conn_"}}]}
{"obj": {"get": "cl"}, "fn": "Client::say(const std::string&)", "pargs": ["hi"], "calls": [{"obj": {"get": "cl.conn_"}, "fn": "Connection::send(const std::string&)", "pargs": ["hi"], "result": 2}], "result": 2}
```

### Results

`result` takes one of these forms:

| `result` | Meaning |
| --- | --- |
| `5`, `"b"`, `null` | That value. |
| `{"get": "r"}` | Shortened from `get-from`, it is the value or object bound to `r`. |
| `{"set": "r", "expected": 5}` | Shortened from `set-to`, it declares that what was returned is `r` (see [**Names**](#names)). `expected` is the value it must have. Without `expected`, the value isn't checked: that's for a value that varies, such as a handle passed back later with `{"get": "r"}`, and for an object with an interface (see [**Returned objects**](#returned-objects) below). A played-back call then returns a value of the type its signature declares, or of the type written with `type`, as in `{"set": "r", "type": "int"}`, where the signature doesn't give a concrete one. |
| `{"moved": "s.a"}` | It declares that what was returned is moved into `s.a` (see [**Names**](#names)), which must already be bound. Only in a language with a standard way to move objects, such as C++; elsewhere, an ERROR. A played-back call returns an object built as under [**Returned objects**](#returned-objects), and the code under test moves it. |
| `{"copied": "s.a"}` | It declares that what was returned is copied into `s.a`, as for `moved`; where assignment rebinds the name, as in Python, that `s.a` is a new object holding a copy of it. |
| `{"type": "int", "expected": 3}` | Checks type and value; without `expected`, the type alone, for a value that varies. Combines with `set`, as in `{"set": "r", "expected": 3, "type": "int"}`. |
| `{"obj": {"get": "s.a"}, "fn": "Array.get", ...}` | The result of the function call. Short form for having it in `calls` as the last entry, assigning it to a name and putting a reference to that name in `result`. The surface view takes that call's `result` as the value. |
| `{"obj": {...}}` | A plain data object, written by its fields and compared field by field; nothing inside it is interpreted. An object with an interface is never written this way: it's referred to by name. |

An object nested in an array, as in `[{"get": "b1"}, 3]`, is interpreted
like any other position, unless it's wrapped in `{"obj": ...}`.

### Returned objects

An object with an interface that a call returns, such as a factory's
product, is bound with `set`, or copied or moved into a named object with
`copied` or `moved` (see [**Names**](#names)). Its state is never written in
the recording; it's checked by its type and by `check`. Example, a pool
handing out a connection:

```jsonl
{"obj": {"get": "p"}, "fn": "Pool.acquire", "result": {"set": "c", "type": "Connection", "check": [{"obj": {"get": "c"}, "fn": "Connection.is_open", "result": true}]}}
{"obj": {"get": "c"}, "fn": "Connection.send", "pargs": ["hi"], "result": 2}
```

- `type`: the object's type. It's needed only where the signature doesn't
  give a concrete type: in JavaScript, in Python without a return
  annotation, and for an abstract return type, such as
  `std::unique_ptr<IConnection>`. When the call is real, Python and
  JavaScript match it exactly. In C++ the compiler checks a result's type
  against the signature, and Replay doesn't check the type of an object
  behind a pointer or reference, so there `type` only says what a
  played-back call builds.
- `check` (optional): calls on the object, each with the fields of a top-level
  record except `calls`, like assertions through its public interface. They may
  call functions the code under test never calls. Replay makes them only when
  the call is real: on a played-back result they would test the recording, not
  the function. It makes them once the result has reached its name, on that
  name:
  - right after the call returns, when the returned object is the named
    object itself;
  - right after the type's move or copy assignment or constructor that takes
    the returned object as its source, which Replay hooks for this, and which
    also confirms the declared copy or move;
  - where the copy or move has no such call to hook, right after the call
    returns, on the returned object: a trivially movable or copyable C++
    type's move only copies its bytes, so the target ends up an identical
    copy (see
    [Which Call Moves a Returned Object](REPLAY_testing.md#which-call-moves-a-returned-object)),
    and a Python copy is taken from the returned object afterwards.

  A check call that raises the not-implemented signal is skipped, since
  playback would only answer itself. Check calls aren't matched against the
  recording, as with `init`'s calls, and aren't counted as interactions. They
  must not change the object's state, or the code under test would see
  something different next.

  Replay never reads an object's state, so it can't see a check that changes
  it, such as a query meant to be const that isn't. The controller finds one
  by running a recording that has check calls twice: as written, and with
  `REPLAY_CHECKS=0`, which makes Replay skip them. If the two runs end
  differently, in status, reason or where they stop, the result is FAIL
  `check_side_effect`, giving both outcomes; otherwise the first run's
  result stands. That covers both directions: a check that changes what the
  code under test sees, and code that works only because a check ran. A
  failure in a check call itself is reported as it is, with no second run.

When the call is played back, Replay returns an object of that type with no
particular state. It needs none: a function that relies on the object's state
depends on the function that returned it, so it's written after it, and until
then its calls are played back too. The object is made as follows:

- **Python:** `object.__new__(T)`, without calling `__init__`.
- **JavaScript:** `Object.create(T.prototype)`, without calling the
  constructor.
- **C++:** with a real constructor, since a virtual call reads the
  object's vtable pointer and the real destructor runs on it later. Its
  arguments, any valid ones, are written as for any value of its type (see
  [**Values**](#values)), as in
  `{"set": "c", "type": "Connection", "pargs": ["db1"]}`; without `pargs`
  or `value`, the default constructor is used. A class with no
  constructor the test can call can't be returned by a played-back call.
  Who owns the object depends on how it's returned (see
  [C++ objects and constructors](#c-objects-and-constructors)).

  A `std::unique_ptr` with a custom deleter is the exception: its object
  comes from the function that makes objects for that deleter, written in
  `from` as a call, as in
  `{"set": "c", "from": {"fn": "make_pooled(const std::string&)", "pargs": ["db1"]}}`.
  Replay calls the real function, which is written with the deleter (see
  [Playback](#playback)), and returns its result, so the deleter frees what
  it expects. Without `from`, the recording is an ERROR.

  A `std::shared_ptr`'s type never shows its deleter, so Replay can't tell
  when one is needed, and `from` is optional there (tentative). With it,
  the played-back `std::shared_ptr` comes from that function, deleter and
  all; without it, Replay builds the object, which `delete` frees, so code
  that relies on the real deleter gets another answer.

Code that reads a played-back object's data members directly, rather than
calling its functions, gets nothing, since only calls are played back.

### Played-back exceptions

When a call is played back with an `exception`, Replay builds the exception
it raises as follows:

- **Written as a value of its type,** with `pargs` or `value` (see
  [**Values**](#values)): with the real constructor, as for any value.
- **Written as a type, in Python:** `BaseException.__new__(T, msg)`,
  without calling `__init__`, so `e.args` is `(msg,)` and `str(e)` is
  `msg`; without `msg`, `BaseException.__new__(T)`.
- **Written as a type, in C++:** with the default constructor. A C++
  exception's message comes from its own `what()`, so a played-back C++
  exception that has a `msg` is written as a value, with the arguments that
  give it that message.

### Values

Every comparison is exact. A JSON value stands for its language's natural
equivalent: an array for a list or array, an object for a dict or plain
object with string keys, `null` for `None`, `null` or a null pointer.
Anything JSON can't express is written with `type`, in the language's own
type names, and with `value` for a value passed in or `expected` for one
that is checked, as under [**Arguments**](#arguments):

| Written as | Meaning |
| --- | --- |
| `{"type": "tuple", "expected": [1, 2]}` | A Python tuple; likewise `set`, and `bytes` as a list of byte values. |
| `{"type": "dict", "expected": [[1, "a"], [2, "b"]]}` | A dict whose keys aren't strings, as key-value pairs; likewise a JavaScript `Map`, and a `Set` as a list. |
| `{"type": "undefined"}` | JavaScript's `undefined`. |
| `{"type": "bigint", "expected": "10"}` | A JavaScript `BigInt`, written as a string. |
| `{"type": "float", "expected": "NaN"}` | NaN, checked as NaN; likewise `"Infinity"` and `"-Infinity"`. |
| `{"expected": 0.3, "epsilon": 1e-4}` | A floating-point value within `epsilon` of `expected`: `abs(actual - expected) <= epsilon`. |

A played-back value has the type written, or the type the function's
signature declares, so the code under test gets what the real function
would return.

A value of a type JSON has no form for, such as a class, is written with
`type` and what it's made from, as the language would write it:

| Written as | Python | C++ |
| --- | --- | --- |
| `{"type": "T", "value": v}` | `T(v)` | `T{v}`; an array's elements are the braced list's, so `"value": ["started", 7]` is `T{"started", 7}` |
| `{"type": "T", "pargs": [a, b]}` | `T(a, b)` | `T(a, b)` |

`value` is the value passed in, `expected` takes its place for one that is
checked, and `pargs` builds either with parentheses. What they hold can be
written in any of these forms, so the forms nest. In C++, braces and
parentheses differ only for a type with a `std::initializer_list`
constructor: `std::vector<int>{3, 1}` holds 3 and 1, while
`std::vector<int>(3, 1)` holds three 1s. A value of such a type is compared
with the type's own equality, as the code would compare it: `==` in
Python, `operator==` in C++ (see
[C++ objects and constructors](#c-objects-and-constructors)).

A constant of the code's own, such as an enumerator or `std::nullopt`, is
written by its name: `{"symbol": "Color::red"}`, in Python
`{"symbol": "Color.RED"}`. The name resolves as code written after the
`imports` would see it, and anything but a qualified name is an ERROR.

Where the type's equality isn't the right comparison, `compare` gives a
call whose result is checked instead. In its arguments, `{"use": "actual"}`
stands for the value the code produced or passed, and `{"use": "expected"}`
or `{"use": "value"}` for the form's own `expected` or `value`; a `use` of
anything else is an ERROR. `fn` names a
function the `imports` make visible, or one of the comparison operators
`<`, `<=`, `>`, `>=`, `==` and `!=`, which takes exactly two `pargs`, the
left-hand side first, and is applied as the code would write it. Its
`result` takes any result form, so a `compare` there checks that result in
turn. Example, a C string, which `operator==` would compare by address:

```json
"result": {"expected": "kinds", "compare": {"fn": "std::strcmp", "pargs": [{"use": "actual"}, {"use": "expected"}], "result": 0}}
```

characters with no NUL after them, passed in a call in `calls`:

```json
"pargs": [{"value": "abc", "compare": {"fn": "std::memcmp", "pargs": [{"use": "actual"}, {"use": "value"}, 3], "result": 0}}, 3]
```

and a value below a bound:

```json
"result": {"expected": 3, "compare": {"fn": "<", "pargs": [{"use": "actual"}, 5], "result": true}}
```

`compare` applies only where Replay checks a value: a result, an out
parameter's `expected`, and an argument in `calls`. It checks the form's
`expected` where it has one, and its `value` otherwise. So an in/out
parameter's value going in is compared by equality, unless its `value` is
written as a form with a `compare` of its own, as for a C string going in
and coming out:

```json
"pargs": [{"set": "p", "value": {"value": "abc", "compare": {"fn": "std::strcmp", "pargs": [{"use": "actual"}, {"use": "value"}], "result": 0}}, "expected": "c", "compare": {"fn": "std::strcmp", "pargs": [{"use": "actual"}, {"use": "expected"}], "result": 0}}]
```

A `compare` holds one call, or a list of calls that must all pass, such as
a range's two bounds:

```json
"result": {"expected": 3, "compare": [{"fn": ">=", "pargs": [{"use": "actual"}, 1], "result": true}, {"fn": "<", "pargs": [{"use": "actual"}, 5], "result": true}]}
```

An empty list is an ERROR.

A played-back call still returns the form's own `expected`, so a bound goes
in `pargs`, and `expected` is a value within it. Before a played-back value,
a result or an out parameter's `expected`, goes to the code under test,
Replay runs the form's `compare` with that value as the actual one, and a
value that fails its own `compare` makes the recording an ERROR. A value
that isn't played back isn't checked this way: the `compare` checks the
real one. A comparator is Replay's own call, so it can't be played back:
one that raises the not-implemented signal, there or when it checks a real
value, is a FAIL with `"reason": "not_implemented"`, as at the surface, and
any other exception from it is an ERROR. So a recording that compares with
a function makes its test depend on that function being written.

### Examples

The contract of a Stack built on an Array (configuration record omitted):

```jsonl
{"fn": "Stack.__init__", "pargs": [10], "ctor": {"set": "s"}, "calls": [{"fn": "Array.__init__", "pargs": [10], "ctor": {"set": "s.a"}}]}
{"obj": {"get": "s"}, "fn": "Stack.push", "pargs": [3], "calls": [{"obj": {"get": "s.a"}, "fn": "Array.set", "pargs": [0, 3]}]}
{"obj": {"get": "s"}, "fn": "Stack.push", "pargs": [5], "calls": [{"obj": {"get": "s.a"}, "fn": "Array.set", "pargs": [1, 5]}]}
{"obj": {"get": "s"}, "fn": "Stack.pop", "result": {"obj": {"get": "s.a"}, "fn": "Array.get", "pargs": [1], "result": 5}}
{"obj": {"get": "s"}, "fn": "Stack.pop", "result": {"obj": {"get": "s.a"}, "fn": "Array.get", "pargs": [0], "result": 3}}
```

Its surface view sees only this:

```jsonl
{"fn": "Stack.__init__", "pargs": [10], "ctor": {"set": "s"}}
{"obj": {"get": "s"}, "fn": "Stack.push", "pargs": [3]}
{"obj": {"get": "s"}, "fn": "Stack.push", "pargs": [5]}
{"obj": {"get": "s"}, "fn": "Stack.pop", "result": 5}
{"obj": {"get": "s"}, "fn": "Stack.pop", "result": 3}
```

In the implementation view, each `pop` returns what its `get` returns; the
5 and the 3 are what Replay answers while `get` isn't written yet. When the
Stack calls something else after `get`, such as clearing the slot, the `get`
goes in `calls` and its result is bound to a name:

```jsonl
{"obj": {"get": "s"}, "fn": "Stack.pop", "calls": [{"obj": {"get": "s.a"}, "fn": "Array.get", "pargs": [1], "result": {"set": "r", "expected": 5}}, {"obj": {"get": "s.a"}, "fn": "Array.set", "pargs": [1, null]}], "result": {"get": "r"}}
```

For compiled languages the first record can use independent build and
run commands, such as:

```json
{
  "surface": {
    "build": ["make", "replay-surface"],
    "run": ["./build/replay-surface"]
  },
  "implementation": {
    "build": ["make", "replay-implementation"],
    "run": ["./build/replay-implementation"]
  }
}
```

Direct compiler commands, Make, CMake or project-specific helpers are
equally valid. The example's named build targets are only illustrations:
a project needn't have them.

## Build and run protocol

The Replay controller selects only the requested view, executes its
optional `build`, then executes `run` if the build succeeds. The
language-specific Replay adapter performs verification inside that
process; per-call interprocess RPC is not required.

Each language's runner is a fixed template, not generated per test. It
reads the recording from `REPLAY_RECORDING` (below), and the files it
brings in from the recording's `imports`, so no command names a source
file:

- **Python and JavaScript:** the runner's one argument is its view,
  `--surface` or `--implementation`, as in
  `["python", "-m", "replay", "--surface"]`. It runs the `imports` in its
  own namespace, after installing the import hook, so the hook also covers
  every module they import. With duck typing, a `Client` can use a `Pool`
  without importing its module; a record that constructs a `Pool` then
  needs `"from pool import Pool"` among the `imports`.
- **C++:** each view is its own build, so the runner knows which view it
  runs. A header generated from the recording holds the `imports`, the map
  of names to functions and members, the conversions its values need (see
  [C++ objects and constructors](#c-objects-and-constructors)), and the
  setup and teardown calls. It's rewritten only when the recording
  changes, which the build tool tracks.

Illustration only, the C++ runner:

```cpp
#include <Replay.hpp>
#include REPLAY_GENERATED  // the imports, the map, SETUP_CALL, TEARDOWN_CALL

int main() {
  Replay replay([] { SETUP_CALL; }, [] { TEARDOWN_CALL; }, symbol_map);
  return replay.result();
}
```

Both `build` and `run` inherit:

- `REPLAY_RECORDING`: absolute path of the selected JSONL recording.
- `REPLAY_RESULT`: absolute path for the invocation's JSON result.

For the second `run` of a recording with check calls (see
[**Returned objects**](#returned-objects)), `run` also gets
`REPLAY_CHECKS=0`.

Before `build`, and again before `run`, the controller deletes any file
at `REPLAY_RESULT`, so a result present after `run` was written by `run`.
It captures stdout, stderr and each command's exit status.

A build helper can catch compilation or linking failure, write an
`INCOMPLETE` result and return a nonzero exit status. A run helper can
do the same for a script parsing error. The controller need not guess
these causes from the exit code.

In C++, a recording that names a function or member the code doesn't have,
or writes a value its type can't be made from, shows up only when the
header generated from it is compiled. So the build helper first compiles
the code under test, and each of the `imports` on its own, reporting
`INCOMPLETE` if any fails; then calibrates the view's toolchain, unless its
facts are kept already, reporting `ERROR` `platform_check_failed` if a fact
Replay needs doesn't hold (see
[C++ objects and constructors](#c-objects-and-constructors)); and then
compiles the runner with the generated header and the calibration's,
reporting `ERROR` if that fails.

Replay for C++ comes with both, for a CMake project. Its module,
`cpp/cmake/Replay.cmake`, adds a recording to the project's own test build
with `replay_add_recording(<recording> VIEW <view> CODE <targets>)`: the
code under test is compiled once, with Replay's flags added to its targets,
Replay's engine and each view's calibration once per build, and each
recording only its runner, with a CTest test that runs it as the controller
would. A recording run through its own commands names Replay's build helper,
`cpp/tools/replay_build.py <build-dir> <name>`, as its `build`, which builds
those stages in order and reports why one failed, and the runner as its
`run`.

The controller accepts PASS only when `run` exits with status zero and
its validated result reports complete PASS. Other reported outcomes
require nonzero exit status. If a command fails without a valid result,
the controller reports ERROR with its exit status and captured
diagnostics. It must not infer a more specific cause without evidence.

Loading a recording does not execute its commands. Configured commands
are executable content and must only be run from trusted recordings in
an authorised execution environment.

## Result protocol

`REPLAY_RESULT` contains a JSON object with one of four statuses:

| Status | Definition |
| --- | --- |
| `PASS` | All required recorded interactions were verified. |
| `FAIL` | Contract mismatch, missing or extra interaction, or an unimplemented function. |
| `INCOMPLETE` | Code could not be compiled, linked or parsed sufficiently to test. |
| `ERROR` | Invalid recording, harness failure or unclassified execution error. |

The result contains:

- `status`: one of the four statuses above.
- `verified`: number of successfully checked interactions. In the surface
  view an interaction is a top-level record; in the implementation view,
  each call in `calls` and each result written as a call is one too.
- `expected_interactions`: total interaction count, counted the same way,
  excluding the configuration record.
- `played_back`, `real_calls`, `confirmed`, `checks_run` and
  `checks_skipped`: how many calls were played back and made for real, how
  many declared copies and moves were confirmed, and how many check calls
  ran and were skipped.

  Every result the runner writes has these counts, an ERROR it finds during
  the run too. A result a build helper writes, before anything ran, has
  none.
- `reason` and `message`: machine-readable failure category and
  explanatory text for non-PASS outcomes.
- `interaction`: 1-based number of the top-level record the failure
  belongs to, when it belongs to one, an ERROR found while that record runs
  too.
- `call`: when the failure is in a call below that record, the 1-based
  index of the call in the record's `calls`, or `"result"` for the call in
  its `result`. Absent when the top-level call itself failed. A call the
  recording doesn't expect, made after the last one it does, has the index
  the next entry would have: one more than the number of entries, the
  result written as a call among them.
- `check`: when the failure is in a call of a result's `check` (see
  [Returned objects](#returned-objects)), that call's 1-based index in the
  list. `interaction` and `call` then give the call whose result it was.
- `compare`: when a value failed a list of `compare` calls (see
  [Values](#values)), the 1-based index in the list of the call it failed.
- `expected` and `actual`: relevant expected and observed call/result
  details, when available.
- `stack`: available stack frames with `file`, `line`, `column`
  and `function` fields for navigating to the offending code.
- `calibration` (C++): the calibration the view was built with: its
  `fingerprint`, the `toolchain`, the signal's way back (`jump`), and in the
  implementation view whether the hooks realign their stack
  (`realign_hooks`) and whether a function destroys its own by-value
  arguments (`callee_destroys`).

A FAIL should try to identify the first useful consumer or provider
source frame rather than only a Replay internal frame. Keep the complete
available stack for debugging. If a location cannot be determined, do
not invent one.

A not-implemented signal that reaches the harness during a call to the API
under test is a FAIL with `"reason": "not_implemented"`, and, when the stack
shows it, the full identifier of the function that raised it in
`actual.fn`. That tells a dependency not implemented yet apart from the
API's own unfinished code. A function the recording names is given as the
recording names it; any other, as the compiler spells it, such as
`unsigned int` for the recording's `unsigned`, or with MSVC
`unsigned __int64` for `unsigned long long`. In the surface view, which
reads no `calls`, a function the recording names only in `calls` counts as
one it doesn't name.

`reason` is one of these:

| `reason` | Status | When |
| --- | --- | --- |
| `not_implemented` | `FAIL` | The not-implemented signal reached the harness at the surface, or from a comparator, which can't be played back. |
| `result_mismatch` | `FAIL` | A result differs from the recording's: a top-level call's, a call's in `calls`, or a `check` call's. |
| `argument_mismatch` | `FAIL` | A call in `calls` was given other arguments than the recording's. |
| `call_mismatch` | `FAIL` | The next call in `calls` went to another function than the recorded one. In C++, a `new` and a plain construction count as different functions. |
| `receiver_mismatch` | `FAIL` | A call in `calls` was made on another object than the one its `obj` names. |
| `member_mismatch` | `FAIL` | When the top-level call returns, a dotted name's member isn't the object the record bound to it. |
| `missing_call` | `FAIL` | The top-level call returned before making every call in its `calls`. |
| `unexpected_call` | `FAIL` | A function the recording names was called after the record's `calls` were used up. |
| `unexpected_exception` | `FAIL` | A call raised an exception the recording doesn't expect. |
| `exception_mismatch` | `FAIL` | A call raised, but an exception of another type, a subclass, or one with another `msg`. |
| `missing_exception` | `FAIL` | A call returned where the recording expects an exception. |
| `copy_mismatch`, `move_mismatch` | `FAIL` | A copy or move the recording declares with `copied` or `moved` didn't happen (see [**Names**](#names)). |
| `out_mismatch` | `FAIL` | An out or in/out parameter's value afterwards differs from its `expected`. |
| `check_side_effect` | `FAIL` | Reported by the controller: the runs with and without check calls end differently (see [**Returned objects**](#returned-objects)). |
| `build_failed` | `INCOMPLETE` | The code under test doesn't compile or link (C++). |
| `import_build_failed` | `INCOMPLETE` | One of the `imports` doesn't compile on its own (C++). |
| `parse_failed` | `INCOMPLETE` | One of the `imports`, or code it brings in, doesn't parse (Python). |
| `invalid_recording` | `ERROR` | The recording is malformed or contradicts itself: invalid JSON or forms, a name used before it's bound, a value that fails its own `compare`, or an exception from a comparator. |
| `unknown_name` | `ERROR` | A record names a function, class, member or constant the code doesn't have (Python), or one the generated map lacks because it's older than the recording (C++). |
| `map_build_failed` | `ERROR` | The header generated from the recording doesn't compile against the code: the recording names something the code doesn't have, or writes a value its type can't be made from or checked with (C++). |
| `import_failed` | `ERROR` | One of the `imports` raised an exception when run (Python). |
| `setup_failed`, `teardown_failed` | `ERROR` | `init`'s `setup` or `teardown` raised an exception. |
| `hook_install_failed` | `ERROR` | Replay couldn't hook a function the recording names (C++). |
| `platform_check_failed` | `ERROR` | The view's calibration found that a fact Replay needs doesn't hold on this toolchain and has no fallback, or Replay's self-check failed; or a class a hooked function returns or takes by value doesn't arrive as the facts say, or is taken by value and its passing wasn't settled and can't be taken as its bytes (C++). |
| `no_valid_result`, `inconsistent_result` | `ERROR` | Reported by the controller: a command ended without a valid result, or its exit status contradicts the result it wrote. |

A build command may report other reasons of its own for failures in the
build tooling, such as a missing library.

Example argument mismatch:

```json
{
  "status": "FAIL",
  "verified": 1,
  "expected_interactions": 3,
  "interaction": 2,
  "reason": "argument_mismatch",
  "message": "Array.set expected (0, 3), got (0, 4)",
  "expected": {"fn": "Array.set", "pargs": [0, 3]},
  "actual": {"fn": "Array.set", "pargs": [0, 4]},
  "stack": [
    {"file": "src/stack.cpp", "line": 42, "column": 5, "function": "Stack::push"}
  ]
}
```

A missing, malformed or inconsistent result can never be
accepted as PASS. A test that skips expected calls is FAIL even if its
process exits zero. The controller validates the result and exit status.

## Python interface and unimplemented functions

The Python interface is:

- `python -m replay --surface` or `--implementation`: the runner, the same
  for every test. It reads the recording from `REPLAY_RECORDING`, installs
  the import hook in the implementation view, runs the recording's
  `imports` in a namespace of its own, from the working directory (the
  repository root), evaluates `setup` there, runs the recording, evaluates
  `teardown` if the run passed, and writes `REPLAY_RESULT`. It exits 0 for
  PASS, 1 FAIL, 2 ERROR and 3 INCOMPLETE. Python needs no generated map: it
  looks the recording's names up in that namespace. It needs Python 3.11 or
  later.
- `replay.NotImplemented`: the not-implemented signal, below; the only part
  of Replay the code under test imports.

Recording calls from a run, and generating a contract from them, is
deferred.

A function not yet written raises the not-implemented signal: Replay's own
`NotImplemented` exception in Python and JavaScript, and in C++ a call to
`replay_not_implemented()`, which isn't an exception (see
[C++ objects and constructors](#c-objects-and-constructors)). Python's built-in
`NotImplementedError` isn't used, because code also raises it on purpose,
in abstract base methods, so a search for unfinished functions couldn't
tell the two apart. Constructors and destructors never raise it, nor does
a custom deleter or the function that makes objects for it (see
[Playback](#playback)). At the surface the signal means the function is
unimplemented: FAIL; directly below it, Replay plays the call back.
Observed behaviour that contradicts a recorded expectation is FAIL, with the
reason and where (see [Result protocol](#result-protocol)). A call to a
function not yet written with no recorded answer is FAIL too:
unimplemented at the surface, unexpected below it.

The harness's calls are the top-level records. A call into an API named
in a record's `calls` or `result` must match the next entry when the code
under test makes it, at any depth within the code under test. Calls made
while such a call is running belong to that API's inside: they run
untouched and are never matched. An API the recording doesn't name is
transparent, as if its code were inlined into its caller: the calls it
makes are matched as the caller's own. Calls among the API under test's
own functions run normally and appear in no list; one that reaches a
function not yet written fails.

## C++ objects and constructors

**Objects the harness constructs.** Replay constructs each object a
top-level record creates in storage it owns, with the global placement
form, `::new (storage) T(args...)`. Illustration only:

```cpp
template <class T>
class Slot : public SlotBase {  // SlotBase: a virtual destructor, so Replay can keep any Slot
 public:
  template <class... Args>
  T& construct(Args&&... args) {  // the only way to construct T
    object_ = ::new (static_cast<void*>(storage_)) T(std::forward<Args>(args)...);
    return *object_;
  }
  ~Slot() override {
    if (object_) object_->~T();
  }

 private:
  alignas(T) unsigned char storage_[sizeof(T)];
  T* object_ = nullptr;  // set once the constructor has returned
};
```

- The object is never copied or moved elsewhere, so a type needn't be
  copyable or movable, and its address never changes. A top-level `copied`
  or `moved` argument copies or moves *from* it into the parameter, and needs the
  type to allow that.
- Each `Slot` is allocated on its own, since the number of objects is known
  only at run time. A constructor that throws leaves nothing to destroy.
- Replay destroys the objects at the end of the run, in reverse order of
  construction, as automatic storage would. Recordings have no destructor
  lines.
- The generated header's constructor entries are `Slot<T>::construct`
  instantiations, such as `{"Stack::Stack(int)", &replay::construct<Stack, int>}`.
- A top-level construction is therefore always a plain constructor call; a
  top-level `new` record isn't allowed.
- In the implementation view, Replay's own allocations go through the
  hooked `operator new`. Replay ignores them, since they don't come from
  the code under test.

**Returned objects.** Replay assumes the code under test follows the
[C++ Core Guidelines](https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines)
on ownership: a reference or a raw pointer never owns (R.3), and ownership
is handed over only by value or by a smart pointer (I.11). So a returned
object's type says who owns it:

| Returned as | Top-level call: Replay receives it | Played-back call: the code under test receives it |
| --- | --- | --- |
| By value | Replay owns it, in a `Slot` built straight from the returned value, so it's never copied or moved. | The code under test owns it. |
| `std::unique_ptr` or `std::shared_ptr` | Replay holds the pointer and releases it at the end of the run. | The code under test owns it. |
| Reference or raw pointer | Replay borrows it and never deletes it. | The code under test borrows it; Replay owns it, in a `Slot`. |

A `set` on a pointer, smart-pointer or reference result names the object it
refers to. The smart pointer itself is like an assignment, so it isn't
expected to be tracked, and its functions don't normally appear in a
recording. A played-back `std::unique_ptr` with a custom deleter comes from
the function its `from` names, not from a constructor, and so may a
`std::shared_ptr` (see [Returned objects](#returned-objects)).

**Calibration.** Some of what a hook must know depends on the toolchain,
and C++ can't tell it: where a result returned by value arrives, how a
by-value argument comes and who destroys it, whether a call within one file
keeps the ABI's stack alignment, and how the not-implemented signal can
jump back without running the destructors of the frames it leaves. Replay
measures these rather than relying on rules written per compiler. Before a
view's runner is compiled, its build compiles Replay's calibration program
with the view's own compiler and flags and runs it, and the runner is
compiled with a header holding the facts it measured. The facts are kept
in the project's `.replay/calibration/`, which Git ignores, keyed by a
fingerprint of the toolchain (compiler, version, target, architecture,
flags and frida-gum version), the view and the calibration program's own
sources, so each toolchain is measured once. The compiler's executable and
version are recorded with the facts, but where the compiler is isn't part of
the key: `PATH` chooses it. A new fingerprint, as after a compiler update, is
measured afresh, and any fact that differs from the last calibration of the
same compiler and target is reported. The project is the top of the Git work
tree holding the build's source directory, so with Replay a submodule it is
the outer repository; `REPLAY_PROJECT_DIR` names another.

- **Results and arguments** are measured on probe classes of each kind
  Replay can tell apart with C++'s own traits: aggregate or not, trivially
  copyable or not, and whether its copy and move constructors, its
  destructor and its copy assignment are trivial. Each kind is probed at
  every size up to 72 bytes and at a few larger ones, in variants that
  differ only by what those traits can't show: a base class, members all of
  one floating-point or vector type, 8-byte alignment. A probe returns its
  class into the caller's own local, and a register counts as the hidden
  pointer only if it holds that local's address, in two calls from different
  stack depths. A register found is then checked by writing through it: in a
  third call, as the probe returns, a marker goes through the pointer the
  register came in with, and it must reach the caller's local. A register
  that held the address only by chance fails, since the caller then copies
  the result over its local, marker and all, and that is an ERROR. A kind and
  size whose variants disagree is unsettled: a result of that kind is bound
  at its first use (below). A hook takes a by-value argument of an unsettled
  kind whose copy and move constructors are trivial as its bytes, the way a
  class of integers of that kind comes, and the recording's own class is
  checked (below); a function that takes any other unsettled class by value
  can't be hooked, so a recording naming it in `calls` is an ERROR.
- **Stack alignment** is measured on a call within one file of the kind GCC
  left misaligned (see [Playback](#playback)). Where it arrives misaligned,
  the hooks realign their stack on entry, as GCC and Clang can on x86-64;
  elsewhere that's an ERROR.
- **The way back** to a `setjmp` is tried from a plain function, from a
  `noexcept` one and from below a hook, each with a local whose destructor
  counts: on Windows `RtlRestoreContext` with a `STATUS_LONGJUMP` record
  first and then `longjmp`, elsewhere `longjmp`. The view uses the first
  that comes back with no destructor run.
- **Replay's self-check** comes last, in the implementation view: a
  recording of Replay's own, on probe classes of its own, run in that view
  with the facts measured. It checks names with operators, a class
  template and a `const` member; a `new`, a `new[]` that keeps a count, a
  default-initialised `new[]` and a plain construction, told apart; a member
  and a free function's result bound through the register measured; and a
  played-back call taking by value a class with a destructor, which is
  destroyed once. Its result is kept beside the facts, by a hash of Replay's
  C++ sources, so a change to Replay's engine runs the self-check again
  without measuring the facts again.
- **The recording's own types** are checked too, in the implementation
  view, before the first record: a class C++'s traits can't tell from the
  probe classes, such as arm64's classes of doubles, could still arrive
  another way. For each class a hooked function returns by value, Replay
  calls a probe returning that very class, as the code under test calls one,
  `T local = f();`, and checks that the register calibration gives for its
  kind and size holds a pointer to `local` as the call arrives. The probe
  jumps back as soon as it's entered, so no object of the code's is made,
  and none of its code runs. Each class whose copy and move constructors are
  trivial that a hooked function takes by value is checked the same way: a
  probe taking that very class is passed one made of a byte pattern, not
  built, so its copy only copies bytes, and jumps back as soon as it's
  entered, so its destructor never runs either. The class must arrive as
  its hook takes it: its bytes in the first argument register, or there the
  address of a copy of them on the caller's stack. One that arrives another
  way, such as in floating-point registers where the hook takes integer
  ones, is the ERROR, and only that class.

A fact Replay needs that doesn't hold, with no fallback, a register that
fails its check, or a self-check that doesn't pass, makes the view's build
an ERROR, `platform_check_failed`, naming the fact or the self-check's
record, and the toolchain; a fact that doesn't hold for one of the
recording's own types makes the run that ERROR, naming the type. Each C++
result names the calibration its view was built with (see
[Result protocol](#result-protocol)). What calibration measured on the
toolchains tested is in the paragraphs below, and in full in
[Calibration and the Self-Check: the Current Design, Stage 3f](REPLAY_testing.md#calibration-and-the-self-check-the-current-design-stage-3f).

**Where an object returned by value in `calls` lands.** A `set` on such a
result binds the name to the caller's object, as in
`Connection c = pool.take();` or `: conn_(pool.take())`. The caller passes
the function a hidden pointer to that object, and the function builds its
result there. The hook can't use its own copy of the result, which is a
different object unless the compiler applies the named return value
optimisation (MSVC doesn't at `/Od`), so it reads the pointer from the
register the call arrived with it in, which calibration measured for the
class's kind and size. On the toolchains tested that's the first argument
register on x86-64, though MSVC passes a member function's second, after
`this`; on arm64, `x8`, though MSVC passes a member function's in `x1`,
after `this`, and a free function's in `x0` unless the class is a plain
aggregate (an aggregate with no base class, whose copy assignment and
destructor are trivial).

A class the ABI returns in registers instead, such as a small trivially
copyable one on x86-64 Linux and macOS or on arm64, or, with MSVC, a small
plain aggregate that a free function returns (1, 2, 4 or 8 bytes on x64, up
to 16 on arm64), has no such pointer: the caller copies it into place after
the call, and no address names it then. Neither does one MSVC returns
through a temporary: at `/Od`, a free function's aggregate whose destructor
and copy assignment are trivial is built in a temporary that the caller
copies into its own object byte for byte, even when a member's copy
constructor isn't trivial. So for these, and for a class whose kind and
size calibration didn't settle, Replay binds the name at its first use, and
checks later uses against that. A first use that says where the object is
binds it: the receiver of a call on it, an argument that refers to it (a
reference or a pointer), or the source of a copy or move of it into a
by-value parameter. The first use itself goes unchecked. If the code uses
the wrong object there, the result still shows that when the function is
real, and so does the surface view; while the function is played back, it
gets the recorded answer either way, as any played-back call does. Two
first uses can't bind the name. An argument passed by value is a copy, so
it can't say where the name is: the call is a FAIL `argument_mismatch` that
says so. A name used inside a value before its first use is an ERROR
`invalid_recording`.

On arm64, a class whose copy and move constructors and destructor are
trivial, and whose members are one to four values of the same
floating-point or vector type, comes back in registers whatever its size,
up to 64 bytes, whether it's an aggregate or has a constructor, private
members or a copy assignment of its own: `struct Vec3 { double x, y, z; }`,
at 24 bytes, comes back in three floating-point registers, not through
`x8`. Without reflection, Replay can't tell such a class from another of
the same size, so calibration finds those kinds unsettled at the sizes where
such a class can exist (24, 32, 48 and 64 bytes with AppleClang and GCC on
macOS, the smaller ones coming back in registers anyway), and Replay binds
them at their first use. The cost: a class of those sizes that the ABI does
return through `x8`, such as one of three `long long`s, also loses the check
of its first receiver. MSVC differs: a member function returns every class
through `x1`, one of doubles too, except one of 16-byte vectors that is an
aggregate or has private members, which arrives with no pointer, so there
trivially copyable classes of 16, 32, 48 and 64 bytes are unsettled, from
member and free functions alike; and a free function's plain aggregate
comes back through a temporary (above), at every size.

A C++17 aggregate with a base class, such as
`struct Trio : LongPair { long long c; };`, is the same kind as a plain
aggregate to C++'s traits, but not to MSVC, which counts aggregates as
C++14 did, with no base classes: a free function returns one through its
hidden pointer where it returns a plain one in registers or through a
temporary. Calibration's probes of each kind include one with a base, so
with MSVC, on x64 and arm64, those kinds are unsettled wherever the two
differ (152 of 228 probes), and Replay binds such a result at its first use.
With GCC, Clang, AppleClang and MinGW, the two never differed.

**Dotted names.** A dotted name's member, a private one too, is reached
through a pointer to the member taken in an explicit template
instantiation, which access checking doesn't apply to.

**Values.** A value written in a recording (see [Values](#values)) becomes
a C++ value the way the same code would make it. The generated header holds
that code, so the compiler makes every choice, as it does in the program:

- **A plain value** converts as the same literal would when passed as that
  argument or returned from that function: a string as a string literal,
  an integer as an integer literal, a number with a fraction as a `double`
  literal, `true` and `false` as `bool`, and `null` as `nullptr`; a
  character, though, is written with its type (see below). An array is a
  braced list, as in `f({"started", 7})`, and an object a braced list of
  key-value pairs, as a `std::map` is initialised. A conversion the program
  couldn't make, because there's none or it's ambiguous, is an ERROR, as is
  anything else the generated header can't compile. So an empty
  `std::optional`, which `nullptr` doesn't convert to, is written
  `{"symbol": "std::nullopt"}`.
- **A value of its type,** `{"type": "T", "value": ...}` or
  `{"type": "T", "pargs": [...]}`, is `T{...}` or `T(...)`, so it can use an
  explicit constructor.
- **A character,** of type `char`, `wchar_t`, `char8_t`, `char16_t` or
  `char32_t`, is written only with its type,
  `{"type": "char", "value": "a"}`, its `value` the one character or its
  code, as in `{"type": "char32_t", "value": 233}`. A bare string or number
  where a character goes is an ERROR, since a reader could take it for text
  or a number. The character must fit in the type: a `char` or `char8_t`
  holds a UTF-8 code unit, so only an ASCII character; a code, made as
  `T{...}`, is an ERROR where it doesn't fit. `signed char` and
  `unsigned char` are integers, written as numbers. In a constructor's
  `pargs`, whose parameter types Replay doesn't know, a bare number still
  converts as the program would convert it.
- **Checking:** the expected value is made the same way and compared with
  the actual one by the type's `operator==`, or by the call in `compare`;
  NaN and `epsilon` compare as under [Values](#values). A `const char*` is a
  pointer like any other, compared by address unless `compare` says how. A
  type without `operator==` can't be checked without `compare`, and the
  recording is an ERROR.
- **Playing back:** a played-back result and out parameters' values are
  made the same way. A string that a played-back `const char*` or
  `std::string_view` refers to is kept by Replay until the end of the run.
- **Failure reports** show the actual value as JSON where Replay can write
  it, for numbers, `std::string`, `std::string_view` and standard
  containers of them, a character as a recording writes it,
  `{"type": "char", "value": "b"}`, and otherwise its type's full name, as
  the compiler spells it. A pointer, raw or smart, is named by its own type,
  such as `const char*` or
  `std::unique_ptr<Connection, std::default_delete<Connection>>`. Replay
  doesn't read what a `const char*` points to, since it may not be a
  NUL-terminated string.
- **A real exception** can be of any type. Replay catches each exception
  type the recording names; an exception of any other type is unexpected.
  `msg` is compared with `what()`, so a recording gives `msg` only for a
  type that has it.
- **The types** come from the code's own declarations, through the
  generated header's entries and the recording's `imports`, so Replay needs
  no reflection and no conversion code written for testing.

**Constructions in `calls`.** In the code under test, `new T(...)` is a
different call from a plain construction, such as a local, a member or a
base: it's named `new T::T(<params>)`, the plain one `T::T(<params>)`.
Both reach the same constructor symbol, so Replay also hooks every
`operator new` and pairs the calls. A constructor call is a `new` when:

1. its `this` is a pointer an `operator new` returned that nothing has been
   constructed into yet;
2. it was entered with the same stack pointer as that `operator new`, so
   both were called from the same frame; and
3. the call instruction before its return address calls the constructor,
   directly or through an import stub (PLT, import table, Mach-O stub),
   not through a function that jumps to it.

Rule 2 is needed because a member at offset 0, or a base, gets the pointer
of the `new` that allocated its enclosing object; rule 3 because a
constructor reached through a tail call is entered from the frame of the
function that jumped to it. The call instruction that called `operator new`
says which one it was, and so the kind: `new`, `new[]`, nothrow, aligned
or the class's own. A nothrow, aligned or class-specific `new` is named like
a plain one, `new T::T(<params>)`, since its constructor call and its
ownership are the same. A `new[]` is named `new[] T::T(<params>)`, with one
record per element, in order, since it's freed with `delete[]`; a later
element is matched by its address in that allocation. A hooked constructor
called by a hooked constructor of the same type on the same object, as when
Clang on macOS builds the complete-object constructor as a call to the
base-object one, is one construction. Tested with frida-gum for MSVC, MinGW GCC and Clang, GCC and
Clang on Linux, and AppleClang and GCC on macOS (see
[Telling a `new` Expression From a Plain Construction](REPLAY_testing.md#telling-a-new-expression-from-a-plain-construction)).

Placement new isn't told apart: Replay doesn't count the standard placement
`operator new` as an allocation, so a placement construction is a plain
`T::T(<params>)` on every compiler, as it already is with Clang, which never
calls it.

**The not-implemented signal.** A C++ skeleton calls
`replay_not_implemented()`, a function marked `[[noreturn]]`, instead of
throwing: an exception can't leave a `noexcept` function (the program
terminates), and some builds have exceptions turned off. Without a harness,
the call aborts with a message. `replay_not_implemented()` and the handler
pointer it calls come from Replay's header. On Windows, each DLL that
includes the header has its own copy of the pointer, so the harness sets it
in every module that has one, found by symbol. Under Replay, the call goes to
the harness's handler, which jumps back to the last place its own thread
marked. A thread with no hook running on it, such as one the code under test
started, has no mark: the signal raised there is the run's FAIL
`not_implemented`, as when it comes back to the harness's own mark. Every
place is marked with `setjmp`, and the jump back is the one calibration
chose for the view: `longjmp`, or on Windows `RtlRestoreContext` with a
`STATUS_LONGJUMP` record:

- Each hook marks its place, then calls the real function. A skeleton's
  signal jumps back to the innermost hook, which plays the call back; a
  written function returns normally and its result is checked.
- A signal with no hook between it and the harness jumps back to the
  harness's own mark: unimplemented at the surface.
- The handler gets the call's return address, from which Replay names the
  function that raised the signal. Because `replay_not_implemented()` is
  `[[noreturn]]`, a compiler can make its call the function's last
  instruction, so that the return address is the next function's first byte.
  Replay therefore looks up the byte before it, which lies inside the call
  itself, as it does for any calling frame.
- Before each mark, the harness or hook saves frida-gum's invocation
  state with `gum_interceptor_save`, and after catching a signal restores
  it with `gum_interceptor_restore`. A signal that passed other hooks on its
  way skipped their bookkeeping; without the restore, frida-gum treats later
  calls to them as recursion and stops calling the hooks.
- An exception a hooked call throws, for real or played back, goes on to the
  code under test, which may catch it or let it through to the record's
  call. frida-gum traps a replaced function's return: as the call arrives,
  it puts its own trampoline's address in place of the return address, and
  the trampoline drops the hook's invocation entry as the hook returns. An
  exception skips the trampoline. The entry left behind makes frida-gum take
  the next call to the same function for the hook calling the original, and
  pass it by; and on Linux x86-64, libgcc's unwinder reads the caller's
  rules at the trampoline's address, which lies outside the caller, and
  can't go past it, so the exception ends in `std::terminate` unless the
  caller catches it (frida-gum's unwind broker translates the address only
  where the caller is looked up and where the personality routine reads
  it). So before an exception leaves a hook, the hook puts the return
  address back, where the call put it on x86-64 or where the hook saved the
  link register on arm64, and drops its entry, as the trampoline would have.
  frida-gum traps the return of a function it watches with a listener the
  same way, so what Replay hooks to tell a `new` from a plain construction,
  every `operator new` and, with MSVC, its runtime's vector constructor
  iterator, which constructs a default-initialised `new[]`'s elements, is
  replaced too, with a frame of its own to do this in when an allocation or
  an element's constructor throws. Their parameters are integers and
  pointers, so the replacement passes them on as it got them; one with more
  than four, or five for an iterator, is still watched by a listener.
- The jump skips the destructors of the frames it leaves, which is safe
  because a skeleton has no locals. MSVC's `longjmp` doesn't skip them:
  Microsoft documents that it "uses the same stack-unwinding semantics as
  exception-handling code", and whether that runs a destructor depends on
  the exception model and on `noexcept`. It calls `RtlUnwind` to the frame
  its jump buffer names. On x64 it skips the unwind when the buffer's
  `Frame` is zero and no CET shadow stack is active; on arm64 it never
  skips it, and a zero `Frame` asks for an exit unwind, which runs past
  `setjmp`'s frame and crashes the process. So on Windows Replay jumps with
  `RtlRestoreContext`, given a `STATUS_LONGJUMP` exception record pointing
  at the jump buffer: as Microsoft's page for it says, it then copies the
  state `setjmp` saved into the context before restoring it, without
  unwinding. The program counter and stack pointer come back with that
  state; Replay sets only the return register, which no jump buffer holds,
  so that `setjmp` returns 1. This works on x64 and arm64, with MSVC and
  MinGW alike, whose `setjmp` writes the same jump buffer. Calibration
  checks the way back on each toolchain, and would fall back to `longjmp`
  only where `RtlRestoreContext` failed and `longjmp` ran no destructor.
- A hook passes a by-value argument on as it came, making no copy, as
  calibration measured classes of its kind and size to come. On the
  toolchains tested, a class whose copy or move constructor or destructor
  isn't trivial comes by address, and the hook passes on a reference to the
  caller's own copy, with two exceptions, where the class comes in registers
  and the hook passes its bytes on. With MSVC, a class whose copy and move
  constructors are trivial comes so even with a destructor of its own, at 1,
  2, 4 or 8 bytes on x64 and at any size up to 16 bytes on arm64. With
  AppleClang 17 on macOS arm64, a class of up to 16 bytes with a move
  constructor of its own, and so no copy constructor, comes so when its
  destructor is trivial, as Clang's pre-C++11 rule, which ignores move
  operations, would pass it; upstream Clang and GCC pass it by address on
  the same target. None of the classes with a destructor of its own came in
  floating-point registers on any toolchain tested, not even one whose
  members are all floats, doubles, long doubles or vectors: on arm64, MSVC
  passes such a class as its bytes in integer registers, as Microsoft's
  ARM64 rules say a class with a destructor of its own isn't a
  homogeneous floating-point aggregate, and the Itanium ABIs pass it by
  address, as any class whose destructor isn't trivial. When the hook
  plays the call back in an ABI where the function called destroys its
  by-value arguments (MSVC's, as calibration measures), it destroys the
  argument itself.

Tested with frida-gum for MSVC, MinGW GCC and Clang, GCC and Clang on Linux,
and AppleClang and GCC on macOS, each with and without exceptions (see
[Signalling Not Implemented Without Exceptions](REPLAY_testing.md#signalling-not-implemented-without-exceptions));
MSVC's register-passed arguments and its unwinding `longjmp` in
[MSVC: Small By-Value Arguments, and When `longjmp` Unwinds](REPLAY_testing.md#msvc-small-by-value-arguments-and-when-longjmp-unwinds);
a result's hidden pointer with MSVC on arm64 in
[Shelf and Maker: the Current Design, Stage 3e](REPLAY_testing.md#shelf-and-maker-the-current-design-stage-3e);
the calibration of all of these on eight toolchains in
[Calibration and the Self-Check: the Current Design, Stage 3f](REPLAY_testing.md#calibration-and-the-self-check-the-current-design-stage-3f);
and why MSVC's `longjmp` unwinds, and the jump with a `STATUS_LONGJUMP`
record, on Windows on x64 and arm64, with MSVC and MinGW, in
[The Signal's Jump on Windows](REPLAY_testing.md#the-signals-jump-on-windows-msvcs-longjmp-and-a-status_longjump-record).

**Why optimisation is off.** In the same tests, an optimised build broke
interception in four ways:

- A function shorter than frida-gum's patch, 5 bytes on x86-64, such as a
  3-byte constructor or getter, can't be hooked as it is.
- GCC's `-fipa-ra` lets a caller rely on which registers the callee really
  uses, so a replacement corrupts the caller.
- A tail call hides which frame made a call.
- Calls to a function the compiler can prove has no side effects are
  merged, so the code makes fewer calls than its source.

With optimisation and inlining off, none of these happen.

**The code under test is linked into the test program.** The implementation
view builds the code under test into the test program, as object files or a
static library, never as a shared library (a DLL, `.so` or `.dylib`).
Replay finds constructors and `operator new` by name in the executable's
own symbol table, apart from the C++ runtime's global `operator new`, which
it finds among its DLL's exports; it names the functions in failure reports
from the executable; and on Windows each module with Replay's header has
its own copy of the signal's handler pointer. So a function defined in a
shared library, such as a third-party or system library's, can't be named
in `calls`. A project that ships its code as a shared library loses nothing:
the view's build compiles the same sources, with its own flags.

A shared library would build no faster where it matters most, in CI, whose
builds start clean: there it was 14% slower with MSVC and GCC and no
different with AppleClang. Only a rebuild after a change gains, since one
library relinks instead of every program built on the code: seconds across
many recordings, and under two seconds for one (see
[The Code Under Test as a Shared Library: Build Time](REPLAY_testing.md#the-code-under-test-as-a-shared-library-build-time)).
Running Replay on such a build would need, untried: each hook installed on
the function in the library that defines it, not on an import stub a test
program's address may lead to; on Windows, the signal's handler pointer set
in every module; with MSVC's static C runtime, which frida-gum's devkit
uses, `operator new` hooked in every module, and objects allocated in one
module and freed in another kept from crossing heaps, or a build with the
DLL runtime.

**MinGW.** Replay works with MinGW's GCC and Clang, in both views. Two
things differ from MSVC:

- Replay names functions from the executable's own COFF symbol table,
  which GNU ld keeps, and lld when it writes no PDB. DbgHelp finds GCC's
  functions only through CodeView, which GCC 15 and 16 can't write for code
  using an enum with no enumerators, such as an aligned `new`'s
  `std::align_val_t`.
- frida-gum's devkit is built with MSVC. A MinGW program can't link it
  with GNU ld, which can't use the library's own copies of UCRT's inline
  `printf` and its relatives, nor against MINGW64's `msvcrt.dll`, which
  lacks functions of UCRT's that the library calls. Built against UCRT
  (MSYS2's UCRT64 or CLANG64) and linked by lld, it can, with three link
  options for MSVC's runtime names (tested in
  [Stage 3e: the Files](REPLAY_testing.md#stage-3e-the-files)). That route
  isn't used yet: Replay calls frida-gum's C functions through a DLL built
  from the devkit with MSVC, so building the implementation view with MinGW
  needs MSVC too.

MinGW uses the Itanium C++ ABI with Windows' x64 calling convention. A
class comes back through a hidden pointer unless it's trivial for calls and
of 1, 2, 4 or 8 bytes, from a member function too, and that pointer comes
before `this`. By-value arguments follow the Itanium rules, and the global
`operator new` is the C++ runtime DLL's. Tested with MSYS2's GCC 15.2 and
Clang 22.1.2 locally, and GCC 16.2 and Clang 23.1.8 in CI (see
[MinGW: the Proof in Both Views](REPLAY_testing.md#mingw-the-proof-in-both-views)).

## Behavioural boundaries

- Replay never snapshots, injects or writes private implementation state,
  and reads it only for the members an implementation view names. A
  harness is responsible for external test setup.
- Replay is dumb playback: it checks each call's inputs and supplies its
  recorded outputs, the result or exception and the values of out and
  in/out parameters (see [Arguments](#arguments)). It assumes
  the system, local or global, is in the state the recording implies, and
  creates none of it. When real code replaces the playback, the objects
  must actually be in that state.
- A played-back call never calls the functions or callable objects it was
  given: it only returns. So, as with state, a function that relies on a
  dependency calling it back is written after that dependency. The same
  holds for a callback one call registers and a later one calls.
- Replay matches calls in one order, as if on one thread, each inside the
  call that made it. So concurrent code, including a callback called on
  another thread, is supported only where the order of the calls a
  recording names is deterministic, as when the code under test waits for
  the other thread before going on; otherwise it's unsupported. In that
  case the calls made on the other thread are matched and played back as on
  the code under test's own; the not-implemented signal raised there with
  no hook to come back to is a FAIL `not_implemented`; and a failure there
  is the run's, the first one kept, though it ends only that thread (tested
  with a joined thread, `std::async` or a thread pool, and a callback, in
  [Worker on Threads: the Current Design, Stage 3g](REPLAY_testing.md#worker-on-threads-the-current-design-stage-3g)).
- Replay keeps each object the harness constructs until the end of the run
  and never copies or moves it elsewhere; it copies or moves *from* one only
  into a parameter, where a top-level record says `copied` or `moved`
  (in C++, see [C++ objects and constructors](#c-objects-and-constructors)).
- Fixed recordings require stable call sequences; type-only expectations
  can check nondeterministic values without asserting exact values.

## Open questions

- Recording (deferred): `record()`, `save()`, and generating contracts
  from a run.
- MinGW without MSVC: building frida-gum's DLL needs MSVC. Two routes avoid
  it: linking the devkit directly, which works with UCRT and lld (see
  [C++ objects and constructors](#c-objects-and-constructors)), and building
  frida-gum from source with MinGW, as Frida's own CI does by
  cross-compiling from Linux, which would suit any MinGW toolchain and isn't
  tried yet.
- JavaScript, after Python and C++: `#private` fields need a temporary
  rename in the test build.
- The type of a real C++ result, a tightening for later: `type` on a real
  result is left to the compiler, which can't see a pointer or reference to
  a derived class. With RTTI on, Replay could check a polymorphic result's
  dynamic type with `typeid`, and a form such as `dtype` could accept any
  class derived from the one named.
- Many recordings at once, in build systems other than CMake: the protocol
  builds and runs one recording's view at a time, so a C++ project with many
  recordings would compile the same code, and Replay's engine, once for
  each. Replay's CMake module (see [Build and run protocol](#build-and-run-protocol))
  adds every recording to the project's own build instead: the code and
  engine are compiled once per view, each recording only its runner, and
  the build tool runs them in parallel. The proof's slowest CI job went
  from about 25 minutes, with the cases run four at a time, to about 11 that
  way (2026-12-30). Any build tool with a dependency graph and parallel jobs
  could do the same (Make, Meson, Bazel), with a module of its own; they'll
  be considered as the work goes on. A language with nothing to compile,
  such as Python, needs no build system: its recordings can simply run in
  parallel.
