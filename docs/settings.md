# The settings panel

```sh
sim-mirror open --settings
```

opens a project's simulator in a browser tab with its settings a click away: the sliders at the top of the viewer open
them over the view. They stand on pages -- **Most used**, General, How it connects, Simulators, iPhone and iPad, Android,
Mac apps, Picture, Agents, Reading the screen, Build and test, Recordings, Server and Security -- and each says in plain
words what it is, with its name in `config.toml` under it. The panel edits the same file `sim-mirror config set` does,
keeping its comments, and the daemon acts on a change before the panel says it is saved.

![The settings until 3.14, on their Server tab: two that need a person at the terminal, one set by a variable](media/settings-panel.png)

## Finding a setting

- **Most used** is the first page: the dozen settings people change most. Each also stands on its own page.
- **Find a setting** looks through every page, by what a setting is called, by its help and by its name in the file:
  `h.264`, `pictures` and `stream.` all find something.
- Hold the pointer over a setting's name in the file to read all there is to say about it, or look in
  [the reference](reference/configuration.md), which has the same words.

## Changing a setting

Change what you like, on as many pages as you like, and choose **Save**. The foot counts the changes, a number beside
each page says how many are on it, and **Undo** takes back those not saved yet. Closed without saving, the panel says so
and still has them when it is opened again in the same view.

- **Save for: This project** writes the project's own `[scopes."<project>"]` table; **Every project** writes the top of
  the file. Server and Security are always for the whole daemon, which is the only place those settings are read; changed
  together with others, they are saved after them, as a change of their own. Each change is written whole or not at all,
  and what is wrong with a value is said at its setting.
  `sim-mirror config scope` prints the id of that table for the folder it runs in (or `--folder PATH`), so the
  command line can set the same thing: `sim-mirror config set --scope "$(sim-mirror config scope)" stream.fps 60`.
- **Reset** stands at a setting whose value comes from the file. It puts back what applies without it, from wherever it
  was set.
- When a change does not apply at once, its setting says when it does, as soon as you change it: after the viewer
  connects again, on the next device, or after a restart of the daemon.

## What the panel cannot change

- **A value a variable or the command line sets.** `SIM_MIRROR_STREAM_QUALITY` in the daemon's environment wins over
  `config.toml`, so the panel shows its value alone and says where to change it.
- **Nothing, from a plain viewer.** `sim-mirror open` without `--settings` shows the settings and changes none of them.
  A settings session lasts an hour; open it again with `--settings` after that.
- **Nothing, in a frame.** An iframe or a host's page never shows the gear.

## Sensitive settings

Twenty-four settings decide what SimMirror runs, what reaches a real device or an Android one, where recordings go,
or who may reach it: `connectors.native.helper_path`, `connectors.idb.companion_path`, `device.developer_dir`,
`real_devices.enabled`, `real_devices.agents_choose`, `real_devices.developer_dir`, `real_devices.team_id`,
`real_devices.wda.enabled`, `real_devices.wda.path`, `android.enabled`, `android.sdk_path`, `android.phones`,
`android.agents_choose`, `android.scrcpy.path`, `android.java_home`, `build.tools`, `recording.folder`, `server.host`,
`server.port`, `security.allowed_origins`, `security.frame_ancestors`, `mac.apps.enabled`, `mac.apps.agents_choose`
and `mac.apps.accessibility`. A web page is not trusted with those alone, so saving a
change to one asks for a code:

1. The panel says the change is waiting.
2. In a terminal, run

   ```sh
   sim-mirror settings confirm
   ```

   It shows each waiting change as it would be written -- `walk: build.tools = true` -- and its code.
3. If it is the change you asked for, type the code into the panel and choose **Confirm**.

A code confirms that change and no other, works once, lasts five minutes, and stops working after five wrong tries. The
panel says how many tries are left, and when the command has to be run again for a new code.
`sim-mirror config set` changes these settings directly, as it always has.

## In a host application

The panel appears wherever the viewer's transport can read settings. A Python host that wants it mounts
`create_settings_router` with a settings store and authenticator of its own; one that keeps its own settings screens
mounts nothing and the gear never shows. See [A Python host application](embedding/python-fastapi.md#settings).
