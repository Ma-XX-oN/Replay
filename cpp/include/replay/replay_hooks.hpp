/**
 * @file replay_hooks.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief The hooks that intercept calls in the implementation view.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `Hook<P>`, `hooked_method<P>`
 *
 *   A hooked method or free function, and its map entry.
 *
 * - `CtorHook`, `hooked_constructor<C, A...>`
 *
 *   A hooked constructor, telling a `new` from a plain one.
 *
 * - `copy_constructors<T>`, `assignments<P>`
 *
 *   Hooks that see a declared copy or move happen.
 *
 * - `run_hooked<R>`, `played_name<R>`
 *
 *   One matched call, run or played back; a result that is a name.
 *
 * - `hook_body`
 *
 *   A hook's body, which an exception leaves by leave_hook.
 */

#pragma once

#include <array>
#include <string>
#include <tuple>
#include <type_traits>
#include <vector>

#if defined(_MSC_VER) && defined(_M_ARM64)
#include <intrin.h>  // _AddressOfReturnAddress
#endif

#include "replay_calibrated.hpp"
#include "replay_fact_checks.hpp"
#include "replay_harness_objects.hpp"
#include "replay_symbol_map.hpp"

#ifdef REPLAY_INTERCEPT

namespace replay {

// A hook calls the original through frida-gum's trampoline. With MSVC that's a
// pointer to member, since a member function takes `this` before a hidden
// return pointer, unlike a free function. With the Itanium C++ ABI (GCC,
// Clang) it's a plain function pointer taking `this` first, which has the same
// calling convention there: a pointer to member can't hold every address,
// since on x86-64 its lowest bit marks a virtual function, and a trampoline
// can be at an odd address.
#if defined(_MSC_VER)
#define REPLAY_MEMBER_ORIGINAL 1
#endif

// Where calibration found that a call within a file can arrive without the
// ABI's stack alignment (GCC before 9, or with -fipa-stack-alignment), every
// hook realigns its stack on entry, since it may be called that way and
// needs the ABI's alignment itself.
#if REPLAY_REALIGN_HOOKS
#define REPLAY_HOOK_ENTRY __attribute__((force_align_arg_pointer))
#else
#define REPLAY_HOOK_ENTRY
#endif

// Where a replacement function's return address is, for leave_hook, taken in
// the replacement's own frame. On arm64 the return address arrives in the
// link register, which the replacement saves in its frame record; on x86-64
// it's on the stack where the call put it, which frida-gum's CPU context
// records, so leave_hook finds it there.
#if defined(__aarch64__) || defined(_M_ARM64)
#if defined(_MSC_VER)
#define REPLAY_HOOK_RETURN_SLOT() _AddressOfReturnAddress()
#else
#define REPLAY_HOOK_RETURN_SLOT() (static_cast<void**>(__builtin_frame_address(0)) + 1)
#endif
#else
#define REPLAY_HOOK_RETURN_SLOT() nullptr
#endif

/**
 * A hook's body, which its replacement function runs; `return_slot` is
 * REPLAY_HOOK_RETURN_SLOT() there. An exception leaving it leaves the hook by
 * leave_hook, as a return would have left it through frida-gum's trampoline.
 */
template <class F>
decltype(auto) hook_body(void* return_slot, F&& body) {
  const unsigned depth = enter_hook();
  try {
    return body();
  } catch (...) {
    leave_hook(depth, return_slot);
    throw;
  }
}

/** Whether a hook reads where an R it returns lands (run_hooked): a class returned by value, not a value Replay writes. */
template <class R>
constexpr bool class_by_value_v = !std::is_void_v<R> && !std::is_reference_v<R> && !writable_v<R> &&
                                  !is_pointer_like_v<R> && std::is_class_v<Plain<R>>;

/** After a matched call, out parameter `index`: checked when the call was real, written when played back. */
template <class P, class V>
void after_param(const CallState& call, std::size_t index, bool real, V& v) {
  if constexpr (std::is_lvalue_reference_v<P> && !std::is_const_v<std::remove_reference_t<P>>) {
    using T = Plain<P>;
    if (!out_form(call, index)) return;
    if (real) {
      out_real(call, index, view_of<P>(v));
      return;
    }
    const ValueEntry* e = out_played(call, index);
    if (!e) return;
    if constexpr (std::is_copy_assignable_v<T> || std::is_move_assignable_v<T>) {
      v = make_value<T>(*e);
      out_bind(call, index, &v, &typed_copy<T>);
    } else {
      fail_error("invalid_recording", "an out parameter of type " + type_name(typeid(T)) + " can't be assigned to");
    }
  } else {
    (void)call, (void)index, (void)real, (void)v;
  }
}

template <class... P, class... V>
void after_params(const CallState& call, bool real, V&... v) {
  std::size_t index = 0;
  (after_param<P>(call, index++, real, v), ...);
  (void)index;
}

/** A played-back call's result, when the recording writes it as a value. */
template <class R>
R played_value_of(const CallState& call, const ValueEntry& e) {
  using T = Plain<R>;
  if constexpr (std::is_abstract_v<T>) {
    (void)call;
    fail_error("invalid_recording", e.path + ": a value of an abstract type can't be made");
  } else {
    if (played_binds(call)) {
      T bound = make_value<T>(e);  // a second, equal value for the name; the first goes to the caller
      played_bind(call, &bound, &typed_copy<T>);
    }
    if constexpr (std::is_reference_v<R>) {
      auto kept = std::make_unique<Slot<T>>();  // Replay owns the value; the caller gets a reference to it
      T& made = kept->emplace([&] { return make_value<T>(e); });
      keep(std::move(kept));
      return made;
    } else {
      return make_value<T>(e);
    }
  }
}

/**
 * A played-back call's result written as a name, {"get": name} (REPLAY.md
 * "Results"): what the name is bound to, the object itself by pointer or
 * reference, or a copy of the value. A smart pointer can't be one, since the
 * object it would own is bound already, nor can a class that can't be copied.
 */
template <class R>
R played_name(const CallState& call, const char* name) {
  using T = Plain<R>;
  if constexpr (std::is_reference_v<R>) {
    (void)call;
    return *static_cast<T*>(const_cast<void*>(bound_address(name, typeid(T))));
  } else if constexpr (std::is_pointer_v<T> && std::is_object_v<std::remove_pointer_t<T>>) {
    (void)call;
    using U = std::remove_cv_t<std::remove_pointer_t<T>>;
    return static_cast<T>(const_cast<void*>(bound_address(name, typeid(U))));
  } else if constexpr ((is_pointer_like_v<R> && !std::is_pointer_v<T>) || !std::is_copy_constructible_v<T>) {
    (void)call;
    fail_error("invalid_recording", std::string(name) + ": a played-back " + type_name(typeid(T)) +
                                        " can't be what a name is bound to");
  } else {
    T value = bound<T>(name);
    if (played_binds(call)) played_bind(call, &value, &typed_copy<T>);
    return value;
  }
}

/**
 * One matched call: run it for real, or play it back when it raises the
 * signal. `after` handles its out parameters. A class returned by value
 * through a hidden pointer lands in the caller's object, which the hook's own
 * copy of the result isn't unless the compiler applied NRVO, so the pointer is
 * read as the call arrived (REPLAY.md "C++ objects and constructors").
 */
template <class R, class F, class G>
R run_hooked(const char* id, const void* self, const Json& args, const View* views, F&& original, G&& after) {
  const void* slot = nullptr;
  if constexpr (!std::is_void_v<R> && !std::is_reference_v<R> && !writable_v<R> && !is_pointer_like_v<R> &&
                std::is_class_v<Plain<R>>) {
    int where = result_where<Plain<R>>(self != nullptr);  // no receiver: a free function or a static member
    if (where >= 0) slot = return_slot(where);
  }
  CallState call = begin_call(id, self, args, false, views);
  if (call.pass) return original();
  Env env;
  save_gum(&env);
  push_env(&env);
  if (REPLAY_SETJMP(env) == 0) {
    try {
      if constexpr (std::is_void_v<R>) {
        original();
        pop_env();
        after(call, true);
        end_real(call, Ret{}, self);
        return;
      } else {
        R r = original();
        pop_env();
        after(call, true);
        Ret ret = ret_of<R>(r);
        ret.slot = slot;
        end_real(call, ret, self);
        return r;
      }
    } catch (...) {
      std::exception_ptr e = std::current_exception();
      pop_env();
      restore_gum(&env);  // the exception skipped the leave bookkeeping of any hooks it passed
      end_real_exception(call, id, e);
      std::rethrow_exception(e);  // the exception the recording expects: on to the code under test
    }
  }
  pop_env();
  restore_gum(&env);
  const Json& form = end_played_back(call);
  after(call, false);
  if constexpr (std::is_void_v<R>) {
    (void)form;
    return;
  } else {
    if (form.has("get")) return played_name<R>(call, form["get"].s.c_str());
    if (const ValueEntry* v = played_value(call)) return played_value_of<R>(call, *v);
    if constexpr (std::is_class_v<Plain<R>> || is_pointer_like_v<R> || std::is_reference_v<R>)
      return played_back_object<R>(call, form, id, slot);
    else
      return Plain<R>{};  // a value the recording doesn't write, such as null
  }
}

/** The bytes of a by-value argument a hook passes on unchanged: trivially copyable, so the ABI passes it alike. */
template <class T>
struct alignas(T) Bits {
  unsigned char bytes[sizeof(T)];
};

/**
 * A hook's parameter for a parameter of type A. A class template, not an
 * alias: MSVC 19.52 expands an alias template that calls a constexpr function
 * template with another template's pack, so Hook's specialization instantiated
 * second failed (error C3528; Developer Community 11199394).
 */
template <class A>
struct HookParamOf {
  using type = std::conditional_t<indirect_v<A>(), Plain<A>&, std::conditional_t<passed_bits_v<A>(), Bits<Plain<A>>, A>>;
};

/** A hook's parameter as the parameter it stands for: the object a stand-in's bytes are. */
template <class A, class V>
decltype(auto) param_of(V& v) {
  if constexpr (passed_bits_v<A>())
    return *std::launder(reinterpret_cast<Plain<A>*>(&v));
  else
    return (v);
}

template <class A, class V>
void destroy_one(V& v) {
  if constexpr (indirect_v<A>() || passed_bits_v<A>())
    v.~V();
  else
    (void)v;
}

/**
 * Where the function called destroys its by-value arguments (MSVC's ABI, as
 * calibration measured), a played-back call's hook does, since the function
 * doesn't run.
 */
template <class... A, class... V>
void destroy_played_back(V&... v) {
#if REPLAY_CALLEE_DESTROYS
  (destroy_one<A>(v), ...);
#else
  ((void)v, ...);
#endif
}

template <auto P, class M = decltype(P)>
struct Hook;

template <auto P, class C, class R, class... A>
struct Hook<P, R (C::*)(A...)> {
  static inline const char* id = nullptr;
#ifdef REPLAY_MEMBER_ORIGINAL
  static inline R (Hook::*original)(typename HookParamOf<A>::type...) = nullptr;
  R call_original(typename HookParamOf<A>::type... a) { return (this->*original)(static_cast<typename HookParamOf<A>::type&&>(a)...); }
#else
  static inline R (*original)(Hook*, typename HookParamOf<A>::type...) = nullptr;
  R call_original(typename HookParamOf<A>::type... a) { return original(this, static_cast<typename HookParamOf<A>::type&&>(a)...); }
#endif

