"""Unit tests for replay_build: a recording's build, stage by stage, with the result each failure writes."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import replay_build

MANIFEST = {'recording': '/p/stack.jsonl', 'view': 'implementation', 'map': 'stack_map', 'code': ['stack', 'array'],
            'imports': 'stack_imports', 'calibration': 'replay_calibration_implementation',
            'runner': 'stack_implementation'}


class Proc:
  def __init__(self, returncode, stdout=''):
    self.returncode, self.stdout, self.stderr = returncode, stdout, ''


class Tmp(unittest.TestCase):

  def setUp(self):
    self.dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.dir)
    self.result = os.path.join(self.dir, 'result.json')
    patcher = mock.patch.dict(os.environ, {'REPLAY_RESULT': self.result})
    patcher.start()
    self.addCleanup(patcher.stop)
    self.built = []

  def fake(self, failing=None, output=''):
    """A build that records each target it's asked for, and fails at `failing`."""

    def run(cmd, **_):
      target = cmd[cmd.index('--target') + 1]
      self.built.append((target, cmd))
      return Proc(1, output) if target == failing else Proc(0)

    return run

  def written(self):
    with open(self.result, encoding='utf-8') as f:
      return json.load(f)


class StagesTest(unittest.TestCase):

  def test_in_the_order_the_protocol_gives(self):
    self.assertEqual(replay_build.stages(MANIFEST), [
        ('ERROR', 'invalid_recording', 'stack_map'), ('INCOMPLETE', 'build_failed', 'stack'),
        ('INCOMPLETE', 'build_failed', 'array'), ('INCOMPLETE', 'import_build_failed', 'stack_imports'),
        ('ERROR', 'platform_check_failed', 'replay_calibration_implementation'),
        ('ERROR', 'map_build_failed', 'stack_implementation')])


class BuildTest(Tmp):

  def test_every_stage_built_nothing_written(self):
    self.assertEqual(replay_build.build('/b', MANIFEST, None, self.fake()), 0)
    self.assertEqual([t for t, _ in self.built], [t for _, _, t in replay_build.stages(MANIFEST)])
    self.assertFalse(os.path.exists(self.result))

  def test_the_build_command(self):
    replay_build.build('/b', MANIFEST, 'RelWithDebInfo', self.fake())
    self.assertEqual(self.built[0][1][:6], ['cmake', '--build', '/b', '--config', 'RelWithDebInfo', '--target'])

  def test_the_code_not_compiling_is_incomplete(self):
    self.assertEqual(replay_build.build('/b', MANIFEST, None, self.fake('array', 'array.cpp: error')), 3)
    self.assertEqual(self.written(), {'status': 'INCOMPLETE', 'reason': 'build_failed', 'message': 'array.cpp: error'})
    self.assertEqual(self.built[-1][0], 'array')  # nothing after it

  def test_an_import_not_compiling_is_incomplete(self):
    replay_build.build('/b', MANIFEST, None, self.fake('stack_imports'))
    self.assertEqual(self.written()['reason'], 'import_build_failed')

  def test_a_recording_the_generator_refuses_is_an_error(self):
    self.assertEqual(replay_build.build('/b', MANIFEST, None, self.fake('stack_map', 'no such form')), 2)
    self.assertEqual(self.written(), {'status': 'ERROR', 'reason': 'invalid_recording', 'message': 'no such form'})

  def test_calibration_failing_reports_from_its_own_message(self):
    replay_build.build('/b', MANIFEST, None, self.fake('replay_calibration_implementation',
                                                      'ninja: build stopped\nplatform_check_failed: no way back'))
    self.assertEqual(self.written()['message'], 'platform_check_failed: no way back')

  def test_the_map_not_compiling_is_an_error(self):
    replay_build.build('/b', MANIFEST, None, self.fake('stack_implementation', 'stack_gen.h: error'))
    result = self.written()
    self.assertEqual((result['status'], result['reason']), ('ERROR', 'map_build_failed'))
    self.assertTrue(result['message'].startswith('the map generated from the recording does not compile'))
    self.assertTrue(result['message'].endswith('stack_gen.h: error'))

  def test_a_long_message_keeps_its_end(self):
    replay_build.build('/b', MANIFEST, None, self.fake('stack_map', 'x' * 5000 + 'the end'))
    self.assertTrue(self.written()['message'].endswith('the end'))
    self.assertLessEqual(len(self.written()['message']), replay_build.MESSAGE_LIMIT)


class MainTest(Tmp):

  def test_reads_the_manifest_replay_cmake_wrote(self):
    folder = os.path.join(self.dir, 'replay', 'recordings')
    os.makedirs(folder)
    with open(os.path.join(folder, 'stack.json'), 'w', encoding='utf-8') as f:
      json.dump(MANIFEST, f)
    with mock.patch('subprocess.run', side_effect=self.fake()):
      self.assertEqual(replay_build.main([self.dir, 'stack', '--config', 'Debug']), 0)
    self.assertEqual(len(self.built), 6)

  def test_a_name_with_no_manifest(self):
    self.assertEqual(replay_build.main([self.dir, 'nothing']), 2)
    self.assertEqual(self.written()['reason'], 'no_recording')


if __name__ == '__main__':
  unittest.main()
