# Replay

Replay tests an API against a recording of its calls: the calls a test makes
to it, and the calls it makes to the APIs it depends on. A function not
written yet is played back from the recording, so code can be written and
tested before what it depends on exists.

Work in progress: the engine is being built from a proof of its design. The
specification comes with the first milestone, as `docs/REPLAY.md`.
