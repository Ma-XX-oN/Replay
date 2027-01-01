"""Replay's calibration (REPLAY.md "C++ objects and constructors", Calibration).

Usage:
  python calibrate.py <view> <toolchain-file> <bin-dir> <generated-dir> -- <build command...>
  python calibrate.py prune [<source-dir>]

Writes <generated-dir>/replay_calibration_<view>.h, the facts a view is
compiled with, measured for the toolchain <toolchain-file> describes
(KEY=VALUE lines its build writes: compiler, version, executable, target,
architecture, flags and frida-gum version). The facts are kept in the
project's .replay/calibration/ (cache.py), the project found from
REPLAY_PROJECT_DIR or the current directory (replay_project.py), keyed by a
fingerprint of the toolchain, the view and the calibration program's own
sources. When none are kept for the fingerprint, it builds the view's
calibration program (target calibrate_<view>, which the build command, given
a target's name last, builds into <bin-dir>), runs each of its probe groups in
a process of its own, keeps what it found, and reports any fact that differs
from the last calibration of the same compiler and target, as after a
compiler update.

For the implementation view it then runs Replay's self-check, unless one is
kept for these facts and Replay's sources: the recording
selfcheck/selfcheck.jsonl, on Replay's own probe classes, in that view (target
selfcheck_implementation), with the facts. A change to Replay's engine runs
the self-check again without measuring the facts again.

Exits 1, explaining on stderr, when a fact Replay needs doesn't hold and has
no fallback, or the self-check doesn't pass; the view's build then reports
ERROR platform_check_failed. The jumps back to a setjmp for the
not-implemented signal it tries are, in order, REPLAY_CALIBRATION_JUMPS
(comma-separated), or by default `restore` (RtlRestoreContext with a
STATUS_LONGJUMP record), then `longjmp`, on Windows, and `longjmp` elsewhere.

`prune` removes from the project's store what no build can match again:
facts measured by other calibration sources, and self-checks of another
engine. The project is the one <source-dir> (by default the current
directory) is in.
"""

import datetime
import json
import os
import subprocess
import sys
import tempfile

import cache

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.dirname(HERE)  # Replay for C++
sys.path.insert(0, os.path.join(HOME, 'tools'))
import replay_project  # pylint: disable=wrong-import-position

# The calibration program's own sources, from HOME, and how it's built: the facts it measures depend on them.
CALIBRATION_SOURCES = ('calibrate/calibrate.cpp', 'calibrate/calibrate.py', 'calibrate/cache.py',
                       'calibrate/CMakeLists.txt', 'cmake/replay_common.cmake', 'tools/replay_nested.py',
                       'include/Replay.hpp', 'include/replay/replay_abi.hpp', 'include/replay/replay_jump.hpp',
                       'include/replay/replay_gum.hpp', 'src/replay_jump.cpp')
# Every source of Replay's C++ harness, from HOME: the self-check's result holds for the engine it ran.
ENGINE_SOURCES = CALIBRATION_SOURCES + (
    'include/replay/json.h', 'include/replay/replay_detail.hpp', 'include/replay/replay_calibrated.hpp',
    'include/replay/replay_core.hpp', 'include/replay/replay_literals.hpp', 'include/replay/replay_writer.hpp',
    'include/replay/replay_bound.hpp', 'include/replay/replay_entries.hpp', 'include/replay/replay_signatures.hpp',
    'include/replay/replay_objects.hpp', 'include/replay/replay_engine.hpp',
    'include/replay/replay_harness_objects.hpp', 'include/replay/replay_symbol_map.hpp',
    'include/replay/replay_fact_checks.hpp', 'include/replay/replay_hooks.hpp', 'src/replay_internal.h',
    'src/engine_state.h', 'src/engine.cpp', 'src/state.cpp', 'src/names.cpp', 'src/failures.cpp', 'src/matching.cpp',
    'src/playback.cpp', 'src/symbols.cpp', 'src/intercept.cpp', 'src/runner.cpp', 'src/fridashim.def',
    'tools/replay_gen/replay_gen.py', 'tools/replay_gen/cppgen/__init__.py', 'tools/replay_gen/cppgen/recording.py',
    'tools/replay_gen/cppgen/identifiers.py', 'tools/replay_gen/cppgen/values.py',
    'tools/replay_gen/cppgen/compare.py', 'tools/replay_gen/cppgen/emit.py', 'calibrate/selfcheck/selfcheck.h',
    'calibrate/selfcheck/selfcheck.cpp', 'calibrate/selfcheck/selfcheck.jsonl')
