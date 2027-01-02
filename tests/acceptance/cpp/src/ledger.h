// Ledger: an API under test on a Store, for the forms the other contracts
// don't use: results played back as null pointers, as an object its default
// constructor builds, and with no value at all; results a record leaves out,
// played back as their type's default, and a class with none; an out
// parameter of the Store's layer whose constructor is hooked; a check call
// with arguments; typed values whose value is a bool or an object; strings
// with every escape JSON has; and an unsigned long long too big for long long.

#pragma once

#include <map>
#include <memory>
#include <string>

/** A keyed entry. */
struct Item {
  Item() = default;
  /** @param k Its key. */
  explicit Item(const std::string& k) : key(k) {}
  std::string key;
};

/** A named tag, which has no default constructor. */
struct Tag {
  /** @param n Its name. */
  explicit Tag(const std::string& n) : name(n) {}
  std::string name;
};

/** What a Ledger reports: of the Store's layer, below the Ledger. */
class Report {
 public:
  Report();
  int entries = 0;  ///< how many entries the store keeps
};

/** Keeps entries by key: the dependency, below the Ledger. */
class Store {
 public:
  Store();

  /** @param key Kept as an entry. */
  void put(const std::string& key);

  /** @return Whether it keeps key. */
  bool has(const std::string& key) const;

  /** @return Its entry under key, which it keeps, or null. */
  Item* find(const std::string& key);

  /** @return A new entry for key, the caller's own, or null when key is empty. */
  std::unique_ptr<Item> make(const std::string& key);

  /** @return Its blank entry, which it keeps. */
  Item* blank();

  /** @return How many entries it keeps. */
  int size() const;

  /** @return s itself. */
  std::string echo(const std::string& s) const;

  /** @return The sum of the counts. */
  int merge(const std::map<std::string, int>& counts);

  /** @return A tag named key. */
  Tag tag(const std::string& key) const;

  /** @param out Given each key it keeps, mapped to true. */
  void keys_into(std::map<std::string, bool>& out) const;

 private:
  std::map<std::string, Item> entries_;
  Item blank_;
};

/** Records entries in a Store. */
class Ledger {
 public:
  /** @param store Its Store. */
  explicit Ledger(Store& store);

  /** @return Whether the store keeps nothing. */
  bool empty() const;

  /** @return How many entries the store keeps. */
  int count() const;

  /** @param key Kept in the store. */
  void add(const std::string& key);

  /** @return Whether the store finds an entry under key. */
  bool holds(const std::string& key);

  /** @return The length of a new entry's key, or -1 when the store makes none. */
  int made(const std::string& key);

  /** @return The key of the store's blank entry. */
  std::string blank_key();

  /** @return s, through the store. */
  std::string echo(const std::string& s) const;

  /** @return on itself. */
  bool flag(bool on) const;

  /** @return The store's sum of the counts. */
  int merge(const std::map<std::string, int>& counts);

  /** @return The largest unsigned long long, 18446744073709551615. */
  unsigned long long biggest() const;

  /** @return The name of the store's tag for key. */
  std::string tag_of(const std::string& key) const;

  /**
   * @param out Given how many entries the store keeps.
   * @return That count, as out holds it.
   */
  int report(Report& out) const;

  /** @return A new Report's count of entries, 0. */
  int fresh() const;

  /** @return The store's keys, each mapped to true. */
  std::map<std::string, bool> key_map() const;

 private:
  Store& store_;
};