  REPLAY_HOOK_ENTRY R replacement(typename HookParamOf<A>::type... a) {
    return hook_body(REPLAY_HOOK_RETURN_SLOT(), [&]() -> R {
      const std::array<View, sizeof...(A) + 1> views{view_of<A>(param_of<A>(a))..., View{}};
      return run_hooked<R>(
          id, this, args_json(param_of<A>(a)...), views.data(),
          [&]() -> R { return call_original(static_cast<typename HookParamOf<A>::type&&>(a)...); },
          [&](const CallState& call, bool real) {
            after_params<A...>(call, real, param_of<A>(a)...);
            if (!real) destroy_played_back<A...>(param_of<A>(a)...);
          });
    });
  }
};

template <auto P, class C, class R, class... A>
struct Hook<P, R (C::*)(A...) const> {
  static inline const char* id = nullptr;
#ifdef REPLAY_MEMBER_ORIGINAL
  static inline R (Hook::*original)(typename HookParamOf<A>::type...) const = nullptr;
  R call_original(typename HookParamOf<A>::type... a) const { return (this->*original)(static_cast<typename HookParamOf<A>::type&&>(a)...); }
#else
  static inline R (*original)(const Hook*, typename HookParamOf<A>::type...) = nullptr;
  R call_original(typename HookParamOf<A>::type... a) const { return original(this, static_cast<typename HookParamOf<A>::type&&>(a)...); }
#endif

