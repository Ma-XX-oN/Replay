"""The map's entries, and the header generated from a recording.

`generate` walks a recording's records and, in the implementation view,
their `calls`, and writes the header replay_gen.py describes: the imports,
SETUP_CALL and TEARDOWN_CALL, the private members dotted names reach, and
the map of functions, members, values, exceptions and copies or moves.

## Overview

- `generate(recording, view)`

  The header for the recording at path `recording`, in `view`.

- `entry(f, hooked)`

  A parsed function's map entry: replay::method or replay::constructor,
  or hooked_method or hooked_constructor for one the view hooks.

- `value_entry(path, t, form, make, check, epsilon=None, recorded=False)`

  A value position's entry, replay::value, with its make, check and
  self-check functions.

- `exception_entry(path, form, can_raise)`

  An exception's entry, replay::exception, with code that throws it.
"""

import json
import re

from cppgen.compare import compare_check
from cppgen.identifiers import arg_type, parse, pointer, ret_type
from cppgen.recording import Invalid, load
from cppgen.values import exact, is_value_form, number, render, type_only, written

INCLUDE = re.compile(r'^#include\s*(?:"[^"\n]+"|<[^>\n]+>)$')


def entry(f, hooked):
  """A function's entry in the map: hooked, it's one the implementation view intercepts."""
  cls_params = ', '.join([f['cls']] + f['params'])
  if f['ctor'] and hooked:
    plain = 'true' if f.get('plain_named', True) else 'false'
    return (f'replay::hooked_constructor<{cls_params}>("{f["id"]}", "{f["cls"]}", '
            f'"{f.get("new_named", "")}", {plain}, "{f.get("new_array_named", "")}")')
  if f['ctor']:
    return f'replay::constructor<{cls_params}>("{f["id"]}", "{f["cls"]}")'
  kind = 'hooked_method' if hooked else 'method'
  return f'replay::{kind}<{pointer(f)}>("{f["id"]}", "{f["cls"]}")'


def value_entry(path, t, form, make, check, epsilon=None, recorded=False):
  """A value position's entry: how to make it, check it and self-check it; with `recorded`, for a set with an
  exact `expected`, the recorded value its name stands for, made in place, so nothing is copied."""
  p = f'replay::Plain<{t}>'
  expr = render(form, t)
  mk = f'+[]() -> {p} {{ return {expr}; }}' if make else 'nullptr'
  rec = (f'+[]() -> std::shared_ptr<const replay::TypedValue> {{ return replay::typed_made<{p}>('
         f'+[]() -> {p} {{ return {expr}; }}); }}') if recorded else 'nullptr'
  self_check = 'nullptr'
  if not check:
    eq = 'nullptr'
  elif isinstance(form, dict) and 'compare' in form:
    made = f'[]() -> {p} {{ return {expr}; }}()'
    condition = compare_check(form, 'a0', 'e0', p, 0)
    eq = (f'+[](const void* a) -> bool {{ const {p}& a0 = *static_cast<const {p}*>(a); '
          f'const {p} e0 = {made}; return {condition}; }}')
    if make:  # checked and made: a value in calls, which playback returns after this check of its own
      self_check = f'+[]() -> bool {{ const {p} a0 = {made}; const {p} e0 = {made}; return {condition}; }}'
  elif epsilon is not None:
    eq = (f'+[](const void* a) -> bool {{ return replay::within(*static_cast<const {p}*>(a), {expr}, '
          f'{number(epsilon)}); }}')
  else:
    eq = (f'+[](const void* a) -> bool {{ return replay::equals<{p}>(*static_cast<const {p}*>(a), '
          f'[]() -> {p} {{ return {expr}; }}()); }}')
  return f'replay::value<{t}>("{path}", {mk}, {eq}, {self_check}, {rec})'


def exception_entry(path, form, can_raise):
  """An exception's entry: the type caught, and, where it can be played back, code that throws it."""
  if isinstance(form, str):
    e, thrown = form, f'{form}()'
  elif isinstance(form, dict) and 'type' in form:
    e = form['type']
    thrown = render(form) if ('pargs' in form or 'value' in form) else f'{e}()'
  else:
    raise Invalid(f'exception {json.dumps(form)}: write it as its type, or as a value with "type" '
                  '(the constructor-call form is retired)')
  raise_fn = f'+[] {{ throw {thrown}; }}' if can_raise else 'nullptr'
  return f'replay::exception<{e}>("{path}", "{e}", {raise_fn})'


