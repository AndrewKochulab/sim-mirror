# Test runs

[`sim_test`](reference/tools.md#sim_test) runs a scheme's tests and answers with the counts and each failure where it
happened. Beside which tests to run, it can be asked for what Xcode offers. Each is off unless the call asks.

| Argument | What it does |
|---|---|
| `coverage: true` | Says how much of the app's code ran, target by target. The tests' own code is not counted |
| `checker: "memory"` | Builds and runs with the address sanitizer: memory used after it was freed, or past its end |
| `checker: "threads"` | Builds and runs with the thread sanitizer: data races. Not on a real device |
| `until_failure: 50` | Runs each test again until it fails, at most that many times. Not together with `retries` |
| `language: "de"`, `region: "DE"` | Runs the tests in that language and region |

An Android project's tests take none of these: they are refused by name.

## Coverage and its change

```text
test ok · Notes (Debug) · 42 passed, 0 failed, 0 skipped · 31s
coverage 61.2%, +1.4 points · 1240 of 2026 lines ran
covered Notes.app 58.0%, +2.1 points
covered NotesKit.framework 70.3%, as before
```

The change is from the last run of the same tests: the same project, scheme, configuration, test plan, `only_testing`
and `skip_testing`, by the same agent. The numbers are kept beside the run's result bundle, so they are still there after
SimMirror was started again. A first run has nothing to compare with and says only its own number.

## A test that fails now and then

`retries` runs a failing test again until it passes, and calls it flaky. `until_failure` is for finding why: it runs a
test again until it fails, and says on which go it did.

```json
{"only_testing": ["NotesTests/SyncTests/testMerges"], "until_failure": 50}
```

## What a checker found

A checker stops the test at a memory fault, so it fails, and each report in the run's log is named in the answer:

```text
threads checker: data race Counter.swift:12 in Counter.add()
```

`no report in the log` says just that. A report Xcode keeps only in its own result bundle is seen when the bundle is
opened in Xcode; the answer names the log beside it.
