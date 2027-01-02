// Replay's C++ engine (REPLAY.md): reads the recording, makes the top-level
// calls, matches intercepted calls (implementation view, built with
// REPLAY_INTERCEPT), plays back calls whose function raises the
// not-implemented signal, and writes the result.  The first failure writes the
// result and ends the process.  This file reads the recording and makes the
// top-level calls; state.cpp, names.cpp, failures.cpp, matching.cpp and
// playback.cpp hold the rest (engine_state.h).
//
// Every value the recording writes is made or checked by code the generated
// header holds, found by the value's place in the recording: "r3" is the
// fourth top-level record, "r3c1" its second matched call, "r3k0" the first
// check on its result, and ".a2", ".o2", ".res", ".val" and ".exc" a value
// passed in, an out parameter's value, a result, a played-back object and an
// exception.  A value bound to a name is kept as a typed copy.
//
// Returned objects are bound with `set`, or copied or moved into a name, which
// the hooked copy and move assignment operators confirm; their `check` calls
// run once the object has reached its name (REPLAY.md "Returned objects").

#include <cstdlib>
#include <fstream>
#include <set>
#include <stdexcept>
#include <string>

#include "engine_state.h"

namespace replay::engine {

/** Runs `teardown` once, if any; returns "" or what it threw. */
std::string run_teardown() {
  State& s = st();
  if (!s.teardown) return "";
  auto teardown = std::move(s.teardown);
  s.teardown = nullptr;
  s.in_init = true;  // its calls go straight to the real code
  std::string error;
  try {
    teardown();
  } catch (...) {
    error = describe(std::current_exception());
  }
  s.in_init = false;
  return error;
}

/**
 * The surface view's names from record `index`'s `calls`, which it otherwise
 * ignores: each bound with an `expected` value, by a call's result or an out
 * parameter, has that value, which replay_gen.py writes for it (REPLAY.md
 * "Surface and implementation views").
 */
void bind_recorded_names(const Json& rec, int index) {
  const Json& calls = rec["calls"];
  for (size_t i = 0; i < calls.a.size(); ++i) {
    const Json& c = calls.a[i];
    std::string base = path_of(index, static_cast<int>(i));
    if (set_with_value(c["result"])) bind_value(c["result"]["set"].s, recorded_value(base + ".res"));
    const Json& pargs = c["pargs"];
    for (size_t j = 0; j < pargs.a.size(); ++j)
      if (set_with_value(pargs.a[j])) bind_value(pargs.a[j]["set"].s, recorded_value(at(base, ".o", j)));
  }
}

/** Makes top-level record `index`'s call, then checks its calls, result, names and checks. */
void run_record(int index) {
  State& s = st();
  const Json& rec = s.records[static_cast<size_t>(index)];
  std::string base = path_of(index, -1);
  s.top = index;
  s.expected.clear();
  s.result_call = -1;
  s.result_value = nullptr;
  s.result_json = Json();
  s.cursor = 0;
  s.members.clear();
  s.constructions.clear();
  s.copy_aliases.clear();
  const Json& result_form = rec["result"];
  bool result_call = result_form.has("fn");
  if (kImplementation) {
    for (const Json& c : rec["calls"].a) s.expected.push_back(&c);
    if (result_call) {
      s.result_call = static_cast<int>(s.expected.size());
      s.expected.push_back(&result_form);
    }
  }
  const Entry& e = entry_for(rec["fn"].s);
  Args args = call_args(rec["pargs"], base);
  Ret actual;
  void* obj = nullptr;
  std::string err;
  std::exception_ptr thrown;
  Env env;
  save_gum(&env);
  push_env(&env);
  if (REPLAY_SETJMP(env) == 0) {
    s.own_call = e.id.c_str();
    s.own_seen = false;
    s.own_self = nullptr;
    try {
      if (e.ctor) {
        obj = e.construct(args, err);
      } else if (e.free) {  // a free function or a static member: no `obj`
        if (rec.has("obj")) fail_error("invalid_recording", rec["fn"].s + " is a free function: it takes no obj");
        actual = e.call(nullptr, args, err);
      } else {
        if (!rec.has("obj")) fail_error("invalid_recording", rec["fn"].s + " is a member function: it needs an obj");
        const Name& target = lookup(rec["obj"]["get"].s);
        if (!target.object) fail_error("invalid_recording", rec["obj"]["get"].s + " isn't an object");
        actual = e.call(const_cast<void*>(target.ptr), args, err);
      }
    } catch (...) {
      thrown = std::current_exception();
    }
    s.own_call = nullptr;
    pop_env();
    restore_gum(&env);  // any hook an exception passed whose entry it couldn't drop (leave_hook)
    if (thrown && !rec.has("exception")) {
      Json a = Json::object();
      a.set("fn", e.id).set("exception", describe(thrown));
      fail("unexpected_exception", e.id + " threw: " + describe(thrown), Json(), nullptr, &a, Json::array());
    }
  } else {
    s.own_call = nullptr;
    pop_env();
    restore_gum(&env);
    not_implemented_failure(s.signal_where);
  }
  if (!err.empty()) fail_error("invalid_recording", rec["fn"].s + ": " + err);
  if (s.cursor < s.expected.size()) {
    const Json& missing = *s.expected[s.cursor];
    fail("missing_call", full_id(missing["fn"].s) + " was never called", label(static_cast<int>(s.cursor)), &missing,
         nullptr, Json::array());
  }
  if (s.pending.active) unconfirmed();
  if (!kImplementation) bind_recorded_names(rec, index);
  if (!thrown)
    for (size_t k = 0; k < actual.outs.size(); ++k)
      if (const Json* out = out_form_at(rec, k)) check_out(*out, k, actual.outs[k], Json(), Json::array(), base);
  if (rec.has("exception")) {
    if (!thrown) {
      Json got = Json::object();
      got.set("result", result_json(actual));
      fail("missing_exception", e.id + " returned instead of throwing", Json(), &rec["exception"], &got, Json::array());
    }
    check_exception(rec, base + ".exc", thrown, Json(), Json::array());
  } else if (e.ctor) {
    bind_object(rec["ctor"]["set"].s, obj, e.cls);
  } else if (result_call) {
    if (kImplementation) {
      bool same = s.result_value && s.result_value->equal && actual.addr && actual.vtype &&
                          *actual.vtype == *s.result_value->type
                      ? s.result_value->equal(s.result_value->data.get(), actual.addr)
                      : s.result_json == actual.value;
      if (!same) {
        Json got = Json::object();
        got.set("result", result_json(actual));
        fail("result_mismatch", rec["fn"].s + " returned " + result_json(actual).dump() + ", not what " +
                                    full_id(result_form["fn"].s) + " returned",
             Json(), &result_form, &got, Json::array());
      }
    } else {
      check_result(result_form.has("result") ? &result_form["result"] : nullptr, actual, Json(), base);
    }
  } else {
    check_result(rec.has("result") ? &result_form : nullptr, actual, Json(), base);
  }
  for (const auto& bound : s.members) {
    const std::string& name = bound.first;
    size_t dot = name.find('.');
    std::string owner_name = name.substr(0, dot);
    const Name& owner = lookup(owner_name);
    std::string member = name.substr(dot + 1);
    const MemberEntry* m = nullptr;
    for (const MemberEntry& me : s.map->members)
      if (me.cls == owner.cls && me.member == member) m = &me;
    if (!m) fail_error("unknown_name", name + ": " + owner.cls + " has no member " + member + " in the generated map");
    Name& n = lookup(name);
    if (n.first_use) {  // returned in registers and not used yet: the member is where it went
      n.ptr = m->address(owner.ptr);
      n.first_use = false;
      continue;
    }
    if (m->address(owner.ptr) != n.ptr) {
      Json want = Json::object();
      want.set("member", name);
      fail("member_mismatch", name + " is not the object " + bound.second, Json(), &want, nullptr, Json::array());
    }
  }
  // The record's own checks, on any bound name, now the call has returned
  // (REPLAY.md "JSONL recording format"); their values' paths are r<k>Rk<j>.
  run_checks(rec, nullptr, "", Json(), base + "R");
  ++s.verified;
  s.top = -1;
}

/** Every function a record uses in this view must be in the generated map: ERROR otherwise. */
void check_names(const Json& rec) {
  entry_for(rec["fn"].s);
  const Json& result = rec["result"];
  for (const Json& chk : result["check"].a) entry_for(chk["fn"].s);
  for (const Json& chk : rec["check"].a) entry_for(chk["fn"].s);
  if (!kImplementation) return;  // the surface view makes only the top-level calls
  for (const Json& c : rec["calls"].a) check_names(c);
  if (result.has("fn")) check_names(result);
}

}  // namespace replay::engine

