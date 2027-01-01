/**
 * @file matching.cpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Matching calls against the recording, and checking what they did.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `begin_call`, `end_real`, `end_real_exception`
 *
 *   A hooked call: matched, then checked.
 *
 * - `engine::check_result`, `engine::run_checks`, `engine::check_out`
 *
 *   A result, its check calls, and out parameters.
 *
 * - `engine::value_equals`, `engine::self_check`
 *
 *   A value compared by the generated code.
 */

#include <cstdlib>
#include <cstring>
#include <exception>
#include <string>

#include "engine_state.h"

namespace replay::engine {

/** Whether the value at `path` equals the actual one at `addr`, by the generated code. */
bool value_equals(const std::string& path, const void* addr) {
  const ValueEntry* e = value_at(path);
  if (!e->equal) fail_error("invalid_recording", path + ": the generated map can't check the value here");
  if (!addr) return false;
  return own_comparison([&] { return e->equal(addr); });
}

/**
 * Before a played-back value goes to the code under test: it must pass its
 * form's own `compare`, or the recording contradicts itself (REPLAY.md
 * "Values"). A real value is checked by the `compare` itself.
 */
void self_check(const ValueEntry& e) {
  if (!e.self) return;
  State& s = st();
  if (!own_comparison([&] { return e.self(); })) {
    std::string message = e.path + ": the recording's own value fails its compare";
    if (s.compare >= 0) message += " (call " + std::to_string(s.compare) + " of the list)";
    fail_error("invalid_recording", message);
  }
}

/** The arguments Replay itself passes: values it makes, bound values or objects, copies and moves. */
Args call_args(const Json& forms, const std::string& base) {
  Args out;
  size_t k = 0;
  for (const Json& f : forms.a) {
    Arg a;
    if (f.has("get")) {
      const Name& n = lookup(f["get"].s);
      if (n.object)
        a.object = const_cast<void*>(n.ptr);
      else
        a.typed = n.value;
    } else if (f.has("copied") || f.has("moved")) {  // a by-value object copied or moved from a bound one
      a.source = true;
      a.move = f.has("moved");
      a.object = const_cast<void*>(lookup(f[a.move ? "moved" : "copied"].s).ptr);
    } else if (f.has("set")) {  // out or in/out: starts as its value, or default-constructed
      if (f.has("value"))
        a.value = value_at(at(base, ".a", k));
      else
        a.out_only = true;
    } else if (value_form(f) || f.has("type")) {  // a value, or a type alone, which replay_gen.py builds as T{}
      a.value = value_at(at(base, ".a", k));
    } else {
      fail_error("invalid_recording", "argument " + std::to_string(k + 1) + ": " + f.dump() + " isn't a value Replay can pass");
    }
    out.push_back(a);
    ++k;
  }
  return out;
}

/**
 * `check` calls: a real result's, on the object it returned or on its name
 * (REPLAY.md "Returned objects"), or a record's own, on any bound name, with
 * no `subject`.
 */
void run_checks(const Json& form, const void* subject, const std::string& name, const Json& call,
                const std::string& base) {
  State& s = st();
  // The controller's second run, without check calls, shows whether one of
  // them changed what the code under test sees (REPLAY.md "Returned objects").
  const char* checks = std::getenv("REPLAY_CHECKS");
  if (checks && std::strcmp(checks, "0") == 0) return;
  size_t k = 0;
  for (const Json& chk : form["check"].a) {
    std::string path = at(base, "k", k++);
    std::string obj_name = chk["obj"]["get"].s;
    const void* target = obj_name == name ? subject : lookup(obj_name).ptr;
    const Entry& e = entry_for(chk["fn"].s);
    Args args = call_args(chk.has("pargs") ? chk["pargs"] : Json::array(), path);
    Ret got;
    std::string err, thrown;
    bool skipped = false;
    bool previous = s.in_init;
    s.in_init = true;  // checks aren't matched against the recording
    Env env;
    save_gum(&env);
    push_env(&env);
    if (REPLAY_SETJMP(env) == 0) {
      try {
        got = e.call(const_cast<void*>(target), args, err);
      } catch (...) {
        thrown = describe(std::current_exception());
      }
      pop_env();
    } else {
      pop_env();
      restore_gum(&env);
      skipped = true;  // a check on a function not written yet: playback would only answer itself
    }
    s.in_init = previous;
    if (skipped) {
      ++s.checks_skipped;
      continue;
    }
    s.check = static_cast<int>(k);
    if (!err.empty()) fail_error("invalid_recording", "check " + std::to_string(k) + ": " + chk["fn"].s + ": " + err);
    if (!thrown.empty()) {
      Json a = Json::object();
      a.set("fn", e.id).set("exception", thrown);
      fail("unexpected_exception", "check " + std::to_string(k) + ": " + e.id + " threw: " + thrown, call, &chk, &a,
           Json::array());
    }
    ++s.checks_run;
    check_result(chk.has("result") ? &chk["result"] : nullptr, got, call, path);  // omitted: unchecked
    s.check = -1;
  }
}

/** Check a real call's result against its result form; null form means unchecked. */
void check_result(const Json* form, const Ret& actual, const Json& call, const std::string& base) {
  if (!form) return;  // no `result`: unchecked
  Json got = Json::object();
  got.set("result", result_json(actual));
  std::string path = base + ".res";
  if (form->has("get")) {
    const Name& n = lookup((*form)["get"].s);
    bool same = n.object ? actual.object == n.ptr : bound_equals(n, actual.addr, actual.vtype, actual.value);
    if (!same)
      fail("result_mismatch", "expected the value bound to " + (*form)["get"].s + ", got " + result_json(actual).dump(),
           call, form, &got, Json::array());
    return;
  }
  if (form->has("set")) {
    std::string name = (*form)["set"].s;
    if (set_with_value(*form)) {  // a value it must have
      if (!value_equals(path, actual.addr))
        fail("result_mismatch", "expected " + (*form)["expected"].dump() + ", got " + actual.value.dump(), call, form,
             &got, Json::array());
      std::shared_ptr<const TypedValue> recorded = recorded_value(path);
      bind_value(name, recorded ? recorded : actual.copy ? actual.copy(actual.addr) : nullptr);
      return;
    }
    if (actual.object) {
      bind_object(name, actual.object, "");
      run_checks(*form, actual.object, name, call, base);
      return;
    }
    bind_value(name, actual.copy ? actual.copy(actual.addr) : nullptr);
    return;
  }
  if (form->has("copied") || form->has("moved"))
    fail_error("invalid_recording", "a top-level call's result is Replay's own; it's bound with set, not copied or moved");
  if (!value_form(*form)) return;  // a type alone, which the signature fixes in C++
  if (!value_equals(path, actual.addr))
    fail("result_mismatch", "expected " + form->dump() + ", got " + result_json(actual).dump(), call, form, &got,
         Json::array());
}

/** The recorded form of out parameter `index` of the matched call `index` of this record, or nullptr. */
const Json* out_form_at(const Json& rec, std::size_t index) {
  const Json& pargs = rec["pargs"];
  if (index >= pargs.a.size()) return nullptr;
  const Json& f = pargs.a[index];
  return f.kind == Json::Object && f.has("set") ? &f : nullptr;
}

/** An out parameter's value after a real call: checked against `expected`, then bound to its name. */
void check_out(const Json& form, std::size_t index, const View& actual, const Json& call, const Json& frames,
               const std::string& base) {
  Json json = actual.copy && actual.addr ? actual.copy(actual.addr)->json : Json();
  if (form.has("expected") && !value_equals(at(base, ".o", index), actual.addr)) {
    Json got = Json::object();
    got.set("parameter", static_cast<int>(index + 1)).set("value", json);
    fail("out_mismatch",
         "parameter " + std::to_string(index + 1) + ": expected " + form["expected"].dump() + ", got " + json.dump(),
         call, &form, &got, frames);
  }
  std::shared_ptr<const TypedValue> recorded = form.has("expected") ? recorded_value(at(base, ".o", index)) : nullptr;
  bind_value(form["set"].s, recorded ? recorded : actual.copy && actual.addr ? actual.copy(actual.addr) : nullptr);
}

/** A real exception against the one the recording expects at `path`: the same type exactly, and its message. */
void check_exception(const Json& rec, const std::string& path, std::exception_ptr e, const Json& call,
                     const Json& frames) {
  const ExceptionEntry& want = exception_at(path);
  std::string what;
  int match = want.match(e, &what);
  Json actual = Json::object();
  actual.set("exception", match ? want.name : describe(e));
  if (match) actual.set("msg", what);
  if (match != 1)
    fail("exception_mismatch",
         "expected " + want.name + ", got " + (match == 2 ? "a subclass of it" : describe(e)), call,
         &rec["exception"], &actual, frames);
  if (rec.has("msg") && rec["msg"].s != what)
    fail("exception_mismatch", "expected the message \"" + rec["msg"].s + "\", got \"" + what + "\"", call, &rec["msg"],
         &actual, frames);
}

}  // namespace replay::engine

