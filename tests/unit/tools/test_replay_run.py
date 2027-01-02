"""Unit tests for replay_run: one recording's run, as the protocol's controller makes it."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import replay_run

# A stand-in for a runner: writes the result in its RUNNER_* variables, or with checks off its
# RUNNER_NOCHECKS_* ones, and exits with the code given.
RUNNER = r'''
import json, os, sys
off = os.environ.get('REPLAY_CHECKS') == '0'
key = 'RUNNER_NOCHECKS_' if off and 'RUNNER_NOCHECKS_RESULT' in os.environ else 'RUNNER_'
with open(os.environ['RUNNER_SEEN'], 'a', encoding='utf-8') as f:
  f.write(json.dumps({'recording': os.environ['REPLAY_RECORDING'], 'checks': os.environ.get('REPLAY_CHECKS'),
                      'left': os.path.exists(os.environ['REPLAY_RESULT'])}) + '\n')
if os.environ.get(key + 'RESULT'):
  with open(os.environ['REPLAY_RESULT'], 'w', encoding='utf-8') as f:
    f.write(os.environ[key + 'RESULT'])
sys.exit(int(os.environ.get(key + 'EXIT', '0')))
'''


class Tmp(unittest.TestCase):

  def setUp(self):
    self.dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.dir)
    self.script = os.path.join(self.dir, 'runner.py')
    with open(self.script, 'w', encoding='utf-8') as f:
      f.write(RUNNER)
    self.seen = os.path.join(self.dir, 'seen.jsonl')
    self.result = os.path.join(self.dir, 'result.json')
    patcher = mock.patch.dict(os.environ, {'RUNNER_SEEN': self.seen})
    patcher.start()
    self.addCleanup(patcher.stop)
    for name in ('REPLAY_RESULT', 'REPLAY_CHECKS'):
      os.environ.pop(name, None)

  def runner(self, result, code=0, nochecks=None, nochecks_code=None):
    os.environ['RUNNER_RESULT'] = json.dumps(result) if isinstance(result, dict) else result
    os.environ['RUNNER_EXIT'] = str(code)
    if nochecks is not None:
      os.environ['RUNNER_NOCHECKS_RESULT'] = json.dumps(nochecks)
      os.environ['RUNNER_NOCHECKS_EXIT'] = str(code if nochecks_code is None else nochecks_code)

  def control(self, checks=False):
    return replay_run.control([sys.executable, self.script], '/p/stack.jsonl', self.result, checks)

  def runs(self):
    with open(self.seen, encoding='utf-8') as f:
      return [json.loads(line) for line in f]


class ControlTest(Tmp):

  def test_a_pass(self):
    self.runner({'status': 'PASS', 'verified': 3})
    self.assertEqual(self.control(), {'status': 'PASS', 'verified': 3})
    self.assertEqual(self.runs(), [{'recording': '/p/stack.jsonl', 'checks': None, 'left': False}])

  def test_a_fail_as_reported(self):
    self.runner({'status': 'FAIL', 'reason': 'result_mismatch'}, 1)
    self.assertEqual(self.control()['reason'], 'result_mismatch')

  def test_no_result_is_an_error(self):
    self.runner('', 3)
    result = self.control()
    self.assertEqual((result['status'], result['reason']), ('ERROR', 'no_valid_result'))

  def test_a_malformed_result_is_no_result(self):
    self.runner('{"status": "GREAT"}', 0)
    self.assertEqual(self.control()['reason'], 'no_valid_result')

  def test_a_runner_that_cant_start_is_no_result(self):
    result = replay_run.control([os.path.join(self.dir, 'no', 'such', 'runner')], '/p/s.jsonl', self.result, False)
    self.assertEqual((result['status'], result['reason']), ('ERROR', 'no_valid_result'))
    self.assertIn('could not start', result['message'])

  def test_a_program_path_written_with_slashes_is_native(self):
    # A recording's commands write paths with /, which Windows won't start a
    # relative program by; its arguments are left as they are.
    self.assertEqual(replay_run.native(['build/bin/runner', 'a/b']), [os.path.join('build', 'bin', 'runner'), 'a/b'])
    self.assertEqual(replay_run.native(['python', '-m', 'replay']), ['python', '-m', 'replay'])

  def test_a_pass_with_a_nonzero_exit_is_inconsistent(self):
    self.runner({'status': 'PASS'}, 1)
    self.assertEqual(self.control()['reason'], 'inconsistent_result')

  def test_a_fail_with_a_zero_exit_is_inconsistent(self):
    self.runner({'status': 'FAIL', 'reason': 'x'}, 0)
    self.assertEqual(self.control()['reason'], 'inconsistent_result')

  def test_a_result_left_from_before_is_deleted_first(self):
    with open(self.result, 'w', encoding='utf-8') as f:
      f.write('{"status": "PASS"}')
    self.runner('', 1)
    self.assertEqual(self.control()['reason'], 'no_valid_result')
    self.assertFalse(self.runs()[0]['left'])


class ChecksTest(Tmp):

  def test_run_again_with_checks_off(self):
    self.runner({'status': 'PASS'})
    self.assertEqual(self.control(checks=True)['status'], 'PASS')
    self.assertEqual([r['checks'] for r in self.runs()], [None, '0'])

  def test_ending_differently_is_a_check_side_effect(self):
    self.runner({'status': 'PASS'}, 0, {'status': 'FAIL', 'reason': 'result_mismatch', 'interaction': 4}, 1)
    result = self.control(checks=True)
    self.assertEqual((result['status'], result['reason'], result['interaction']), ('FAIL', 'check_side_effect', 4))
    self.assertIn('PASS with them, FAIL result_mismatch at interaction 4 without them', result['message'])

  def test_the_same_failure_both_ways_stands(self):
    fail = {'status': 'FAIL', 'reason': 'result_mismatch', 'interaction': 2}
    self.runner(fail, 1, fail, 1)
    self.assertEqual(self.control(checks=True)['reason'], 'result_mismatch')

  def test_a_failing_check_isnt_compared(self):
    self.runner({'status': 'FAIL', 'reason': 'result_mismatch', 'check': 0}, 1, {'status': 'PASS'}, 0)
    self.assertEqual(self.control(checks=True)['reason'], 'result_mismatch')

  def test_an_error_isnt_run_again(self):
    self.runner({'status': 'ERROR', 'reason': 'invalid_recording'}, 2)
    self.control(checks=True)
    self.assertEqual(len(self.runs()), 1)


class MainTest(Tmp):

  def test_passes_only_for_a_pass(self):
    self.runner({'status': 'PASS'})
    with mock.patch('builtins.print'):
      self.assertEqual(replay_run.main(['--recording', '/p/s.jsonl', '--result', self.result, '--',
                                        sys.executable, self.script]), 0)
    self.runner({'status': 'FAIL', 'reason': 'x'}, 1)
    with mock.patch('builtins.print') as printed:
      self.assertEqual(replay_run.main(['--recording', '/p/s.jsonl', '--result', self.result, '--',
                                        sys.executable, self.script]), 1)
    self.assertIn('FAIL x', printed.call_args_list[0].args[0])

  def test_replay_result_from_the_controller_wins(self):
    # A controller running the test, such as RWF's, names where the result goes.
    theirs = os.path.join(self.dir, 'theirs.json')
    os.environ['REPLAY_RESULT'] = theirs
    self.runner({'status': 'PASS'})
    with mock.patch('builtins.print'):
      replay_run.main(['--recording', '/p/s.jsonl', '--result', self.result, '--', sys.executable, self.script])
    self.assertTrue(os.path.exists(theirs))
    self.assertFalse(os.path.exists(self.result))


if __name__ == '__main__':
  unittest.main()
