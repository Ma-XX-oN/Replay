/**
 * @file failures.cpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Failures and reports: the result a run writes when it stops.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `engine::fail`, `fail_error`, `engine::not_implemented_failure`
 *
 *   A FAIL or an ERROR, written, and the process ended.
 *
 * - `engine::counts`, `engine::write`
 *
 *   A result's counts, and writing the result file.
 *
 * - `type_name`, `describe`, `character_json`
 *
 *   Types, exceptions and characters, in reports.
 */

#include <cstdio>
#include <cstdlib>
#include <exception>
#include <fstream>
#include <string>

#if defined(__GNUC__) || defined(__clang__)
#include <cxxabi.h>
#endif

#include "engine_state.h"

namespace replay::engine {

/** The records, plus in the implementation view their `calls` and results written as a call. */
long long expected_interactions() {
  long long n = static_cast<long long>(st().records.size());
  if (kImplementation)
    for (const Json& r : st().records) n += static_cast<long long>(r["calls"].a.size()) + (r["result"].has("fn") ? 1 : 0);
  return n;
}

/** A result with `status` and the run's counts so far. */
Json counts(const char* status) {
  State& s = st();
  Json r = Json::object();
  r.set("status", status)
      .set("verified", s.verified)
      .set("expected_interactions", expected_interactions())
      .set("played_back", s.played_back)
      .set("real_calls", s.real_calls)
      .set("confirmed", s.confirmed)
      .set("checks_run", s.checks_run)
      .set("checks_skipped", s.checks_skipped);
  return r;
}

/** Writes the result, with the calibration this view was built with: its fingerprint, toolchain and choices. */
void write(const Json& result) {
  Json r = result;
  r.set("calibration", Json::parse(REPLAY_CALIBRATION_SUMMARY));
  std::ofstream out(env("REPLAY_RESULT"));
  out << r.dump() << "\n";
}

/**
 * Writes a FAIL result with `reason` and `message`, the running record, call
 * (`call`, null for the record's own), check and compare, what was `expected`
 * and the `actual`, and the stack `frames`; ends the process.
 */
[[noreturn]] void fail(const std::string& reason, const std::string& message, const Json& call,
                       const Json* expected, const Json* actual, const Json& frames) {
  State& s = st();
  Json r = counts("FAIL");
  r.set("reason", reason).set("message", message);
  if (s.top >= 0) r.set("interaction", s.top + 1);
  if (call.kind != Json::Null) r.set("call", call);
  if (s.check >= 0) r.set("check", s.check);
  if (s.compare >= 0) r.set("compare", s.compare);
  if (expected) r.set("expected", *expected);
  if (actual) r.set("actual", *actual);
  r.set("stack", frames);
  write(r);  // no teardown after a FAIL, as after an ERROR (REPLAY.md, `init`)
  std::fflush(nullptr);
  std::_Exit(1);
}

/**
 * FAIL not_implemented, for the function that raised the signal at `where`:
 * the return address of its call to replay_not_implemented(). That call is
 * [[noreturn]], so the compiler can make it the function's last instruction,
 * and its return address the next function's first byte; one byte back lies
 * inside the call itself.
 */
[[noreturn]] void not_implemented_failure(void* where) {
  void* site = static_cast<char*>(where) - 1;
  std::string fn = function_at(site);
  if (fn.empty()) fn = "?";
  Json a = Json::object();
  a.set("fn", fn);
  Json frames = Json::array();
  frames.push(frame_at(site));
  fail("not_implemented", fn + " is not implemented", Json(), nullptr, &a, frames);
}

/** A matched call as a report names it: "result" for the result written as a call, else its 1-based index. */
Json label(int index) {
  return index == st().result_call ? Json("result") : Json(index + 1);
}

/** A result for a report: its JSON, or, for an object or a value Replay can't write, {"type": its type}. */
Json result_json(const Ret& r) {
  if (!r.object) return r.value;
  return r.type ? Json::object().set("type", type_name(*r.type)) : Json("<object>");
}

}  // namespace replay::engine