EXE = '.exe' if os.name == 'nt' else ''
KEYS = 32    # replay_abi.hpp kKeys
SIZES = 73   # replay_abi.hpp kSizes: 1 to 72 bytes, then larger
NO_POINTER, UNSETTLED = -1, -2  # replay_abi.hpp
GROUP_TIMEOUT = 600


def size_index(n):
  return n - 1 if n <= 72 else 72


def read_toolchain(path):
  """The toolchain file's KEY=VALUE lines."""
  out = {}
  with open(path, encoding='utf-8') as f:
    for line in f:
      key, sep, value = line.rstrip('\n').partition('=')
      if sep:
        out[key.strip()] = value.strip()
  return out


def describe(toolchain):
  """The toolchain in words, for reports and results."""
  return (f'{toolchain.get("compiler", "?")} {toolchain.get("version", "?")} ({toolchain.get("target", "?")}), '
          f'flags {" ".join(toolchain.get("flags", "").split())}, frida-gum {toolchain.get("frida") or "none"}')


def jump_candidates():
  wanted = os.environ.get('REPLAY_CALIBRATION_JUMPS')
  if wanted:
    return [w.strip() for w in wanted.split(',') if w.strip()]
  return ['restore', 'longjmp'] if os.name == 'nt' else ['longjmp']


def fakes():
  """Proof only: the faked facts asked for, which a calibration is kept apart by."""
  return ' | '.join(os.environ.get(k, '') for k in ('REPLAY_CALIBRATION_FAKE', 'REPLAY_CALIBRATION_FAKE_PROBE')
                    if os.environ.get(k)) or ''


def fake(facts):
  """Proof only: REPLAY_CALIBRATION_FAKE="result <member|free> <key> <size index>=<register>" or
  "by_address <key> <size index>=<0|1>" overrides a measured fact before the self-check runs, to show the checks
  catch a wrong one. (REPLAY_CALIBRATION_FAKE_PROBE, which calibrate.cpp reads, fakes a register the probes found,
  to show the check by writing through it refuses it.)"""
  wanted = os.environ.get('REPLAY_CALIBRATION_FAKE')
  if not wanted:
    return
  name, value = wanted.split('=')
  parts = name.split()
  if parts[0] == 'result' and 'result' in facts:
    _, kind, key, index = parts
    facts['result'][(kind, int(key), int(index))] = facts['registers'].index(value)
  elif parts[0] == 'by_address' and 'by_address' in facts:
    _, key, index = parts
    facts['by_address'][(int(key), int(index))] = int(value)


def run_group(program, args):
  """One probe group's output as JSON, or {"crashed": ...} when its process didn't end well."""
  try:
    proc = subprocess.run([program] + args, capture_output=True, text=True, timeout=GROUP_TIMEOUT, check=False)
  except subprocess.TimeoutExpired:
    return {'crashed': f'no answer in {GROUP_TIMEOUT} s'}
  if proc.returncode != 0:
    return {'crashed': f'exit status {proc.returncode}', 'stderr': proc.stderr[-1000:]}
  try:
    return json.loads(proc.stdout)
  except ValueError:
    return {'crashed': 'unreadable output', 'stdout': proc.stdout[-1000:]}


def measure(view, program, jumps):
  """Every group's raw output."""
  raw = {'jump': {}}
  probes = ['plain', 'noexcept'] + (['hooked'] if view == 'implementation' else [])
  for how in jumps:
    raw['jump'][how] = {p: run_group(program, ['jump', how, p]) for p in probes}
  if view == 'implementation':
    for group in ('results', 'args', 'align'):
      raw[group] = run_group(program, [group])
  return raw


def settle(values):
  """The one value all observations agree on, or None."""
  values = set(values)
  return values.pop() if len(values) == 1 else None


