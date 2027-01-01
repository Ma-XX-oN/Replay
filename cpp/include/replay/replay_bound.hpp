/**
 * @file replay_bound.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Values bound to names: a `set`, then a `get`.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `TypedValue`
 *
 *   A value bound to a name: its copy, its equality and its JSON.
 *
 * - `typed_copy<T>`, `typed_made<T>`
 *
 *   A run's value kept for a name; the recorded value a name stands for.
 *
 * - `keepable_v<T>`
 *
 *   Whether Replay can safely keep a copy of a T.
 */

#pragma once

#include <memory>
#include <type_traits>
#include <typeinfo>

#include "replay_core.hpp"
#include "replay_literals.hpp"
#include "replay_writer.hpp"

namespace replay {

template <class T, class = void>
struct HasEqual : std::false_type {};
template <class T>
struct HasEqual<T, std::void_t<decltype(std::declval<const T&>() == std::declval<const T&>())>> : std::true_type {};

/**
 * Whether Replay can safely keep a copy of a T bound to a name: a value it
 * can write as JSON, whose elements are values too, a trivially copyable
 * class, an enum, or a raw pointer, kept and compared by its address.  (A
 * container of non-copyable elements claims to be copyable, so the type
 * traits alone can't say.)
 */
template <class T>
constexpr bool keepable_v = writable_v<T> || std::is_enum_v<T> || std::is_pointer_v<T> ||
                            (std::is_class_v<T> && std::is_trivially_copyable_v<T>);

/** A value bound to a name: a copy of it, its equality, and its JSON for reports. */
struct TypedValue {
  const std::type_info* type = nullptr;
  std::shared_ptr<void> data;  ///< a copy, or null when Replay can't keep one
  bool (*equal)(const void*, const void*) = nullptr;
  Json json;
};
using Copier = std::shared_ptr<const TypedValue> (*)(const void*);

template <class T>
std::shared_ptr<const TypedValue> typed_copy(const void* p) {
  auto tv = std::make_shared<TypedValue>();
  const T& v = *static_cast<const T*>(p);
  tv->type = &typeid(T);
  tv->json = write_json(v);
  if constexpr (keepable_v<T>) {
    Internal internal;  // Replay's own copy: hooks pass it through
    tv->data = std::shared_ptr<void>(new T(v), [](void* q) { delete static_cast<T*>(q); });
    if constexpr (HasEqual<T>::value) {
      tv->equal = [](const void* a, const void* b) {
        return equals<T>(*static_cast<const T*>(a), *static_cast<const T*>(b));
      };
    }
  }
  return tv;
}

/**
 * The value a name bound by a `set` with an exact `expected` stands for: the
 * recorded value, made as the recording writes it, straight into Replay's own
 * storage. It equals the value returned, so nothing of the run's is copied,
 * whatever its type (REPLAY.md "Names").
 */
template <class T>
std::shared_ptr<const TypedValue> typed_made(T (*make)()) {
  auto tv = std::make_shared<TypedValue>();
  tv->type = &typeid(T);
  {
    Internal internal;  // Replay's own construction: a hooked constructor passes it through
    tv->data = std::shared_ptr<void>(new T(make()), [](void* q) { delete static_cast<T*>(q); });
  }
  tv->json = write_json(*static_cast<const T*>(tv->data.get()));
  if constexpr (HasEqual<T>::value) {
    tv->equal = [](const void* a, const void* b) {
      return equals<T>(*static_cast<const T*>(a), *static_cast<const T*>(b));
    };
  }
  return tv;
}
using Recorded = std::shared_ptr<const TypedValue> (*)();

}  // namespace replay
