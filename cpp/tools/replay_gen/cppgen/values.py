"""Recorded values as the C++ a program would write.

REPLAY.md "C++ objects and constructors", Values: a string, number, boolean
or null is its literal, an array a braced list, an object a braced list of
key-value pairs, `{"type": T, "value": v}` is `T{...}`, `{"type": T,
"pargs": [...]}` is `T(...)` and `{"symbol": name}` that name. `render`
writes them; at a position of known type a bare string or number goes
through `replay::text` or `replay::number`, which refuse a character.

## Overview

- `render(form, t=None)`

  The C++ expression for a recorded value at a position of type `t`.

- `c_string(s)`, `number(text)`, `literal(form, t=None)`

  A C++ string literal; a JSON number's literal; one where a `t` goes.

- `is_value_form(form)`, `type_only(form)`, `function_type(text)`

  Whether a form is a value the generated code makes or checks; a type
  alone; whether a `type` is a function type.

- `written(form, key)`, `part_key(form)`, `value_part(form)`, `exact(form)`

  The value a set, out or in/out form writes; a `compare` form's value
  and its key; whether a set form's `expected` is the value itself.
"""

import json
import re

from cppgen.identifiers import split_call, split_params
from cppgen.recording import Invalid, Num

FORM_KEYS = ('set', 'get', 'copied', 'moved', 'fn', 'obj')
FLOATS = ('float', 'double', 'long double')
QUALIFIED = re.compile(r'^(?:::)?[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*$')


def is_value_form(form):
  """Whether a form is a value the generated code makes or checks (engine.cpp's value_form)."""
  if not isinstance(form, dict):
    return True  # a literal, null among them, or an array
  if any(k in form for k in FORM_KEYS):
    return False
  if 'type' in form or 'epsilon' in form:
    return any(k in form for k in ('value', 'expected', 'pargs'))
  return True


def c_string(s):
  """A C++ string literal; bytes outside printable ASCII as octal escapes, which can't run into what follows."""
  out = ['"']
  for b in s.encode('utf-8'):
    c = chr(b)
    if c in '"\\':
      out.append('\\' + c)
    elif 0x20 <= b < 0x7F and c != '?':
      out.append(c)
    else:
      out.append('\\%03o' % b)
  out.append('"')
  return ''.join(out)


def number(text):
  """A JSON number as a C++ literal: the same text; an integer too big for long long gets ULL."""
  if re.fullmatch(r'-?\d+', text) and int(text) > 9223372036854775807:
    return text + 'ULL'
  return text


def literal(form, t=None):
  """A JSON number as the literal a program would write where a t goes: a long double one keeps its digits."""
  if t and any(c in form for c in '.eE'):  # a double, or a long double where one goes
    return f'replay::real<{t}>({form}, {form}L)'
  return number(form)


