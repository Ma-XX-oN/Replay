// Minimal JSON for Replay's C++ proof: null, bool, integer, floating point,
// string, array and object.  Enough to read recordings and write result files.

#pragma once

#include <cmath>
#include <cstdio>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

/** A JSON value. */
struct Json {
  /** The value's kind. */
  enum Kind { Null, Bool, Int, Double, String, Array, Object };

  Kind kind = Null;
  bool b = false;
  long long i = 0;
  double d = 0;
  std::string s;
  std::vector<Json> a;
  std::map<std::string, Json> o;

  Json() = default;
  Json(int v) : kind(Int), i(v) {}
  Json(long long v) : kind(Int), i(v) {}
  Json(const char* v) : kind(String), s(v) {}
  Json(std::string v) : kind(String), s(std::move(v)) {}

  /** @return A boolean value. */
  static Json boolean(bool v) { Json j; j.kind = Bool; j.b = v; return j; }
  /** @return A floating-point value. */
  static Json number(double v) { Json j; j.kind = Double; j.d = v; return j; }
  /** @return Whether this is a number, integer or floating point. */
  bool is_number() const { return kind == Int || kind == Double; }
  /** @return The number as a double. */
  double as_double() const { return kind == Int ? static_cast<double>(i) : d; }
  /** @return An empty array. */
  static Json array() { Json j; j.kind = Array; return j; }
  /** @return An empty object. */
  static Json object() { Json j; j.kind = Object; return j; }

  /** @return Whether this is an object with key k. */
  bool has(const std::string& k) const { return kind == Object && o.count(k) != 0; }

  /** @return The member k, or null if absent. */
  const Json& operator[](const std::string& k) const {
    static const Json null;
    auto it = o.find(k);
    return (kind == Object && it != o.end()) ? it->second : null;
  }

  /** Set member k (makes this an object). */
  Json& set(const std::string& k, Json v) { kind = Object; o[k] = std::move(v); return *this; }

  /** Append v (makes this an array). */
  Json& push(Json v) { kind = Array; a.push_back(std::move(v)); return *this; }

  bool operator==(const Json& r) const {
    return kind == r.kind && b == r.b && i == r.i && (kind != Double || d == r.d) && s == r.s && a == r.a &&
           o == r.o;
  }
  bool operator!=(const Json& r) const { return !(*this == r); }

  /** @return Compact JSON text. */
  std::string dump() const {
    switch (kind) {
      case Null: return "null";
      case Bool: return b ? "true" : "false";
      case Int: return std::to_string(i);
      case Double: {
        if (std::isnan(d)) return "\"NaN\"";  // JSON has no NaN or infinity: written as Replay's forms are
        if (std::isinf(d)) return d > 0 ? "\"Infinity\"" : "\"-Infinity\"";
        char buf[32];
        for (int digits = 15; digits <= 17; ++digits) {  // the shortest form that reads back exactly
          std::snprintf(buf, sizeof buf, "%.*g", digits, d);
          if (std::stod(buf) == d) break;
        }
        return buf;
      }
      case String: return quote(s);
      case Array: {
        std::string out = "[";
        for (size_t k = 0; k < a.size(); ++k) out += (k ? ", " : "") + a[k].dump();
        return out + "]";
      }
      case Object: {
        std::string out = "{";
        bool first = true;
        for (const auto& kv : o) {
          out += (first ? "" : ", ") + quote(kv.first) + ": " + kv.second.dump();
          first = false;
        }
        return out + "}";
      }
    }
    return "null";
  }

  /** @return str as a JSON string literal. */
  static std::string quote(const std::string& str) {
    std::string out = "\"";
    for (unsigned char c : str) {
      if (c == '"' || c == '\\') { out += '\\'; out += static_cast<char>(c); }
      else if (c == '\n') out += "\\n";
      else if (c < 0x20) { char buf[8]; std::snprintf(buf, sizeof buf, "\\u%04x", c); out += buf; }
      else out += static_cast<char>(c);
    }
    return out + "\"";
  }

  /** Parse text; throws std::runtime_error on malformed input. */
  static Json parse(const std::string& text) {
    size_t p = 0;
    Json v = parse_value(text, p);
    skip_ws(text, p);
    if (p != text.size()) throw std::runtime_error("trailing characters in JSON");
    return v;
  }

private:
  static void skip_ws(const std::string& t, size_t& p) {
    while (p < t.size() && (t[p] == ' ' || t[p] == '\t' || t[p] == '\r' || t[p] == '\n')) ++p;
  }

