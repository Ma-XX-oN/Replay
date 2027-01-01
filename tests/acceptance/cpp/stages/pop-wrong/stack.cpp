// Stack whose pop returns one more than the Array gave it.

#include "stack.h"

Stack::Stack(int capacity) : a_(capacity) {}

void Stack::push(int v) {
  a_.set(n_, v);
  ++n_;
}

int Stack::pop() {
  --n_;
  return a_.get(n_) + 1;
}
