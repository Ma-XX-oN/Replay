"""A value's `compare` as a C++ condition.

REPLAY.md "Values": a form's `compare` is a call, or a list of calls that
must all pass, whose results are checked in place of ==. `compare_check`
writes them as one C++ condition, `{"use": "actual"}` standing for the value
checked and `{"use": "expected"}` or `{"use": "value"}` for the form's own;
an operator is applied as the code would write it, `pargs[0]` on its left.

## Overview

- `compare_check(form, actual, expected, t, depth)`

  The C++ condition that `form`'s compare calls all pass, for C++
  expressions `actual` and `expected` of type `t`.

- `result_check(form, call, depth)`

  The C++ condition that what `call` returns matches `form`: equal to a
  value, or by a `compare` of its own.

- `placeholder(form)`, `compare_calls(form)`

  What a `{"use": ...}` stands for; a form's compare calls as a list.
"""

import json

from cppgen.recording import Invalid
from cppgen.values import QUALIFIED, part_key, render, value_part

PLACEHOLDERS = ('actual', 'expected', 'value')
OPERATORS = ('<', '<=', '>', '>=', '==', '!=')


def placeholder(form):
  """'actual', 'expected' or 'value' for a placeholder such as {"use": "actual"}, else None."""
  if not (isinstance(form, dict) and 'use' in form):
    return None
  if len(form) != 1 or form['use'] not in PLACEHOLDERS:
    raise Invalid(f'{json.dumps(form)}: "use" stands for "actual", "expected" or "value", and nothing else')
  return form['use']


def compare_calls(form):
  """A form's `compare` as a list: its one call, or its list of calls, which mustn't be empty."""
  cmp = form['compare']
  calls = cmp if isinstance(cmp, list) else [cmp]
  if not calls:
    raise Invalid(f'{json.dumps(form)}: a compare list needs at least one call')
  return calls


def compare_check(form, actual, expected, t, depth):
  """A C++ condition: the calls in `form`'s compare, their placeholders filled in and their results checked.

  `{"use": "actual"}` stands for `actual`, and `{"use": "expected"}` or
  `{"use": "value"}` for the form's own value under that key: `expected`, the
  value compared, or the form's other value, made at type t. An operator is
  applied as the code would write it, `pargs[0]` on its left. In a list, the
  first call that fails is noted for the report.
  """
  key = part_key(form)
  conditions = []
  for cmp in compare_calls(form):
    fn = cmp.get('fn') if isinstance(cmp, dict) else None
    if not isinstance(fn, str) or not (fn in OPERATORS or QUALIFIED.match(fn)):
      raise Invalid(f'compare {json.dumps(cmp)}: "fn" must name a function or a comparison operator, '
                    'and nothing else')
    if 'result' not in cmp:
      raise Invalid(f'compare {json.dumps(cmp)}: its "result" says what the call must return')
    args = []
    for a in cmp.get('pargs', []):
      kind = placeholder(a)
      if kind == 'actual':
        args.append(actual)
      elif kind == key:
        args.append(expected)
      elif kind:
        if kind not in form:
          raise Invalid(f'compare {fn}: {{"use": "{kind}"}} names a "{kind}" the form doesn\'t have')
        other = {'type': form['type'], kind: form[kind]} if 'type' in form else form[kind]
        args.append(f'[]() -> {t} {{ return {render(other, t)}; }}()')
      else:
        args.append(render(a))
    if fn in OPERATORS:
      if len(args) != 2 or cmp.get('nargs'):
        raise Invalid(f'compare {fn}: an operator takes exactly two pargs, the left-hand side first')
      call = f'({args[0]} {fn} {args[1]})'
    else:
      call = f'{fn}({", ".join(args)})'
    conditions.append(result_check(cmp['result'], call, depth + 1))
  if not isinstance(form['compare'], list):
    return conditions[0]
  steps = ' '.join(f'if (!({c})) return replay::compare_failed({k});' for k, c in enumerate(conditions, 1))
  return f'[&]() -> bool {{ {steps} return true; }}()'


def result_check(form, call, depth):
  """A C++ condition checking what `call` returns: equal to a value, or by a `compare` of its own."""
  a, e, t = f'a{depth}', f'e{depth}', f'T{depth}'
  if isinstance(form, dict) and 'compare' in form:
    return (f'[&](const auto& {a}) -> bool {{ using {t} = std::decay_t<decltype({a})>; '
            f'const {t} {e} = []() -> {t} {{ return {render(value_part(form), t)}; }}(); '
            f'return {compare_check(form, a, e, t, depth)}; }}({call})')
  return (f'[&](const auto& {a}) -> bool {{ using {t} = std::decay_t<decltype({a})>; '
          f'return replay::equals<{t}>({a}, []() -> {t} {{ return {render(form, t)}; }}()); }}({call})')
