#include "ledger.h"

#include <limits>

Store::Store() = default;

void Store::put(const std::string& key) { entries_.emplace(key, Item(key)); }

bool Store::has(const std::string& key) const { return entries_.count(key) != 0; }

Item* Store::find(const std::string& key) {
  auto it = entries_.find(key);
  return it == entries_.end() ? nullptr : &it->second;
}

std::unique_ptr<Item> Store::make(const std::string& key) {
  return key.empty() ? nullptr : std::make_unique<Item>(key);
}

Item* Store::blank() { return &blank_; }

int Store::size() const { return static_cast<int>(entries_.size()); }

std::string Store::echo(const std::string& s) const { return s; }

int Store::merge(const std::map<std::string, int>& counts) {
  int sum = 0;
  for (const auto& kv : counts) sum += kv.second;
  return sum;
}

Tag Store::tag(const std::string& key) const { return Tag(key); }

void Store::keys_into(std::map<std::string, bool>& out) const {
  for (const auto& kv : entries_) out[kv.first] = true;
}

Report::Report() = default;

Ledger::Ledger(Store& store) : store_(store) {}

bool Ledger::empty() const { return store_.size() == 0; }

int Ledger::count() const { return store_.size(); }

void Ledger::add(const std::string& key) { store_.put(key); }

bool Ledger::holds(const std::string& key) { return store_.find(key) != nullptr; }

int Ledger::made(const std::string& key) {
  std::unique_ptr<Item> e = store_.make(key);
  return e ? static_cast<int>(e->key.size()) : -1;
}

std::string Ledger::blank_key() { return store_.blank()->key; }

std::string Ledger::echo(const std::string& s) const { return store_.echo(s); }

bool Ledger::flag(bool on) const { return on; }

int Ledger::merge(const std::map<std::string, int>& counts) { return store_.merge(counts); }

unsigned long long Ledger::biggest() const { return std::numeric_limits<unsigned long long>::max(); }

std::string Ledger::tag_of(const std::string& key) const { return store_.tag(key).name; }

int Ledger::report(Report& out) const {
  out.entries = store_.size();
  return out.entries;
}

int Ledger::fresh() const {
  Report r;
  return r.entries;
}

std::map<std::string, bool> Ledger::key_map() const {
  std::map<std::string, bool> out;
  store_.keys_into(out);
  return out;
}
