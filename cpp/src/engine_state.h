/**
 * @file engine_state.h
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief The engine's state, and the helpers its files share.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * Internal to engine.cpp, state.cpp, names.cpp, failures.cpp, matching.cpp
 * and playback.cpp, in replay::engine; each helper is declared under the
 * file that defines it.
 *
 * ## Overview
 *
 * - `engine::State`, `engine::Name`, `engine::Pending`
 *
 *   The run's state, a bound name, and a copy or move not yet seen.
 *
 * - `engine::kImplementation`
 *
 *   Whether this is the implementation view.
 *
 * - `engine::own_comparison`
 *
 *   One of Replay's own comparisons, which may call the code.
 */

#pragma once

#include <cstddef>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "replay_internal.h"

namespace replay {

/** names.cpp: whether `self` is the copy a top-level {"copied": name} argument made. */
bool copy_of(const std::string& name, const void* self);

namespace engine {

/** Whether this is the implementation view (built with REPLAY_INTERCEPT). */
#ifdef REPLAY_INTERCEPT
const bool kImplementation = true;
#else
const bool kImplementation = false;
#endif

/** What a name the recording binds stands for: an object or a value. */
struct Name {
  bool object = false;
  const void* ptr = nullptr;  // an object
  bool first_use = false;     // an object returned in registers: bound to the receiver of the first call on it
  std::shared_ptr<const TypedValue> value;  // a value
  std::string cls;            // the object's class, for its dotted names
};

/** A result copied or moved into a name, waiting for the assignment that does it. */
struct Pending {
  bool active = false;
  bool move = false;
  std::string name;
  const void* target = nullptr;
  const void* source = nullptr;  // known when the call returned a reference
  const Json* form = nullptr;    // the result form, for its checks
  int call = -1;
  bool real = false;             // checks run only on a real call's result
  std::string path;              // where the result is, for its checks' values
};

/** The run's state: the recording, its lookups, the names and the running record. */
struct State {
  Json config;
  std::vector<Json> records;
  std::map<std::string, std::string> table;  // symbol-table name -> full identifier
  std::map<std::string, const Entry*> entries;
  std::map<std::string, const ValueEntry*> values;
  std::map<std::string, const ExceptionEntry*> exceptions;
  const SymbolMap* map = nullptr;
  std::map<std::string, Name> names;
  std::vector<std::unique_ptr<SlotBase>> kept;
  std::vector<Env*> envs;
  int depth = 0;  // > 0 while an intercepted function's own code runs
  int top = -1;   // the running top-level record
  int check = -1; // the running check call, for a failure in it
  int compare = -1;  // the call of a compare list a value failed, for the report
  std::vector<const Json*> expected;
  size_t cursor = 0;
  int result_call = -1;
  std::shared_ptr<const TypedValue> result_value;  // what the result written as a call returned
  Json result_json;
  std::vector<std::pair<std::string, std::string>> members;  // dotted names bound in this record, and how
  Pending pending;
  std::map<const void*, std::pair<bool, const void*>> constructions;  // copy/move constructed: target -> (move, source)
  long long verified = 0, played_back = 0, real_calls = 0;
  long long confirmed = 0, checks_run = 0, checks_skipped = 0;
  void* signal_where = nullptr;
  std::function<void()> teardown;
  bool in_init = false;  // Replay's own calls (init, checks, building): hooks pass them through
  // The top-level call Replay is making, while it runs: its function's hook,
  // if it has one, passes that one call through, since it isn't the code
  // under test's, and the calls made inside it are matched as usual. A
  // constructor can reach two hooks for one construction: on macOS Clang
  // doesn't make the complete-object constructor (Itanium's C1) an alias of
  // the base-object one (C2) but calls it, so a constructor hook on the same
  // object passes too.
  const char* own_call = nullptr;
  bool own_seen = false;          // its hook has passed it through
  const void* own_self = nullptr; // the object it was called on, or is building
  // The copies a top-level {"copied": name} argument made, by name: the code
  // under test calls its copy, which the recording lists under the name.
  std::map<std::string, const void*> copy_aliases;
};

// state.cpp
State& st();
std::string env(const char* name);
std::string full_id(const std::string& fn);
std::string path_of(int top, int call);
std::string at(const std::string& base, const char* what, size_t index);
void strip_notes(Json& j);
bool value_form(const Json& form);
bool set_with_value(const Json& form);
const ValueEntry* value_at(const std::string& path);
const Entry& entry_for(const std::string& fn);
const ExceptionEntry& exception_at(const std::string& path);

// names.cpp
Name& lookup(const std::string& name);
void bind_value(const std::string& name, std::shared_ptr<const TypedValue> value);
std::shared_ptr<const TypedValue> recorded_value(const std::string& path);
void bind_object(const std::string& name, const void* ptr, const std::string& cls);
bool bound_equals(const Name& n, const void* addr, const std::type_info* type, const Json& json);
void bind_returned(const std::string& name, const void* slot);
[[noreturn]] void unconfirmed();
void transfer(const CallState& call, const Json& form, const void* object, bool reference, bool trivial, bool real);

// failures.cpp
long long expected_interactions();
Json counts(const char* status);
void write(const Json& result);
[[noreturn]] void fail(const std::string& reason, const std::string& message, const Json& call,
                       const Json* expected, const Json* actual, const Json& frames);
[[noreturn]] void not_implemented_failure(void* where);
Json label(int index);
Json result_json(const Ret& r);

// matching.cpp
bool value_equals(const std::string& path, const void* addr);
void self_check(const ValueEntry& e);
Args call_args(const Json& forms, const std::string& base);
void run_checks(const Json& form, const void* subject, const std::string& name, const Json& call,
                const std::string& base);
void check_result(const Json* form, const Ret& actual, const Json& call, const std::string& base);
const Json* out_form_at(const Json& rec, std::size_t index);
void check_out(const Json& form, std::size_t index, const View& actual, const Json& call, const Json& frames,
               const std::string& base);
void check_exception(const Json& rec, const std::string& path, std::exception_ptr e, const Json& call,
                     const Json& frames);

// playback.cpp
void on_signal(void* where);

// engine.cpp
std::string run_teardown();
void bind_recorded_names(const Json& rec, int index);
void run_record(int index);
void check_names(const Json& rec);

/**
 * Runs one of Replay's own comparisons, which may call the code. A comparator
 * can't be played back, since nothing records its answer, so one that raises
 * the not-implemented signal is a FAIL, as at the surface (REPLAY.md "Values").
 */
template <class F>
bool own_comparison(F&& compare) {
  State& s = st();
  s.compare = -1;
  bool previous = s.in_init;
  s.in_init = true;  // a hooked comparator goes straight to the real code
  bool same = false;
  Env env;
  save_gum(&env);
  push_env(&env);
  if (REPLAY_SETJMP(env) == 0) {
    same = compare();
    pop_env();
    s.in_init = previous;
    return same;
  }
  pop_env();
  restore_gum(&env);
  s.in_init = previous;
  not_implemented_failure(s.signal_where);
}

}  // namespace engine
}  // namespace replay
