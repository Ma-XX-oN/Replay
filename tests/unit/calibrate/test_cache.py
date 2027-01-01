"""Unit tests for cache: calibration's fingerprint, and the store of facts and self-checks in .replay/calibration/."""

import json
import os
import shutil
import tempfile
import unittest

import cache

TOOLCHAIN = {'compiler': 'GNU', 'version': '15.2.0', 'executable': 'g++.exe', 'target': 'Windows-AMD64',
             'arch': '', 'processor': 'AMD64', 'flags': '-O0 -fno-inline', 'frida': '17.31.1'}


def entry(fp, measured='2027-01-01T00:00:00+00:00', sources='s1', facts=None, **toolchain):
  return {'fingerprint': fp, 'view': 'implementation', 'toolchain': dict(TOOLCHAIN, **toolchain),
          'jumps': ['restore', 'longjmp'], 'fake': '', 'sources': sources, 'measured': measured,
          'facts': facts if facts is not None else {'jump': 'restore'}, 'problems': []}


class Tmp(unittest.TestCase):

  def setUp(self):
    self.dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.dir)
    self.store = cache.Store(self.dir)

  def files(self):
    return sorted(os.listdir(self.dir))


class FingerprintTest(unittest.TestCase):

  def fp(self, view='implementation', toolchain=None, jumps=('restore', 'longjmp'), fake='', sources='s1'):
    return cache.fingerprint(view, toolchain or TOOLCHAIN, list(jumps), fake, sources)

  def test_the_same_toolchain_the_same_fingerprint(self):
    self.assertEqual(self.fp(), self.fp(toolchain=dict(TOOLCHAIN)))
    self.assertRegex(self.fp(), '^[0-9a-f]{16}$')

  def test_where_the_compiler_is_and_what_it_is_called_are_not_in_it(self):
    self.assertEqual(self.fp(), self.fp(toolchain=dict(TOOLCHAIN, executable='c++.exe', path=r'C:\other\g++.exe')))

  def test_each_key_field_is_in_it(self):
    for name in cache.KEY:
      with self.subTest(name):
        self.assertNotEqual(self.fp(), self.fp(toolchain=dict(TOOLCHAIN, **{name: 'other'})))

  def test_the_view_the_jumps_the_fake_and_the_sources_are_in_it(self):
    base = self.fp()
    self.assertNotEqual(base, self.fp(view='surface'))
    self.assertNotEqual(base, self.fp(jumps=['longjmp']))
    self.assertNotEqual(base, self.fp(fake='result member 3 7=rdx'))
    self.assertNotEqual(base, self.fp(sources='s2'))


class SourcesHashTest(Tmp):

  def write(self, name, text):
    with open(os.path.join(self.dir, name), 'w', encoding='utf-8') as f:
      f.write(text)

  def test_a_file_changed_changes_it(self):
    self.write('a.cpp', 'int a;')
    self.write('b.h', 'int b;')
    before = cache.sources_hash(self.dir, ['a.cpp', 'b.h'])
    self.assertEqual(before, cache.sources_hash(self.dir, ['a.cpp', 'b.h']))
    self.write('b.h', 'int b2;')
    self.assertNotEqual(before, cache.sources_hash(self.dir, ['a.cpp', 'b.h']))

  def test_the_names_are_in_it(self):
    self.write('a.cpp', 'x')
    self.write('b.cpp', 'x')
    self.assertNotEqual(cache.sources_hash(self.dir, ['a.cpp']), cache.sources_hash(self.dir, ['b.cpp']))


class StoreTest(Tmp):

  def test_facts_kept_and_read_again(self):
    self.assertIsNone(self.store.facts('f1'))
    self.store.save_facts(entry('f1'))
    self.assertEqual(self.store.facts('f1'), entry('f1'))
    self.assertEqual(self.files(), ['f1.json'])  # written whole, then renamed: nothing partial left

  def test_a_self_check_is_kept_by_the_engine_it_ran(self):
    self.store.save_facts(entry('f1'))
    self.store.save_selfcheck('f1', 'e1', {'status': 'PASS'})
    self.assertEqual(self.store.selfcheck('f1', 'e1')['result'], {'status': 'PASS'})
    self.assertIsNone(self.store.selfcheck('f1', 'e2'))  # an engine changed: checked again, facts kept
    self.assertEqual(self.store.facts('f1'), entry('f1'))

  def test_an_unreadable_entry_is_none(self):
    with open(os.path.join(self.dir, 'f1.json'), 'w', encoding='utf-8') as f:
      f.write('{')
    self.assertIsNone(self.store.facts('f1'))


