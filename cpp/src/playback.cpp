/**
 * @file playback.cpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Playback: the signal coming back, and what a played-back call gives.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `engine::on_signal`
 *
 *   The not-implemented signal's way back to a mark.
 *
 * - `end_played_back`, `played_value`, `played_object`
 *
 *   A played-back call's result.
 *
 * - `out_form`, `out_real`, `out_played`, `out_bind`
 *
 *   A matched call's out parameters.
 */

#include <cstdio>
#include <cstdlib>
#include <thread>

#include "engine_state.h"

namespace replay::engine {

/** The not-implemented signal's handler: raised at `where`, it goes back to this thread's newest mark. */
void on_signal(void* where) {
  State& s = st();
  s.signal_where = where;
  if (s.envs.empty()) {
    std::fputs("replay: the not-implemented signal reached no hook or harness\n", stderr);
    std::abort();
  }
  // Back to this thread's newest mark. In concurrent code that waits for the
  // threads it starts (REPLAY.md "Behavioural boundaries"), a thread's signal
  // comes back on that thread, to a hook there. A thread with no mark of its
  // own, one the code under test started, has nowhere to come back to: the
  // signal reached it from no hook, as it would reach the harness from a
  // skeleton at the surface, so it's the run's FAIL.
  Env* mark = nullptr;
  for (auto it = s.envs.rbegin(); it != s.envs.rend() && !mark; ++it)
    if ((*it)->thread == std::this_thread::get_id()) mark = *it;
  if (!mark) not_implemented_failure(where);
  // Back to that mark, the way calibration chose for this view: the first it
  // found to return there without running a destructor of a frame it leaves,
  // such as a skeleton's by-value argument (REPLAY.md "C++ objects and
  // constructors", the not-implemented signal). MSVC's longjmp unwinds, as
  // Microsoft documents, and on arm64 it always calls RtlUnwind
  // (probes/msvc-arm64), so on Windows it's RtlRestoreContext.
#if REPLAY_JUMP_RESTORE
  jump_restore(*mark);
#else
  jump_longjmp(*mark);
#endif
}

}  // namespace replay::engine

namespace replay {

using namespace engine;

const Json& end_played_back(const CallState& call) {
  State& s = st();
  --s.depth;
  ++s.played_back;
  ++s.verified;
  const Json& exp = *s.expected[static_cast<size_t>(call.index)];
  if (exp.has("exception")) {
    // REPLAY.md "Played-back exceptions": built by the generated code, as the
    // recording writes it; thrown from the hook to the code under test.
    const ExceptionEntry& x = exception_at(path_of(s.top, call.index) + ".exc");
    if (!x.raise) fail_error("invalid_recording", x.path + ": the generated map can't throw " + x.name);
    {
      Internal internal;
      x.raise();
    }
  }
  static const Json none;
  return exp.has("result") ? exp["result"] : none;
}

const ValueEntry* played_value(const CallState& call) {
  State& s = st();
  const Json& exp = *s.expected[static_cast<size_t>(call.index)];
  if (!exp.has("result"))  // REPLAY.md "JSONL recording format"
    fail_error("invalid_recording", full_id(exp["fn"].s) + " returns a value, so a record of a call to it that is "
                                        "played back needs a result");
  const Json& form = exp["result"];
  if (!(value_form(form) || set_with_value(form))) return nullptr;
  const ValueEntry* e = value_at(path_of(s.top, call.index) + ".res");
  self_check(*e);
  return e;
}

bool played_binds(const CallState& call) {
  State& s = st();
  const Json& exp = *s.expected[static_cast<size_t>(call.index)];
  return exp["result"].has("set") || call.index == s.result_call;
}

void played_bind(const CallState& call, const void* value, Copier copy) {
  State& s = st();
  const Json& exp = *s.expected[static_cast<size_t>(call.index)];
  std::shared_ptr<const TypedValue> typed = recorded_value(path_of(s.top, call.index) + ".res");
  if (!typed) typed = copy(value);
  if (exp["result"].has("set")) bind_value(exp["result"]["set"].s, typed);
  if (call.index == s.result_call) {
    s.result_value = typed;
    s.result_json = typed->json;
  }
}

/** A played-back object's entry: its `type`, `pargs`, `value` or `from`, as replay_gen.py writes it; else none. */
const ValueEntry* object_entry(const CallState& call) {
  State& s = st();
  const Json& exp = *s.expected[static_cast<size_t>(call.index)];
  const Json& form = exp["result"];
  if (!form.has("pargs") && !form.has("value") && !form.has("type") && !form.has("from")) return nullptr;
  return value_at(path_of(s.top, call.index) + ".val");
}

void played_object(const CallState& call, const Json& form, const void* object, bool reference, bool trivial,
                   const void* slot) {
  if (form.has("copied") || form.has("moved")) {
    transfer(call, form, object, reference, trivial, false);
    return;
  }
  if (form.has("set")) {
    if (reference)
      bind_object(form["set"].s, object, "");
    else
      bind_returned(form["set"].s, slot);
  }
}

const Json* out_form(const CallState& call, std::size_t index) {
  return out_form_at(*st().expected[static_cast<size_t>(call.index)], index);
}

void out_real(const CallState& call, std::size_t index, const View& actual) {
  check_out(*out_form(call, index), index, actual, label(call.index), caller_frames(),
            path_of(st().top, call.index));
}

const ValueEntry* out_played(const CallState& call, std::size_t index) {
  const Json& form = *out_form(call, index);
  if (!form.has("expected")) return nullptr;
  const ValueEntry* e = value_at(at(path_of(st().top, call.index), ".o", index));
  self_check(*e);
  return e;
}

void out_bind(const CallState& call, std::size_t index, const void* value, Copier copy) {
  std::shared_ptr<const TypedValue> recorded = recorded_value(at(path_of(st().top, call.index), ".o", index));
  bind_value((*out_form(call, index))["set"].s, recorded ? recorded : copy(value));
}

}  // namespace replay
