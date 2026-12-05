<!-- SPDX-License-Identifier: Apache-2.0 -->
# Step timeline

A step can answer `ok` while the app logs an error, throws in its web view, or crashes a moment later. With
`timeline` on, `sim_act` and `sim_motion` say under the steps what came while each one played.

```
sim_act {"steps": [{"tap": "e4"}, {"pause": 2000}], "timeline": true}
```

```
ok tap e4 "Save" (201,518) +57ms
ok pause 2000ms +2061ms
timeline: com.example.Notes's log, crash reports and web console, by step
step 1: 2
  +13ms log: 2026-12-05 18:08:09.958 E Notes[78749:1bdc53] [com.example.Notes:sync] the request failed with status 500
  +200ms log: ...
step 2: 2
  +191ms crash: 2026-12-05 18:08:12.137 Df Notes[78749:1bdc53] Fatal error: index out of range
  +2967ms crash: com.example.Notes crashed: EXC_BREAKPOINT (SIGTRAP) -- report ~/Library/Logs/DiagnosticReports/Notes-2026-12-05-180814.ips
```

Each event belongs to the step that was playing when it came: from that step's start to the next step's, the last
step until the answer. `+ms` is from the step's start.

## Sources

- **The log**, through the device's own tool (`simctl log show`, `adb logcat`): the lines of `bundle_id`, else of
  the app launched last through SimMirror, else the device's errors and faults. A line that says the app crashed --
  a Swift fatal error, an uncaught exception, an Android `FATAL EXCEPTION` -- is marked `crash`. With no app known,
  no line is: the log is then every process's errors, and a system daemon's fatal line is not the app's crash.
- **Crash reports** a simulator's app leaves on the Mac (`~/Library/Logs/DiagnosticReports`): when the log shows a
  crash, the timeline waits a few seconds for the report, which the crash reporter writes after the app has ended,
  and names its file. Only the report's header is read, never its stack.
- **A web console**: the console of the inspectable web view's page in front, on an iOS simulator or Android
  ([Web content](web-content.md)). A timeline starts watching it before the steps play -- or keeps the watch
  `sim_web console` started -- and each line is placed by the time the inspector gave it, else by when SimMirror
  heard it. With no inspectable page in front there is no console line, and nothing is said of it. A host fills
  this through `DeviceInstance.web_console` (`core.timeline.WebConsole`) for a console of its own.

A source that cannot be read is said after the steps (`timeline: the log could not be read: ...`); the steps were
played either way.

## Options

`timeline` is `true`, or an object:

| Field | Default | |
|---|---|---|
| `bundle_id` | the app launched last here | whose log lines are read |
| `filter` | none | keep only lines containing this text, case ignored; crashes are always kept |
| `max_lines` | 8 (1 to 50) | lines shown per step; errors and faults first, the rest counted |

Each line is cut at 200 characters.
