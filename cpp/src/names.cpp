/**
 * @file names.cpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Names a recording binds, and copies and moves into them.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `engine::lookup`, `engine::bind_value`, `engine::bind_object`
 *
 *   A name, and binding one.
 *
 * - `engine::transfer`, `assigned`, `constructed`
 *
 *   A copy or move into a name, seen happening.
 *
 * - `bound_address`, `copy_of`
 *
 *   A name inside a value; the copy a `copied` argument made.
 */

#include <string>

#include "engine_state.h"

namespace replay::engine {

/** What `name` is bound to; ERROR invalid_recording if it isn't bound yet. */
Name& lookup(const std::string& name) {
  auto it = st().names.find(name);
  if (it == st().names.end()) fail_error("invalid_recording", name + " is used before it is bound");
  return it->second;
}

/** Binds `name` to a value, replacing what it was bound to. */
void bind_value(const std::string& name, std::shared_ptr<const TypedValue> value) {
  Name n;
  n.value = std::move(value);
  st().names[name] = n;
}

/**
 * The value a name stands for when its `set` has an exact `expected` at
 * `path`: the recorded one, which equals the value returned, so nothing of
 * the run's is copied (REPLAY.md "Names"). Null otherwise, as for a value a
 * `compare` or `epsilon` checks, where the name is the run's own value.
 */
std::shared_ptr<const TypedValue> recorded_value(const std::string& path) {
  auto it = st().values.find(path);
  if (it == st().values.end() || !it->second->recorded) return nullptr;
  return it->second->recorded();
}

/** Binds `name` to the object at `ptr`, of class `cls` (for its dotted names), replacing what it was bound to. */
void bind_object(const std::string& name, const void* ptr, const std::string& cls) {
  Name n;
  n.object = true;
  n.ptr = ptr;
  n.cls = cls;
  st().names[name] = n;
}

/** Whether a bound value equals an actual one: by the type's equality, or failing that by their JSON. */
bool bound_equals(const Name& n, const void* addr, const std::type_info* type, const Json& json) {
  if (!n.value) return false;
  if (n.value->equal && addr && type && *type == *n.value->type)
    return n.value->equal(n.value->data.get(), addr);
  return n.value->json == json;
}

/** Binds a name to an object a hooked call returned by value: the caller's object, or at its first use. */
void bind_returned(const std::string& name, const void* slot) {
  if (slot) {
    bind_object(name, slot, "");
  } else {
    Name n;  // returned in registers: no address names it (REPLAY.md "C++ objects and constructors")
    n.object = true;
    n.first_use = true;
    st().names[name] = n;
  }
  if (name.find('.') != std::string::npos) st().members.push_back({name, "the call returned"});
}

/** FAIL copy_mismatch or move_mismatch: the copy or move into a name that's pending never happened. */
[[noreturn]] void unconfirmed() {
  State& s = st();
  Pending p = s.pending;
  s.pending.active = false;
  Json want = Json::object();
  want.set(p.move ? "moved" : "copied", p.name);
  fail(p.move ? "move_mismatch" : "copy_mismatch",
       p.name + " was never " + (p.move ? "moved" : "copied") + " into from what the call returned", label(p.call), &want,
       nullptr, Json::array());
}

/** A result copied or moved into a name (REPLAY.md "Names"): wait for the assignment that does it. */
void transfer(const CallState& call, const Json& form, const void* object, bool reference, bool trivial, bool real) {
  State& s = st();
  bool move = form.has("moved");
  std::string name = form[move ? "moved" : "copied"].s;
  const Name& target = lookup(name);
  if (!target.object) fail_error("invalid_recording", name + " isn't an object, so nothing can be copied or moved into it");
  std::string path = path_of(s.top, call.index);
  if (trivial) {
    // Copied byte for byte, with no call to hook: the target ends up an
    // identical copy, so the checks run now, on the returned object.
    if (real) run_checks(form, object, name, label(call.index), path);
    return;
  }
  if (s.pending.active) unconfirmed();
  s.pending = Pending{true, move, name, target.ptr, reference ? object : nullptr, &form, call.index, real, path};
}

}  // namespace replay::engine

namespace replay {

using namespace engine;

const void* bound_address(const char* name, const std::type_info& type) {
  const Name& n = lookup(name);
  if (n.object) {
    if (!n.ptr) fail_error("invalid_recording", std::string(name) + " is used inside a value before its first use binds it");
    return n.ptr;  // an object: its class isn't kept, so the code's own type is trusted
  }
  if (!n.value || !n.value->data)
    fail_error("invalid_recording", std::string(name) + " is bound to a value Replay keeps no copy of, so it can't be "
                                                       "used inside a value");
  if (*n.value->type != type)
    fail_error("invalid_recording", std::string(name) + " is a " + type_name(*n.value->type) + ", not a " +
                                        type_name(type));
  return n.value->data.get();
}

/**
 * Whether `self` stands for `name` as the copy a top-level {"copied": name}
 * argument made, which the code under test calls in its place (REPLAY.md
 * "Names"). The copy's address isn't known before its first call, since a
 * type copied byte for byte has no constructor to hook, so the receiver of
 * the first call listed under the name is bound to it for the record.
 */
bool copy_of(const std::string& name, const void* self) {
  State& s = st();
  bool copied = false;
  for (const Json& a : s.records[static_cast<size_t>(s.top)]["pargs"].a)
    copied = copied || (a.kind == Json::Object && a.has("copied") && a["copied"].s == name);
  if (!copied) return false;
  auto it = s.copy_aliases.find(name);
  if (it != s.copy_aliases.end()) return it->second == self;
  s.copy_aliases[name] = self;
  return true;
}

void constructed(bool move, const void* target, const void* source) {
  State& s = st();
  if (s.in_init || s.depth > 0 || s.top < 0) return;  // only the code under test's own, at its level
  s.constructions[target] = {move, source};
}

void assigned(bool move, const void* target, const void* source) {
  State& s = st();
  if (s.in_init || !s.pending.active || target != s.pending.target) return;
  Pending p = s.pending;
  s.pending.active = false;
  bool other_source = p.source && source != p.source;
  if (move != p.move || other_source) {
    Json want = Json::object();
    want.set(p.move ? "moved" : "copied", p.name);
    Json actual = Json::object();
    actual.set("assignment", move ? "move" : "copy").set("from_returned_object", Json::boolean(!other_source));
    fail(p.move ? "move_mismatch" : "copy_mismatch",
         p.name + " was " + (move ? "moved" : "copied") + " into" + (other_source ? " from another object" : "") +
             ", but the recording declares a " + (p.move ? "move" : "copy") + " of what the call returned",
         label(p.call), &want, &actual, caller_frames());
  }
  ++s.confirmed;
  if (p.real) run_checks(*p.form, target, p.name, label(p.call), p.path);
}

}  // namespace replay
