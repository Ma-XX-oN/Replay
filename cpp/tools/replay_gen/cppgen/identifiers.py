"""C++ function identifiers, and the types and pointers made from them.

A recording names each function as C++ does (REPLAY.md "C++ objects and
constructors"): `parse` takes a member, constructor, free or static
function, operator or conversion function, with template arguments or not,
and a `new` or `new[]` expression of a constructor.

## Overview

- `parse(identifier)`

  A function identifier as a dict: `id`, `cls`, `name`, `params`, `const`
  and `ctor`, and `new_id` or `new_array_id` for a `new` expression.

- `pointer(f)`, `arg_type(f, i)`, `ret_type(f)`

  The pointer to a parsed function, its overload chosen by its parameters;
  a parameter's type; its return type.

- `split_params(text)`, `split_call(text)`, `split_name(text)`

  A parameter list at its top-level commas; `name(params)`; a qualified
  name's class or namespace and name.

- `templated(text)`, `scopes(text)`

  Whether text is an identifier with template arguments or not; text split
  at its `::`.
"""

import re

from cppgen.recording import Invalid

IDENTIFIER = re.compile(r'[A-Za-z_]\w*')
OPERATOR = re.compile(r'operator\s*(?:\(\)|\[\]|new\s*\[\]|delete\s*\[\]|new|delete|->\*|->|<=>|<<=|>>=|<<|>>|<=|>=|==|!=|'
                      r'&&|\|\||\+\+|--|[-+*/%^&|]=|[-+*/%^&|~!=<>,]|""\s*_\w+)')
CONVERSION = re.compile(r'operator\s+[A-Za-z_:][^()]*')


def split_params(text):
  """A parameter list split at its top-level commas, not those inside template arguments or parentheses."""
  out, depth, current = [], 0, ''
  for ch in text:
    depth += {'<': 1, '>': -1, '(': 1, ')': -1}.get(ch, 0)
    if ch == ',' and depth == 0:
      out.append(current.strip())
      current = ''
    else:
      current += ch
  if current.strip():
    out.append(current.strip())
  return out


def split_call(text):
  """(name, parameter list) of `name(params)`: the last top-level parentheses, which may nest, as in
  `pick(bool (*)(int, int))`; None if it isn't one."""
  if not text.endswith(')'):
    return None
  depth = 0
  for i in range(len(text) - 1, -1, -1):
    depth += {')': 1, '(': -1}.get(text[i], 0)
    if depth == 0:
      return text[:i].strip(), text[i + 1:-1]
  return None


def templated(text):
  """Whether text is an identifier, with template arguments or not, as in `Box` or `Box<std::pair<int, int>>`."""
  m = IDENTIFIER.match(text)
  if not m:
    return False
  rest, depth = text[m.end():], 0
  if not rest:
    return True
  if rest[0] != '<' or rest[-1] != '>':
    return False
  for ch in rest:
    depth += {'<': 1, '>': -1}.get(ch, 0)
    if depth < 0:
      return False
  return depth == 0


def scopes(text):
  """text split at its `::`, outside template arguments."""
  parts, depth, start, i = [], 0, 0, 0
  while i < len(text):
    if text[i] == '<':
      depth += 1
    elif text[i] == '>':
      depth -= 1
    elif depth == 0 and text.startswith('::', i):
      parts.append(text[start:i])
      i += 2
      start = i
      continue
    i += 1
  return parts + [text[start:]]


def split_name(text):
  """(class or namespace, name) of a function's qualified name, or None. The name is an identifier, with
  template arguments or not (`max<int>`), a destructor, an operator (`operator[]`) or a conversion
  function (`operator bool`); each scope is an identifier, with template arguments or not (`Box<int>`)."""
  m = re.match(r'^(?:(?P<cls>.*)::)?(?P<op>operator(?!\w).*)$', text)
  if m:
    name = m['op']
    if not (OPERATOR.fullmatch(name) or CONVERSION.fullmatch(name)):
      return None
    cls = m['cls'] or ''
  else:
    *outer, name = scopes(text)
    cls = '::'.join(outer)
    if not (templated(name) or (name.startswith('~') and IDENTIFIER.fullmatch(name[1:]))):
      return None
  if cls and not all(templated(part) for part in scopes(cls)):
    return None
  return cls, name


def parse(identifier):
  """A function identifier: a member (`C::f(int) const`), a constructor, a free function (`f(int)`,
  `ns::f(int)`) or a static member, the last two alike; any of them an operator (`C::operator[](int)`) or a
  conversion function (`C::operator bool() const`), and with template arguments (`Box<int>::get() const`,
  `biggest<int>(int, int)`)."""
  for prefix, key in (('new[] ', 'new_array_id'), ('new ', 'new_id')):
    if identifier.startswith(prefix):  # a `new` expression: the same constructor, told apart at run time
      f = parse(identifier[len(prefix):])
      if not f['ctor']:
        raise Invalid(f'{identifier!r}: only a constructor can be a new expression')
      f[key] = identifier
      return f
  text, const = identifier, False
  if text.endswith(' const'):
    text, const = text[:-len(' const')].rstrip(), True
  call = split_call(text)
  names = split_name(call[0]) if call else None
  if not names:
    raise Invalid(f'{identifier!r} is not a C++ function identifier this proof handles')
  cls, name = names
  # A constructor is named after its class, without the class's template arguments: Box<int>::Box.
  ctor = bool(cls) and name == scopes(cls)[-1].split('<', 1)[0]
  return {'id': identifier, 'cls': cls, 'name': name, 'params': split_params(call[1]), 'const': const, 'ctor': ctor}


def pointer(f):
  """The pointer to f, a member or a free function, its overload chosen by its parameter types."""
  sig = 'csig' if f['const'] else 'sig'
  name = f'{f["cls"]}::{f["name"]}' if f['cls'] else f['name']
  return f'replay::{sig}<{", ".join(f["params"])}>::of(&{name})'


def arg_type(f, i):
  """Parameter i's type: as the identifier spells it for a constructor, else through the member pointer."""
  if i >= len(f['params']):
    raise Invalid(f'{f["id"]} takes {len(f["params"])} arguments, the recording gives more')
  return f['params'][i] if f['ctor'] else f'replay::ArgT<{pointer(f)}, {i}>'


def ret_type(f):
  """The return type of f, through its pointer."""
  return f'replay::RetT<{pointer(f)}>'