def generate(recording, view):
  """The header for the recording at path `recording`, in `view`: Invalid if it can't be turned into one."""
  config, records = load(recording)
  table = config.get('symbol-table', {})
  implementation = view == 'implementation'

  def full(fn):
    return table.get(fn, fn)

  top, hooked, checked, members = {}, {}, {}, {}  # members: (owner class, member) -> member type
  values, exceptions, transfers = {}, {}, {}
  classes = {}  # plain name -> class of the object a top-level constructor bound

  def member(name, member_type):
    """A dotted name's member, reached through a pointer to it (one per class member, however many objects)."""
    owner, member_name = name.split('.', 1)
    if owner not in classes:
      raise Invalid(f'{name}: {owner} is not bound by a top-level constructor')
    members.setdefault((classes[owner], member_name), member_type)

  def add_value(path, t, form, make, check, epsilon=None, recorded=False):
    values[path] = value_entry(path, t, form, make, check, epsilon, recorded)

  def result_values(result, f, base, matched):
    """The values in a result form: checked, and made when the call is played back; its checks' values."""
    if not isinstance(result, dict) or 'fn' not in result:
      r = None if f['ctor'] else ret_type(f)
      eps = result.get('epsilon') if isinstance(result, dict) else None
      if r and is_value_form(result):
        add_value(f'{base}.res', r, result, matched, True, eps)
      elif r and isinstance(result, dict) and 'set' in result and 'expected' in result:
        add_value(f'{base}.res', r, written(result, 'expected'), matched, True, eps, exact(result))
      elif r and matched and isinstance(result, dict) and 'from' in result:
        # A played-back smart pointer from the function that makes objects
        # for its deleter, called for real: a std::unique_ptr with a deleter
        # of its own, or a std::shared_ptr whose recording names `from`.
        src = result['from']
        g = parse(full(src['fn']))
        args = ', '.join(render(a, arg_type(g, n)) for n, a in enumerate(src.get('pargs', [])))
        name = f'{g["cls"]}::{g["name"]}' if g['cls'] else g['name']
        values[f'{base}.val'] = (f'replay::from_value<{r}>("{base}.val", '
                                 f'+[]() -> replay::Plain<{r}> {{ return {name}({args}); }})')
      elif (r and matched and isinstance(result, dict) and any(k in result for k in ('pargs', 'value', 'type'))
            and any(k in result for k in ('set', 'moved', 'copied'))):
        # A played-back object, of the class `type` names (which may derive
        # from the one returned, as for an abstract one), built from `pargs`
        # or `value`, or with its default constructor.
        returned = f'replay::ObjectT<{r}>'
        obj = result.get('type', returned)
        if 'pargs' in result:
          built = {'type': obj, 'pargs': result['pargs']}
        elif 'value' in result:
          built = {'type': obj, 'value': result['value']}
        else:
          built = {'type': obj, 'pargs': []}
        values[f'{base}.val'] = (f'replay::object_value<{returned}, {obj}>("{base}.val", '
                                 f'+[]() -> replay::Plain<{obj}> {{ return {render(built)}; }})')
    if isinstance(result, dict):
      for j, chk in enumerate(result.get('check', [])):
        g = parse(full(chk['fn']))
        checked[g['id']] = g
        cbase = f'{base}k{j}'
        for n, a in enumerate(chk.get('pargs', [])):
          if is_value_form(a):
            add_value(f'{cbase}.a{n}', arg_type(g, n), a, True, False)
        if 'result' in chk:  # omitted, the result isn't checked
          result_values(chk['result'], g, cbase, False)

  def call_values(rec, f, base, matched):
    """The values a record or matched call writes: its arguments, out parameters, result and exception."""
    for i, a in enumerate(rec.get('pargs', [])):
      t = arg_type(f, i)
      if isinstance(a, dict) and 'set' in a:
        if 'value' in a:
          add_value(f'{base}.a{i}', t, written(a, 'value'), not matched, matched)
        if 'expected' in a:
          add_value(f'{base}.o{i}', t, written(a, 'expected'), matched, True, a.get('epsilon'), exact(a))
      elif is_value_form(a):
        add_value(f'{base}.a{i}', t, a, not matched, matched, a.get('epsilon') if isinstance(a, dict) else None)
      elif type_only(a) and not matched:  # Replay passes it: a value of its type, default-built
        add_value(f'{base}.a{i}', t, {'type': a['type'], 'value': []}, True, False)
    if 'exception' in rec:  # a constructor is never played back, so Replay never throws its exception
      exceptions[f'{base}.exc'] = exception_entry(f'{base}.exc', rec['exception'], matched and not f['ctor'])
    elif 'result' in rec:
      result_values(rec['result'], f, base, matched)

  def parts(entry_, matched):
    """Copies and moves of one record or call: hook the type's constructors or assignments."""
    if matched:  # an argument copied or moved into a by-value parameter: hook that type's constructors
      params = parse(full(entry_['fn']))['params']
      for k, form in enumerate(entry_.get('pargs', [])):
        if isinstance(form, dict) and ('copied' in form or 'moved' in form) and k < len(params):
          t = params[k]
          transfers[f'ctor {t}'] = f'replay::copy_constructors<{t}>("{t}")'
    result = entry_.get('result')
    if not isinstance(result, dict):
      return
    if matched and ('copied' in result or 'moved' in result):
      f = parse(full(entry_['fn']))
      transfers[f['id']] = f'replay::assignments<{pointer(f)}>()'
    if matched and '.' in result.get('set', ''):  # a member initialised in place from the result
      member(result['set'], f'replay::RetOf<{pointer(parse(full(entry_["fn"])))}>')

  for k, rec in enumerate(records):
    f = parse(full(rec['fn']))
    if 'new_id' in f or 'new_array_id' in f:
      raise Invalid(f'{f.get("new_id", f.get("new_array_id"))}: a top-level record is a plain construction, '
                    'never a new expression')
    top[f['id']] = f
    if f['ctor'] and 'ctor' in rec:
      classes[rec['ctor']['set']] = f['cls']
    base = f'r{k}'
    result = rec.get('result')
    result_is_call = isinstance(result, dict) and 'fn' in result
    call_values({key: v for key, v in rec.items() if not (key == 'result' and result_is_call)}, f, base, False)
    if result_is_call and not implementation:  # the surface view takes that call's result as the value
      result_values(result.get('result'), f, base, False)
    for j, chk in enumerate(rec.get('check', [])):  # the record's own checks, after the call: r<k>Rk<j>
      g = parse(full(chk['fn']))
      checked[g['id']] = g
      cbase = f'{base}Rk{j}'
      for n, a in enumerate(chk.get('pargs', [])):
        if is_value_form(a):
          add_value(f'{cbase}.a{n}', arg_type(g, n), a, True, False)
      if 'result' in chk:  # omitted, the result isn't checked
        result_values(chk['result'], g, cbase, False)
    parts(rec, False)
    if not implementation:
      # The surface view ignores calls, except that a name bound there with an
      # `expected` value has that value (REPLAY.md "Surface and implementation
      # views"): recorded, for the engine to bind once the record's call returns.
      for i, c in enumerate(rec.get('calls', [])):
        g = parse(full(c['fn']))
        result = c.get('result')
        if isinstance(result, dict) and 'set' in result and 'expected' in result and not g['ctor']:
          add_value(f'{base}c{i}.res', ret_type(g), written(result, 'expected'), False, False, result.get('epsilon'),
                    True)
        for n, a in enumerate(c.get('pargs', [])):
          if isinstance(a, dict) and 'set' in a and 'expected' in a:
            add_value(f'{base}c{i}.o{n}', arg_type(g, n), written(a, 'expected'), False, False, a.get('epsilon'),
                      True)
      continue
    entries = list(rec.get('calls', []))
    if result_is_call:
      entries.append(result)
    for i, c in enumerate(entries):
      g = parse(full(c['fn']))
      h = hooked.setdefault(g['id'], dict(g, plain_named=False, new_named='', new_array_named=''))
      if 'new_id' in g:
        h['new_named'] = g['new_id']  # one hook serves every form of a constructor
      elif 'new_array_id' in g:
        h['new_array_named'] = g['new_array_id']
      else:
        h['plain_named'] = True
      call_values(c, g, f'{base}c{i}', True)
      parts(c, True)
      name = c.get('ctor', {}).get('set', '')
      if g['ctor'] and '.' in name:
        member(name, g['cls'])

  out = [f'// Generated by replay_gen.py from {recording.replace(chr(92), "/").split("/")[-1]} '
         f'for the {view} view; do not edit.',
         '#pragma once', '']
  for imp in config.get('imports', []):
    if not isinstance(imp, str) or not INCLUDE.match(imp):
      raise Invalid(f'imports: {imp!r} is not a single #include line')
    out.append(imp)
  out += ['', '#include <replay_detail.hpp>', '']
  init = config.get('init', {})
  if 'file' in init:
    raise Invalid('init.file is replaced by imports: list the file there')
  out.append(f'#define SETUP_CALL {init.get("setup") or "(void)0"}')
  out.append(f'#define TEARDOWN_CALL {init.get("teardown") or "(void)0"}')
  out.append('')
  tags = []
  for (owner_cls, member_name), member_type in members.items():
    tag = f'M_{owner_cls.replace("::", "_")}_{member_name}'
    tags.append((tag, owner_cls, member_name))
    out.append(f'namespace replay_generated {{ struct {tag} {{ using type = {member_type} {owner_cls}::*; }}; }}')
    out.append(f'template struct replay::Steal<replay_generated::{tag}, &{owner_cls}::{member_name}>;')
  out += ['', 'static const replay::SymbolMap symbol_map = replay::make_map(', '    {']
  for fid, f in top.items():
    if fid not in hooked:
      out.append(f'        {entry(f, False)},')
  for f in hooked.values():
    out.append(f'        {entry(f, True)},')
  for fid, f in checked.items():
    if fid not in hooked and fid not in top:
      out.append(f'        {entry(f, False)},')
  out += ['    },', '    {']
  for tag, owner_cls, member_name in tags:
    out.append(f'        replay::member<replay_generated::{tag}, {owner_cls}>("{owner_cls}", "{member_name}"),')
  out += ['    },', '    {']
  out += [f'        {v},' for v in values.values()]
  out += ['    },', '    {']
  out += [f'        {x},' for x in exceptions.values()]
  out += ['    },', '    {']
  out += [f'        {t},' for t in transfers.values()]
  out += ['    });', '']
  return '\n'.join(out)