class PreviousTest(Tmp):
  """The last calibration of the same compiler and target, whose facts a new one is compared with."""

  def test_none_kept(self):
    self.assertIsNone(self.store.previous(entry('new')))

  def test_the_latest_of_the_same_compiler(self):
    self.store.save_facts(entry('old', measured='2026-12-01T00:00:00+00:00', version='14.2.0'))
    self.store.save_facts(entry('newer', measured='2026-12-20T00:00:00+00:00', version='15.1.0'))
    self.assertEqual(self.store.previous(entry('new', version='15.2.0'))['fingerprint'], 'newer')

  def test_not_itself(self):
    self.store.save_facts(entry('new'))
    self.assertIsNone(self.store.previous(entry('new')))

  def test_not_another_compiler_target_view_or_switch(self):
    others = [entry('exe', executable='clang++.exe'), entry('compiler', compiler='Clang'),
              entry('target', target='Linux-x86_64'), entry('arch', processor='ARM64'),
              dict(entry('view'), view='surface'), dict(entry('jumps'), jumps=['longjmp']),
              dict(entry('fake'), fake='by_address 3 7=1'), {'fingerprint': 'old-format', 'view': 'implementation'}]
    for other in others:
      self.store.save_facts(other)
    self.assertIsNone(self.store.previous(entry('new')))

  def test_an_unreadable_one_is_passed_over(self):
    self.store.save_facts(entry('old'))
    with open(os.path.join(self.dir, 'broken.json'), 'w', encoding='utf-8') as f:
      f.write('not json')
    self.assertEqual(self.store.previous(entry('new'))['fingerprint'], 'old')


class ChangesTest(unittest.TestCase):

  def test_the_tables_kept_as_json_and_read_back(self):
    facts = {'jump': 'restore', 'result': {('member', 3, 7): 2, ('free', 0, 0): -1}, 'by_address': {(3, 7): 1}}
    text = json.dumps(cache.stored(facts))
    self.assertEqual(cache.loaded(json.loads(text)), facts)

  def test_what_differs_in_words(self):
    old = {'jump': 'restore', 'result': {('member', 3, 7): 2, ('free', 0, 0): -1}}
    new = {'jump': 'restore', 'result': {('member', 3, 7): 1, ('free', 0, 0): -1}, 'realign_hooks': True}
    self.assertEqual(cache.changes(old, new), ['realign_hooks: None -> True', 'result member 3 7: 2 -> 1'])
    self.assertEqual(cache.changes(old, old), [])


class PruneTest(Tmp):
  """Entries no build can match again: facts measured by other calibration sources, self-checks of another engine."""

  def test_what_no_longer_matches_goes(self):
    self.store.save_facts(entry('current', sources='s2'))
    self.store.save_facts(entry('stale', sources='s1'))
    self.store.save_facts({'fingerprint': 'old-format', 'view': 'implementation'})
    self.store.save_selfcheck('current', 'e2', {'status': 'PASS'})
    self.store.save_selfcheck('current', 'e1', {'status': 'PASS'})
    self.store.save_selfcheck('gone', 'e2', {'status': 'PASS'})  # its facts aren't kept
    removed = self.store.prune('s2', 'e2')
    self.assertEqual(sorted(removed), ['current.selfcheck-e1.json', 'gone.selfcheck-e2.json', 'old-format.json',
                                       'stale.json'])
    self.assertEqual(self.files(), ['current.json', 'current.selfcheck-e2.json'])

  def test_a_stale_entrys_self_checks_go_with_it(self):
    self.store.save_facts(entry('stale', sources='s1'))
    self.store.save_selfcheck('stale', 'e2', {'status': 'PASS'})
    self.store.prune('s2', 'e2')
    self.assertEqual(self.files(), [])

  def test_other_files_are_left(self):
    with open(os.path.join(self.dir, 'notes.txt'), 'w', encoding='utf-8') as f:
      f.write('mine')
    self.assertEqual(self.store.prune('s2', 'e2'), [])
    self.assertEqual(self.files(), ['notes.txt'])


if __name__ == '__main__':
  unittest.main()