def merge(view, toolchain, raw, jumps):
  """The facts, and the problems that have no fallback."""
  facts, problems = {}, []

  # The signal's way back: the first that came back with no destructor run, everywhere it was tried.
  tried = []
  for how in jumps:
    outcome = raw['jump'].get(how, {})
    bad = []
    for probe, got in outcome.items():
      if got.get('unavailable'):
        bad.append('unavailable on this system')
        break
      if 'crashed' in got:
        bad.append(f'{probe}: the process crashed ({got["crashed"]})')
      elif not got.get('came_back'):
        bad.append(f'{probe}: it did not come back')
      elif got.get('destroyed'):
        bad.append(f'{probe}: it ran {got["destroyed"]} destructor(s) of the frames it left')
    if not bad:
      facts['jump'] = how
      break
    tried.append(f'{how} ({"; ".join(bad)})')
  if 'jump' not in facts:
    problems.append('the not-implemented signal has no way back that returns to its mark without running the '
                    'destructors of the frames it leaves: ' + ', '.join(tried))

  if view != 'implementation':
    return facts, problems

  # Where a class returned by value arrives, by function kind, key and size.
  results = raw.get('results', {})
  if 'crashed' in results:
    problems.append(f'measuring where results arrive crashed ({results["crashed"]})')
    results = {}
  registers = results.get('registers', [])
  seen = {}
  for fn, key, size, variant, where, verified in results.get('probes', []):
    kind = 'member' if fn == 'member' else 'free'  # a static member is called as a free function is
    seen.setdefault((kind, key, size_index(size)), []).append(where)
    # A register found is a fact only if a marker written through it, as the
    # probe returned, reached the caller's object (calibrate.cpp).
    if verified is False:
      problems.append(f'a {fn} function\'s {size}-byte result of kind {key} ({variant}) seemed to arrive through '
                      f'{where}, but a marker written through {where} didn\'t reach the caller\'s object')
  table = {}
  for kind in ('member', 'free'):
    for key in range(KEYS):
      for index in range(SIZES):
        where = settle(seen.get((kind, key, index), []))
        if where == 'no pointer':
          table[(kind, key, index)] = NO_POINTER
        elif where in registers:
          table[(kind, key, index)] = registers.index(where)
        else:
          table[(kind, key, index)] = UNSETTLED
  facts['result'] = table
  facts['registers'] = registers

  # How a by-value class argument comes, by key and size, and who destroys it.
  args = raw.get('args', {})
  if 'crashed' in args:
    problems.append(f'measuring how by-value arguments come crashed ({args["crashed"]})')
    args = {}
  seen, destroyers = {}, []
  for key, size, variant, how, by_callee in args.get('probes', []):
    seen.setdefault((key, size_index(size)), []).append(how)
    if by_callee >= 0:
      destroyers.append(by_callee)
  facts['by_address'] = {}
  for key in range(KEYS):
    for index in range(SIZES):
      how = settle(seen.get((key, index), []))
      facts['by_address'][(key, index)] = 1 if how == 'address' else 0 if how == 'in place' else -1
  callee = settle(destroyers)
  if callee is None:
    problems.append('by-value arguments are destroyed sometimes by the function called and sometimes by its caller')
  facts['callee_destroys'] = bool(callee)

  # Stack alignment at a hook.
  align = raw.get('align', {})
  observed = [p[1] for p in align.get('probes', [])]
  if 'crashed' in align or not observed or any(o not in (True, False) for o in observed):
    problems.append(f'stack alignment could not be measured ({align.get("crashed") or observed})')
    observed = [True]
  facts['calls_aligned'] = all(observed)
  facts['realign_hooks'] = not facts['calls_aligned']
  x86_64 = (toolchain.get('arch') or toolchain.get('processor', '')).lower() in ('amd64', 'x86_64', 'x64')
  can_realign = toolchain.get('compiler') in ('GNU', 'Clang', 'AppleClang') and x86_64  # force_align_arg_pointer
  if facts['realign_hooks'] and not can_realign:
    problems.append('a call within a file arrives without the ABI\'s stack alignment, and this compiler can\'t '
                    'make Replay\'s hooks realign their stack')
  return facts, problems


