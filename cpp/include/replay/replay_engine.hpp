/**
 * @file replay_engine.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief The engine's functions, which hooks and the map call.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `Env`, `REPLAY_SETJMP`
 *
 *   A place the not-implemented signal comes back to.
 *
 * - `CallState`, `begin_call`, `end_real`, `end_played_back`
 *
 *   A hooked call, matched, run and checked.
 *
 * - `enter_hook`, `leave_hook`
 *
 *   A hook an exception leaves.
 *
 * - `played_value`, `played_object`, `out_real`, `out_played`
 *
 *   A played-back call's result and out parameters.
 *
 * - `assigned`, `constructed`
 *
 *   A copy or move the recording declares, seen happening.
 */

#pragma once

#include <cstddef>
#include <exception>
#include <string>
#include <thread>

#include "json.h"
#include "replay_jump.hpp"
#include "replay_bound.hpp"
#include "replay_entries.hpp"
#include "replay_objects.hpp"

namespace replay {

/**
 * A place the not-implemented signal can jump back to (REPLAY.md "C++
 * objects and constructors", the signal), marked with setjmp. The jump back
 * is the way calibration chose for this view (REPLAY_JUMP_RESTORE,
 * playback.cpp on_signal).
 */
struct Env : SetjmpMark {
  unsigned gum_state = 0;
  std::thread::id thread;  // the thread that marked it, the only one that can come back to it
};

/**
 * Marks a place for the signal to come back to, as setjmp does: 0 now, and
 * nonzero when the signal comes back. Expand it in the function whose frame
 * stays alive while the code it protects runs, never in a helper that returns
 * first.
 */
#define REPLAY_SETJMP(env) REPLAY_MARK_SETJMP(env)
/** Makes a mark the newest this thread's signal comes back to. */
void push_env(Env* env);
/** Removes the newest mark, once the code it protects has returned, thrown, or the signal has come back. */
void pop_env();
/** Saves frida-gum's invocation state in the mark; a no-op without interception. */
void save_gum(Env* env);
/** Restores what save_gum saved, which a jump or exception past hooks skipped; a no-op without interception. */
void restore_gum(Env* env);

/** How an intercepted call is handled. */
struct CallState {
  bool pass = true;  ///< not matched: an API's inside, init, teardown or Replay's own call
  int index = -1;    ///< its entry among the running record's calls
};
/** A hooked call, before it runs: its arguments as JSON (for reports) and as Views (null for none). */
CallState begin_call(const char* id, const void* self, const Json& args, bool ctor, const View* views);
/** A real call returned: checks its result, or binds the object it built or returned. */
void end_real(const CallState& call, const Ret& result, const void* self);
/** A real call threw: returns if it's the exception the recording expects, else fails. */
void end_real_exception(const CallState& call, const char* id, std::exception_ptr e);
/** A played-back call: throws its recorded exception, or returns its result form (null if none). */
const Json& end_played_back(const CallState& call);
/** A played-back call's value, if the recording writes one. */
const ValueEntry* played_value(const CallState& call);
/** Whether a played-back value is bound to a name, or is the result written as a call. */
bool played_binds(const CallState& call);
/** Binds a played-back value to its name, or keeps it as the result written as a call; `copy` copies it. */
void played_bind(const CallState& call, const void* value, Copier copy);
/** How a played-back object is built: the `type` with `pargs` or `value`, or null for its default constructor. */
const ValueEntry* object_entry(const CallState& call);
/**
 * A played-back call's object: binds it, or waits for its copy or move.
 * `slot` is the caller's object when it came by value through a hidden
 * pointer.
 */
void played_object(const CallState& call, const Json& form, const void* object, bool reference, bool trivial,
                   const void* slot);
/** The recorded form of a matched call's out or in/out parameter `index`, or nullptr if it isn't one. */
const Json* out_form(const CallState& call, std::size_t index);
/** After a real call: checks out parameter `index` against `expected`, and binds its name. */
void out_real(const CallState& call, std::size_t index, const View& actual);
/** After a played-back call: the value to write into out parameter `index` (its `expected`), or null. */
const ValueEntry* out_played(const CallState& call, std::size_t index);
/** After a played-back call: binds out parameter `index`'s name to the value written into it; `copy` copies it. */
void out_bind(const CallState& call, std::size_t index, const void* value, Copier copy);
#ifdef REPLAY_INTERCEPT
/**
 * intercept.cpp: the hidden pointer to the caller's object, as the running
 * hooked call arrived with it in register `where` (an index of
 * abi::kRegisterNames, as result_where gives it).
 */
const void* return_slot(int where);
/**
 * intercept.cpp: whether the running hooked constructor, of `self`, was
 * called by a `new` expression (REPLAY.md "Constructions in calls"): `self`
 * is a pointer an operator new returned that nothing has been constructed
 * into yet (for a `new[]`, an address in what it returned), both were
 * entered with the same stack pointer, and the call instruction before the
 * constructor's return address calls one of its `n` variants in `ctors`,
 * directly or through an import stub. Returns 1 for a `new`, 2 for a
 * `new[]`'s element, and 0 for neither.
 */
int made_by_new(const void* self, void* const* ctors, std::size_t n);
/** Whether hooks pass calls straight through now: an API's inside, init, teardown or Replay's own call. */
bool passing();
/** intercept.cpp: frida-gum's invocation depth as a hook is entered, its own entry the newest (leave_hook). */
unsigned enter_hook();
/**
 * intercept.cpp: before an exception leaves a hook entered at `depth`, drops
 * the entries of hooks it passed below this one, puts the caller's return
 * address back where frida-gum put its trampoline's, and drops the hook's own
 * entry, as the trampoline would have on a return. `return_slot` is where the
 * hook saved the return address on arm64 (REPLAY_HOOK_RETURN_SLOT); on x86-64
 * frida-gum's CPU context says where it is.
 */
void leave_hook(unsigned depth, void* return_slot);
#endif
/** A copy or move assignment of a type a recording copies or moves into a name. */
void assigned(bool move, const void* target, const void* source);
/** A copy or move construction of a type an argument copies or moves: the next matched call checks it. */
void constructed(bool move, const void* target, const void* source);
/** FAIL unexpected_exception: matched call `call`, of `id`, threw `e`, which the recording doesn't expect. */
[[noreturn]] void unexpected_exception(const CallState& call, const char* id, std::exception_ptr e);
/** What an exception is, for a report: its type and message, as far as Replay can tell. */
std::string describe(std::exception_ptr e);

}  // namespace replay
