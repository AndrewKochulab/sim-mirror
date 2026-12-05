# Motion Lab

A one-screen iOS app to try `sim_motion` and pressed-state capture against, built with `swiftc` alone -- no Xcode
project.

| Control | What it gives a check |
|---|---|
| **Press me** | blue at rest, orange while a finger is on it: a `press` step with `capture` shows the pressed picture |
| **Smooth** | a square crosses the screen in 1.2 s, a step each displayed frame: `max_hitch_ms` and `max_frame_ms` pass |
| **Janky** | the same, with the main thread blocked 150 ms every 12th frame: `max_hitch_ms` and `max_frame_ms` fail with numbers |
| **Shift later** | a banner arrives 900 ms after the tap and pushes the label below it down: `no_layout_shift` fails |

Each run of the square writes its frame intervals to the app's `Documents/frames.json` -- `{"source", "frames",
"janky_frames", "frame_ms"}` -- the shape a host's `FrameTimingSource.end` answers with, so a host can report the
app's own frames on an iOS simulator, which has none of its own.

```sh
./build.sh                                   # build/MotionLab.app, for the Mac's architecture
xcrun simctl install <udid> build/MotionLab.app
xcrun simctl launch <udid> dev.simmirror.example.motionlab
```

Then, after `sim_snapshot` (refs as it names them):

```json
{"steps": [{"press": "e2", "hold_ms": 300, "capture": true}]}
```

```json
{"steps": [{"tap": "e4"}], "track": {"square": {"ref": "e6"}}, "expect": [{"max_hitch_ms": 50}, {"monotonic": "square"}]}
```

```json
{"steps": [{"tap": "e5"}], "track": {"label": {"ref": "e7"}}, "expect": [{"no_layout_shift": "label"}], "settle_ms": 1500}
```
