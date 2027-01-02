/**
 * @file replay_core.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief What every part of Replay's C++ harness interface uses.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `Plain<T>`
 *
 *   T without const, volatile or reference: the type a value is kept as.
 *
 * - `type_name`, `fail_error`, `compare_failed`, `bound_address`
 *
 *   The engine's functions, which the generated code and the templates call.
 *
 * - `bound<T>(name)`, `bound_any(name)`
 *
 *   A name inside a value: a copy of what it is bound to.
 *
 * - `Internal`
 *
 *   While one exists, Replay itself is calling the code: hooks pass calls.
 */

#pragma once

#include <string>
#include <type_traits>
#include <typeinfo>

namespace replay {

template <class T>
using Plain = std::remove_cv_t<std::remove_reference_t<T>>;

/** A type's name as the source writes it (failures.cpp). */
std::string type_name(const std::type_info& type);
/** Writes an ERROR result with `reason`, `message`, the counts and the running record, and ends the process (failures.cpp). */
[[noreturn]] void fail_error(const std::string& reason, const std::string& message);

/** Notes that call `index` (1-based) of a `compare` list failed, for the report; returns false (failures.cpp). */
bool compare_failed(int index);

/**
 * names.cpp: where the object or value bound to `name` is, for a name
 * inside a value the generated code makes; ERROR if it isn't bound, or is a
 * value of a type other than `type`.
 */
const void* bound_address(const char* name, const std::type_info& type);

/**
 * A name inside a value, such as the {"get": "x"} in [{"get": "x"}, 3]: a
 * copy of what it's bound to, made when the value is, at run time, as the
 * program copies a named object into a braced list (REPLAY.md "Values").
 */
template <class T>
std::remove_cv_t<std::remove_reference_t<T>> bound(const char* name) {
  using U = std::remove_cv_t<std::remove_reference_t<T>>;
  return *static_cast<const U*>(bound_address(name, typeid(U)));
}

/** A name inside a construction's arguments, whose parameter types the generated code doesn't know. */
struct BoundAny {
  const char* name;
  template <class U>
  operator U() const {
    return bound<U>(name);
  }
};
inline BoundAny bound_any(const char* name) { return {name}; }

/** While one exists, Replay itself is calling the code: hooks pass calls straight through. */
class Internal {
 public:
  Internal();
  ~Internal();
  Internal(const Internal&) = delete;
  Internal& operator=(const Internal&) = delete;

 private:
  bool previous_;
};

}  // namespace replay
