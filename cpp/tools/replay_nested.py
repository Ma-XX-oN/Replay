"""Replay's calibration project, built with a view's toolchain: the build command Replay.cmake gives calibrate.py.

Usage: python replay_nested.py <settings.json> <target>

calibrate.py builds its calibration program, and Replay's self-check, only
when it has no facts or self-check kept for the toolchain, so the project
that builds them, cpp/calibrate/CMakeLists.txt, is configured only then: on
the first target asked for, in the folder <settings.json> names, with the
view's generator, compiler, configuration and flags, as Replay.cmake wrote
them there. Each target is then built with `cmake --build`. Exits with the
first command's failing status, or 0.

## Overview

- `configure_command(settings)`

  The command that configures the calibration project with the view's
  toolchain.

- `main(argv)`

  Configures the project if it isn't yet, and builds the target.
"""

import json
import os
import subprocess
import sys


def configure_command(s):
  """The command configuring the calibration project with the view's toolchain, as Replay.cmake describes it in
  `s`: its generator, compiler and configuration, the flags the view's programs are compiled and linked with, and
  where frida-gum's devkit and the calibration's headers are."""
  cmd = ['cmake', '-S', s['source'], '-B', s['build'], '-G', s['generator']]
  if s.get('platform'):
    cmd += ['-A', s['platform']]
  if s.get('toolset'):
    cmd += ['-T', s['toolset']]
  visual_studio = s['generator'].startswith('Visual Studio')
  if s.get('make_program') and not visual_studio:
    cmd.append(f'-DCMAKE_MAKE_PROGRAM={s["make_program"]}')
  if s.get('compiler') and not visual_studio:  # Visual Studio chooses its own, from the platform and toolset
    cmd.append(f'-DCMAKE_CXX_COMPILER={s["compiler"]}')
  cmd += [f'-DCMAKE_CXX_FLAGS={s["cxx_flags"]}', f'-DCMAKE_EXE_LINKER_FLAGS={s["linker_flags"]}']
  if s.get('config'):
    upper = s['config'].upper()
    cmd += [f'-DCMAKE_BUILD_TYPE={s["config"]}', f'-DCMAKE_CXX_FLAGS_{upper}={s["config_cxx_flags"]}',
            f'-DCMAKE_EXE_LINKER_FLAGS_{upper}={s["config_linker_flags"]}']
  options = s['options'] if isinstance(s['options'], str) else ';'.join(s['options'])  # a CMake list, either way
  cmd += [f'-DREPLAY_VIEW={s["view"]}', f'-DREPLAY_OPTIONS={options}',
          f'-DREPLAY_GENERATED_DIR={s["generated"]}', f'-DREPLAY_FRIDA_DEVKIT={s["frida_devkit"]}',
          f'-DREPLAY_FRIDA_SHIM={s["frida_shim"]}']
  return cmd


def run(cmd):
  """Runs a command, passing its output on to stderr; its exit status."""
  proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
  sys.stderr.write((proc.stdout or '') + (proc.stderr or ''))
  return proc.returncode


def main(argv):
  if len(argv) != 2:
    sys.stderr.write(__doc__.split('## Overview')[0])
    return 2
  with open(argv[0], encoding='utf-8') as f:
    s = json.load(f)
  if not os.path.exists(os.path.join(s['build'], 'CMakeCache.txt')) and run(configure_command(s)) != 0:
    return 1
  build = ['cmake', '--build', s['build']] + (['--config', s['config']] if s.get('config') else [])
  return 1 if run(build + ['--target', argv[1]]) != 0 else 0


if __name__ == '__main__':
  sys.exit(main(sys.argv[1:]))