  REPLAY_HOOK_ENTRY R replacement(typename HookParamOf<A>::type... a) const {
    return hook_body(REPLAY_HOOK_RETURN_SLOT(), [&]() -> R {
      const std::array<View, sizeof...(A) + 1> views{view_of<A>(param_of<A>(a))..., View{}};
      return run_hooked<R>(
          id, this, args_json(param_of<A>(a)...), views.data(),
          [&]() -> R { return call_original(static_cast<typename HookParamOf<A>::type&&>(a)...); },
          [&](const CallState& call, bool real) {
            after_params<A...>(call, real, param_of<A>(a)...);
            if (!real) destroy_played_back<A...>(param_of<A>(a)...);
          });
    });
  }
};

/** A free function or a static member: the hook has no receiver. */
template <auto P, class R, class... A>
struct Hook<P, R (*)(A...)> {
  static inline const char* id = nullptr;
  static inline R (*original)(typename HookParamOf<A>::type...) = nullptr;

  REPLAY_HOOK_ENTRY static R replacement(typename HookParamOf<A>::type... a) {
    return hook_body(REPLAY_HOOK_RETURN_SLOT(), [&]() -> R {
      const std::array<View, sizeof...(A) + 1> views{view_of<A>(param_of<A>(a))..., View{}};
      return run_hooked<R>(
          id, nullptr, args_json(param_of<A>(a)...), views.data(),
          [&]() -> R { return original(static_cast<typename HookParamOf<A>::type&&>(a)...); },
          [&](const CallState& call, bool real) {
            after_params<A...>(call, real, param_of<A>(a)...);
            if (!real) destroy_played_back<A...>(param_of<A>(a)...);
          });
    });
  }
};

/** A hooked method or free function; it can be a top-level call too. */
template <auto P>
Entry hooked_method(const char* id, const char* cls) {
  using H = Hook<P>;
  H::id = id;
  Entry e = method<P>(id, cls);
  e.hooked = true;
  // A free function's code is its pointer. A member function's is found by
  // its symbol when the hooks are installed, since a pointer to a virtual one
  // holds a vtable offset (Itanium) or a thunk's address (MSVC), not its code.
  e.target = code_address(P);
  if (!e.free) {
    e.params = &typeid(typename FnPtrOf<typename Traits<decltype(P)>::Params>::type);
    e.method_const = IsConstMember<decltype(P)>::value;
  }
  e.replacement = code_address(&H::replacement);
  e.original = reinterpret_cast<void**>(&H::original);
  e.unsettled = Unsettled<typename Traits<decltype(P)>::Params>::names();
  using R = typename Traits<decltype(P)>::Ret;
  if constexpr (class_by_value_v<R>) e.fact_checks.push_back(result_fact_check<R>(!e.free));
  ArgFactChecks<typename Traits<decltype(P)>::Params>::add(e.fact_checks);
  return e;
}

/** The code of each variant of a constructor, as hooked: a call to any of them is a call to it. */
template <class C, class... A>
struct CtorTargets {
  static inline void* addrs[4] = {};
};

/**
 * One hook per constructor variant found (Itanium C1/C2 may both exist). A
 * `new T(...)`, a `new T[n]`'s elements and a plain construction reach the
 * same constructor; the hook tells them apart, and a form the recording
 * doesn't name runs unmatched.
 */
template <class C, int K, class... A>
struct CtorHook {
  static inline const char* id = nullptr;            ///< the plain form's identifier, if the recording names it
  static inline const char* new_id = nullptr;        ///< the `new` form's, if the recording names it
  static inline const char* new_array_id = nullptr;  ///< the `new[]` form's, if the recording names it
#ifdef REPLAY_MEMBER_ORIGINAL
  static inline void* (CtorHook::*original)(typename HookParamOf<A>::type...) = nullptr;
  void call_original(typename HookParamOf<A>::type... a) {
    (this->*original)(static_cast<typename HookParamOf<A>::type&&>(a)...);
  }
#else
  static inline void (*original)(CtorHook*, typename HookParamOf<A>::type...) = nullptr;
  void call_original(typename HookParamOf<A>::type... a) {
    original(this, static_cast<typename HookParamOf<A>::type&&>(a)...);
  }
#endif

