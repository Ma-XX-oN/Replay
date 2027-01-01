/**
 * @file replay_objects.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Objects, pointers, arguments, and what a call returned.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `PointerLike<T>`, `ObjectT<R>`
 *
 *   A raw or smart pointer, and the object a function returns.
 *
 * - `View`, `view_of<A>`
 *
 *   What a call sees of one argument.
 *
 * - `Arg`, `Held<P>`
 *
 *   An argument Replay passes, and the parameter filled from it.
 *
 * - `Ret`, `ret_of<R>`, `out_view<P>`
 *
 *   What a call returned, and an out parameter afterwards.
 */

#pragma once

#include <memory>
#include <new>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

#include "replay_core.hpp"
#include "replay_writer.hpp"
#include "replay_bound.hpp"
#include "replay_entries.hpp"
#include "replay_signatures.hpp"

namespace replay {

/** A raw or smart pointer: a set on its result names the object it points to. */
template <class T>
struct PointerLike : std::false_type {};
template <class T>
struct PointerLike<T*> : std::true_type {
  using Pointee = std::remove_const_t<T>;
  static const void* get(T* p) { return p; }
};
template <class T, class D>
struct PointerLike<std::unique_ptr<T, D>> : std::true_type {
  using Pointee = std::remove_const_t<T>;
  static const void* get(const std::unique_ptr<T, D>& p) { return p.get(); }
};
template <class T>
struct PointerLike<std::shared_ptr<T>> : std::true_type {
  using Pointee = std::remove_const_t<T>;
  static const void* get(const std::shared_ptr<T>& p) { return p.get(); }
};
template <class T>
constexpr bool is_pointer_like_v = PointerLike<Plain<T>>::value;

/** The type of the object a function returns: what a pointer points to, or the plain type. */
template <class R, class = void>
struct ObjectOf {
  using type = Plain<R>;
};
template <class R>
struct ObjectOf<R, std::enable_if_t<is_pointer_like_v<R> && !writable_v<R>>> {
  using type = typename PointerLike<Plain<R>>::Pointee;
};
template <class R>
using ObjectT = typename ObjectOf<R>::type;

/** The object an argument refers to: a reference's or pointer's, or a by-value parameter itself. */
template <class A, class V>
const void* address_of(V& v) {
  if constexpr (std::is_pointer_v<Plain<A>> && std::is_function_v<std::remove_pointer_t<Plain<A>>>)
    return reinterpret_cast<const void*>(v);  // a function pointer: no implicit conversion to void*
  else if constexpr (std::is_pointer_v<Plain<A>>)
    return v;
  else
    return &v;
}

/** What a call sees of one argument: the object it is, and the value, for comparisons. */
struct View {
  const void* identity = nullptr;  ///< an object: what a reference or pointer refers to, or the parameter
  const void* addr = nullptr;      ///< the value itself
  const std::type_info* type = nullptr;
  Copier copy = nullptr;
  bool refers = false;             ///< identity is what a reference or pointer refers to, not a by-value copy
};

template <class A, class V>
View view_of(V& v) {
  return {address_of<A>(v), &v, &typeid(Plain<A>), &typed_copy<Plain<A>>,
          std::is_reference_v<A> || std::is_pointer_v<Plain<A>>};
}

/** A recorded argument Replay passes: a value it makes, a bound value or object, or a copy or move. */
struct Arg {
  const ValueEntry* value = nullptr;        ///< a value the recording writes
  std::shared_ptr<const TypedValue> typed;  ///< a value bound to a name
  void* object = nullptr;                   ///< an object bound to a name (for a pointer, what it points to)
  bool out_only = false;                    ///< an out parameter with no value: it starts default-constructed
  bool source = false;                      ///< a by-value object copied or moved from `object`
  bool move = false;
};
using Args = std::vector<Arg>;

/**
 * A parameter of type P, filled from an Arg: a value is made in place, as
 * the program would make it; an object is referred to; a by-value object is
 * copied or moved from the one Replay holds, straight into the parameter.
 */
template <class P>
struct Held {
  using T = Plain<P>;
  alignas(T) unsigned char storage[sizeof(T)];
  T* made = nullptr;
  void* object = nullptr;
  bool source = false;
  bool move = false;

  Held() = default;
  Held(const Held&) = delete;
  Held& operator=(const Held&) = delete;
  ~Held() {
    if (made) made->~T();
  }

