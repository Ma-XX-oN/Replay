/**
 * @file replay_symbol_map.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief The SymbolMap replay_gen.py builds, and its function entries.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `Entry`, `SymbolMap`, `make_map`
 *
 *   One function the recording names, and the whole map.
 *
 * - `method<P>`, `constructor<C, A...>`
 *
 *   A top-level function or constructor, called with recorded arguments.
 *
 * - `FactCheck`
 *
 *   A check of one of calibration's facts on one of the recording's types.
 *
 * - `Steal<Tag, P>`, `member<Tag, Owner>`
 *
 *   A private member a dotted name reaches.
 */

#pragma once

#include <cstddef>
#include <functional>
#include <initializer_list>
#include <memory>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

#include "replay_signatures.hpp"
#include "replay_objects.hpp"
#include "replay_harness_objects.hpp"

namespace replay {

/** One hook for one variant of a constructor (Itanium's C1 and C2 may both exist). */
struct CtorVariant {
  void* replacement = nullptr;
  void** original = nullptr;  ///< where frida-gum puts the trampoline
  void** target = nullptr;    ///< where the variant's own code address goes, or null
};

/**
 * A check, before the first record (implementation view), that a fact
 * calibration measured on its probe classes holds for one of the recording's
 * own types: `key` names the type and the fact, so that each is checked once;
 * `run` returns "" when it holds, else what didn't.
 */
struct FactCheck {
  std::string key;
  std::function<std::string()> run;
};

struct Entry {
  std::string id;   ///< full function identifier, as in the recording
  std::string new_id;  ///< hooked constructor: its `new T::T(...)` identifier, when the recording names it
  std::string new_array_id;  ///< hooked constructor: its `new[] T::T(...)` identifier, when the recording names it
  std::string cls;  ///< the class it belongs to
  bool ctor = false;
  bool free = false;  ///< a free function or a static member: called with no receiver
  /** Constructor or hooked member function: typeid(void (*)(A...)), to find its symbol. */
  const std::type_info* params = nullptr;
  bool method_const = false;                                     ///< hooked member function: const-qualified
  std::function<void*(const Args&, std::string&)> construct;     ///< top-level constructor
  std::function<Ret(void*, const Args&, std::string&)> call;     ///< top-level method, or a check
  bool hooked = false;                                           ///< intercepted (implementation view)
  bool optional = false;                                         ///< a hook that may find nothing to patch
  void* target = nullptr;                                        ///< method's code
  void* replacement = nullptr;                                   ///< its hook
  void** original = nullptr;                                     ///< where frida-gum puts the trampoline
  std::vector<CtorVariant> ctor_hooks;                           ///< hooked constructor: hook per variant
  /** Hooked: its by-value parameter types that calibration didn't settle how this toolchain passes, if any. */
  std::string unsettled;
  /** Hooked: calibration's facts its hook relies on, checked on its own types before the first record. */
  std::vector<FactCheck> fact_checks;
};

struct MemberEntry {
  std::string cls;     ///< owning class
  std::string member;  ///< member name
  std::function<const void*(const void*)> address;  ///< member address from the owner's
};

struct SymbolMap {
  std::vector<Entry> entries;
  std::vector<MemberEntry> members;
  std::vector<ValueEntry> values;
  std::vector<ExceptionEntry> exceptions;
};

/** The map, with each type's assignment and copy-constructor hooks spliced into its entries. */
inline SymbolMap make_map(std::vector<Entry> entries, std::vector<MemberEntry> members,
                          std::vector<ValueEntry> values, std::vector<ExceptionEntry> exceptions,
                          std::initializer_list<std::vector<Entry>> assignments = {}) {
  for (const auto& group : assignments) entries.insert(entries.end(), group.begin(), group.end());
  return {std::move(entries), std::move(members), std::move(values), std::move(exceptions)};
}

template <class P, std::size_t... I>
bool fill_all(std::tuple<Held<std::tuple_element_t<I, P>>...>& held, const Args& args, std::string& err,
              std::index_sequence<I...>) {
  if (args.size() != sizeof...(I)) {
    err = "expects " + std::to_string(sizeof...(I)) + " arguments, the recording gives " + std::to_string(args.size());
    return false;
  }
  return (std::get<I>(held).fill(args[I], err) && ... && true);
}

template <auto P, std::size_t... I>
Ret call_with(void* self, const Args& args, std::string& err, std::index_sequence<I...> seq) {
  using Tr = Traits<decltype(P)>;
  using C = typename Tr::Class;
  using R = typename Tr::Ret;
  using Params = typename Tr::Params;
  auto box = std::make_unique<Box<Held<std::tuple_element_t<I, Params>>...>>();
  auto& held = box->held;
  if (!fill_all<Params>(held, args, err, seq)) return Ret{};
  auto invoke = [&]() -> R {
    if constexpr (std::is_void_v<C>) {  // a free function: no receiver
      (void)self;
      return P(std::get<I>(held).pass()...);
    } else {
      return (static_cast<C*>(self)->*P)(std::get<I>(held).pass()...);
    }
  };
  Ret ret;
  if constexpr (std::is_void_v<R>) {
    invoke();
  } else if constexpr (std::is_reference_v<R>) {
    R r = invoke();
    ret = ret_of<R>(r);
  } else {
    auto slot = std::make_unique<Slot<R>>();  // Replay owns it, built straight from the call
    R& made = slot->emplace(invoke);
    keep(std::move(slot));
    ret = ret_of<R>(made);
  }
  ret.outs = {out_view<std::tuple_element_t<I, Params>>(std::get<I>(held))...};
  keep(std::move(box));
  return ret;
}

/** A top-level method or free function, or a function a check calls. */
template <auto P>
Entry method(const char* id, const char* cls) {
  Entry e;
  e.id = id;
  e.cls = cls;
  e.free = std::is_void_v<typename Traits<decltype(P)>::Class>;
  e.target = code_address(P);
  e.call = [](void* self, const Args& args, std::string& err) {
    return call_with<P>(self, args, err,
                        std::make_index_sequence<std::tuple_size_v<typename Traits<decltype(P)>::Params>>{});
  };
  return e;
}

template <class C, class... A, std::size_t... I>
void* construct_with(const Args& args, std::string& err, std::index_sequence<I...> seq) {
  using Params = std::tuple<A...>;
  auto box = std::make_unique<Box<Held<A>...>>();
  auto& held = box->held;
  if (!fill_all<Params>(held, args, err, seq)) return nullptr;
  auto slot = std::make_unique<Slot<C>>();
  C& obj = slot->construct(std::get<I>(held).pass()...);
  keep(std::move(slot));
  keep(std::move(box));
  return &obj;
}

/** A top-level constructor. */
template <class C, class... A>
Entry constructor(const char* id, const char* cls) {
  Entry e;
  e.id = id;
  e.cls = cls;
  e.ctor = true;
  e.params = &typeid(void (*)(A...));
  e.construct = [](const Args& args, std::string& err) {
    return construct_with<C, A...>(args, err, std::index_sequence_for<A...>{});
  };
  return e;
}

template <class Tag>
struct Member {
  static typename Tag::type ptr;
};
template <class Tag>
typename Tag::type Member<Tag>::ptr;

template <class Tag, typename Tag::type P>
struct Steal {
  struct Init {
    Init() { Member<Tag>::ptr = P; }
  };
  static Init init;
};
template <class Tag, typename Tag::type P>
typename Steal<Tag, P>::Init Steal<Tag, P>::init;

template <class Tag, class Owner>
MemberEntry member(const char* cls, const char* name) {
  return {cls, name, [](const void* owner) -> const void* {
            return &(static_cast<const Owner*>(owner)->*Member<Tag>::ptr);
          }};
}

}  // namespace replay
