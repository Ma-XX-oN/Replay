/**
 * @file replay_harness_objects.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief Objects the harness constructs and keeps; played-back objects.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `SlotBase`, `Slot<T>`, `Box<H...>`, `keep`
 *
 *   Storage Replay keeps to the end of the run.
 *
 * - `from_value<R>`, `object_value<U, B>`
 *
 *   A played-back object's entry: from a function, or built.
 *
 * - `played_back_object<R>`
 *
 *   The object a played-back call returns.
 */

#pragma once

#include <memory>
#include <new>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>

#include "replay_core.hpp"
#include "replay_entries.hpp"
#include "replay_objects.hpp"
#include "replay_engine.hpp"

namespace replay {

struct SlotBase {
  virtual ~SlotBase() = default;
};

template <class T>
class Slot : public SlotBase {
 public:
  template <class... A>
  T& construct(A&&... args) {  // the only way to construct T
    object_ = ::new (static_cast<void*>(storage_)) T(std::forward<A>(args)...);
    return *object_;
  }
  /** Constructs T straight from what `f` returns, so it's never copied or moved. */
  template <class F>
  T& emplace(F&& f) {
    object_ = ::new (static_cast<void*>(storage_)) T(f());
    return *object_;
  }
  void* storage() { return storage_; }
  /** Takes the object something else constructed in storage(). */
  T& adopt() {
    object_ = std::launder(reinterpret_cast<T*>(storage_));
    return *object_;
  }
  ~Slot() override {
    if (object_) object_->~T();
  }

