// Client whose attach asks the Pool for its shared Connection and never copies it.

#include "client.h"

Client::Client(Pool& pool) : pool_(pool) {}

std::string Client::connect() {
  try {
    conn_ = pool_.take();
  } catch (const PoolEmpty& e) {
    return e.what();
  }
  return "";
}

void Client::attach() { pool_.current(); }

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
