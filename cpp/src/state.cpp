/**
 * @file state.cpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief The engine's state: the recording, its lookups, marks and keeps.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `engine::st`, `engine::full_id`, `engine::path_of`, `engine::value_at`
 *
 *   The run's state, a function's identifier, a value's place and its entry.
 *
 * - `push_env`, `pop_env`, `save_gum`, `restore_gum`
 *
 *   Marks the signal comes back to.
 *
 * - `Internal`, `keep`, `passing`
 *
 *   Replay's own calls, and what it keeps to the run's end.
 */

#include <cstdlib>
#include <stdexcept>
#include <string>
#include <thread>

#include "engine_state.h"

#ifdef REPLAY_INTERCEPT
#include "frida-gum.h"
#endif

namespace replay::engine {

/** The run's one State. */
State& st() {
  static State s;
  return s;
}

/** Environment variable `name`; throws if it isn't set. */
std::string env(const char* name) {
  const char* v = std::getenv(name);
  if (!v) throw std::runtime_error(std::string(name) + " is not set");
  return v;
}

/** A function's full identifier: its entry in the recording's `symbol-table`, or `fn` itself. */
std::string full_id(const std::string& fn) {
  auto it = st().table.find(fn);
  return it == st().table.end() ? fn : it->second;
}

/** Where a value is in the recording: record `top`, or its matched call `call`. */
std::string path_of(int top, int call) {
  return "r" + std::to_string(top) + (call < 0 ? "" : "c" + std::to_string(call));
}

/** The path of item `index` of kind `what` (".a", ".o" or "k") at `base`, such as "r3c1.a2". */
std::string at(const std::string& base, const char* what, size_t index) { return base + what + std::to_string(index); }

/** Removes every `note`: free text Replay ignores (REPLAY.md "JSONL recording format"). */
void strip_notes(Json& j) {
  if (j.kind == Json::Object) {
    j.o.erase("note");
    for (auto& kv : j.o) strip_notes(kv.second);
  } else if (j.kind == Json::Array) {
    for (Json& e : j.a) strip_notes(e);
  }
}

/**
 * Whether a form is a value the generated code makes or checks, as
 * replay_gen.py decides: a plain JSON value (null is `nullptr`), a typed
 * form with a value, an `epsilon` or `compare` form, or a `symbol`.
 */
bool value_form(const Json& form) {
  if (form.kind != Json::Object) return true;  // a literal, null among them, or an array
  for (const char* key : {"set", "get", "copied", "moved", "fn", "obj"})
    if (form.has(key)) return false;
  if (form.has("type") || form.has("epsilon"))
    return form.has("value") || form.has("expected") || form.has("pargs");
  return true;  // an object: key-value pairs
}

/**
 * A set form that also writes the value it must have, in `expected`. (A set
 * with `pargs` or `value` instead builds a played-back object.)
 */
bool set_with_value(const Json& form) {
  return form.kind == Json::Object && form.has("set") && form.has("expected");
}

/** The generated map's value at `path`; ERROR unknown_name if it has none. */
const ValueEntry* value_at(const std::string& path) {
  auto it = st().values.find(path);
  if (it == st().values.end())
    fail_error("unknown_name", path + ": the generated map has no value here; rebuild after changing the recording");
  return it->second;
}

/** The generated map's entry for function `fn`; ERROR unknown_name if it has none. */
const Entry& entry_for(const std::string& fn) {
  auto it = st().entries.find(full_id(fn));
  if (it == st().entries.end())
    fail_error("unknown_name", fn + " (" + full_id(fn) + ") isn't in the generated map; rebuild after changing the recording");
  return *it->second;
}

/** The generated map's exception at `path`; ERROR unknown_name if it has none. */
const ExceptionEntry& exception_at(const std::string& path) {
  auto it = st().exceptions.find(path);
  if (it == st().exceptions.end())
    fail_error("unknown_name", path + ": the generated map has no exception here; rebuild after changing the recording");
  return *it->second;
}

}  // namespace replay::engine

namespace replay {

using namespace engine;

void push_env(Env* e) {
  e->thread = std::this_thread::get_id();
  st().envs.push_back(e);
}

void pop_env() { st().envs.pop_back(); }

#ifdef REPLAY_INTERCEPT
void save_gum(Env* e) { gum_interceptor_save(&e->gum_state); }
void restore_gum(Env* e) { gum_interceptor_restore(&e->gum_state); }
#else
void save_gum(Env*) {}
void restore_gum(Env*) {}
std::string install_hooks(const SymbolMap&) { return ""; }
Json caller_frames() { return Json::array(); }
#endif

bool passing() {
  const State& s = st();
  return s.depth > 0 || s.top < 0 || s.in_init;
}

Internal::Internal() : previous_(st().in_init) { st().in_init = true; }

Internal::~Internal() { st().in_init = previous_; }

void keep(std::unique_ptr<SlotBase> slot) { st().kept.push_back(std::move(slot)); }

}  // namespace replay
