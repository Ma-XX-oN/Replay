#include "desk.h"

Desk::Desk() : visitor_("visitor"), staff_("staff") {}

const Badge& Desk::badge(bool staff) const { return staff ? staff_ : visitor_; }

void Desk::file(Badge b) { filed_.push_back(b); }

int Desk::filed() const { return static_cast<int>(filed_.size()); }
