#include "hall.h"

#include <memory>
#include <new>

Full::Full(const std::string& what) : std::runtime_error(what) {}

int Seat::left = 0;
bool Seat::open = true;

Seat::Seat() {
  if (left == 0) throw Full("no seat left");
  --left;
}

Seat::~Seat() { ++left; }

void* Seat::operator new(std::size_t n) {
  if (!open) throw Full("the hall is closed");
  return ::operator new(n);
}

void Seat::operator delete(void* p) { ::operator delete(p); }

Hall::Hall(int seats) {
  Seat::left = seats;
  Seat::open = true;
}

int Hall::seat_one() {
  std::unique_ptr<Seat> s(new Seat);
  return Seat::left;
}

int Hall::seat_row(int n) {
  std::unique_ptr<Seat[]> row(new Seat[n]);
  return Seat::left;
}

void Hall::close() { Seat::open = false; }

void Hall::reopen() { Seat::open = true; }
