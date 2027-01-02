// Desk: keeps Badges and files those handed to it by value, the API below the
// Gate.

#pragma once

#include <vector>

#include "badge.h"

/** Keeps a visitor's badge and a staff badge, and files badges. */
class Desk {
 public:
  /** Its "visitor" and "staff" badges. */
  Desk();

  /** @param staff Which. @return Its staff badge, or its visitor's badge, which it keeps. */
  const Badge& badge(bool staff) const;

  /** @param b A badge to file, by value: the caller copies it in. */
  void file(Badge b);

  /** @return How many badges were filed. */
  int filed() const;

 private:
  Badge visitor_;
  Badge staff_;
  std::vector<Badge> filed_;
};
