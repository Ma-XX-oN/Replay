// Gate: the API under test, built on a Desk and its Badges. Each of its
// calls can let a Badge's exception through: from a constructor, a copy
// constructor or a copy assignment.

#pragma once

#include <string>

#include "badge.h"
#include "desk.h"

/** Lets holders through with Badges from a Desk. */
class Gate {
 public:
  /** @param desk Its Desk. It starts with a visitor's badge. */
  explicit Gate(Desk& desk);

  /** @param holder Whose badge to make. @return The holder, from a Badge made for them. */
  std::string admit(const std::string& holder);

  /** Takes a copy of one of the Desk's badges. @param staff Which. */
  void adopt(bool staff);

  /** Files a copy of its badge with the Desk. */
  void file();

 private:
  Desk& desk_;
  Badge badge_;
};
