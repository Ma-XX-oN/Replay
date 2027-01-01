/**
 * @file replay_fact_checks.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Calibration's facts on classes by value, as hooks rely on them.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `result_where<T>`, `result_fact_check<R>`
 *
 *   Where a class returned by value arrives, and its check.
 *
 * - `arg_mode<A>`, `Unsettled<Params>`
 *
 *   How a hook takes a by-value parameter, and those not settled.
 *
 * - `ArgFactChecks<Params>`
 *
 *   The checks of how a hook's by-value parameters arrive.
 */

#pragma once

#include <cstdint>
#include <cstring>
#include <memory>
#include <new>
#include <string>
#include <vector>

#include <Replay.hpp>
#include "replay_abi.hpp"
#include "replay_calibrated.hpp"
#include "replay_signatures.hpp"
#include "replay_symbol_map.hpp"

#ifdef REPLAY_INTERCEPT

namespace replay {

/**
 * Where a T returned by value by a member function (`member`) or by a free
 * one arrives, as calibration measured it for classes of T's key and size
 * (replay_abi.hpp): the index of the register a pointer to the caller's own
 * object comes in; abi::kNoPointer when none does, since the result comes back
 * in registers or through a temporary the caller copies; or abi::kUnsettled
 * when calibration couldn't tell, as where classes of that key and size come
 * back one way when their members are all floating point and another way when
 * they aren't. A result that doesn't come through a pointer Replay knows of is
 * bound at its first use (REPLAY.md "C++ objects and constructors").
 */
template <class T>
int result_where(bool member) {
  return calibration::result_where[member ? 0 : 1][abi::key_v<T>][abi::size_index(sizeof(T))];
}

//
// Calibration measures where a class returned by value arrives on probe
// classes, keyed by what C++'s traits show of a class and its size; a class
// the traits can't tell apart from them, such as arm64's of doubles, could
// still arrive another way. So before the first record, Replay calls a probe
// of each class the hooks will return by value, built as the code under test
// builds one, `T local = f();`, and checks that the register calibration
// gives for the class's kind and size holds a pointer to `local` as the call
// arrives. The probe never returns: it jumps back as soon as it's entered, so
// no object of the code's is made, and none of its code runs.

/**
 * intercept.cpp: makes `call()`, which calls the probe at `code`, the probe
 * jumping back (fact_back) once entered, and gives the registers that call
 * arrived with, as abi::kRegisterNames orders them, and if asked its first
 * integer argument. False when the call wasn't seen.
 */
bool fact_registers(void* code, void (*call)(), unsigned long long* regs, unsigned long long* first = nullptr);
/** intercept.cpp: back to fact_registers from a probe, the way calibration chose for the signal. */
[[noreturn]] void fact_back();

inline const void* fact_local = nullptr;  ///< the caller's object a probe's result is for

#define REPLAY_FACT_PARAMS long long, long long, long long, long long, long long, long long, long long, long long
#define REPLAY_FACT_ARGS 1, 2, 3, 4, 5, 6, 7, 8

/** A member function returning T by value, as a probe; eight known arguments, as calibration's probes take. */
template <class T>
struct FactHost {
  REPLAY_NOINLINE T member(REPLAY_FACT_PARAMS) { fact_back(); }
};

/** A free function returning T by value, as a probe. */
template <class T>
REPLAY_NOINLINE T fact_free(REPLAY_FACT_PARAMS) {
  fact_back();
}

// The caller's object's address is taken in its own initializer, before the
// call, which builds the result there when a pointer to it is passed.
template <class T>
REPLAY_NOINLINE void fact_call_member() {
  FactHost<T> host;
  T local = ((void)(fact_local = &local), host.member(REPLAY_FACT_ARGS));
  (void)local;
}

template <class T>
REPLAY_NOINLINE void fact_call_free() {
  T local = ((void)(fact_local = &local), fact_free<T>(REPLAY_FACT_ARGS));
  (void)local;
}

/** "" when calibration's fact for where a T returned by value lands holds for T itself, else what didn't. */
template <class T>
std::string result_fact_problem(bool member) {
  int where = result_where<T>(member);
  if (where < 0) return "";  // no pointer, or unsettled: bound at its first use, so there's no register to check
  unsigned long long regs[abi::kRegisterCount] = {};
  bool seen = member ? fact_registers(code_address(&FactHost<T>::member), &fact_call_member<T>, regs)
                     : fact_registers(code_address(&fact_free<T>), &fact_call_free<T>, regs);
  std::string what = type_name(typeid(T)) + ", returned by value from a " + (member ? "member" : "free") + " function";
  if (!seen) return what + ": the probe's call wasn't seen";
  if (regs[where] == static_cast<unsigned long long>(reinterpret_cast<std::uintptr_t>(fact_local))) return "";
  return what + ", comes with a pointer to the caller's object in " + abi::kRegisterNames[where] +
         ", as calibration measured for classes of its kind and size, but for " + type_name(typeid(T)) +
         " itself the pointer isn't there";
}

/** The check of where a hook's by-value class result lands, for a function returning R. */
template <class R>
FactCheck result_fact_check(bool member) {
  using T = Plain<R>;
  return {std::string("result ") + (member ? "member " : "free ") + typeid(T).name(),
          [member] { return result_fact_problem<T>(member); }};
}

/**
 * How a hook takes a by-value parameter of type A, so that it passes the
 * caller's own object on rather than making another (REPLAY.md "C++ objects
 * and constructors"): 0 as declared; 1 as a reference, where a pointer to the
 * caller's copy comes in its place, which is the same in the ABI; 2 as its
 * bytes, where the object itself comes though copying or destroying it isn't
 * trivial; -1 not settled. A class whose copy and destruction are trivial is
 * taken as declared, since passing it on is copying its bytes; any other one
 * as calibration measured classes of its key and size to come (MSVC passes
 * one of 1, 2, 4 or 8 bytes whose copy and move constructors are trivial in a
 * register even when its destructor isn't).
 */
template <class A>
constexpr int arg_mode() {
  if constexpr (std::is_reference_v<A> || !std::is_class_v<Plain<A>> || writable_v<A> || is_pointer_like_v<A>) {
    return 0;
  } else {
    using T = Plain<A>;
    if constexpr (abi::trivial_ctors_v<T>() && std::is_trivially_destructible_v<T>) {
      return 0;
    } else {
      constexpr signed char how = calibration::by_address[abi::key_v<T>][abi::size_index(sizeof(T))];
      if (how == abi::kByAddress) return 1;
      if (how == abi::kInPlace) return 2;
      // Not settled: classes of this kind and size came different ways, as by
      // their members. One whose copy and move constructors are trivial is
      // taken as its bytes, as one of bytes comes, and Replay checks this very
      // class before the first record (arg_fact_problem); any other is -1.
      return abi::trivial_ctors_v<T>() ? 2 : -1;
    }
  }
}

/** Whether calibration settled how classes of T's kind and size come by value. */
template <class T>
constexpr bool arg_settled_v() {
  return calibration::by_address[abi::key_v<T>][abi::size_index(sizeof(T))] != abi::kArgUnsettled;
}

/** Whether a hook takes the parameter as a reference: it comes by address, or isn't settled (Replay then refuses to run). */
template <class A>
constexpr bool indirect_v() {
  return arg_mode<A>() == 1 || arg_mode<A>() == -1;
}

/**
 * Whether a hook takes the parameter as its bytes: the object comes itself,
 * in registers, though copying or destroying it isn't trivial. The hook passes
 * its bytes on unchanged as a stand-in of the same size, so no second object
 * is made or destroyed; the function called destroys it where the function
 * called destroys its by-value arguments, or, when the call is played back,
 * the hook does.
 */
template <class A>
constexpr bool passed_bits_v() {
  return arg_mode<A>() == 2;
}

/** The by-value parameter types of a hooked function that calibration didn't settle how this toolchain passes. */
template <class Params>
struct Unsettled;
template <class... A>
struct Unsettled<std::tuple<A...>> {
  static std::string names() {
    std::string out;
    ((arg_mode<A>() == -1 ? (void)(out += (out.empty() ? "" : ", ") + type_name(typeid(Plain<A>))) : (void)0), ...);
    return out;
  }
};

//
// A class whose copy and move constructors are trivial can come by value in
// registers, and the hook takes it as calibration measured for classes of its
// kind and size: by address, or as its bytes. Before the first record Replay
// passes each such class the hooks take to a probe and sees how it arrives.
// The argument is made of bytes, not built: its copy is trivial, so passing it
// copies the bytes, and the probe only notes where its parameter is and jumps
// back, so the class's destructor never runs. None of its code runs.

inline const void* fact_param = nullptr;  ///< where a probe's by-value parameter is, as the probe sees it

/** A probe taking a T by value: it notes where its parameter is and jumps back, so it's never destroyed. */
template <class T>
REPLAY_NOINLINE void fact_take(T p) {
  fact_param = std::addressof(p);
  fact_back();
}

/** A byte a probe's argument is filled with, so that its bytes can be told in a register. */
constexpr unsigned char kFactPattern = 0x5A;

template <class T>
REPLAY_NOINLINE void fact_call_take() {
  alignas(T) unsigned char bytes[sizeof(T)];
  std::memset(bytes, kFactPattern, sizeof bytes);
  fact_take<T>(*std::launder(reinterpret_cast<T*>(bytes)));
}

/** "" when a T taken by value arrives as the hook takes it, else what didn't. */
template <class A>
std::string arg_fact_problem() {
  using T = Plain<A>;
  unsigned long long regs[abi::kRegisterCount] = {}, first = 0;
  std::string what = type_name(typeid(T)) + ", taken by value,";
  fact_param = nullptr;
  if (!fact_registers(code_address(&fact_take<T>), &fact_call_take<T>, regs, &first) || !fact_param)
    return what + " wasn't seen arriving at its probe";
  bool in_place = true;  // the first argument register holds its bytes
  for (std::size_t k = 0; k < sizeof(T) && k < 8; ++k) in_place = in_place && ((first >> (8 * k)) & 0xFF) == kFactPattern;
  // Or it holds the address of the copy the probe's parameter is. The copy
  // can't be read once the probe has jumped back, its frame being gone, so
  // the addresses are compared, as calibration's own probes do.
  bool by_address = !in_place && first == static_cast<unsigned long long>(reinterpret_cast<std::uintptr_t>(fact_param));
  constexpr int mode = arg_mode<A>();
  if ((mode == 2 && in_place) || (mode == 1 && by_address)) return "";
  std::string came = in_place ? "in registers, as its bytes" : by_address ? "by address"
                                                                         : "another way, as in floating-point registers";
  std::string hook = mode == 1 ? "by address" : "as its bytes";
  std::string why = arg_settled_v<T>() ? "as calibration measured classes of its kind and size to come"
                                       : "as one of bytes comes, since calibration found classes of its kind and size "
                                         "coming different ways";
  return what + " comes " + came + ", but a hook takes it " + hook + ", " + why +
         ", so a function taking it can't be hooked";
}

template <class A>
void add_arg_check(std::vector<FactCheck>& out) {
  using T = Plain<A>;
  if constexpr (!std::is_reference_v<A> && std::is_class_v<T> && !writable_v<A> && !is_pointer_like_v<A>) {
    if constexpr (abi::trivial_ctors_v<T>() && (arg_mode<A>() == 1 || arg_mode<A>() == 2))
      out.push_back({std::string("arg ") + typeid(T).name(), [] { return arg_fact_problem<A>(); }});
  }
}

/** The checks of how a hook's by-value class parameters arrive, for a function taking these. */
template <class Params>
struct ArgFactChecks;
template <class... A>
struct ArgFactChecks<std::tuple<A...>> {
  static void add(std::vector<FactCheck>& out) {
    (add_arg_check<A>(out), ...);
    (void)out;
  }
};

}  // namespace replay

#endif  // REPLAY_INTERCEPT
