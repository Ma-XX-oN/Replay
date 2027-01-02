"""Build helper for the C++ proof: python build.py <surface|implementation|production>

Configures this folder's CMake project (CMakeLists.txt) for the view of the
recording REPLAY_RECORDING names, on Replay's CMake module, and has Replay's
replay_build.py build the view's stages in order: the map generated from the
recording, the code under test, each of the recording's imports on its own,
the view's calibration, and the runner. replay_build.py writes a result to
REPLAY_RESULT and exits nonzero when a stage fails:

- ERROR invalid_recording when the recording can't be turned into a map;
- INCOMPLETE when the code under test or one of the imports doesn't compile;
- ERROR platform_check_failed when a fact the calibration measured doesn't
  let Replay work with this toolchain;
- ERROR map_build_failed when the map doesn't compile against the code: the
  recording names a function or member the code doesn't have, or writes a
  value its type can't be made from.

A configuration that fails, as when frida-gum's devkit can't be had, is ERROR
configure_failed. `production` builds the shipped program alone.

The build is in the case graph's configuration, REPLAY_PROOF_CONFIG, which the
controller passes: calibration keeps its facts by the flags, so the two share
them. Empty, it's CMake's default. Replay's C++ files are in REPLAY_HOME. The
project whose .replay/ keeps the calibration and the devkit is
REPLAY_PROJECT_DIR, or the one this folder is in.
REPLAY_PROOF_KEEP_IPA_STACK_ALIGNMENT=1 builds GCC's views without
-fno-ipa-stack-alignment, for the proof's case of hooks that realign.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, 'build')
CONFIG = os.environ.get('REPLAY_PROOF_CONFIG', '')  # the case graph's; empty, CMake's default
sys.path.insert(0, os.path.join(os.environ['REPLAY_HOME'], 'tools'))
import replay_project  # pylint: disable=wrong-import-position


def finish(status, reason, message):
  """Report a failed build in REPLAY_RESULT and exit nonzero."""
  path = os.environ.get('REPLAY_RESULT')
  if path:
    with open(path, 'w', encoding='utf-8') as f:
      json.dump({'status': status, 'reason': reason, 'message': message[-3000:]}, f, indent=2)
  sys.exit(3 if status == 'INCOMPLETE' else 2)


def run(cmd):
  proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
  sys.stderr.write(proc.stdout + proc.stderr)
  return proc.returncode, proc.stdout + proc.stderr


def main():
  view = sys.argv[1]
  home = os.environ['REPLAY_HOME']
  os.environ.setdefault('REPLAY_PROJECT_DIR', replay_project.project_dir(HERE))
  configure = ['cmake', '-S', HERE, '-B', BUILD, f'-DREPLAY_HOME={home}']
  config = ['--config', CONFIG] if CONFIG else []
  if CONFIG:
    configure.append(f'-DCMAKE_BUILD_TYPE={CONFIG}')
  if view != 'production':
    configure += [f'-DREPLAY_RECORDING={os.environ["REPLAY_RECORDING"]}', f'-DREPLAY_VIEW={view}']
  code, out = run(configure)
  if code != 0:
    finish('ERROR', 'configure_failed', out)
  if view == 'production':
    code, out = run(['cmake', '--build', BUILD] + config + ['--target', 'production'])
    sys.exit(0 if code == 0 else 3)
  sys.exit(subprocess.run([sys.executable, os.path.join(home, 'tools', 'replay_build.py'), BUILD, view] + config,
                          check=False).returncode)


if __name__ == '__main__':
  main()