namespace replay {

using namespace engine;

CallState begin_call(const char* id, const void* self, const Json& args, bool ctor, const View* views) {
  State& s = st();
  if (s.depth > 0 || s.top < 0 || s.in_init) return CallState{};
  if (s.own_call && std::strcmp(id, s.own_call) == 0) {  // Replay's own top-level call
    if (!s.own_seen) {
      s.own_seen = true;
      s.own_self = self;
      return CallState{};
    }
    if (ctor && self == s.own_self) return CallState{};  // the constructor's other variant, on the same object
  }
  if (s.pending.active) unconfirmed();  // a copy or move must happen before the next call
  int index = static_cast<int>(s.cursor);
  std::string base = path_of(s.top, index);
  Json actual = Json::object();
  actual.set("fn", id).set("pargs", args);
  if (s.cursor >= s.expected.size())
    fail("unexpected_call", std::string(id) + " was called, but the recording expects no further call in this record",
         label(index), nullptr, &actual, caller_frames());
  const Json& exp = *s.expected[s.cursor];
  if (full_id(exp["fn"].s) != id)
    fail("call_mismatch", "expected " + full_id(exp["fn"].s) + ", got " + id, label(index), &exp, &actual,
         caller_frames());
  if (!ctor && !self) {  // a free function or a static member: no receiver
    if (exp.has("obj")) fail_error("invalid_recording", full_id(exp["fn"].s) + " is a free function: it takes no obj");
  } else if (!ctor) {
    if (!exp.has("obj")) fail_error("invalid_recording", full_id(exp["fn"].s) + " is a member function: it needs an obj");
    Name& want = lookup(exp["obj"]["get"].s);
    if (want.object && want.first_use) {  // returned in registers: the first call on it says where it is
      want.ptr = self;
      want.first_use = false;
    } else if ((!want.object || want.ptr != self) && !copy_of(exp["obj"]["get"].s, self)) {
      fail("receiver_mismatch", std::string(id) + " was called on another object", label(index), &exp, &actual,
           caller_frames());
    }
  }
  const Json& want_args = exp["pargs"];
  bool same = want_args.a.size() == args.a.size();
  std::string unbound;  // why an argument that is a name's first use can't say where the name is
  for (size_t k = 0; same && k < want_args.a.size(); ++k) {
    const Json& form = want_args.a[k];
    const View& view = views[k];
    if (form.has("copied") || form.has("moved")) {  // the parameter must have been copied or moved from the name
      bool move = form.has("moved");
      std::string name = form[move ? "moved" : "copied"].s;
      Name& source = lookup(name);
      auto it = view.identity ? s.constructions.find(view.identity) : s.constructions.end();
      if (source.object && source.first_use && it != s.constructions.end() && it->second.first == move) {
        // Not bound yet: returned with no pointer to it, and this copy or move
        // is its first use, so the source of the copy or move is where it is.
        source.ptr = it->second.second;
        source.first_use = false;
      }
      const void* from = source.ptr;
      if (it == s.constructions.end() || it->second.first != move || it->second.second != from) {
        std::string what = it == s.constructions.end() ? "isn't a copy or a move of anything"
                           : it->second.second != from ? "was made from another object"
                           : it->second.first          ? "was moved"
                                                       : "was copied";
        Json want = Json::object();
        want.set(move ? "moved" : "copied", name);
        fail(move ? "move_mismatch" : "copy_mismatch",
             std::string(id) + ": argument " + std::to_string(k + 1) + " " + what + ", but the recording declares a " +
                 (move ? "move" : "copy") + " of " + name,
             label(index), &want, &actual, caller_frames());
      }
      ++s.confirmed;
    } else if (form.has("get")) {
      Name& n = lookup(form["get"].s);
      if (n.object && n.first_use) {  // not bound yet: returned with no pointer to it, and this is its first use
        if (view.refers && view.identity) {  // a reference or pointer to it says where it is
          n.ptr = view.identity;
          n.first_use = false;
        } else {
          unbound = std::string(id) + ": argument " + std::to_string(k + 1) + " is the first use of " +
                    form["get"].s + ", which came back with no pointer to it, and an argument passed by value is " +
                    "a copy, so it can't say where " + form["get"].s + " is";
        }
      }
      same = n.object ? view.identity == n.ptr : bound_equals(n, view.addr, view.type, args.a[k]);
    } else if (form.has("set")) {  // out or in/out: only what goes in is checked here
      if (form.has("value")) same = value_equals(at(base, ".a", k), view.addr);
    } else if (value_form(form)) {
      same = value_equals(at(base, ".a", k), view.addr);
    }
  }
  if (!same) {
    Json want = Json::object();
    want.set("fn", full_id(exp["fn"].s)).set("pargs", want_args);
    fail("argument_mismatch",
         unbound.empty() ? std::string(id) + " expected " + want_args.dump() + ", got " + args.dump() : unbound,
         label(index), &want, &actual, caller_frames());
  }
  s.constructions.clear();
  ++s.cursor;
  ++s.depth;
  return CallState{false, index};
}

void end_real(const CallState& call, const Ret& result, const void* self) {
  State& s = st();
  --s.depth;
  ++s.real_calls;
  const Json& exp = *s.expected[static_cast<size_t>(call.index)];
  std::string base = path_of(s.top, call.index);
  if (exp.has("exception")) {
    Json got = Json::object();
    got.set("result", result_json(result));
    fail("missing_exception", full_id(exp["fn"].s) + " returned instead of throwing", label(call.index),
         &exp["exception"], &got, caller_frames());
  }
  if (exp.has("ctor")) {
    std::string name = exp["ctor"]["set"].s;
    bind_object(name, self, entry_for(exp["fn"].s).cls);
    if (name.find('.') != std::string::npos) s.members.push_back({name, "its constructor built"});
  } else {
    const Json* form = exp.has("result") ? &exp["result"] : nullptr;
    if (form && (form->has("copied") || form->has("moved"))) {
      transfer(call, *form, result.object, result.reference, result.trivial, true);
    } else if (form && form->has("set") && !set_with_value(*form) && result.object && !result.reference) {
      // By value: the name is the caller's object; checks run on the hook's copy of the result, its equal.
      bind_returned((*form)["set"].s, result.slot);
      run_checks(*form, result.object, (*form)["set"].s, label(call.index), base);
    } else {
      check_result(form, result, label(call.index), base);
    }
  }
  if (call.index == s.result_call) {
    s.result_value = result.copy && result.addr ? result.copy(result.addr) : nullptr;
    s.result_json = result.value;
  }
  ++s.verified;
}

void end_real_exception(const CallState& call, const char* id, std::exception_ptr e) {
  State& s = st();
  const Json& exp = *s.expected[static_cast<size_t>(call.index)];
  if (!exp.has("exception")) unexpected_exception(call, id, e);
  --s.depth;
  check_exception(exp, path_of(s.top, call.index) + ".exc", e, label(call.index), caller_frames());
  ++s.real_calls;
  ++s.verified;
}

}  // namespace replay