  bool fill(const Arg& a, std::string& err) {
    if (a.value || a.typed || a.out_only) {
      // Replay's own construction, as an argument of a top-level record: a
      // hooked constructor, such as one of the next layer's classes, passes it.
      Internal internal;
      if constexpr (std::is_abstract_v<T>) {
        err = "a value of an abstract type can't be made";
        return false;
      } else if (a.value) {
        made = ::new (static_cast<void*>(storage)) T(make_value<T>(*a.value));
      } else if (a.typed) {
        if (*a.typed->type != typeid(T) || !a.typed->data) {
          err = "the value bound to the name isn't a " + type_name(typeid(T));
          return false;
        }
        if constexpr (std::is_lvalue_reference_v<P> && std::is_const_v<std::remove_reference_t<P>>) {
          object = a.typed->data.get();  // a const reference to the value the name stands for: nothing copied
        } else if constexpr (keepable_v<T>) {
          made = ::new (static_cast<void*>(storage)) T(*static_cast<const T*>(a.typed->data.get()));
        } else {
          err = "a value of type " + type_name(typeid(T)) + " can't be passed by name";
          return false;
        }
      } else {
        if constexpr (std::is_default_constructible_v<T>) {
          made = ::new (static_cast<void*>(storage)) T();
        } else {
          err = "an out parameter of type " + type_name(typeid(T)) + " needs a value to start from";
          return false;
        }
      }
      return true;
    }
    object = a.object;
    source = a.source;
    move = a.move;
    if (!object && !std::is_pointer_v<T>) {
      err = "an argument of type " + type_name(typeid(T)) + " needs a value or a bound object";
      return false;
    }
    return true;
  }

  P pass() {
    if constexpr (std::is_lvalue_reference_v<P>) {
      if (made) return *made;
      return *static_cast<T*>(object);
    } else if constexpr (std::is_rvalue_reference_v<P>) {
      if (made) return std::move(*made);
      return std::move(*static_cast<T*>(object));
    } else if constexpr (std::is_pointer_v<T>) {
      if (made) return *made;
      if constexpr (std::is_function_v<std::remove_pointer_t<T>>)
        return reinterpret_cast<T>(object);  // a function pointer: static_cast can't take one from void*
      else
        return static_cast<T>(object);
    } else {
      if (made) return std::move(*made);
      T& from = *static_cast<T*>(object);
      if constexpr (std::is_copy_constructible_v<T>) {
        if (source && move) return T(std::move(from));
        return T(from);
      } else {
        return T(std::move(from));
      }
    }
  }
};

/** What a call returned: a value, or an object (REPLAY.md "Returned objects"). */
struct Ret {
  Json value;                          ///< its JSON, for reports; null for an object
  const void* addr = nullptr;          ///< the value itself, for comparisons
  const std::type_info* vtype = nullptr;
  Copier copy = nullptr;
  const void* object = nullptr;        ///< an object: where it is
  bool reference = false;              ///< returned by reference: `object` is the object referred to
  bool trivial = false;                ///< trivially copyable: copied or moved with no call to hook
  const std::type_info* type = nullptr;
  const void* slot = nullptr;          ///< by value through a hidden pointer: the caller's object
  std::vector<View> outs;              ///< top-level call: each out parameter afterwards (empty View for others)
};

/** The type a member function returns, as a plain type: for a member declared by a result's `set`. */
template <auto P>
using RetOf = Plain<typename Traits<decltype(P)>::Ret>;

/** A value Replay can write as JSON is a value; any other class, or a pointer, is an object. */
template <class R>
Ret ret_of(const Plain<R>& r) {
  Ret ret;
  ret.addr = &r;
  ret.vtype = &typeid(Plain<R>);
  ret.copy = &typed_copy<Plain<R>>;
  if constexpr (writable_v<R>) {
    ret.value = write_json(r);
  } else if constexpr (is_pointer_like_v<R>) {
    // The object pointed to, which stays put however the pointer is moved;
    // a null pointer is the value null. A report names the pointer's own type.
    ret.object = PointerLike<Plain<R>>::get(r);
    ret.reference = true;
    ret.type = &typeid(Plain<R>);
  } else if constexpr (std::is_class_v<Plain<R>>) {
    ret.object = &r;
    ret.reference = std::is_reference_v<R>;
    ret.trivial = std::is_trivially_copyable_v<Plain<R>>;
    ret.type = &typeid(Plain<R>);
  } else {
    ret.value = write_json(r);
  }
  return ret;
}

/** A top-level call's out parameter afterwards: a View of its value, or an empty View. */
template <class P>
View out_view(Held<P>& h) {
  if constexpr (std::is_lvalue_reference_v<P> && !std::is_const_v<std::remove_reference_t<P>>) {
    if (h.made) return {nullptr, h.made, &typeid(Plain<P>), &typed_copy<Plain<P>>};
  }
  return View{};
}

}  // namespace replay
