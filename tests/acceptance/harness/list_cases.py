"""Writes one language's cases as CMake calls, for replay-proof/CMakeLists.txt.

Usage: python list_cases.py <lang> "<tags>" <output.cmake> <env-dir>

Each case becomes `replay_case(<lang> <id> <state> <recording> <view> <how> <checks> <env-file>)`:
<how> is `graph` for a C++ case the CMake project builds from shared parts, and
`protocol` for one run through its recording's commands, in a working copy of
its own: every Python case, and a C++ case whose build is what it tests;
<checks> is 1 when the recording has check calls; <env-file>, a CMake script of
the case's own environment, or `none`. A production case becomes
`replay_production(<lang> <id>)`, a CTest case `replay_ctest(<lang> <id> <of-id>)`
for the case <of-id> whose test it runs; a facts case is the judge's alone.
"""

import os
import sys

import cases


def main():
  lang, tags, output, env_dir = sys.argv[1], sys.argv[2].split(), sys.argv[3], sys.argv[4]
  os.makedirs(env_dir, exist_ok=True)
  lines = []
  loaded = cases.load(lang)
  for e in loaded:
    if e.get('kind') == 'production':
      lines.append(f'replay_production({lang} {e["id"]})')
      continue
    if e.get('kind') == 'ctest':
      of = next(c for c in loaded if c.get('name') == e['of'])
      lines.append(f'replay_ctest({lang} {e["id"]} {of["id"]})  # {e["name"]}')
      continue
    if e.get('kind'):
      continue
    _, env = cases.resolve(e, tags)
    env_file = 'none'
    if env:
      env_file = os.path.join(env_dir, e['id'] + '.cmake').replace('\\', '/')
      with open(env_file, 'w', encoding='utf-8') as f:
        for k, v in env.items():
          f.write(f'set(ENV{{{k}}} [==[{v}]==])\n')
    how = 'protocol' if lang == 'python' or e.get('own_build') else 'graph'
    checks = '1' if cases.has_checks(lang, e['recording']) else '0'
    lines.append(f'replay_case({lang} {e["id"]} {e["state"]} {e["recording"]} {e["view"]} {how} {checks} '
                 f'{env_file})  # {e["name"]}')
  with open(output, 'w', encoding='utf-8') as f:
    f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
  main()
