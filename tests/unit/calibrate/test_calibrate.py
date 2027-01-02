"""Unit tests for calibrate: the sources its keys hash, and its prune command."""

import os
import shutil
import tempfile
import unittest
from unittest import mock

import cache
import calibrate

# Replay for C++'s files no calibration or self-check depends on: one finds the
# project and gets the devkit, whose version the key holds; the others build
# and run a project's recordings, and the toolchain their build gives is in
# the key.
NOT_HASHED = {'tools/replay_project.py', 'tools/replay_build.py', 'tools/replay_run.py', 'cmake/Replay.cmake'}


class SourcesTest(unittest.TestCase):

  def test_every_source_of_the_harness_is_hashed(self):
    # A file left out would let a self-check's pass stand for an engine it
    # didn't run, as a file added to the engine and not to the list would.
    found = set()
    for top in ('include', 'src', 'calibrate', 'tools', 'cmake'):
      for folder, dirs, files in os.walk(os.path.join(calibrate.HOME, top)):
        dirs[:] = [d for d in dirs if d != '__pycache__']
        for name in files:
          found.add(os.path.relpath(os.path.join(folder, name), calibrate.HOME).replace(os.sep, '/'))
    self.assertEqual(sorted(found - NOT_HASHED - set(calibrate.ENGINE_SOURCES)), [])
    self.assertEqual(sorted(set(calibrate.ENGINE_SOURCES) - found), [])

  def test_the_calibration_programs_sources_are_the_engines_too(self):
    self.assertEqual(sorted(set(calibrate.CALIBRATION_SOURCES) - set(calibrate.ENGINE_SOURCES)), [])
    self.assertEqual(len(set(calibrate.ENGINE_SOURCES)), len(calibrate.ENGINE_SOURCES))


class PruneTest(unittest.TestCase):

  def setUp(self):
    self.project = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.project)
    patcher = mock.patch.dict(os.environ, {'REPLAY_PROJECT_DIR': self.project})
    patcher.start()
    self.addCleanup(patcher.stop)

  def test_what_no_longer_matches_is_removed(self):
    store = cache.Store(os.path.join(self.project, '.replay', 'calibration'))
    os.makedirs(store.directory)
    current = cache.sources_hash(calibrate.HOME, calibrate.CALIBRATION_SOURCES)
    store.save_facts({'fingerprint': 'kept', 'sources': current})
    store.save_facts({'fingerprint': 'stale', 'sources': 'other'})
    with mock.patch('builtins.print') as printed:
      self.assertEqual(calibrate.main(['prune']), 0)
    self.assertEqual(sorted(os.listdir(store.directory)), ['kept.json'])
    self.assertEqual(printed.call_args_list, [mock.call(f'removed {os.path.join(store.directory, "stale.json")}')])

  def test_a_project_with_no_store_is_left_as_it_is(self):
    self.assertEqual(calibrate.main(['prune']), 0)
    self.assertEqual(os.listdir(self.project), [])


if __name__ == '__main__':
  unittest.main()
