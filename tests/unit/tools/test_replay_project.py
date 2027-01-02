"""Unit tests for replay_project: the project's .replay/ folder, and frida-gum's devkit kept there."""

import io
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

import replay_project


def git(*args, cwd):
  subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True)


def same(a, b):
  return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def remove(path):
  """Removes a folder, Git's read-only object files in it too."""

  def writable(func, p, _):
    os.chmod(p, stat.S_IWRITE)
    func(p)

  if sys.version_info >= (3, 12):
    shutil.rmtree(path, onexc=writable)
  else:
    shutil.rmtree(path, onerror=writable)


class Tmp(unittest.TestCase):
  """A fresh temporary folder per test, which Git searches no higher than."""

  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(remove, self.tmp)
    env = {'GIT_CEILING_DIRECTORIES': os.path.dirname(os.path.realpath(self.tmp))}
    patcher = mock.patch.dict(os.environ, env)
    patcher.start()
    self.addCleanup(patcher.stop)
    for name in ('REPLAY_PROJECT_DIR', 'FRIDA_DEVKIT', 'FRIDA_SHIM'):
      os.environ.pop(name, None)

  def folder(self, *parts):
    path = os.path.join(self.tmp, *parts)
    os.makedirs(path, exist_ok=True)
    return path


class ProjectDirTest(Tmp):

  def test_named_by_replay_project_dir(self):
    named = self.folder('named')
    os.environ['REPLAY_PROJECT_DIR'] = named
    self.assertTrue(same(replay_project.project_dir(self.folder('elsewhere')), named))

  def test_the_git_top_of_the_source_directory(self):
    top = self.folder('repo')
    git('init', '-q', cwd=top)
    self.assertTrue(same(replay_project.project_dir(self.folder('repo', 'a', 'b')), top))

  def test_the_outer_repository_when_replay_is_a_submodule(self):
    # The build's source directory is the outer repository's, so its top is the
    # project, not the top of Replay's own checkout inside it.
    outer = self.folder('outer')
    git('init', '-q', cwd=outer)
    git('init', '-q', cwd=self.folder('outer', 'external', 'replay'))
    self.assertTrue(same(replay_project.project_dir(self.folder('outer', 'src')), outer))

  def test_the_source_directory_outside_git(self):
    source = self.folder('loose')
    self.assertTrue(same(replay_project.project_dir(source), source))

  def test_the_source_directory_without_git(self):
    source = self.folder('repo')
    with mock.patch('subprocess.run', side_effect=FileNotFoundError('git')):
      self.assertTrue(same(replay_project.project_dir(source), source))


class ReplayDirTest(Tmp):

  def test_made_with_a_gitignore_of_everything(self):
    project = self.folder('p')
    path = replay_project.replay_dir(project, 'calibration')
    self.assertTrue(same(path, os.path.join(project, '.replay', 'calibration')))
    self.assertTrue(os.path.isdir(path))
    with open(os.path.join(project, '.replay', '.gitignore'), encoding='utf-8') as f:
      self.assertEqual(f.read(), '*\n')

  def test_git_ignores_it(self):
    project = self.folder('p')
    git('init', '-q', cwd=project)
    with open(os.path.join(replay_project.replay_dir(project, 'calibration'), 'x.json'), 'w', encoding='utf-8') as f:
      f.write('{}')
    status = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=all'], cwd=project,
                            capture_output=True, text=True, check=True)
    self.assertEqual(status.stdout, '')

  def test_an_existing_gitignore_is_left_as_it_is(self):
    project = self.folder('p')
    os.makedirs(os.path.join(project, '.replay'))
    with open(os.path.join(project, '.replay', '.gitignore'), 'w', encoding='utf-8') as f:
      f.write('calibration/\n')
    replay_project.replay_dir(project, 'devkit')
    with open(os.path.join(project, '.replay', '.gitignore'), encoding='utf-8') as f:
      self.assertEqual(f.read(), 'calibration/\n')


