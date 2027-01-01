/**
 * @file replay_literals.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief The literals the generated code writes a recorded value with.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `is_char_v<T>`, `bare_character`
 *
 *   A character type, which a recording writes with its type only.
 *
 * - `real<T>`, `number<T>`, `text<T>`, `typed_text<T>`
 *
 *   A bare number or string, or a typed one, at a position of type T.
 *
 * - `Elem<T>`
 *
 *   The element type of a container, for a braced list.
 *
 * - `equals`, `within`
 *
 *   Equality as the code tests it, and within an `epsilon`.
 */

#pragma once

#include <cmath>
#include <cstddef>
#include <limits>
#include <string>
#include <type_traits>
#include <typeinfo>

#include "replay_core.hpp"

namespace replay {

/**
 * A character type: char, wchar_t, char8_t, char16_t or char32_t. A recording
 * writes a character with its type, {"type": "char", "value": "a"}, and a
 * bare string or number where one goes is an ERROR (REPLAY.md "C++ objects
 * and constructors", Values). signed char and unsigned char are integers.
 */
template <class T>
struct IsChar : std::false_type {};
template <> struct IsChar<char> : std::true_type {};
template <> struct IsChar<wchar_t> : std::true_type {};
#if defined(__cpp_char8_t)
template <> struct IsChar<char8_t> : std::true_type {};
#endif
template <> struct IsChar<char16_t> : std::true_type {};
template <> struct IsChar<char32_t> : std::true_type {};
template <class T>
constexpr bool is_char_v = IsChar<std::remove_cv_t<T>>::value;

/** ERROR: a bare string or number, as `written`, where a character of `type` goes (failures.cpp). */
[[noreturn]] void bare_character(const std::string& written, const std::type_info& type);

/**
 * A number with a fraction, written both as a double and as a long double
 * literal: the one a program would write where a T goes, so a long double
 * keeps the digits a double can't hold.
 */
template <class T>
constexpr auto real(double d, long double ld) {
  if constexpr (std::is_same_v<std::remove_cv_t<std::remove_reference_t<T>>, long double>) {
    (void)d;
    return ld;
  } else {
    (void)ld;
    return d;
  }
}

/**
 * A bare JSON number at a position of type T: the literal's own value, which
 * converts as the literal would in the program. It stays a constant
 * expression, so a braced list checks narrowing as the program's would, and
 * an integer 0 stays a null pointer where only a null pointer converts.
 * Where a character goes, an ERROR, since a character is written with its
 * type.
 */
template <class T, class V>
constexpr auto number(V n) {
  using P = Plain<T>;
  if constexpr (is_char_v<P>) {
    bare_character(std::to_string(n), typeid(P));
    return P{};
  } else if constexpr (std::is_integral_v<V> && !std::is_convertible_v<V, P> &&
                       std::is_convertible_v<std::nullptr_t, P>) {
    if (n != 0) fail_error("invalid_recording", std::to_string(n) + " where a " + type_name(typeid(P)) + " goes");
    return P(nullptr);
  } else {
    return n;
  }
}

/**
 * The code point of a one-character UTF-8 string, which must be no more than
 * `max`; ERROR for anything else, naming `type` (failures.cpp).
 */
char32_t one_character(const char* s, std::size_t n, char32_t max, const std::type_info& type);

/**
 * A bare JSON string at a position of type T: the string literal itself,
 * which then converts as it would in the program. Where a character goes, an
 * ERROR, since a character is written with its type.
 */
template <class T, std::size_t N>
decltype(auto) text(const char (&s)[N]) {
  using P = Plain<T>;
  if constexpr (is_char_v<P>) {
    bare_character("\"" + std::string(s, N - 1) + "\"", typeid(P));
    return P{};
  } else {
    return (s);
  }
}

/**
 * The string in a value written with its type, {"type": "T", "value": "..."}:
 * where T is a character type, the one character it holds, which must fit in
 * T, and in a char or char8_t, which hold UTF-8 code units, be ASCII;
 * otherwise the string literal itself, as in T{"..."}.
 */
template <class T, std::size_t N>
decltype(auto) typed_text(const char (&s)[N]) {
  using P = Plain<T>;
  if constexpr (is_char_v<P>) {
    constexpr bool unit = std::is_same_v<P, char>
#if defined(__cpp_char8_t)
                          || std::is_same_v<P, char8_t>
#endif
        ;
    constexpr char32_t max = unit ? 0x7F : static_cast<char32_t>(std::numeric_limits<P>::max());
    return static_cast<P>(one_character(s, N - 1, max, typeid(P)));
  } else {
    return (s);
  }
}

/** The element type of a container, for the elements of a braced list; void for anything else. */
template <class T, class = void>
struct ElemOf {
  using type = void;
};
template <class T>
struct ElemOf<T, std::void_t<typename T::value_type>> {
  using type = typename T::value_type;
};
template <class T>
using Elem = typename ElemOf<Plain<T>>::type;

/**
 * Equality as the code would test it, with operator==: a `const char*` is a
 * pointer like any other, and a recording that means its characters says so
 * with `compare`. NaN equals NaN, for a NaN the recording writes.
 */
template <class T>
bool equals(const T& a, const T& b) {
  if constexpr (std::is_floating_point_v<T>)
    return a == b || (std::isnan(a) && std::isnan(b));
  else
    return a == b;
}

/** A floating-point value within `epsilon` of `expected` (REPLAY.md "Values"). */
template <class T>
bool within(const T& a, long double expected, long double epsilon) {
  return std::fabs(static_cast<long double>(a) - expected) <= epsilon;
}

}  // namespace replay
