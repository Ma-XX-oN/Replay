"""Unit tests for replay_nested: Replay's calibration project, configured once with a view's toolchain, then built."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import replay_nested

SETTINGS = {'source': '/r/cpp/calibrate', 'build': '/b/replay/calibration/implementation/Debug/build',
            'generator': 'Ninja', 'platform': '', 'toolset': '', 'make_program': '/usr/bin/ninja',
            'compiler': '/usr/bin/g++', 'config': 'Debug', 'cxx_flags': '-Wall', 'config_cxx_flags': '-g',
            'linker_flags': '', 'config_linker_flags': '', 'view': 'implementation',
            'options': ['-O0', '-fno-inline'], 'generated': '/b/replay/calibration/implementation/Debug',
            'frida_devkit': '/p/.replay/devkit/linux-x86_64', 'frida_shim': ''}


class Proc:
  def __init__(self, returncode=0):
    self.returncode, self.stdout, self.stderr = returncode, '', ''


class ConfigureTest(unittest.TestCase):

  def test_the_views_toolchain_and_flags(self):
    cmd = replay_nested.configure_command(SETTINGS)
    self.assertEqual(cmd[:7], ['cmake', '-S', '/r/cpp/calibrate', '-B', SETTINGS['build'], '-G', 'Ninja'])
    for arg in ('-DCMAKE_MAKE_PROGRAM=/usr/bin/ninja', '-DCMAKE_CXX_COMPILER=/usr/bin/g++', '-DCMAKE_BUILD_TYPE=Debug',
                '-DCMAKE_CXX_FLAGS=-Wall', '-DCMAKE_CXX_FLAGS_DEBUG=-g', '-DREPLAY_VIEW=implementation',
                '-DREPLAY_OPTIONS=-O0;-fno-inline', '-DREPLAY_GENERATED_DIR=' + SETTINGS['generated'],
                '-DREPLAY_FRIDA_DEVKIT=/p/.replay/devkit/linux-x86_64'):
      self.assertIn(arg, cmd)

  def test_visual_studio_chooses_its_compiler(self):
    cmd = replay_nested.configure_command(dict(SETTINGS, generator='Visual Studio 17 2022', platform='ARM64',
                                               toolset='v143', make_program='', config='RelWithDebInfo'))
    self.assertEqual(cmd[cmd.index('-A') + 1], 'ARM64')
    self.assertEqual(cmd[cmd.index('-T') + 1], 'v143')
    self.assertFalse([a for a in cmd if a.startswith(('-DCMAKE_CXX_COMPILER=', '-DCMAKE_MAKE_PROGRAM='))])
    self.assertIn('-DCMAKE_CXX_FLAGS_RELWITHDEBINFO=-g', cmd)

  def test_options_as_replay_cmake_writes_them(self):
    self.assertIn('-DREPLAY_OPTIONS=/Od;/Ob0', replay_nested.configure_command(dict(SETTINGS, options='/Od;/Ob0')))

  def test_no_config_no_config_flags(self):
    cmd = replay_nested.configure_command(dict(SETTINGS, config=''))
    self.assertFalse([a for a in cmd if a.startswith(('-DCMAKE_BUILD_TYPE', '-DCMAKE_CXX_FLAGS_'))])


class BuildTest(unittest.TestCase):

  def setUp(self):
    self.dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.dir)
    self.settings = dict(SETTINGS, build=os.path.join(self.dir, 'build'))
    self.path = os.path.join(self.dir, 'nested.json')
    with open(self.path, 'w', encoding='utf-8') as f:
      json.dump(self.settings, f)
    self.commands = []

  def run_fake(self, failing=None):
    def run(cmd, **_):
      self.commands.append(cmd)
      if cmd[1] == '-S':
        os.makedirs(self.settings['build'], exist_ok=True)
        open(os.path.join(self.settings['build'], 'CMakeCache.txt'), 'w', encoding='utf-8').close()
      return Proc(1 if failing and failing in cmd else 0)
    return run

  def test_configured_once_then_built(self):
    with mock.patch('subprocess.run', side_effect=self.run_fake()):
      self.assertEqual(replay_nested.main([self.path, 'calibrate_implementation']), 0)
      self.assertEqual(replay_nested.main([self.path, 'selfcheck_implementation']), 0)
    self.assertEqual([c[1] for c in self.commands], ['-S', '--build', '--build'])
    self.assertEqual(self.commands[1], ['cmake', '--build', self.settings['build'], '--config', 'Debug', '--target',
                                        'calibrate_implementation'])

  def test_a_configure_that_fails(self):
    with mock.patch('subprocess.run', side_effect=self.run_fake('-S')):
      self.assertEqual(replay_nested.main([self.path, 'calibrate_implementation']), 1)
    self.assertEqual(len(self.commands), 1)

  def test_a_build_that_fails(self):
    with mock.patch('subprocess.run', side_effect=self.run_fake('selfcheck_implementation')):
      self.assertEqual(replay_nested.main([self.path, 'selfcheck_implementation']), 1)


if __name__ == '__main__':
  unittest.main()
