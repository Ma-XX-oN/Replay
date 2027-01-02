#include "gate.h"

Gate::Gate(Desk& desk) : desk_(desk), badge_("visitor") {}

std::string Gate::admit(const std::string& holder) {
  Badge b(holder);
  return b.holder();
}

void Gate::adopt(bool staff) { badge_ = desk_.badge(staff); }

void Gate::file() { desk_.file(badge_); }
