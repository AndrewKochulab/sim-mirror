<!-- SPDX-License-Identifier: Apache-2.0 -->
# Device state

A device keeps what earlier sessions did to it: a simulator left in landscape, a larger text size, dark mode, a
status bar someone overrode, a permission prompt still waiting. Nothing about that shows in a snapshot, so an agent
can spend a whole session chasing a layout that is only wrong because of how the device was left.

`sim_device state` says how the device is now, and keeps a baseline to compare with and put it back to.

## What it reads

```
sim_device {"action": "state", "bundle_id": "com.example.Notes"}
```

```
orientation: portrait
appearance: light
text_size: large
contrast: off
reduce_motion: off
status_bar: overridden: Time: 09:41
location: none set by SimMirror (one set elsewhere cannot be read)
front_app: com.example.Notes
running: com.apple.Spotlight, com.example.Notes
permissions: com.example.Notes camera denied; com.example.Notes photos granted
input_path: touches go through dtuhid; dtuhid reached this boot first or since: it takes dtuhid
system_alert: none
baseline: none saved (baseline: save keeps this state as it)
```

| Key | Simulator | Android | Real iPhone |
|---|---|---|---|
| `orientation` | how the app on screen lies, read now | the display's `user_rotation` | how the app lies |
| `appearance`, `text_size`, `contrast`, `reduce_motion` | simctl `ui`, and the device's own accessibility defaults | `adb` settings | where devicectl says them |
| `status_bar` | simctl `status_bar list` | SimMirror's demo mode, if it set it | SimMirror's demo bar, if it set it |
| `location` | only one SimMirror set: simctl cannot read a location back | the same | the same |
| `front_app` | the app the screen's elements belong to | `dumpsys activity` | not read |
| `running` | the apps the simulator's launchd runs | not read | not read |
| `permissions` | the simulator's TCC database and locationd, for `bundle_id`, the apps running and the apps launched here | runtime permissions in `dumpsys package` | not read |
| `input_path` | which way touches go in (dtuhid or Indigo), and whether dtuhid has reached this boot | the connector | the connector |
| `system_alert` | an alert or a system prompt in front of the app | a permission dialog, or "isn't responding" | an alert in front |

A key that cannot be read says `unknown` and why. Nothing is changed by reading: permissions are read from the
simulator's own files without writing them.

`sim_device info` and `sim_device health` end with a short `state:` line -- orientation, appearance, text size,
status bar -- from what is already known, without reading the screen.

## A baseline

```
sim_device {"action": "state", "baseline": "save"}
```

saves orientation, appearance, text size, contrast, reduce motion, status bar and location as this device's
baseline. It is kept by the daemon (`baselines.json` in its run folder, private to the user) and survives a restart.

From then on every agent's first call on that device starts with a note when the device no longer matches it:

```
note: Test iPhone differs from its saved baseline -- appearance: was light, now dark; text_size: was large, now
extra-extra-large. sim_device state with baseline: "reset" puts it back.
```

Each agent is told once per device. Running `sim_device state` compares with the baseline on its last line.

```
sim_device {"action": "state", "baseline": "reset"}
```

puts back each key that differs, through the same change ledger the other `sim_device` actions use, and says what
it put back and what it could not. A value SimMirror cannot set again -- a status bar someone overrode by hand with
other values -- is said as `not put back:` with the reason, and the answer is an error so it is not missed. A reset
is refused while the device is busy (building, recording).

Permissions and the app in front are reported but never part of a baseline: putting them back would mean resetting
an app's data or quitting it.
