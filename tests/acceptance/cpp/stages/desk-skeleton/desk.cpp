// Desk as a skeleton: the constructor written, the rest not yet.

#include "desk.h"

#include <Replay.hpp>

Desk::Desk() : visitor_("visitor"), staff_("staff") {}

const Badge& Desk::badge(bool) const { replay_not_implemented(); }

void Desk::file(Badge) { replay_not_implemented(); }

int Desk::filed() const { replay_not_implemented(); }
