// Hall: an API under test that makes Seats with `new` and `new[]`, where a
// Seat's own operator new or its constructor can throw, and lets the
// exception through.

#pragma once

#include <cstddef>
#include <stdexcept>
#include <string>

/** No seat left, or no room for one. */
class Full : public std::runtime_error {
 public:
  /** @param what Why. */
  explicit Full(const std::string& what);
};

/**
 * A seat, taken while it exists. Its default constructor throws when none is
 * left, and its own operator new while the hall is closed. With MSVC, each
 * element of a `new Seat[n]` is made in its runtime's vector constructor
 * iterator.
 */
class Seat {
 public:
  /** @throws Full when no seat is left. */
  Seat();
  ~Seat();
  /** @throws Full while the hall is closed. */
  static void* operator new(std::size_t n);
  static void operator delete(void* p);

  static int left;   ///< seats not taken
  static bool open;  ///< whether operator new makes room for a Seat
};

/** Seats people, one or a row at a time. */
class Hall {
 public:
  /** @param seats How many seats it has. It's open. */
  explicit Hall(int seats);

  /** Takes a seat for a moment. @return The seats left while it was taken. */
  int seat_one();

  /** Takes a row of n seats for a moment. @return The seats left while they were taken. */
  int seat_row(int n);

  /** Closes: no room for a new Seat. */
  void close();

  /** Opens again. */
  void reopen();
};
