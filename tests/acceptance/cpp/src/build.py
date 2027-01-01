"""Build helper for the C++ proof: python build.py <surface|implementation|production>

Generates the view's header from REPLAY_RECORDING with Replay's replay_gen.py,
configures CMake, builds the code under test on its own, then each of the
recording's imports on its own, has Replay's calibrate.py write the view's
calibration header (building and running the calibration program when the
facts for this toolchain aren't kept yet), and then builds the view's runner.
Writes a result to REPLAY_RESULT and exits nonzero when the build fails:

- INCOMPLETE when the code under test or one of the imports doesn't compile;
- ERROR platform_check_failed when a fact the calibration measured doesn't
  let Replay work with this toolchain;
- ERROR when the recording can't be turned into a map, or the map doesn't
  compile against the code: the recording names a function or member the
  code doesn't have, or writes a value its type can't be made from.

REPLAY_PROOF_KEEP_IPA_STACK_ALIGNMENT=1 builds GCC's views without
-fno-ipa-stack-alignment, for the proof's case of hooks that realign.

Replay's C++ files are in REPLAY_HOME. The project whose .replay/ keeps the
calibration and the devkit is REPLAY_PROJECT_DIR, or the one this folder is in
(Replay's replay_project.py). frida-gum's devkit is FRIDA_DEVKIT, or
downloaded into the project's .replay/devkit/. With MinGW (Windows, and CXX
naming a GCC or Clang that targets it), which can't link the devkit's
MSVC-built library, the implementation view links a DLL of frida-gum's C
functions instead: FRIDA_SHIM, or built once with MSVC into the same folder.
"""

import glob
import json
import os
import platform
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, 'build')
GENERATED = os.path.join(BUILD, 'generated')
CONFIG = 'RelWithDebInfo'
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


def mingw():
  """Whether CMake builds with MinGW: on Windows, with CXX naming a GCC or Clang that targets it."""
  cxx = os.environ.get('CXX')
  if platform.system() != 'Windows' or not cxx:
    return False
  proc = subprocess.run([cxx, '-dumpmachine'], capture_output=True, text=True, check=False)
  return any(t in proc.stdout for t in ('mingw', 'windows-gnu'))  # GCC: x86_64-w64-mingw32; Clang: ...-windows-gnu


def main():
  view = sys.argv[1]
  home = os.environ['REPLAY_HOME']
  # calibrate.py keeps its facts in the same project's .replay/.
  project = os.environ.setdefault('REPLAY_PROJECT_DIR', replay_project.project_dir(HERE))
  os.makedirs(GENERATED, exist_ok=True)
  imports = []
  if view != 'production':
    code, out = run([sys.executable, os.path.join(home, 'tools', 'replay_gen', 'replay_gen.py'),
                     os.environ['REPLAY_RECORDING'], view,
                     os.path.join(GENERATED, f'replay_generated_{view}.h')])
    if code != 0:
      finish('ERROR', 'invalid_recording', out)
    with open(os.environ['REPLAY_RECORDING'], encoding='utf-8') as f:
      imports = json.loads(f.readline()).get('imports', [])
  # Each import compiled on its own, so that its errors are INCOMPLETE too.
  for old in glob.glob(os.path.join(GENERATED, 'import_check_*.cpp')):
    os.remove(old)
  for k, line in enumerate(imports or ['// no imports']):
    with open(os.path.join(GENERATED, f'import_check_{k}.cpp'), 'w', encoding='utf-8') as f:
      f.write(line + '\n')
  try:
    kit = replay_project.devkit(project) if view == 'implementation' else ''
    kit_shim = replay_project.shim(project, kit) if kit and mingw() else ''
  except Exception as e:  # pylint: disable=broad-except
    finish('ERROR', 'no_devkit', f'could not get the frida-gum devkit: {e}')
  configure = ['cmake', '-S', HERE, '-B', BUILD, f'-DCMAKE_BUILD_TYPE={CONFIG}', f'-DREPLAY_HOME={home}',
               f'-DGENERATED_DIR={GENERATED}', f'-DFRIDA_VERSION={replay_project.FRIDA_VERSION}',
               '-DKEEP_IPA_STACK_ALIGNMENT=' + ('ON' if os.environ.get('REPLAY_PROOF_KEEP_IPA_STACK_ALIGNMENT') else 'OFF')]
  if kit_shim:
    configure.append(f'-DFRIDA_SHIM={kit_shim}')
  if kit:
    configure.append(f'-DFRIDA_DEVKIT={kit}')
  code, out = run(configure)
  if code != 0:
    finish('ERROR', 'configure_failed', out)
  build = ['cmake', '--build', BUILD, '--config', CONFIG, '--target']
  if view == 'production':
    code, out = run(build + ['production'])
    sys.exit(0 if code == 0 else 3)
  code, out = run(build + [f'code_{view}'])
  if code != 0:
    finish('INCOMPLETE', 'build_failed', out)
  code, out = run(build + [f'imports_{view}'])
  if code != 0:
    finish('INCOMPLETE', 'import_build_failed', out)
  code, out = run([sys.executable, os.path.join(home, 'calibrate', 'calibrate.py'), view,
                   os.path.join(GENERATED, f'toolchain-{view}.txt'), os.path.join(HERE, 'bin'), GENERATED,
                   '--'] + build)
  if code != 0:  # the result's message from the failure on, after any report of facts changed
    finish('ERROR', 'platform_check_failed', out[max(out.find('platform_check_failed:'), 0):])
  code, out = run(build + [view])
  if code != 0:
    finish('ERROR', 'map_build_failed', 'the map generated from the recording does not compile against the code: '
           'the recording names a function or member the code does not have, or writes a value its type '
           'cannot be made from.\n' + out)


if __name__ == '__main__':
  main()
