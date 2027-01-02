"""The protocol's build helper for a recording Replay.cmake added (REPLAY.md "Build and run protocol").

Usage: python replay_build.py <build-dir> <name> [--config <config>]

A recording's `build` command, for a C++ project whose build, already
configured in <build-dir>, adds the recording with replay_add_recording(...
NAME <name>). It builds the recording's stages in order, each a target
Replay.cmake made, so that a failure says why the build failed. On the first
stage that fails it writes REPLAY_RESULT, and exits 3 for INCOMPLETE, 2 for
ERROR:

1. the map generated from the recording: ERROR invalid_recording;
2. each target of the code under test: INCOMPLETE build_failed;
3. the recording's imports, each compiled on its own: INCOMPLETE
   import_build_failed;
4. the view's calibration: ERROR platform_check_failed;
5. the runner, with the map: ERROR map_build_failed, since the recording
   names a function or member the code doesn't have, or writes a value its
   type can't be made from.

## Overview

- `stages(manifest)`

  The stages of a recording's build, as (status, reason, target).

- `build(build_dir, manifest, config, run)`

  Builds them in order; the exit status, the result written on a failure.

- `MESSAGE_LIMIT`

  How much of a failed build's output a result keeps: its end.
"""

import argparse
import json
import os
import subprocess
import sys

MESSAGE_LIMIT = 3000
MAP_FAILED = ('the map generated from the recording does not compile against the code: the recording names a '
              'function or member the code does not have, or writes a value its type cannot be made from.\n')


def stages(manifest):
  """The stages of the recording's build, in order: (status, reason, target)."""
  return ([('ERROR', 'invalid_recording', manifest['map'])]
          + [('INCOMPLETE', 'build_failed', code) for code in manifest['code']]
          + [('INCOMPLETE', 'import_build_failed', manifest['imports']),
             ('ERROR', 'platform_check_failed', manifest['calibration']),
             ('ERROR', 'map_build_failed', manifest['runner'])])


def finish(status, reason, message):
  """Writes a failed build's result to REPLAY_RESULT, if set; the exit status for it."""
  path = os.environ.get('REPLAY_RESULT')
  if path:
    with open(path, 'w', encoding='utf-8') as f:
      json.dump({'status': status, 'reason': reason, 'message': message[-MESSAGE_LIMIT:]}, f, indent=2)
  return 3 if status == 'INCOMPLETE' else 2


def message(reason, output):
  """What a failed stage's output says, as its result's message."""
  if reason == 'platform_check_failed' and 'platform_check_failed:' in output:
    return output[output.find('platform_check_failed:'):]  # after any report of facts changed
  if reason == 'map_build_failed':
    return MAP_FAILED + output[-(MESSAGE_LIMIT - len(MAP_FAILED)):]
  return output


def build(build_dir, manifest, config, run=None):
  """Builds each stage in `build_dir`, with `config` for a multi-config generator, through `run`
  (subprocess.run by default); 0, or the exit status of the first stage that fails, having written its result."""
  run = run or subprocess.run
  command = ['cmake', '--build', build_dir] + (['--config', config] if config else []) + ['--target']
  for status, reason, target in stages(manifest):
    proc = run(command + [target], capture_output=True, text=True, check=False)
    output = (proc.stdout or '') + (proc.stderr or '')
    sys.stderr.write(output)
    if proc.returncode != 0:
      return finish(status, reason, message(reason, output))
  return 0


def main(argv):
  parser = argparse.ArgumentParser(description='Builds a recording Replay.cmake added, stage by stage.')
  parser.add_argument('build_dir')
  parser.add_argument('name')
  parser.add_argument('--config')
  args = parser.parse_args(argv)
  path = os.path.join(args.build_dir, 'replay', 'recordings', f'{args.name}.json')
  try:
    with open(path, encoding='utf-8') as f:
      manifest = json.load(f)
  except (OSError, ValueError) as e:
    return finish('ERROR', 'no_recording', f'{args.name}: no recording Replay.cmake added by that name in '
                                           f'{args.build_dir} ({e})')
  return build(args.build_dir, manifest, args.config)


if __name__ == '__main__':
  sys.exit(main(sys.argv[1:]))