  // By-value arguments are passed on as they came, as for a method's hook.
  REPLAY_HOOK_ENTRY void* replacement(typename HookParamOf<A>::type... a) {
    return hook_body(REPLAY_HOOK_RETURN_SLOT(), [&]() -> void* {
      void* self = this;
      const char* chosen = nullptr;
      if (!passing()) {
        int kind = new_id || new_array_id ? made_by_new(self, CtorTargets<C, A...>::addrs, 4) : 0;
        chosen = kind == 1 ? new_id : kind == 2 ? new_array_id : id;
      }
      if (!chosen) {  // not matched: an API's inside, Replay's own, or a form the recording doesn't name
        call_original(static_cast<typename HookParamOf<A>::type&&>(a)...);
        return self;
      }
      const std::array<View, sizeof...(A) + 1> views{view_of<A>(param_of<A>(a))..., View{}};
      CallState call = begin_call(chosen, self, args_json(param_of<A>(a)...), true, views.data());
      try {
        call_original(static_cast<typename HookParamOf<A>::type&&>(a)...);  // constructors always run for real
      } catch (...) {
        // Checked against the recording's exception, as a function's is, which
        // also ends the call: unended, it would leave later calls unmatched.
        if (!call.pass) end_real_exception(call, chosen, std::current_exception());
        throw;
      }
      if (!call.pass) end_real(call, Ret{}, self);
      return self;  // some ABIs return `this` from a constructor
    });
  }
};

/**
 * A copy (Move false) or move (Move true) constructor of T: confirms an
 * argument that a recording copies or moves into a by-value parameter.
 */
template <class T, bool Move, int K>
struct CopyCtorHook {
  using Source = std::conditional_t<Move, T&&, const T&>;
#ifdef REPLAY_MEMBER_ORIGINAL
  static inline void* (CopyCtorHook::*original)(Source) = nullptr;
  void call_original(Source other) { (this->*original)(static_cast<Source>(other)); }
#else
  static inline void (*original)(CopyCtorHook*, Source) = nullptr;
  void call_original(Source other) { original(this, static_cast<Source>(other)); }
#endif