class DevkitTest(Tmp):

  def test_names(self):
    self.assertEqual(replay_project.devkit_name('Windows', 'AMD64'), 'windows-x86_64')
    self.assertEqual(replay_project.devkit_name('Windows', 'ARM64'), 'windows-arm64')
    self.assertEqual(replay_project.devkit_name('Linux', 'x86_64'), 'linux-x86_64')
    self.assertEqual(replay_project.devkit_name('Linux', 'aarch64'), 'linux-arm64')
    self.assertEqual(replay_project.devkit_name('Darwin', 'arm64'), 'macos-arm64')

  def test_named_by_frida_devkit(self):
    os.environ['FRIDA_DEVKIT'] = os.path.join(self.tmp, 'mine')
    self.assertEqual(replay_project.devkit(self.folder('p')), os.environ['FRIDA_DEVKIT'])
    self.assertFalse(os.path.exists(os.path.join(self.tmp, 'p', '.replay')))

  def test_a_kept_one_is_used_again(self):
    project = self.folder('p')
    kept = os.path.join(replay_project.replay_dir(project, 'devkit'), replay_project.devkit_name())
    os.makedirs(kept)
    open(os.path.join(kept, 'frida-gum.h'), 'w', encoding='utf-8').close()
    with mock.patch('urllib.request.urlretrieve', side_effect=AssertionError('downloaded')):
      self.assertTrue(same(replay_project.devkit(project), kept))

  def test_downloaded_into_the_project(self):
    project = self.folder('p')
    urls = []

    def fetch(url, path):
      urls.append(url)
      with tarfile.open(path, 'w:xz') as tar:
        data = b'// frida-gum\n'
        info = tarfile.TarInfo('frida-gum.h')
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))

    with mock.patch('urllib.request.urlretrieve', side_effect=fetch):
      kit = replay_project.devkit(project)
    name = replay_project.devkit_name()
    self.assertTrue(same(kit, os.path.join(project, '.replay', 'devkit', name)))
    self.assertTrue(os.path.exists(os.path.join(kit, 'frida-gum.h')))
    self.assertEqual(urls, [f'https://github.com/frida/frida/releases/download/{replay_project.FRIDA_VERSION}/'
                            f'frida-gum-devkit-{replay_project.FRIDA_VERSION}-{name}.tar.xz'])


class ShimTest(Tmp):

  def test_named_by_frida_shim(self):
    os.environ['FRIDA_SHIM'] = os.path.join(self.tmp, 'shim')
    self.assertEqual(replay_project.shim(self.folder('p'), 'kit'), os.environ['FRIDA_SHIM'])

  def test_a_kept_one_is_used_again(self):
    project = self.folder('p')
    kept = os.path.join(replay_project.replay_dir(project, 'devkit'), 'windows-x86_64-mingw-shim')
    os.makedirs(kept)
    for name in ('fridashim.dll', 'fridashim.lib'):
      open(os.path.join(kept, name), 'w', encoding='utf-8').close()
    with mock.patch('subprocess.run', side_effect=AssertionError('built')):
      self.assertTrue(same(replay_project.shim(project, 'kit'), kept))


class MainTest(Tmp):

  def test_the_pinned_version(self):
    with mock.patch('builtins.print') as printed:
      self.assertEqual(replay_project.main(['version']), 0)
    printed.assert_called_once_with(replay_project.FRIDA_VERSION)

  def test_the_project_of_a_source_directory(self):
    source = self.folder('loose')
    with mock.patch('builtins.print') as printed:
      self.assertEqual(replay_project.main(['dir', source]), 0)
    self.assertTrue(same(printed.call_args.args[0], source))

  def test_anything_else_is_a_usage_error(self):
    with mock.patch('sys.stderr'):
      self.assertEqual(replay_project.main(['nonsense']), 2)


if __name__ == '__main__':
  unittest.main()