def render(form, t=None):
  """The C++ expression for a recorded value at a position of type t (None inside a construction).

  A bare string or number goes through replay::text or replay::number, which
  make it an ERROR where a character goes, since a character is written with
  its type, {"type": "char", "value": "a"} (REPLAY.md "C++ objects and
  constructors", Values).
  """
  if isinstance(form, bool):
    return 'true' if form else 'false'
  if form is None:
    return 'nullptr'
  if isinstance(form, Num):
    return f'replay::number<{t}>({literal(form, t)})' if t else literal(form)
  if isinstance(form, str):
    lit = c_string(form)
    return f'replay::text<{t}>({lit})' if t else lit
  if isinstance(form, list):
    elem = f'replay::Elem<{t}>' if t else None
    return '{' + ', '.join(render(e, elem) for e in form) + '}'
  if not isinstance(form, dict):
    raise Invalid(f'{form!r} is not a value')
  if set(form) == {'get'} and isinstance(form['get'], str):  # a name inside a value: looked up at run time
    return f'replay::bound<{t}>("{form["get"]}")' if t else f'replay::bound_any("{form["get"]}")'
  if any(k in form for k in FORM_KEYS):
    raise Invalid(f'{json.dumps(form)} is not a value the generated code can make')
  if 'symbol' in form:
    if not isinstance(form['symbol'], str) or not QUALIFIED.match(form['symbol']) or len(form) != 1:
      raise Invalid(f'{json.dumps(form)}: a symbol is a qualified name and nothing else')
    return form['symbol']
  if 'compare' in form:
    return render(value_part(form), t)
  if 'type' in form and function_type(form['type']):
    return function_value(form)
  if 'type' in form:
    x = form['type']
    if 'pargs' in form:
      return f'{x}(' + ', '.join(render(a) for a in form['pargs']) + ')'
    v = form.get('value', form.get('expected'))
    if x in FLOATS and v in ('NaN', 'Infinity', '-Infinity'):
      limit = 'quiet_NaN' if v == 'NaN' else 'infinity'
      return f'{"-" if v == "-Infinity" else ""}std::numeric_limits<{x}>::{limit}()'
    if isinstance(v, list):
      return f'{x}{{' + ', '.join(render(e, f'replay::Elem<{x}>') for e in v) + '}'
    if isinstance(v, Num):  # the type is named, so a character's code is fine here (Num is a str: first)
      return f'{x}{{{literal(v, x)}}}'
    if isinstance(v, str):  # a character written with its type, or a string, as in T{"..."}
      return f'{x}{{replay::typed_text<{x}>({c_string(v)})}}'
    return f'{x}{{{render(v, x)}}}'
  if 'epsilon' in form:
    return render(form['expected'], t)
  return '{' + ', '.join('{' + render(k) + ', ' + render(v) + '}' for k, v in form.items()) + '}'


def function_type(text):
  """Whether a `type` is a function type, such as `bool(int, int)`: its return type, then its parameters."""
  call = split_call(text) if isinstance(text, str) else None
  return bool(call) and bool(call[0]) and '(' not in call[0]


def function_value(form):
  """A function passed as a value (REPLAY.md "Arguments"): {"type": "bool(int, int)", "value":
  "less(int, int)"} is a pointer to the function `value` names, its overload chosen by the type."""
  call = split_call(form.get('value')) if isinstance(form.get('value'), str) else None
  if not call or not QUALIFIED.match(call[0]):
    raise Invalid(f'{json.dumps(form)}: a function is written as its type and, in "value", its name and '
                  'parameters, such as "less(int, int)"')
  want = [p.replace(' ', '') for p in split_params(split_call(form['type'])[1])]
  if [p.replace(' ', '') for p in split_params(call[1])] != want:
    raise Invalid(f'{json.dumps(form)}: the function\'s parameters and the type\'s differ')
  return f'static_cast<std::add_pointer_t<{form["type"]}>>(&{call[0]})'


def type_only(form):
  """Whether a form is a type alone, such as {"type": "Less"}: unchecked where Replay checks, and built with
  its default construction, T{}, where Replay makes one (REPLAY.md "Arguments")."""
  return isinstance(form, dict) and 'type' in form and not any(
      k in form for k in ('value', 'expected', 'pargs', 'epsilon', 'compare') + FORM_KEYS)


def written(form, key):
  """The value a set, out or in/out form writes under `key`, keeping its type.

  Its `compare` goes with it where that checks `key`: the form's `expected`,
  or its `value` when it has no `expected`. The other value goes along too,
  for the compare's placeholders. So an in/out parameter's value going in is
  compared by equality.
  """
  extra = {k: form[k] for k in ('type',) if k in form}
  if 'compare' in form and (key == 'expected' or 'expected' not in form):
    extra.update({k: form[k] for k in ('compare', 'value', 'expected') if k in form})
  return dict(extra, **{key: form[key]}) if extra else form[key]


def part_key(form):
  """Which of a `compare` form's keys holds the value it compares: `expected` or `value`."""
  key = 'expected' if 'expected' in form else 'value'
  if key not in form:
    raise Invalid(f'{json.dumps(form)}: a compare needs the expected value or value it compares')
  return key


def value_part(form):
  """A `compare` form's value: its `expected` or `value`, with its type."""
  key = part_key(form)
  return {'type': form['type'], key: form[key]} if 'type' in form else form[key]


def exact(form):
  """Whether a set form's `expected` is the value itself, not one a `compare` or `epsilon` lets differ."""
  return isinstance(form, dict) and 'compare' not in form and 'epsilon' not in form