def c_string(s):
  return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def header(view, toolchain, fp, facts):
  """The view's calibration header."""
  summary = {'fingerprint': fp, 'toolchain': describe(toolchain), 'jump': facts.get('jump')}
  if view == 'implementation':
    summary['realign_hooks'] = facts['realign_hooks']
    summary['callee_destroys'] = facts['callee_destroys']
  lines = [
      f'// Replay\'s calibration of the {view} view\'s toolchain, written by calibrate.py: do not edit.',
      f'// {describe(toolchain)}',
      f'// Measured facts: the project\'s .replay/calibration/{fp}.json',
      '#pragma once',
      f'#define REPLAY_CALIBRATION_SUMMARY {c_string(json.dumps(summary))}',
      f'#define REPLAY_JUMP_RESTORE {1 if facts.get("jump") == "restore" else 0}',
  ]
  if view == 'implementation':
    lines += [
        f'#define REPLAY_REALIGN_HOOKS {1 if facts["realign_hooks"] else 0}',
        f'#define REPLAY_CALLEE_DESTROYS {1 if facts["callee_destroys"] else 0}',
        'namespace replay::calibration {',
        '// Where a class returned by value arrives, [member, free][key][size index]: the index of the register',
        '// a pointer to the caller\'s object comes in (replay_abi.hpp kRegisterNames), -1 none, -2 unsettled.',
        f'inline constexpr signed char result_where[2][{KEYS}][{SIZES}] = {{',
    ]
    for kind in ('member', 'free'):
      lines.append('  {')
      for key in range(KEYS):
        row = ', '.join(str(facts['result'][(kind, key, i)]) for i in range(SIZES))
        lines.append(f'    {{{row}}},')
      lines.append('  },')
    lines += ['};',
              '// How a by-value class argument comes, [key][size index]: 1 a pointer to the caller\'s copy,',
              '// 0 the object itself, -1 unsettled.',
              f'inline constexpr signed char by_address[{KEYS}][{SIZES}] = {{']
    for key in range(KEYS):
      row = ', '.join(str(facts['by_address'][(key, i)]) for i in range(SIZES))
      lines.append(f'  {{{row}}},')
    lines += ['};', '}  // namespace replay::calibration']
  return '\n'.join(lines) + '\n'


