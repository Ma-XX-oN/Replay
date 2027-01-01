"""The project's .replay/ folder: where it is, and frida-gum's devkit kept in it.

Replay for C++ keeps what it measures and downloads in the project that uses
it, in `<project>/.replay/`, which holds a `.gitignore` of everything so the
project's own needn't change. The project is the top of the Git work tree
that holds the build's source directory: with Replay a submodule, the outer
repository, whose build it is.

Usage:
  python replay_project.py dir <source-dir>
  python replay_project.py devkit <project> [--shim]
  python replay_project.py version

`dir` prints the project for a build whose source directory is <source-dir>;
`devkit` prints frida-gum's devkit for this machine, getting it first if it
isn't kept yet, and with `--shim`, on a second line, the folder of the DLL of
its C functions a MinGW program links; `version` prints the version of
frida-gum Replay pins.

## Overview

- `project_dir(source_dir)`

  The project: REPLAY_PROJECT_DIR, else the Git top of `source_dir`, else
  `source_dir` itself.

- `replay_dir(project, *parts)`

  A folder in the project's `.replay/`, made with its `.gitignore`.

- `devkit(project)`, `devkit_name()`, `FRIDA_VERSION`

  frida-gum's devkit: FRIDA_DEVKIT, or the pinned version, downloaded once.

- `shim(project, kit)`

  For MinGW: FRIDA_SHIM, or a DLL of frida-gum's C functions built once.
"""

import os
import platform
import subprocess
import sys
import tarfile
import urllib.request

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # Replay for C++
FRIDA_VERSION = '17.31.1'

# The Windows libraries frida-gum's GLib calls, which an MSVC build links by default.
SYSTEM_LIBS = ('kernel32', 'user32', 'advapi32', 'shell32', 'ole32', 'oleaut32', 'uuid', 'ws2_32', 'dnsapi',
               'iphlpapi', 'psapi', 'shlwapi', 'winmm')


def project_dir(source_dir):
  """The project whose build's source directory is `source_dir`: REPLAY_PROJECT_DIR if set, else the top of the Git
  work tree holding `source_dir`, else `source_dir` itself, when it isn't in Git or Git can't be run."""
  if os.environ.get('REPLAY_PROJECT_DIR'):
    return os.path.abspath(os.environ['REPLAY_PROJECT_DIR'])
  try:
    proc = subprocess.run(['git', 'rev-parse', '--show-toplevel'], cwd=source_dir, capture_output=True, text=True,
                          check=False)
  except OSError:
    proc = None
  if proc and proc.returncode == 0 and proc.stdout.strip():
    return os.path.abspath(proc.stdout.strip())
  return os.path.abspath(source_dir)


def replay_dir(project, *parts):
  """`<project>/.replay/<parts>`, made if it isn't there; `.replay/` gets a `.gitignore` of everything, unless it
  has one."""
  top = os.path.join(project, '.replay')
  path = os.path.join(top, *parts)
  os.makedirs(path, exist_ok=True)
  ignore = os.path.join(top, '.gitignore')
  if not os.path.exists(ignore):
    with open(ignore, 'w', encoding='utf-8') as f:
      f.write('*\n')
  return path


def devkit_name(system=None, machine=None):
  """The devkit's name for a system and machine, platform.system() and platform.machine() by default."""
  system = {'Windows': 'windows', 'Linux': 'linux', 'Darwin': 'macos'}[system or platform.system()]
  arch = 'arm64' if (machine or platform.machine()).lower() in ('arm64', 'aarch64') else 'x86_64'
  return f'{system}-{arch}'


def devkit(project):
  """frida-gum's devkit for this machine: FRIDA_DEVKIT, or the pinned version, downloaded once into the project's
  `.replay/devkit/`."""
  if os.environ.get('FRIDA_DEVKIT'):
    return os.environ['FRIDA_DEVKIT']
  name = devkit_name()
  target = os.path.join(replay_dir(project, 'devkit'), name)
  if not os.path.exists(os.path.join(target, 'frida-gum.h')):
    os.makedirs(target, exist_ok=True)
    asset = f'frida-gum-devkit-{FRIDA_VERSION}-{name}.tar.xz'
    archive = os.path.join(target, asset)
    urllib.request.urlretrieve(f'https://github.com/frida/frida/releases/download/{FRIDA_VERSION}/{asset}', archive)
    with tarfile.open(archive) as tar:
      tar.extractall(target, filter='data')
  return target


def vcvars():
  """MSVC's environment script, found by vswhere: MinGW needs MSVC only to build frida-gum's DLL."""
  vswhere = os.path.join(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'), 'Microsoft Visual Studio',
                         'Installer', 'vswhere.exe')
  proc = subprocess.run([vswhere, '-latest', '-products', '*', '-requires',
                         'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'],
                        capture_output=True, text=True, check=False)
  script = os.path.join(proc.stdout.strip(), 'VC', 'Auxiliary', 'Build', 'vcvars64.bat')
  if proc.returncode != 0 or not proc.stdout.strip() or not os.path.exists(script):
    raise RuntimeError('MSVC, which MinGW needs to build frida-gum\'s DLL, was not found')
  return script


def shim(project, kit):
  """A DLL of frida-gum's C functions, which a MinGW program can link, since it can't link the devkit's MSVC-built
  library: FRIDA_SHIM, or built once with MSVC, from the devkit `kit` and Replay's fridashim.def, into the project's
  `.replay/devkit/`."""
  if os.environ.get('FRIDA_SHIM'):
    return os.environ['FRIDA_SHIM']
  target = os.path.join(replay_dir(project, 'devkit'), 'windows-x86_64-mingw-shim')
  if all(os.path.exists(os.path.join(target, f)) for f in ('fridashim.dll', 'fridashim.lib')):
    return target
  os.makedirs(target, exist_ok=True)
  script = os.path.join(target, 'build_shim.bat')
  with open(script, 'w', encoding='utf-8') as f:
    f.write(f'@call "{vcvars()}" >nul\n'
            f'@link /nologo /DLL /MACHINE:X64 /OUT:"{os.path.join(target, "fridashim.dll")}" '
            f'/DEF:"{os.path.join(HOME, "src", "fridashim.def")}" "{os.path.join(kit, "frida-gum.lib")}" '
            + ' '.join(f'{name}.lib' for name in SYSTEM_LIBS) + '\n')
  proc = subprocess.run(['cmd', '/c', script], capture_output=True, text=True, check=False)
  if proc.returncode != 0:
    raise RuntimeError(f'building fridashim.dll failed:\n{proc.stdout}{proc.stderr}')
  return target


def main(argv):
  if argv == ['version']:
    print(FRIDA_VERSION)
  elif len(argv) == 2 and argv[0] == 'dir':
    print(project_dir(argv[1]))
  elif len(argv) in (2, 3) and argv[0] == 'devkit' and argv[2:] in ([], ['--shim']):
    kit = devkit(argv[1])
    print(kit)
    if argv[2:]:
      print(shim(argv[1], kit))
  else:
    sys.stderr.write(__doc__.split('## Overview')[0])
    return 2
  return 0


if __name__ == '__main__':
  sys.exit(main(sys.argv[1:]))