Replay::Replay(std::function<void()> setup, std::function<void()> teardown, const replay::SymbolMap& map) {
  using namespace replay;
  using namespace replay::engine;
  State& s = st();
  s.map = &map;
  try {
    std::ifstream in(env("REPLAY_RECORDING"));
    if (!in) throw std::runtime_error("cannot open REPLAY_RECORDING");
    std::string line;
    bool first = true;
    for (int number = 1; std::getline(in, line); ++number) {
      if (!line.empty() && line.back() == '\r') line.pop_back();
      if (line.find_first_not_of(" \t") == std::string::npos) continue;
      Json rec;
      try {
        rec = Json::parse(line);
      } catch (const std::exception& e) {
        throw std::runtime_error("recording line " + std::to_string(number) + ": " + e.what());
      }
      strip_notes(rec);
      if (first) {
        s.config = rec;
        first = false;
      } else {
        s.records.push_back(rec);
      }
    }
  } catch (const std::exception& e) {
    fail_error("invalid_recording", e.what());
  }
  for (const auto& kv : s.config["symbol-table"].o) s.table[kv.first] = kv.second.s;
  for (const Entry& e : map.entries) {
    if (e.id.find('(') == std::string::npos) continue;  // an assignment hook: no identifier of its own
    s.entries[e.id] = &e;
    if (!e.new_id.empty()) s.entries[e.new_id] = &e;
    if (!e.new_array_id.empty()) s.entries[e.new_array_id] = &e;
    if (e.target && !e.ctor) name_function(e.target, e.id);
  }
  for (const ValueEntry& v : map.values) s.values[v.path] = &v;
  for (const ExceptionEntry& x : map.exceptions) s.exceptions[x.path] = &x;
  for (const Json& rec : s.records) check_names(rec);
  replay_handler = on_signal;
  for (const Entry& e : map.entries)
    if (e.hooked && !e.unsettled.empty())
      fail_error("platform_check_failed",
                 e.id + " takes " + e.unsettled + " by value, and calibration didn't settle how this toolchain passes " +
                     "a class of its kind and size, so it can't be hooked: " +
                     Json::parse(REPLAY_CALIBRATION_SUMMARY)["toolchain"].s);
  std::string failures = install_hooks(map);
  if (!failures.empty()) fail_error("hook_install_failed", failures);

  s.in_init = true;
  // Calibration's facts, on the recording's own types (replay_detail.hpp,
  // FactCheck): each checked once, before setup, so that no record runs on
  // a fact that doesn't hold for a type it uses.
  std::set<std::string> checked;
  for (const Entry& e : map.entries)
    for (const FactCheck& c : e.fact_checks)
      if (checked.insert(c.key).second) {
        std::string why = c.run();
        if (!why.empty())
          fail_error("platform_check_failed",
                     why + ": " + Json::parse(REPLAY_CALIBRATION_SUMMARY)["toolchain"].s);
      }
  try {
    setup();
  } catch (...) {
    fail_error("setup_failed", describe(std::current_exception()));
  }
  s.in_init = false;
  s.teardown = std::move(teardown);
  for (size_t k = 0; k < s.records.size(); ++k) run_record(static_cast<int>(k));
  std::string teardown_error = run_teardown();
  if (!teardown_error.empty()) fail_error("teardown_failed", teardown_error);
  write(counts("PASS"));
  status_ = 0;
}