 private:
  alignas(T) unsigned char storage_[sizeof(T)];
  T* object_ = nullptr;  // set once the constructor has returned
};

/** A top-level call's parameters, kept until the end of the run so that its out parameters can be read. */
template <class... H>
struct Box : SlotBase {
  std::tuple<H...> held;
};

/** Keep a top-level object until the end of the run. */
void keep(std::unique_ptr<SlotBase> slot);

/**
 * A played-back object's entry: a B, as its recording builds it, returned as
 * a U, the class the function returns, which B is or derives from. So `type`
 * can name a class that can be built where the function returns an abstract
 * one (REPLAY.md "Returned objects").
 */
/**
 * A played-back smart pointer from the function the recording's `from` names
 * (REPLAY.md "Returned objects"), which `make` calls, so that it carries the
 * deleter that function gives: a `std::unique_ptr` with a custom deleter must
 * come so, and a `std::shared_ptr`, whose type never shows its deleter, may.
 */
template <class R>
ValueEntry from_value(const char* path, Plain<R> (*make)()) {
  ValueEntry v = value<R>(path, make, nullptr);
  v.from = true;
  return v;
}

/** Whether T is a `std::unique_ptr` with a deleter of its own. */
template <class T>
struct CustomDeleter : std::false_type {};
template <class U, class D>
struct CustomDeleter<std::unique_ptr<U, D>> : std::bool_constant<!std::is_same_v<D, std::default_delete<U>>> {};

template <class U, class B>
ValueEntry object_value(const char* path, Plain<B> (*make)()) {
  static_assert(std::is_same_v<Plain<U>, Plain<B>> || std::is_base_of_v<Plain<U>, Plain<B>>,
                "a played-back object's type must be the class returned or derive from it");
  ValueEntry v = value<B>(path, make, nullptr);
  v.make_object = [](const ValueEntry& e, std::unique_ptr<SlotBase>* kept) -> void* {
    using T = Plain<B>;
    auto made = reinterpret_cast<T (*)()>(e.make);
    Internal internal;  // Replay's own construction: a hooked constructor passes it through
    if (!kept) return static_cast<Plain<U>*>(new T(made()));
    auto slot = std::make_unique<Slot<T>>();
    T& obj = slot->emplace(made);
    *kept = std::move(slot);
    return static_cast<Plain<U>*>(&obj);
  };
  return v;
}

/** Builds a played-back object of type U in `storage`: from its entry, or with its default constructor. */
template <class U>
void build(void* storage, const ValueEntry* e, const char* id) {
  if constexpr (std::is_abstract_v<U>) {
    (void)storage;
    (void)e;
    fail_error("invalid_recording", std::string(id) + ": a played-back " + type_name(typeid(U)) +
                                        " is abstract; its `type` must name a class that can be built");
  } else if (e) {
    ::new (storage) U(make_value<U>(*e));
  } else if constexpr (std::is_default_constructible_v<U>) {
    Internal internal;
    ::new (storage) U();
  } else {
    fail_error("invalid_recording", std::string(id) + ": a played-back " + type_name(typeid(U)) +
                                        " needs \"pargs\" or \"value\", since it has no default constructor");
  }
}

/** The object a played-back call returns (REPLAY.md "Returned objects"). */
template <class R>
R played_back_object(const CallState& call, const Json& form, const char* id, const void* slot) {
  using T = Plain<R>;
  const ValueEntry* e = object_entry(call);
  if constexpr (is_pointer_like_v<R>) {
    // REPLAY.md's ownership table: a raw pointer borrows an object Replay
    // owns; a smart pointer owns one Replay built for it. `null` is a null
    // pointer.
    using U = typename PointerLike<T>::Pointee;
    if (form.kind == Json::Null) {
      if constexpr (std::is_default_constructible_v<T>) {
        return T();
      } else {  // a std::unique_ptr whose deleter is a pointer, which has no default; null, it's never called
        return T(nullptr, typename T::deleter_type());
      }
    }
    if constexpr (std::is_pointer_v<T>) {
      U* obj = nullptr;
      if (e && e->make_object) {  // of the class `type` names, which may derive from U
        std::unique_ptr<SlotBase> kept;
        obj = static_cast<U*>(e->make_object(*e, &kept));
        keep(std::move(kept));
      } else {
        auto kept = std::make_unique<Slot<U>>();
        build<U>(kept->storage(), e, id);
        obj = &kept->adopt();
        keep(std::move(kept));
      }
      played_object(call, form, obj, true, false, nullptr);
      return obj;
    } else if constexpr (CustomDeleter<T>::value) {
      // From the function that makes objects for its deleter, which Replay
      // calls for real, so the deleter frees what it expects.
      if (!e || !e->from)
        fail_error("invalid_recording", std::string(id) + ": a played-back " + type_name(typeid(T)) +
                                            " has a deleter of its own, so its object comes from the function `from` names");
      T made = make_value<T>(*e);
      played_object(call, form, made.get(), true, false, nullptr);
      return made;
    } else if (e && e->from) {
      // A smart pointer whose type shows no deleter of its own, as a
      // std::shared_ptr's never does, made by the function `from` names, so
      // that it carries the deleter that function gives (tentative, the user:
      // "Not sure but try it for now").
      T made = make_value<T>(*e);
      played_object(call, form, made.get(), true, false, nullptr);
      return made;
    } else {
      U* obj = nullptr;
      if (e && e->make_object) {
        obj = static_cast<U*>(e->make_object(*e, nullptr));  // with `new`, for the smart pointer to own
      } else {
        void* storage = ::operator new(sizeof(U));  // as `new U`, so the smart pointer's delete matches
        build<U>(storage, e, id);
        obj = std::launder(static_cast<U*>(storage));
      }
      played_object(call, form, obj, true, false, nullptr);
      return T(obj);
    }
  } else if constexpr (std::is_reference_v<R>) {
    T* obj = nullptr;  // Replay owns it; the code under test borrows it
    if (e && e->make_object) {
      std::unique_ptr<SlotBase> kept;
      obj = static_cast<T*>(e->make_object(*e, &kept));
      keep(std::move(kept));
    } else {
      auto kept = std::make_unique<Slot<T>>();
      build<T>(kept->storage(), e, id);
      obj = &kept->adopt();
      keep(std::move(kept));
    }
    played_object(call, form, obj, true, std::is_trivially_copyable_v<T>, nullptr);
    return *obj;
  } else {
    Slot<T> made;  // moved into the caller's return value, then destroyed
    build<T>(made.storage(), e, id);
    T& obj = made.adopt();
    played_object(call, form, &obj, false, std::is_trivially_copyable_v<T>, slot);
    return std::move(obj);
  }
}

}  // namespace replay