  static Json parse_value(const std::string& t, size_t& p) {
    skip_ws(t, p);
    if (p >= t.size()) throw std::runtime_error("unexpected end of JSON");
    char c = t[p];
    if (c == '{') {
      Json obj = object();
      ++p;
      skip_ws(t, p);
      if (t[p] == '}') { ++p; return obj; }
      for (;;) {
        skip_ws(t, p);
        std::string key = parse_string(t, p);
        skip_ws(t, p);
        if (t[p++] != ':') throw std::runtime_error("expected ':' in JSON");
        obj.o[key] = parse_value(t, p);
        skip_ws(t, p);
        if (t[p] == ',') { ++p; continue; }
        if (t[p++] != '}') throw std::runtime_error("expected '}' in JSON");
        return obj;
      }
    }
    if (c == '[') {
      Json arr = array();
      ++p;
      skip_ws(t, p);
      if (t[p] == ']') { ++p; return arr; }
      for (;;) {
        arr.a.push_back(parse_value(t, p));
        skip_ws(t, p);
        if (t[p] == ',') { ++p; continue; }
        if (t[p++] != ']') throw std::runtime_error("expected ']' in JSON");
        return arr;
      }
    }
    if (c == '"') return Json(parse_string(t, p));
    if (t.compare(p, 4, "null") == 0) { p += 4; return Json(); }
    if (t.compare(p, 4, "true") == 0) { p += 4; return boolean(true); }
    if (t.compare(p, 5, "false") == 0) { p += 5; return boolean(false); }
    size_t start = p;
    if (t[p] == '-') ++p;
    while (p < t.size() && t[p] >= '0' && t[p] <= '9') ++p;
    if (p == start) throw std::runtime_error("unexpected character in JSON");
    bool fraction = false;
    while (p < t.size() && (t[p] == '.' || t[p] == 'e' || t[p] == 'E' || t[p] == '+' || t[p] == '-' ||
                            (t[p] >= '0' && t[p] <= '9'))) {
      fraction = true;
      ++p;
    }
    if (fraction) return number(std::stod(t.substr(start, p - start)));
    try {
      return Json(std::stoll(t.substr(start, p - start)));
    } catch (const std::out_of_range&) {  // beyond long long, such as a large unsigned long long: as a double
      return number(std::stod(t.substr(start, p - start)));
    }
  }

  static std::string parse_string(const std::string& t, size_t& p) {
    if (t[p++] != '"') throw std::runtime_error("expected string in JSON");
    std::string out;
    while (p < t.size() && t[p] != '"') {
      char c = t[p++];
      if (c != '\\') { out += c; continue; }
      char e = t[p++];
      switch (e) {
        case 'b': out += '\b'; break;
        case 'f': out += '\f'; break;
        case 'n': out += '\n'; break;
        case 't': out += '\t'; break;
        case 'r': out += '\r'; break;
        case 'u': {
          unsigned long code = hex4(t, p);
          if (code >= 0xD800 && code <= 0xDBFF && t.compare(p, 2, "\\u") == 0) {  // a surrogate pair: one character
            size_t q = p + 2;
            unsigned long low = hex4(t, q);
            if (low >= 0xDC00 && low <= 0xDFFF) {
              code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
              p = q;
            }
          }
          append_utf8(out, code);
          break;
        }
        default: out += e;  // '"', '\\' and '/' stand for themselves
      }
    }
    ++p;
    return out;
  }

  /** The four hex digits of a \u escape at p, as a number; p moves past them. */
  static unsigned long hex4(const std::string& t, size_t& p) {
    if (p + 4 > t.size()) throw std::runtime_error("a \\u escape in JSON needs four hex digits");
    unsigned long v = 0;
    for (int k = 0; k < 4; ++k) {
      char h = t[p++];
      v <<= 4;
      if (h >= '0' && h <= '9') v |= static_cast<unsigned long>(h - '0');
      else if (h >= 'a' && h <= 'f') v |= static_cast<unsigned long>(h - 'a' + 10);
      else if (h >= 'A' && h <= 'F') v |= static_cast<unsigned long>(h - 'A' + 10);
      else throw std::runtime_error("a \\u escape in JSON needs four hex digits");
    }
    return v;
  }

  /** Appends the UTF-8 encoding of the character `code` to out. */
  static void append_utf8(std::string& out, unsigned long code) {
    if (code < 0x80) {
      out += static_cast<char>(code);
    } else if (code < 0x800) {
      out += static_cast<char>(0xC0 | (code >> 6));
      out += static_cast<char>(0x80 | (code & 0x3F));
    } else if (code < 0x10000) {
      out += static_cast<char>(0xE0 | (code >> 12));
      out += static_cast<char>(0x80 | ((code >> 6) & 0x3F));
      out += static_cast<char>(0x80 | (code & 0x3F));
    } else {
      out += static_cast<char>(0xF0 | (code >> 18));
      out += static_cast<char>(0x80 | ((code >> 12) & 0x3F));
      out += static_cast<char>(0x80 | ((code >> 6) & 0x3F));
      out += static_cast<char>(0x80 | (code & 0x3F));
    }
  }
};