  REPLAY_HOOK_ENTRY void* replacement(Source other) {
    return hook_body(REPLAY_HOOK_RETURN_SLOT(), [&]() -> void* {
      call_original(static_cast<Source>(other));
      constructed(Move, this, &other);
      return this;
    });
  }
};

template <class T, bool Move>
Entry copy_ctor_entry(const char* cls) {
  using S = std::conditional_t<Move, T&&, const T&>;
  std::string name = cls;
  std::string last = name.substr(name.rfind(':') == std::string::npos ? 0 : name.rfind(':') + 1);
  Entry e;
  e.id = name + "::" + last + (Move ? "(" + name + "&&)" : "(const " + name + "&)");
  e.cls = cls;
  e.ctor = true;
  e.hooked = true;
  e.optional = true;  // a class with only a copy constructor has no move constructor to find
  e.params = &typeid(void (*)(S));
  e.ctor_hooks = {
      {code_address(&CopyCtorHook<T, Move, 0>::replacement),
       reinterpret_cast<void**>(&CopyCtorHook<T, Move, 0>::original), nullptr},
      {code_address(&CopyCtorHook<T, Move, 1>::replacement),
       reinterpret_cast<void**>(&CopyCtorHook<T, Move, 1>::original), nullptr},
      {code_address(&CopyCtorHook<T, Move, 2>::replacement),
       reinterpret_cast<void**>(&CopyCtorHook<T, Move, 2>::original), nullptr},
      {code_address(&CopyCtorHook<T, Move, 3>::replacement),
       reinterpret_cast<void**>(&CopyCtorHook<T, Move, 3>::original), nullptr}};
  return e;
}

/**
 * Hooks on T's copy and move constructors, for arguments the recording
 * copies or moves into a by-value parameter of type T. A trivially copyable
 * type is copied byte for byte, with no call to hook.
 */
template <class T>
std::vector<Entry> copy_constructors(const char* cls) {
  std::vector<Entry> out;
  if constexpr (!std::is_trivially_copyable_v<T>) {
    out.push_back(copy_ctor_entry<T, false>(cls));
    out.push_back(copy_ctor_entry<T, true>(cls));
  }
  return out;
}

template <class C, int K, class... A>
CtorVariant ctor_hook(const char* id, const char* new_id, const char* new_array_id) {
  using H = CtorHook<C, K, A...>;
  H::id = id;
  H::new_id = new_id;
  H::new_array_id = new_array_id;
  return {code_address(&H::replacement), reinterpret_cast<void**>(&H::original), &CtorTargets<C, A...>::addrs[K]};
}

/**
 * A hooked constructor; it can be a top-level call too. `new_id` and
 * `new_array_id` name its `new T::T(...)` and `new[] T::T(...)` forms, when
 * the recording does; `plain` says whether the recording names the plain
 * form too.
 */
template <class C, class... A>
Entry hooked_constructor(const char* id, const char* cls, const char* new_id = "", bool plain = true,
                         const char* new_array_id = "") {
  Entry e = constructor<C, A...>(id, cls);
  e.hooked = true;
  e.new_id = new_id;
  e.new_array_id = new_array_id;
  const char* plain_id = plain ? id : nullptr;
  const char* new_form = *new_id ? new_id : nullptr;
  const char* new_array_form = *new_array_id ? new_array_id : nullptr;
  e.ctor_hooks = {ctor_hook<C, 0, A...>(plain_id, new_form, new_array_form),
                  ctor_hook<C, 1, A...>(plain_id, new_form, new_array_form),
                  ctor_hook<C, 2, A...>(plain_id, new_form, new_array_form),
                  ctor_hook<C, 3, A...>(plain_id, new_form, new_array_form)};
  e.unsettled = Unsettled<std::tuple<A...>>::names();
  ArgFactChecks<std::tuple<A...>>::add(e.fact_checks);
  return e;
}

/** A copy (Move false) or move (Move true) assignment operator of T: confirms a declared copy or move. */
template <class T, bool Move>
struct AssignHook {
  using Source = std::conditional_t<Move, T&&, const T&>;
#ifdef REPLAY_MEMBER_ORIGINAL
  static inline T& (AssignHook::*original)(Source) = nullptr;
  T& call_original(Source other) { return (this->*original)(static_cast<Source>(other)); }
#else
  static inline T& (*original)(AssignHook*, Source) = nullptr;
  T& call_original(Source other) { return original(this, static_cast<Source>(other)); }
#endif

