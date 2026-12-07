# Privacy

Maxse stores nothing user-related.

## What Maxse stores

Nothing. Prompts, responses, history, file contents, screenshots, clipboard contents, and task results exist only in memory while Maxse runs, and they are cleared when it exits. Maxse writes no log files, no config files, and no cache.

## What leaves your machine

Nothing. In phase 1, Maxse makes no network calls.

## How this is checked

`tests/privacy/test_no_user_data_on_disk.py` runs Maxse with its home, temp, and config directories pointed at an empty sandbox, then fails if any file is left behind. CI runs this test on macOS and Windows.

## Changes

Every later phase adds its network destinations, and any on-disk exception, to this file before it ships.
