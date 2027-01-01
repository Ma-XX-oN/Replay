/**
 * @file replay_signatures.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief A function's overload chosen by its parameter types, and its parts.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `sig<A...>::of`, `csig<A...>::of`
 *
 *   The overload of a function that takes A..., non-const or const.
 *
 * - `Traits<M>`, `ArgT<P, I>`, `RetT<P>`
 *
 *   A function's class, parameter types and return type.
 *
 * - `code_address(m)`
 *
 *   The code address in a pointer to a non-virtual member function.
 */

#pragma once

#include <cstddef>
#include <cstring>
#include <tuple>

namespace replay {

/**
 * sig<int>::of(&Array::set) is the non-const set(int); csig for a const one.
 * sig also takes a free function or a static member, such as
 * sig<int, int>::of(&less).
 */
template <class... A>
struct sig {
  template <class C, class R>
  static constexpr auto of(R (C::*p)(A...)) { return p; }
  template <class R>
  static constexpr auto of(R (*p)(A...)) { return p; }
};
template <class... A>
struct csig {
  template <class C, class R>
  static constexpr auto of(R (C::*p)(A...) const) { return p; }
};

template <class M>
struct Traits;
template <class C, class R, class... A>
struct Traits<R (C::*)(A...)> {
  using Class = C;
  using Ret = R;
  using Params = std::tuple<A...>;
};
template <class C, class R, class... A>
struct Traits<R (C::*)(A...) const> {
  using Class = C;
  using Ret = R;
  using Params = std::tuple<A...>;
};
/** A free function or a static member: no class, no receiver. */
template <class R, class... A>
struct Traits<R (*)(A...)> {
  using Class = void;
  using Ret = R;
  using Params = std::tuple<A...>;
};

/** void (*)(A...) for a tuple of parameter types: its typeid spells them as the compiler does. */
template <class Tuple>
struct FnPtrOf;
template <class... A>
struct FnPtrOf<std::tuple<A...>> {
  using type = void (*)(A...);
};

/** Whether a pointer to member function is to a const-qualified one. */
template <class M>
struct IsConstMember : std::false_type {};
template <class C, class R, class... A>
struct IsConstMember<R (C::*)(A...) const> : std::true_type {};

/** Parameter I's type and the return type of the member function P: a value's type, in generated code. */
template <auto P, std::size_t I>
using ArgT = std::tuple_element_t<I, typename Traits<decltype(P)>::Params>;
template <auto P>
using RetT = typename Traits<decltype(P)>::Ret;

/** The code address in a pointer to a non-virtual member function (its first word). */
template <class M>
void* code_address(M m) {
  void* p;
  static_assert(sizeof(m) >= sizeof(p), "unexpected member pointer size");
  std::memcpy(&p, &m, sizeof p);
  return p;
}

}  // namespace replay
