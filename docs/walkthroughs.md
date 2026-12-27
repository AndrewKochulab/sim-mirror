# Walkthroughs

A walkthrough is a file with steps and what must be seen. It is played by a program, with no AI, so it says the same
each time and costs nothing to run. The file is described in
[A walkthrough's file](../protocol/flows/README.md).

What there is today is the reader, the writer, the **player**, and a **driver** for the devices SimMirror shows. A
program can bring a driver of its own: for a page in a browser, a terminal, anything with a screen. A command that plays a
file is not there yet.

## Playing one

```python
from sim_mirror.api import Caller, DeviceDriver, FlowPlayer, read_walkthrough

walkthrough = read_walkthrough(Path("add-a-note.yaml").read_bytes())
driver = DeviceDriver(runtime, Caller(scope, key="run-7", title="Walkthrough"))
result = await FlowPlayer(driver, places=["iphone"], secrets=os.environ.get).run(walkthrough)
print(result.outcome, result.why)
```

`run` answers the result. `play` answers each thing as it happens, for a view that follows along; its last event has the
result:

```python
async with contextlib.aclosing(player.play(walkthrough)) as events:
    async for event in events:
        print(event.kind, event.step.said if event.step else "")
```

`pause`, `go_on` and `stop` are for a person who watches. They take hold before the next thing is done.

## Four results

| Outcome | When |
|---|---|
| `passed` | Every step did what it must, and all that must be seen was |
| `failed` | Something was not seen, a thing is not there, or two could be meant |
| `flaky` | It failed, and passed when it was tried again (`retry` in the file). Never counted as passed in silence |
| `not_judged` | Nobody can tell: the screen could not be read, the driver went away or cannot do what a step asks, somebody stopped it |

`why` is a sentence with the step and its line, `cause` a word for a program (`not_seen`, `several`, `no_device`, ...),
`steps` what became of each step, and `tries` every time it was played, with a picture and the log where the driver has
them. `exit_code` is what a command would end with: 0 passed or flaky, 1 failed, 3 no device, 4 not judged.

## How it plays

- **By whole name and kind.** `Save` is not `Save as`. Two that match fail the step and are both named; `near`, `in` or
  `nth` says which.
- **It never waits for a time.** It waits for something to be seen, 8 seconds or as long as `within` says.
- **A thing drawn anew between looking and pressing is looked for again.** A press that arrived is not made twice.
- **What the driver cannot do is said**, and the walkthrough is not judged. Nothing is passed over in silence, except
  steps `only` for elsewhere and steps with `if`, which are listed as skipped.
- **A secret is asked for by its name and never said.** `secrets` answers its value. It is left out of every event,
  message and log line. A picture shows what the screen shows.

## On a device

`DeviceDriver` plays on a simulator, an iPhone, an Android device or a macOS app of a `Runtime`, by the same code as an
agent's calls.

- **On the device that was chosen**, for the scope or by the caller, or the one named with `udid`. None is made or started
  because a file is played: with none chosen the result is `not_judged`, `no_device`.
- **Its app is started anew for each try**, the one `app` in the file names or the one the driver was given. That is so
  for a macOS app too: it is quit and opened. With neither, it begins where the device is.
- **No agent may touch the device meanwhile**, and it is let go at the end. A device another agent works on is refused,
  unless the driver was made with `steal`.
- **A person's touch in the viewer lets go of it at once.** The walkthrough ends as `not_judged`, `person`. A finger on a
  real phone's own glass is not seen, unless the host [pauses](embedding/python-fastapi.md) for it.
- **It can** press, hold, type, press keys, drag, swipe, scroll, open links and start the app again; `hover`, a held key
  and the other mouse button are for a macOS app. It judges `not-blank`, and `no-crash` on a simulator, whose crash
  reports are on this Mac. It keeps a picture and the log. What a file `needs` it cannot arrange yet: such a file is not
  judged.
- **What is typed into a field replaces what it held.** A secret is typed and shown to nobody who watches.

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
