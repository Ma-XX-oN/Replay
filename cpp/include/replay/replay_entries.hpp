/**
 * @file replay_entries.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief The values and exceptions a recording writes, made by the map.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `ValueEntry`, `value<T>`, `make_value<T>`
 *
 *   One value the recording writes, at its path: made and checked.
 *
 * - `ExceptionEntry`, `exception<E>`
 *
 *   An exception the recording names: thrown and recognised.
 */

#pragma once

#include <exception>
#include <memory>
#include <string>
#include <typeinfo>

#include "replay_core.hpp"
#include "replay_bound.hpp"

namespace replay {

using AnyFn = void (*)();

/**
 * One value the recording writes, at `path`: made by `make`, checked by
 * `equal`, and, for a value with a `compare`, `self` checks that the value
 * passes its own compare (each null when unused).
 */
struct SlotBase;

struct ValueEntry {
  std::string path;
  const std::type_info* type = nullptr;  ///< Plain<T>
  AnyFn make = nullptr;                  ///< Plain<T> (*)()
  bool (*equal)(const void* actual) = nullptr;
  bool (*self)() = nullptr;
  /**
   * A played-back object (".val"): builds it, of the class `type` names,
   * which may be a subclass of the one returned, and gives its address as
   * the returned class, in storage Replay keeps (`kept`) or, when `kept` is
   * null, with `new`, for a smart pointer to own.
   */
  void* (*make_object)(const ValueEntry& e, std::unique_ptr<SlotBase>* kept) = nullptr;
  /** A played-back `std::unique_ptr` with a custom deleter: `make` calls the function its `from` names. */
  bool from = false;
  /** For a `set` with an exact `expected`: the recorded value its name stands for (typed_made). */
  Recorded recorded = nullptr;
};

template <class T>
ValueEntry value(const char* path, Plain<T> (*make)(), bool (*equal)(const void*), bool (*self)() = nullptr,
                 Recorded recorded = nullptr) {
  ValueEntry e{path, &typeid(Plain<T>), reinterpret_cast<AnyFn>(make), equal, self};
  e.recorded = recorded;
  return e;
}

/** Makes a value from its entry, which must hold one of exactly that type. */
template <class T>
Plain<T> make_value(const ValueEntry& e) {
  if (!e.make || *e.type != typeid(Plain<T>))
    fail_error("invalid_recording", e.path + ": there's no " + type_name(typeid(Plain<T>)) + " to make here");
  Internal internal;  // Replay's own construction: a hooked constructor passes it through
  return reinterpret_cast<Plain<T> (*)()>(e.make)();
}

template <class E, class = void>
struct HasWhat : std::false_type {};
template <class E>
struct HasWhat<E, std::void_t<decltype(std::declval<const E&>().what())>> : std::true_type {};

template <class E>
std::string what_of(const E& e) {
  if constexpr (HasWhat<E>::value)
    return e.what();
  else
    return (void)e, std::string();
}

/** An exception the recording names, at `path`: thrown by `raise`, recognised by `match`. */
struct ExceptionEntry {
  std::string path;
  std::string name;  ///< the type as the recording writes it
  const std::type_info* type = nullptr;
  void (*raise)() = nullptr;  ///< null where it's never played back
  /** 1: that type exactly; 2: a subclass of it; 0: anything else. Sets *what from what(), if it has one. */
  int (*match)(std::exception_ptr, std::string* what) = nullptr;
};

template <class E>
int match_exception(std::exception_ptr p, std::string* what) {
  try {
    std::rethrow_exception(p);
  } catch (const E& e) {
    if (what) *what = what_of(e);
    return typeid(e) == typeid(E) ? 1 : 2;
  } catch (...) {
    return 0;
  }
}

template <class E>
ExceptionEntry exception(const char* path, const char* name, void (*raise)()) {
  return {path, name, &typeid(E), raise, &match_exception<E>};
}

}  // namespace replay