namespace replay {

using namespace engine;

/** A type's name as the source writes it. */
std::string type_name(const std::type_info& type) {
#if defined(__GNUC__) || defined(__clang__)
  int status = 0;
  char* d = ::abi::__cxa_demangle(type.name(), nullptr, nullptr, &status);  // cxxabi.h's, not replay::abi
  std::string out = status == 0 && d ? d : type.name();
  std::free(d);
  return out;
#else
  std::string out = type.name();
  for (const char* prefix : {"class ", "struct "})
    if (out.rfind(prefix, 0) == 0) out = out.substr(std::string(prefix).size());
  return out;
#endif
}

char32_t one_character(const char* s, std::size_t n, char32_t max, const std::type_info& type) {
  const auto* u = reinterpret_cast<const unsigned char*>(s);
  std::size_t len = n == 0 ? 0 : u[0] < 0x80 ? 1 : (u[0] >> 5) == 0x6 ? 2 : (u[0] >> 4) == 0xE ? 3 : (u[0] >> 3) == 0x1E ? 4 : 0;
  std::string name = type_name(type);
  if (len == 0 || len != n)
    fail_error("invalid_recording", "a " + name + " holds one character, not \"" + std::string(s, n) + "\"");
  char32_t c = len == 1 ? u[0] : u[0] & (0x7F >> len);
  for (std::size_t k = 1; k < len; ++k) c = (c << 6) | (u[k] & 0x3F);
  if (c > max)
    fail_error("invalid_recording", "\"" + std::string(s, n) + "\" doesn't fit in a " + name +
                                        (max == 0x7F ? ", which holds an ASCII character" : ""));
  return c;
}

void bare_character(const std::string& written, const std::type_info& type) {
  std::string name = type_name(type);
  fail_error("invalid_recording", written + " where a " + name + " goes: a character is written with its type, as "
                                      "{\"type\": \"" + name + "\", \"value\": " + written + "}");
}

Json character_json(long long code, long long max, const std::type_info& type) {
  Json j = Json::object().set("type", type_name(type));
  if (code < 0 || code > max || (code >= 0xD800 && code <= 0xDFFF)) return j.set("value", Json(code));
  auto c = static_cast<unsigned long>(code);
  std::string s;
  if (c < 0x80) {
    s += static_cast<char>(c);
  } else if (c < 0x800) {
    s += static_cast<char>(0xC0 | (c >> 6));
    s += static_cast<char>(0x80 | (c & 0x3F));
  } else if (c < 0x10000) {
    s += static_cast<char>(0xE0 | (c >> 12));
    s += static_cast<char>(0x80 | ((c >> 6) & 0x3F));
    s += static_cast<char>(0x80 | (c & 0x3F));
  } else {
    s += static_cast<char>(0xF0 | (c >> 18));
    s += static_cast<char>(0x80 | ((c >> 12) & 0x3F));
    s += static_cast<char>(0x80 | ((c >> 6) & 0x3F));
    s += static_cast<char>(0x80 | (c & 0x3F));
  }
  return j.set("value", Json(s));
}

std::string describe(std::exception_ptr e) {
  try {
    std::rethrow_exception(e);
  } catch (const std::exception& x) {
    return type_name(typeid(x)) + ": " + x.what();
  } catch (...) {
    return "an exception of a type the recording doesn't name";
  }
}

bool compare_failed(int index) {
  st().compare = index;
  return false;
}

[[noreturn]] void fail_error(const std::string& reason, const std::string& message) {
  State& s = st();
  Json r = counts("ERROR");  // how far the run got
  r.set("reason", reason).set("message", message);
  if (s.top >= 0) r.set("interaction", s.top + 1);  // the record it belongs to
  write(r);
  std::fflush(nullptr);
  std::_Exit(2);
}

[[noreturn]] void unexpected_exception(const CallState& call, const char* id, std::exception_ptr e) {
  State& s = st();
  const Json& exp = *s.expected[static_cast<size_t>(call.index)];
  Json a = Json::object();
  a.set("fn", id).set("exception", describe(e));
  fail("unexpected_exception", std::string(id) + " threw: " + describe(e), label(call.index), &exp, &a,
       caller_frames());
}

}  // namespace replay
