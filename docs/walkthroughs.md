# Walkthroughs

A walkthrough is a file with steps and what must be seen. It is played by a program, with no AI, so it says the same
each time and costs nothing to run. The file is described in
[A walkthrough's file](../protocol/flows/README.md).

What there is today is the reader, the writer, the **player**, and a **driver** for the devices SimMirror shows. A
program can bring a driver of its own: for a page in a browser, a terminal, anything with a screen.

`sim-mirror run` plays files from a terminal or on a build server, and the tool `sim_flow` lets an agent do the same.

## From a terminal

```sh
sim-mirror run walkthroughs/add-a-note.yaml
sim-mirror run walkthroughs --device "iPhone 17 Pro" --tag smoke --results results
```

It needs no viewer and no agent. Each step is shown as it is done:

```text
On iPhone 17 Pro
Add a note
  1  press button “New note”   0.9 s
  2  type “Milk” into field “Title” 0.5 s
  3  press button “Save”, see text “Milk” 0.7 s
Passed. 3 steps, 1 thing checked
```

| Option | |
|---|---|
| `--device` | The device, by its whole name or its udid. Else the project's own. One that is switched off is started |
| `--tag` | Only those with this tag. It can be given again |
| `--retry` | How often to try again what failed, in place of what each file says |
| `--seed` | The seed of an earlier result, so that `{n}` is filled with the same numbers |
| `--results` | The folder for [what came of it](#the-results-folder). Else one of SimMirror's own, of which the last 20 are kept |
| `--json` | The result as JSON on stdout, and the steps on stderr |
| `--no-film` | Keep no film. Making one takes time after each walkthrough |
| `--open-links` | A kind of link that files may open [on a real device](#a-file-is-not-a-person), beside web addresses: `notes`, `tel`. It can be given again |
| `--may-stay` | Let a file leave on the device what [nothing can take back](#what-a-file-needs) |
| `--confirm` | Play also in a project where agents only observe |
| `--steal` | Take the device from an agent that works on it |

It ends with a code a script can go by:

| Code | |
|---|---|
| 0 | All passed. One that passed only when it was tried again is flaky, and said to be |
| 1 | One failed |
| 2 | A file has a fault, or is not there. Nothing was played |
| 3 | There is no device to play on, or none was chosen. It says which there are |
| 4 | Something was not judged: nobody can tell whether it passes. So it is when the daemon cannot be reached, or the results cannot be written |

**All files are read first,** and one with a fault stops the whole of it: every fault is told with its file and its line,
before a device is touched. A folder is read with those in it, and when one of them cannot be read nothing is played. What
begins with a dot and `node_modules` are left out. So is a file or a folder that is a link, and that is said. A file that
another one uses as a part is not played by itself.

**A secret** that a file asks for is read from the environment, as `WALKTHROUGH_SECRET_<NAME>`:
`WALKTHROUGH_SECRET_PASSWORD` for `{ secret: PASSWORD }`. Nothing else of the environment is read for a file.

Ctrl-C ends the run, and the device gets back what it had. A run whose terminal is gone ends by itself after a minute.

### On a build server

```sh
sim-mirror run walkthroughs --device "iPhone 17 Pro" --results results
```

Keep the folder `results`, and give `results/junit.xml` to whatever reads JUnit there. The command starts the daemon when
it is not running.

### The results folder

| File | |
|---|---|
| `result.json` | All that is known: each walkthrough, each try, each step, the seed and the device. Written again after each one, so a run that was killed leaves what it had |
| `junit.xml` | The same for a build server. What was not judged, and a file with a fault, is an `error` there and never a pass |
| `films/` | Each walkthrough from its start to its end |
| `pictures/`, `logs/` | What the screen showed, and what the app wrote, in a try that did not pass |

A run that never began, because of a fault or without a daemon, writes both files too, so that no earlier pass stands in
their place. Nothing else that was in the folder is deleted, and nothing is written through a link there. What could not be
saved, such as a film on a full disk, is said in the walkthrough's `notes`. A picture and a film show what the screen
showed, also a secret that the app itself shows.

## From an agent

`sim_flow` has `list`, `read`, `write`, `run`, `status`, `stop` and `result`. A run answers with its result, or with a
`run_id` once `wait_s` has passed; `status` and `result` take that.

- **Files are inside the project,** as a screenshot's are. `write` reads the text first: one with a fault, or with
  something that looks like a secret, is not saved. It replaces a walkthrough only with `overwrite: true`, and never a
  file that is none, such as a build server's own with `steps:`.
- **Where agents only observe** (`agent.observe`), `run` is refused until the call says `confirm: true`. That is no
  yes to anything else: `open_links` names the kinds of [links](#a-file-is-not-a-person) files may open on a real device.
- **Secrets are not given to an agent's run.** It could read them off the screen. Such a file is not judged there, and the
  pictures of a run that was given secrets in a terminal are not shown to an agent.

## Playing one from Python

```python
from sim_mirror.api import Caller, DeviceDriver, FlowPlayer, read_walkthrough

walkthrough = read_walkthrough(Path("add-a-note.yaml").read_bytes())
driver = DeviceDriver(runtime, Caller(scope, key="run-7", title="Walkthrough"))
secrets = {"PASSWORD": os.environ["NOTES_TEST_PASSWORD"]}
result = await FlowPlayer(driver, places=["iphone"], secrets=secrets.get).run(walkthrough)
print(result.outcome, result.why)
```

A file names the secrets it asks for, and it may be somebody else's. So give the player those meant for walkthroughs, by
name, and never everything there is, such as `os.environ.get`.

`run` answers the result. `play` answers each thing as it happens, for a view that follows along; its last event has the
result:

```python
async with contextlib.aclosing(player.play(walkthrough)) as events:
    async for event in events:
        print(event.kind, event.step.said if event.step else "")
```

`pause`, `go_on` and `stop` are for a person who watches. They take hold before the next thing is done.

## Parts, rows and tags

Between reading a file and playing it stand three things. None of them touches a device.

```python
from sim_mirror.api import expand_walkthrough, read_beside, tagged_walkthroughs, walkthrough_plays

folder = Path("walkthroughs")
found = {path: read_walkthrough(path.read_bytes()) for path in sorted(folder.rglob("*.yaml"))}
for path, walkthrough in tagged_walkthroughs(found, ["smoke"]).items():
    whole = expand_walkthrough(walkthrough, read_beside(path, within=folder))
    for play in walkthrough_plays(whole):
        result = await player.run(play.walkthrough, row=play.row)
        print(play.name, result.outcome, result.why)
```

**A part's file is a walkthrough's file.** Several can share it, and it can be played by itself:

```yaml
# parts/sign-in.yaml
name: Sign in
data: { email: test@example.com }
steps:
  - type: { into: { field: Email }, text: "{email}" }
  - type: { into: { field: Password }, text: { secret: PASSWORD } }
  - press: { button: Sign in }
    see: Notes
```

```yaml
# add-a-note.yaml
name: Add a note
parts:
  sign in: { file: parts/sign-in.yaml }
steps:
  - use: sign in
    data: { email: anna@example.com }
```

- Used as a part it gives its steps, its `data` and its own `parts`. Its app, `needs`, `always`, `on`, rows, tags and
  `retry` count only when it is played by itself: those of the file that uses it hold.
- `{email}` is what the step says beside `use`, else what stands beside `file:`, else what the part's file says. A name
  its file does not fill is taken from the walkthrough's own data and rows. One that nothing fills is a fault, and so is
  a word the part does not take.
- A part's file is named from the folder of the file that names it. `read_beside` reads nothing outside `within`, which is
  the walkthrough's own folder when nobody says, and follows a link before it judges. A host that keeps its files
  elsewhere gives a function of its own: a name in, the text out, `OSError` for what cannot be read.
- Every fault of every file is said at once, with its file and its line. Parts may stand in 100 files
  with 1,000,000 letters together and leave 100 names to whoever uses them, and one that leads back to itself is refused.
- What `expand_walkthrough` answers is for playing. `write_walkthrough` writes the one that was read.

**A file with rows is played once for each**, in the order of the file, each with a result of its own: `row` in it is the
row's name, or its place (`Row 2`) when it has none. The next row is played whatever became of the one before.

**A tag chooses.** With several, a walkthrough that has any of them is played. A tag that none has is an error and not an
empty run: a word mistyped would else look as if all had passed.

The same files give the same steps in the same order each time. Only `{n}`, the number of the play, is new.

## Four results

| Outcome | When |
|---|---|
| `passed` | Every step did what it must, and all that must be seen was |
| `failed` | Something was not seen, a thing is not there, or two could be meant |
| `flaky` | It failed, and passed when it was tried again (`retry` in the file). Never counted as passed in silence |
| `not_judged` | Nobody can tell: the screen could not be read, the driver went away or cannot do what a step asks, somebody stopped it |

`why` is a sentence with the step and its line, `cause` a word for a program (`not_seen`, `several`, `no_device`, ...),
`steps` what became of each step, and `tries` every time it was played, with a picture and the log where the driver has
them. `exit_code` is what `sim-mirror run` ends with for it: 0 passed or flaky, 1 failed, 3 no device, 4 not judged.

## How it plays

- **By whole name and kind.** `Save` is not `Save as`. Two that match fail the step and are both named; `near`, `in` or
  `nth` says which.
- **It never waits for a time.** It waits for something to be seen, 8 seconds or as long as `within` says.
- **A thing drawn anew between looking and pressing is looked for again.** A press that arrived is not made twice.
- **What the driver cannot do is said**, and the walkthrough is not judged. Nothing is passed over in silence, except
  steps `only` for elsewhere and steps with `if`, which are listed as skipped.
- **A secret is asked for by its name and never said.** `secrets` answers its value. It is left out of every event,
  message and log line, and so is every piece of it of 8 letters or more. A picture shows what the screen shows. It is
  never put into a link: a file that asks for that is not judged, and ends before its first step. Where the step may be
  passed over, it ends there.
- **It ends.** A try may take half an hour (`limit_s`), not counting while it is held, and begin 5,000 steps, those of its
  parts counted. One that goes on longer is `not_judged`, `stopped`.

## On a device

`DeviceDriver` plays on a simulator, an iPhone, an Android device or a macOS app of a `Runtime`, by the same code as an
agent's calls.

- **On the device that was chosen**, for the scope or by the caller, or the one named with `udid`. None is made or started
  because a file is played: with none chosen, or one that is switched off, the result is `not_judged`, `no_device`. A
  macOS app is started, since that is what the file does there.
- **Its app is started anew for each try**, the one `app` in the file names or the one the driver was given. That is so
  for a macOS app too: it is quit and opened. With neither, it begins where the device is.
- **No agent may touch the device meanwhile**, whatever `device.exclusive` says, and it is let go at the end. A device
  another agent works on is refused as a tool is there, unless the driver was made with `steal`. One that takes the
  device with `steal: true` ends the walkthrough before the next thing is done, as `not_judged`, `gone`. On one device
  one walkthrough plays at a time.
- **A person's touch in the viewer lets go of it at once**, also while the walkthrough is paused, and so does whatever
  else a person does to the device there. The walkthrough ends as `not_judged`, `person`, once it would go on. A finger on a
  real phone's own glass is not seen, unless the host [pauses](embedding/python-fastapi.md) for it.
- **It can** press, hold, type, press keys, drag, swipe, scroll, open links and start the app again; `hover`, a held key
  and the other mouse button are for a macOS app. It judges [the rules](#the-rules-of-always), `no-crash` only on a
  simulator, whose crash reports are on this Mac. It keeps a picture and the log. What a file
  `needs` it [arranges first and puts back](#what-a-file-needs).
- **What is typed into a field replaces what it held.** A secret is typed and shown to nobody who watches.

### The rules of `always`

| Rule | It is broken when |
|---|---|
| `no-crash` | The app crashed since it was started |
| `no-error-in-log` | The app wrote an error or a fault since it was started. What the system's own parts write into an iOS or macOS app's log does not count, except what they say the app does wrong. Android does not say who wrote a line, so there every error of the app's process counts. A real iPhone's log is read over its cable |
| `no-layout-fault` | A control is too small to press, covered, on top of another or cut off at a side, or a page's text is cut. What a list scrolls under a bar or past the foot of the screen is no fault. It is measured as [`sim_audit`](web-content.md) does |
| `not-blank` | The screen shows nothing |
| `not-stuck` | The app does not say what is on its screen within 10 seconds, or Android says that it does not answer |

What cannot be read is not judged, and never counts as kept.

### A file is not a person

On a real device a file opens web addresses, `http:` and `https:`, and no other link: one can call, write to somebody,
pay, run a shortcut or install an app, and nobody can list all that do. The walkthrough is not judged, unless whoever
plays it names that kind of link: `--open-links notes`, `open_links: [notes]` in `sim_flow`, or
`DeviceDriver(..., open_links=["notes"])`. So an app's own links need its name once. On a simulator they need none. An
`intent:` link is opened nowhere, named or not, and a macOS app opens no link yet.

## What a file needs

```yaml
name: A new note, refused the camera
app: com.example.Notes
needs:
  state: clean
  permissions: { camera: refuse, location: allow }
  language: de
  region: AT
  place: 48.21, 16.37
steps:
  - press: { button: Neue Notiz }
```

`DeviceDriver` brings the device there before the app starts, for each try anew. **All of it is put back afterwards**,
also when a step failed, a person took over or it was stopped. What the device had is written down before it is changed,
so a program that was killed puts it back when it starts again or next shows that device; what an app wrote in between is then kept beside, in
`sim-mirror` in the simulator's data or `.sim-mirror` in the Android app's folder. What cannot be put back is in
`driver.left` and in the log, and is tried again.

**What cannot be done is said before anything is changed**, with why, and the file is `not_judged`. So is one whose
device's tool failed: that is never the app's fault.

| | Simulator | Android | iPhone, iPad | macOS app |
|---|---|---|---|---|
| `state: clean`, or a state that was kept | Yes | An app that can be debugged; on a phone with `may_stay` | No | No |
| `permissions` | Yes, but `notifications` | Yes | No | No |
| `language`, `region` | Yes | Android 13 and later | Yes, the region beside a language | The same |
| `place` | Yes | An emulator | Yes, where its connector can | No |
| `appearance`, `text_size` | Yes | Yes | Yes | No |
| `photos` | They stay | Yes | No | No |
| `push` | It stays | No | No | No |
| `network` | No | No | No | No |

- **`state: clean`** is the app as just installed: nothing of its own on the disk, and asked for every permission again.
  What it had is moved aside on the device and moved back; nothing of it is copied or deleted. A folder it shares with
  another installed app stays, and so does the keychain, as when an app is installed again. `keep` is the app as it is.
- **A state of your own** is kept once and used by name. It holds what the app wrote, not what it may use, and it stays on
  that device:

  ```python
  driver = DeviceDriver(runtime, caller, app="com.example.Notes")
  await driver.keep_state("signed in")     # now: needs: { state: signed in }
  ```

- **`permissions`** are `allow` or `refuse`, so that no question stands in the way. The names are `calendar`, `camera`,
  `contacts`, `location`, `location-always`, `microphone`, `motion` and `photos`; on Android also `notifications`, on a
  simulator also `contacts-limited`, `media-library`, `photos-add`, `reminders` and `siri`.
- **`language` and `region`** are the app's. The device keeps its own, and so do the system's own questions.
- **`photos`** are files from the walkthrough's folder, and **`push`** is what a push message says that arrives once the
  app runs, or a `.json` or `.apns` file with all of it. Give the driver `files=needs_beside(path)`, which reads nothing
  outside that folder.
- **What no tool can take back** is done only when you say that it may stay: `may_stay=True`. That is a picture in a
  simulator's library and a message that arrived there. A file may be somebody else's. It is asked for a `state` on a real
  Android phone too: what the app had is set aside in its own folder there, and an app that has Android clear all its
  data would take that along.
- **`network`** is read and never done: no way to cut or slow the network of one device is proved to work.

These were written from what simctl and Android's tools say of themselves and are tested against stand-ins. They have
not been played on a real device yet.

## Writing a driver

A driver is a class with the methods of `FlowDriver`. It looks and it does; it decides nothing.

| | |
|---|---|
| `can` | Every word it knows: `press`, `type`, ..., the rules and needs it can judge, `picture`, `log`, and words of its own |
| `open`, `close` | Stand around each try |
| `look` | What is on the screen: `FlowThing`s with a kind, a whole name, and where the driver knows them a value, a state, edges and what they are in |
| `do` | One `FlowDeed`, once |
| `check` | Whether a rule such as `no-crash` holds, or whether a step of the host's own is done |
| `settled` | Whether the screen stands still |
| `relaunch`, `picture`, `log` | As they say |

What goes wrong is raised as `FlowTrouble` with why: `moved` when the thing is no longer where it was and nothing was
done, `unreadable`, `cannot`, `failed`, `no_device`, `person`, `gone`.

**Steps of your own.** Name the words when you read the file, `read_walkthrough(text, host=["reload"])`, and have them in
`can`. A step made of them alone reaches `check`; beside another step they reach `look` and `do`.

`sim_mirror.testing.flows.FakeDriver` is a driver over screens written down in a test, with everything that can go
wrong to ask for.
