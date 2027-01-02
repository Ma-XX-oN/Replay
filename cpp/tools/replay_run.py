"""One recording's run, as the protocol's controller makes it (REPLAY.md "Build and run protocol").

Usage: python replay_run.py --recording <recording> --result <path> [--checks] -- <runner> [<argument>...]

The test Replay.cmake adds for a recording: it runs the runner with
REPLAY_RECORDING set and REPLAY_RESULT deleted first, and checks the result
against how the runner exited. PASS stands only with exit status 0, and
anything else only with a nonzero one; no valid result is ERROR
no_valid_result, one the exit status contradicts ERROR inconsistent_result.
With --checks, for a recording with check calls, a run that ends PASS or
FAIL is made again with REPLAY_CHECKS=0, and runs that end differently are
FAIL check_side_effect (REPLAY.md "Returned objects"), unless the failure
came from a check call. It prints the result, and exits 0 for a PASS, 1
otherwise. The result goes to REPLAY_RESULT when a controller running the
test names one, else to --result.

## Overview

- `control(command, recording, result_path, checks)`

  The recording's result: the runner's, checked, with the run without
  check calls when `checks`.

- `run_once(command, recording, result_path, checks_off)`

  One run: its result, checked against its exit status; a runner that can't
  start has none.

- `native(command)`

  The command with its program's path in the system's form.

- `outcome(result)`, `in_words(outcome)`

  What two runs must agree on; an outcome, for a message.
"""

import argparse
import json
import os
import subprocess
import sys

STATUSES = ('PASS', 'FAIL', 'INCOMPLETE', 'ERROR')


def read_result(path):
  """The result file, or None if it's missing or isn't a result."""
  try:
    with open(path, encoding='utf-8') as f:
      result = json.load(f)
  except (OSError, ValueError):
    return None
  return result if isinstance(result, dict) and result.get('status') in STATUSES else None


def native(command):
  """The command, its program's path written with the system's separator: a recording's commands write paths with
  /, and Windows won't start a relative program written so; arguments are left as they are."""
  return [command[0].replace('/', os.sep)] + list(command[1:]) if command else command


def run_once(command, recording, result_path, checks_off):
  """Runs the runner once, with check calls off if `checks_off`; its result, checked against its exit status."""
  env = dict(os.environ, REPLAY_RECORDING=recording, REPLAY_RESULT=result_path)
  if checks_off:
    env['REPLAY_CHECKS'] = '0'
  else:
    env.pop('REPLAY_CHECKS', None)
  if os.path.exists(result_path):
    os.remove(result_path)
  try:
    proc = subprocess.run(native(command), env=env, capture_output=True, text=True, check=False)
  except OSError as e:
    return {'status': 'ERROR', 'reason': 'no_valid_result', 'message': f'could not start {command[0]}: {e}'}
  result = read_result(result_path)
  if result is None:
    return {'status': 'ERROR', 'reason': 'no_valid_result',
            'message': f'the runner exited {proc.returncode} without a valid result; stderr: {proc.stderr[-800:]}'}
  if (result['status'] == 'PASS') != (proc.returncode == 0):
    return {'status': 'ERROR', 'reason': 'inconsistent_result',
            'message': f'result {result["status"]} but the runner exited {proc.returncode}', 'reported': result}
  return result


def outcome(result):
  """What the runs with and without check calls must agree on."""
  return {k: result.get(k) for k in ('status', 'reason', 'interaction', 'call')}


def in_words(o):
  """An outcome in words: its status and reason, and where."""
  what = ' '.join(o[k] for k in ('status', 'reason') if o.get(k))
  where = ', '.join(f'{k} {o[k]}' for k in ('interaction', 'call') if o.get(k) is not None)
  return f'{what} at {where}' if where else what


def control(command, recording, result_path, checks):
  """The recording's result: the runner's, checked; with `checks`, compared with a run without its check calls."""
  result = run_once(command, recording, result_path, False)
  if checks and result['status'] in ('PASS', 'FAIL') and 'check' not in result:
    without = run_once(command, recording, result_path + '.nochecks', True)
    if outcome(without) != outcome(result):
      where = result if result['status'] != 'PASS' else without
      result = {'status': 'FAIL', 'reason': 'check_side_effect',
                'message': f'the runs with and without check calls end differently: {in_words(outcome(result))} '
                           f'with them, {in_words(outcome(without))} without them',
                'interaction': where.get('interaction'), 'with_checks': result, 'without_checks': without}
      with open(result_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=2)
  return result


def main(argv):
  if '--' not in argv:
    sys.stderr.write(__doc__.split('## Overview')[0])
    return 2
  split = argv.index('--')
  parser = argparse.ArgumentParser(description='Runs a recording\'s runner as the protocol\'s controller does.')
  parser.add_argument('--recording', required=True)
  parser.add_argument('--result', required=True)
  parser.add_argument('--checks', action='store_true')
  args = parser.parse_args(argv[:split])
  result_path = os.environ.get('REPLAY_RESULT') or args.result
  os.makedirs(os.path.dirname(os.path.abspath(result_path)), exist_ok=True)
  result = control(argv[split + 1:], os.path.abspath(args.recording), result_path, args.checks)
  words = ' '.join(result[k] for k in ('status', 'reason') if result.get(k))
  print(f'{words}: {result.get("message", "")}' if result['status'] != 'PASS' else 'PASS')
  print(json.dumps(result, indent=2))
  return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
  sys.exit(main(sys.argv[1:]))
