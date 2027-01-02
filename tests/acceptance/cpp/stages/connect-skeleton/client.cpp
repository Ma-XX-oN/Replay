// Client as a skeleton: connect() not written yet.

#include "client.h"

#include <Replay.hpp>

Client::Client(Pool& pool) : pool_(pool) {}

std::string Client::connect() { replay_not_implemented(); }

void Client::attach() { conn_ = pool_.current(); }

int Client::say(const std::string& text) { return conn_.send(text); }

int Client::once(const std::string& text) {
  Connection c("spare");
  c = pool_.take();
  return c.send(text);
}

std::string Client::retry() {
  std::string why = connect();
  return why.empty() ? why : connect();
}

int Client::stamp() {
  ticket_ = pool_.ticket();
  return ticket_.id();
}
