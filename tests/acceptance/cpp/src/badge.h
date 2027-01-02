// Badge: what a Desk keeps and a Gate holds, whose constructor and copies
// can throw.

#pragma once

#include <stdexcept>
#include <string>

/** A Badge that can't be made or copied. */
class BadBadge : public std::runtime_error {
 public:
  /** @param what Why. */
  explicit BadBadge(const std::string& what);
};

/**
 * A badge for one holder. A visitor's badge can't be copied; with no move
 * operations of its own, a Badge is never moved, only copied.
 */
class Badge {
 public:
  /** @param holder Whose it is. @throws BadBadge when holder is empty. */
  explicit Badge(const std::string& holder);
  /** @throws BadBadge when other is a visitor's badge. */
  Badge(const Badge& other);
  /** @throws BadBadge when other is a visitor's badge. */
  Badge& operator=(const Badge& other);
  ~Badge();

  /** @return Whose it is. */
  std::string holder() const;

 private:
  std::string holder_;
};
