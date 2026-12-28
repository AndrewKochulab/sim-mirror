# Answers in fields

Every agent tool answers in text, worded for a model to read. A script should not have to read sentences: it can ask
for the same answer in fields. The text stays as it was, word for word; the fields come beside it, in MCP's
`structuredContent`.

## Asking for them

| From | How |
|---|---|
| A script that speaks MCP | Start its server as `sim-mirror mcp --fields` |
| A relay a host starts | `relay.py --fields` |
| HTTP | `"fields": true` beside `name` and `arguments` in the body of `POST .../agent/call` |
| Python | `await runtime.call(caller, name, arguments, fields=True)` |

**An agent's own client should not ask.** Some clients give the model only `structuredContent` when an answer has
both, so the model would lose the text, which is shorter and says what to do next. That is why it is off until asked
for. `sim_act`, `sim_motion`, `sim_web`, `sim_audit`, `sim_matrix`, `sim_compare`, `sim_build_run` and `sim_test`
answer with the `structuredContent` they always had when nobody asks.

## What is in them

A size or a place is in points, as a tap's target is. A field nobody can fill is `null`; it is not left out.

| Tool | Fields |
|---|---|
| `sim_snapshot` | `device`, `changed` and `screen`: `app`, `width_pt`, `height_pt`, `orientation`, `digest`, `elements`, `unlisted`, `modal`, `covers`, `notes` |
| `sim_act`, `sim_motion` | What they always had, and `steps`, `wait` and `screen` |
| `sim_device` | `device`, and what the action found, such as `devices` for `list` and `ready` for `health` |
| `sim_screenshot` | `device`, `note` and `pictures`, each with `width_px`, `height_px`, `shows` and `saved` |
| `sim_app` | `device`, and what the action did |
| `sim_record` | What was started, stopped or kept |
| `sim_build_run`, `sim_test` | What they always had, and `scheme`, `configuration`, `bundle_id`, `app`, `log`, `not_launched`, `problems`, `tests`, `notes` |
| `sim_flow` | For a run `run_id`, `folder` and all that `result.json` has; for files `walkthroughs`, `text`, `faults` |
| `sim_web`, `sim_audit`, `sim_matrix`, `sim_compare` | What they always had |

An element is `{"ref", "kind", "name", "value", "id", "x", "y", "frame", "state", "covered_by"}`. `x` and `y` are where a
tap on it lands. A name is whole here, where the text cuts a long one. A heading has no `ref`.

A step of `sim_act` is `{"step", "kind", "said", "at_ms", "code"}`. `code` is `null` when it was done. A step after the
one that failed was not tried and is not listed.

What an agent is told before the answer, such as who else works on the device, is in `told`.

`tests` of a test run is its counts, `failures`, `flaky` and `seconds`, with `coverage` and `checked` when they were
asked for and `null` when they were not. `coverage` is `{"lines", "ran", "share", "was", "targets"}`: `was` is the share
the same tests had before, or `null`. `checked` lists what the checker reported.

## When it was not done

A refusal has `isError` and `{"refused": {"code": "...", "message": "..."}}`. The message is the sentence an agent reads
and may be worded anew in any release. The code stays:

| Code | What it means |
|---|---|
| `bad_arguments` | The call is wrong: an argument is missing, malformed or out of bounds. Nothing was done |
| `no_such_tool` | There is no tool of that name |
| `not_allowed` | A setting, the host or observe mode keeps it from being done |
| `held` | Another agent works on the device, or started what the call would end |
| `busy` | The device is busy with a build, a test run or another change |
| `person` | A person is using the device, or has paused agents on it |
| `unsupported` | This device, or what shows it, cannot do it |
| `unavailable` | There is no device to do it on |
| `not_chosen` | Nobody has chosen a device, and `device.unchosen` is `ask`: the message names those there are |
| `not_ready` | The device is still starting: the same call works in a moment |
| `not_found` | What the call names is not there: a ref, a page, a file, a build, a baseline |
| `not_met` | A step was played, and what its `expect` asks for did not come. The message says what was there instead |
| `several` | What a step names is on the screen more than once. `alike` lists each, with where it is |
| `changed` | The screen changed since the snapshot the ref is from: look again |
| `covered` | Something is in front of it |
| `unreadable` | The screen could not be read |
| `failed` | The device, or the program that does it, failed |
| `shut_down` | The device was shut down outside SimMirror |
| `build_refused` | A build or a test run was not started, or what it built was not installed |
| `refused` | Anything else: the message says why |

A later release may add a code or a field. A script treats a code it does not know as `refused`.
