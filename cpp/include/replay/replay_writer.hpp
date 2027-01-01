/**
 * @file replay_writer.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Values written as JSON, for failure reports.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `Writer<T>`, `writable_v<T>`
 *
 *   Whether, and how, a value of type T is written as JSON.
 *
 * - `write_json(v)`, `args_json(a...)`
 *
 *   A value's JSON, or {"type": its type's name}; arguments'.
 *
 * - `character_json`
 *
 *   A character as a recording writes it (failures.cpp).
 */

#pragma once

#include <array>
#include <cstddef>
#include <limits>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <tuple>
#include <type_traits>
#include <typeinfo>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#include "json.h"
#include "replay_core.hpp"
#include "replay_literals.hpp"

namespace replay {

template <class T, class = void>
struct Writer {
  static constexpr bool known = false;
};
template <class T>
constexpr bool writable_v = Writer<Plain<T>>::known;

template <class T>
Json write_json(const T& v);

/**
 * A character as a recording writes it, {"type": "char", "value": "a"}: the
 * character itself when its code is a Unicode character no more than `max`,
 * otherwise the code (failures.cpp).
 */
Json character_json(long long code, long long max, const std::type_info& type);

template <class T>
struct Writer<T, std::enable_if_t<std::is_arithmetic_v<T>>> {
  static constexpr bool known = true;
  static Json write(T v) {
    if constexpr (std::is_same_v<T, bool>) {
      return Json::boolean(v);
    } else if constexpr (is_char_v<T>) {
      constexpr bool unit = std::is_same_v<T, char>
#if defined(__cpp_char8_t)
                            || std::is_same_v<T, char8_t>
#endif
          ;
      return character_json(static_cast<long long>(v), unit ? 0x7F : 0x10FFFF, typeid(T));
    } else if constexpr (std::is_integral_v<T>) {
      if constexpr (std::is_unsigned_v<T> && sizeof(T) >= sizeof(long long)) {
        if (v > static_cast<T>(std::numeric_limits<long long>::max())) return Json::number(static_cast<double>(v));
      }
      return Json(static_cast<long long>(v));
    } else {
      return Json::number(static_cast<double>(v));
    }
  }
};
template <>
struct Writer<std::string> {
  static constexpr bool known = true;
  static Json write(const std::string& v) { return Json(v); }
};
template <>
struct Writer<std::string_view> {
  static constexpr bool known = true;
  static Json write(std::string_view v) { return Json(std::string(v)); }
};
// No Writer for const char*: it may not point to a NUL-terminated string, so
// Replay doesn't read through it; a report gives its type.
template <class T>
struct Writer<std::optional<T>, std::enable_if_t<writable_v<T>>> {
  static constexpr bool known = true;
  static Json write(const std::optional<T>& v) { return v ? write_json(*v) : Json(); }
};
template <class A, class B>
struct Writer<std::pair<A, B>, std::enable_if_t<writable_v<A> && writable_v<B>>> {
  static constexpr bool known = true;
  static Json write(const std::pair<A, B>& v) { return Json::array().push(write_json(v.first)).push(write_json(v.second)); }
};
template <class... A>
struct Writer<std::tuple<A...>, std::enable_if_t<(writable_v<A> && ...)>> {
  static constexpr bool known = true;
  static Json write(const std::tuple<A...>& v) {
    Json j = Json::array();
    std::apply([&](const A&... a) { (j.push(write_json(a)), ...); }, v);
    return j;
  }
};
template <class C>
Json write_sequence(const C& c) {
  Json j = Json::array();
  for (const auto& e : c) j.push(write_json(e));
  return j;
}
template <class T, class A>
struct Writer<std::vector<T, A>, std::enable_if_t<writable_v<T>>> {
  static constexpr bool known = true;
  static Json write(const std::vector<T, A>& v) { return write_sequence(v); }
};
template <class T, std::size_t N>
struct Writer<std::array<T, N>, std::enable_if_t<writable_v<T>>> {
  static constexpr bool known = true;
  static Json write(const std::array<T, N>& v) { return write_sequence(v); }
};
template <class T, class C, class A>
struct Writer<std::set<T, C, A>, std::enable_if_t<writable_v<T>>> {
  static constexpr bool known = true;
  static Json write(const std::set<T, C, A>& v) { return write_sequence(v); }
};
template <class T, class H, class E, class A>
struct Writer<std::unordered_set<T, H, E, A>, std::enable_if_t<writable_v<T>>> {
  static constexpr bool known = true;
  static Json write(const std::unordered_set<T, H, E, A>& v) { return write_sequence(v); }
};
/** A map: an object when its keys are strings, otherwise key-value pairs. */
template <class M>
Json write_map(const M& m) {
  using K = typename M::key_type;
  if constexpr (std::is_same_v<K, std::string> || std::is_same_v<K, std::string_view>) {
    Json j = Json::object();
    for (const auto& kv : m) j.set(std::string(kv.first), write_json(kv.second));
    return j;
  } else {
    Json j = Json::array();
    for (const auto& kv : m) j.push(Json::array().push(write_json(kv.first)).push(write_json(kv.second)));
    return j;
  }
}
template <class K, class V, class C, class A>
struct Writer<std::map<K, V, C, A>, std::enable_if_t<writable_v<K> && writable_v<V>>> {
  static constexpr bool known = true;
  static Json write(const std::map<K, V, C, A>& v) { return write_map(v); }
};
template <class K, class V, class H, class E, class A>
struct Writer<std::unordered_map<K, V, H, E, A>, std::enable_if_t<writable_v<K> && writable_v<V>>> {
  static constexpr bool known = true;
  static Json write(const std::unordered_map<K, V, H, E, A>& v) { return write_map(v); }
};

/** A value as JSON for a failure report: its JSON form, or {"type": its type's name}. */
template <class T>
Json write_json(const T& v) {
  if constexpr (writable_v<T>) {
    return Writer<Plain<T>>::write(v);
  } else {
    (void)v;
    return Json::object().set("type", type_name(typeid(Plain<T>)));
  }
}

template <class... A>
Json args_json(const A&... a) {
  Json j = Json::array();
  (j.push(write_json(a)), ...);
  return j;
}

}  // namespace replay