  REPLAY_HOOK_ENTRY T& replacement(Source other) {
    return hook_body(REPLAY_HOOK_RETURN_SLOT(), [&]() -> T& {
      T& result = call_original(static_cast<Source>(other));
      assigned(Move, this, &other);  // after the assignment, so that checks see the result
      return result;
    });
  }
};

template <class T, class S, class = void>
struct HasAssign : std::false_type {};
template <class T, class S>
struct HasAssign<T, S, std::void_t<decltype(static_cast<T& (T::*)(S)>(&T::operator=))>> : std::true_type {};

template <class T, bool Move>
Entry assign_entry() {
  using H = AssignHook<T, Move>;
  using S = typename H::Source;
  Entry e;
  e.id = std::string(typeid(T).name()) + (Move ? " move assignment" : " copy assignment");
  e.hooked = true;
  e.target = code_address(static_cast<T& (T::*)(S)>(&T::operator=));
  e.replacement = code_address(&H::replacement);
  e.original = reinterpret_cast<void**>(&H::original);
  return e;
}

/**
 * Hooks on the copy and move assignment operators of the type P returns, so
 * that Replay sees a declared copy or move happen. A trivially copyable type has
 * none to hook: it's copied byte for byte.
 */
template <auto P>
std::vector<Entry> assignments() {
  using T = Plain<typename Traits<decltype(P)>::Ret>;
  std::vector<Entry> out;
  if constexpr (!std::is_trivially_copyable_v<T>) {
    if constexpr (HasAssign<T, const T&>::value) out.push_back(assign_entry<T, false>());
    if constexpr (HasAssign<T, T&&>::value) out.push_back(assign_entry<T, true>());
  }
  return out;
}

}  // namespace replay

#endif  // REPLAY_INTERCEPT