def self_check(bin_dir, generated, build):
  """Runs Replay's self-check in the implementation view: its result, as the runner wrote it."""
  recording = os.path.join(HERE, 'selfcheck', 'selfcheck.jsonl')
  proc = subprocess.run([sys.executable, os.path.join(HOME, 'tools', 'replay_gen', 'replay_gen.py'), recording,
                         'implementation',
                         os.path.join(generated, 'selfcheck_generated.h')],
                        capture_output=True, text=True, check=False)
  if proc.returncode != 0:
    return {'status': 'ERROR', 'reason': 'map_failed', 'message': (proc.stdout + proc.stderr)[-2000:]}
  proc = subprocess.run(build + ['selfcheck_implementation'], capture_output=True, text=True, check=False)
  if proc.returncode != 0:
    return {'status': 'ERROR', 'reason': 'build_failed', 'message': (proc.stdout + proc.stderr)[-2000:]}
  with tempfile.TemporaryDirectory() as tmp:
    result_path = os.path.join(tmp, 'result.json')
    env = dict(os.environ, REPLAY_RECORDING=recording, REPLAY_RESULT=result_path)
    env.pop('REPLAY_CHECKS', None)
    try:
      proc = subprocess.run([os.path.join(bin_dir, 'selfcheck_implementation' + EXE)], env=env, capture_output=True,
                            text=True, timeout=GROUP_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
      return {'status': 'ERROR', 'reason': 'no_valid_result', 'message': f'no answer in {GROUP_TIMEOUT} s'}
    try:
      with open(result_path, encoding='utf-8') as f:
        return json.load(f)
    except (OSError, ValueError):
      return {'status': 'ERROR', 'reason': 'no_valid_result',
              'message': f'exit status {proc.returncode} without a result; stderr: {proc.stderr[-1500:]}'}


def self_check_problem(result):
  """What a self-check that didn't pass shows, in words, naming the record's note."""
  if result.get('status') == 'PASS':
    return None
  what = 'Replay\'s self-check'
  interaction = result.get('interaction')
  if isinstance(interaction, int):
    with open(os.path.join(HERE, 'selfcheck', 'selfcheck.jsonl'), encoding='utf-8') as f:
      records = [json.loads(line) for line in f if line.strip()][1:]
    if 0 < interaction <= len(records):
      what += f' of {records[interaction - 1].get("note", f"record {interaction}")}'
  return (f'{what} ended {result.get("status")} {result.get("reason", "")}: {result.get("message", "")}'
          + (f' (call {result["call"]})' if result.get('call') is not None else ''))


def calibrate(store, view, toolchain, jumps, sources, fp, bin_dir, build):
  """Measures the view's facts with its calibration program and keeps them in `store`, reporting what changed
  since the last calibration of the same compiler and target; the entry kept, or None when the program didn't
  build."""
  proc = subprocess.run(build + [f'calibrate_{view}'], capture_output=True, text=True, check=False)
  if proc.returncode != 0:
    sys.stderr.write(f'platform_check_failed: Replay\'s calibration program did not build with this toolchain '
                     f'({describe(toolchain)}):\n{(proc.stdout + proc.stderr)[-3000:]}\n')
    return None
  raw = measure(view, os.path.join(bin_dir, f'calibrate_{view}' + EXE), jumps)
  facts, problems = merge(view, toolchain, raw, jumps)
  fake(facts)
  data = {'fingerprint': fp, 'view': view, 'toolchain': toolchain, 'jumps': jumps, 'fake': fakes(),
          'sources': sources, 'measured': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
          'facts': cache.stored(facts), 'problems': problems, 'raw': raw}
  previous = store.previous(data)
  if previous:
    changed = cache.changes(cache.loaded(previous.get('facts', {})), facts)
    data['changed_since'] = {'fingerprint': previous['fingerprint'], 'toolchain': previous.get('toolchain', {}),
                             'facts': changed}
    if changed:
      sys.stderr.write(f'calibration: {len(changed)} fact(s) changed since {describe(previous.get("toolchain", {}))}'
                       ':\n  ' + '\n  '.join(changed[:40]) + '\n')
  store.save_facts(data)
  return data


def prune(argv):
  """`prune [<source-dir>]`: removes what no build can match again from the store of the project <source-dir> is
  in, and names each file removed."""
  project = replay_project.project_dir(argv[0] if argv else os.getcwd())
  directory = os.path.join(project, '.replay', 'calibration')
  if not os.path.isdir(directory):
    return 0
  store = cache.Store(directory)
  for name in store.prune(cache.sources_hash(HOME, CALIBRATION_SOURCES), cache.sources_hash(HOME, ENGINE_SOURCES)):
    print(f'removed {os.path.join(directory, name)}')
  return 0


def main(argv):
  if argv[:1] == ['prune']:
    return prune(argv[1:])
  sep = argv.index('--')
  view, toolchain_file, bin_dir, generated = argv[:4]
  build = argv[sep + 1:]
  header_path = os.path.join(generated, f'replay_calibration_{view}.h')
  toolchain = read_toolchain(toolchain_file)
  jumps = jump_candidates()
  sources = cache.sources_hash(HOME, CALIBRATION_SOURCES)
  fp = cache.fingerprint(view, toolchain, jumps, fakes(), sources)
  store = cache.Store(replay_project.replay_dir(replay_project.project_dir(os.getcwd()), 'calibration'))
  kept = os.path.join(store.directory, f'{fp}.json')
  data = store.facts(fp) or calibrate(store, view, toolchain, jumps, sources, fp, bin_dir, build)
  if data is None:
    return 1
  if data['problems']:
    sys.stderr.write(f'platform_check_failed: on this toolchain ({describe(toolchain)}): '
                     + '; '.join(data['problems']) + f' (facts in {kept})\n')
    return 1
  with open(header_path, 'w', encoding='utf-8') as f:  # the self-check is built with it
    f.write(header(view, toolchain, fp, cache.loaded(data['facts'])))
  if view == 'implementation':
    engine = cache.sources_hash(HOME, ENGINE_SOURCES)
    record = store.selfcheck(fp, engine)
    if record is None:
      result = self_check(bin_dir, generated, build)
      store.save_selfcheck(fp, engine, result)
    else:
      result = record['result']
    problem = self_check_problem(result)
    if problem:
      os.remove(header_path)  # no view is built with facts its self-check refutes
      sys.stderr.write(f'platform_check_failed: on this toolchain ({describe(toolchain)}): {problem} (facts in '
                       f'{kept})\n')
      return 1
  return 0


if __name__ == '__main__':
  sys.exit(main(sys.argv[1:]))
