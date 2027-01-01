// Replay's C++ harness interface: what the generated header (replay_gen.py)
// and the fixed runner (runner.cpp) use.  Test-only; code under test never
// includes it.
//
// The generated header builds a SymbolMap: one Entry per function the
// recording names, made from a pointer to member (methods) or from the class
// and parameter types (constructors, which have no address), and one
// MemberEntry per dotted name.  Every value the recording writes has a
// ValueEntry, keyed by where it is in the recording, holding the code that
// makes it as the program would (a function returning the value, compiled
// from the JSON as a C++ literal, a braced list or a construction) and, where
// it's checked, the code that compares it with operator== (REPLAY.md "C++
// objects and constructors", Values).  Every exception the recording names
// has an ExceptionEntry, with generated code to throw it and to catch that
// type.  In the implementation view (REPLAY_INTERCEPT), an Entry also carries
// a hook: a member function of a Hook class, whose `this` is really the
// hooked object, so it has the original's calling convention on every ABI.  A
// type copied or moved into a name gets hooks on its copy and move assignment
// operators.

#pragma once

#include <Replay.hpp>

#include <array>
#include <cmath>
#include <csetjmp>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <exception>
#include <functional>
#include <initializer_list>
#include <limits>
#include <map>
#include <memory>
#include <new>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <thread>
#include <tuple>
#include <type_traits>
#include <typeinfo>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#include "json.h"
#include "replay_abi.hpp"
#include "replay_jump.hpp"

// The parts, in the order each relies on the ones before (the generated code
// includes this header only).
#include "replay_calibrated.hpp"
#include "replay_core.hpp"
#include "replay_literals.hpp"
#include "replay_writer.hpp"
#include "replay_bound.hpp"
#include "replay_entries.hpp"
#include "replay_signatures.hpp"
#include "replay_objects.hpp"
#include "replay_engine.hpp"
#include "replay_harness_objects.hpp"
#include "replay_symbol_map.hpp"
#include "replay_fact_checks.hpp"
#include "replay_hooks.hpp"

/** Runs the whole test (REPLAY.md "Build and run protocol"); result() is the exit status. */
class Replay {
 public:
  Replay(std::function<void()> setup, std::function<void()> teardown, const replay::SymbolMap& map);
  int result() const { return status_; }

 private:
  int status_ = 2;
};
