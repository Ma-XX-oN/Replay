#include "badge.h"

BadBadge::BadBadge(const std::string& what) : std::runtime_error(what) {}

Badge::Badge(const std::string& holder) : holder_(holder) {
  if (holder_.empty()) throw BadBadge("a badge needs a holder");
}

Badge::Badge(const Badge& other) : holder_(other.holder_) {
  if (holder_ == "visitor") throw BadBadge("a visitor's badge can't be copied");
}

Badge& Badge::operator=(const Badge& other) {
  if (other.holder_ == "visitor") throw BadBadge("a visitor's badge can't be copied");
  holder_ = other.holder_;
  return *this;
}

Badge::~Badge() = default;

std::string Badge::holder() const { return holder_; }
