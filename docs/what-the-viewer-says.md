# What the viewer says when something is in the way

One sentence says what is in the way, a second what it means, and one or two buttons what helps. It stands where you
look: over the device while its picture is there, on the device's own dark screen while it is not, and on the empty stage
where there is no device to draw. The foot says the same in a word.

A note over the device goes away with its button or its cross. One about the device is there again when the page is loaded
again; the one about this browser is said once.

## Reasons a server gives

The server sends a reason as a sentence and, for these, with a `code`
([the protocol](reference/protocol.md)). The viewer says a known one in its own words; the server's sentence is behind
the first one, as its tooltip. A reason without a code, or with one a viewer is too old to know, is shown as the server
wrote it -- so a host that says things in words of its own ([`HostCopy`](embedding/python-fastapi.md)) sees them unchanged.

| `code` | What it says | What helps |
|---|---|---|
| `locked` | The phone is locked | Unlock it. SimMirror never types a passcode |
| `untrusted` | The phone does not know this Mac | Press Trust on the phone |
| `developer_mode_off` | Developer Mode is off | Settings › Privacy & Security › Developer Mode, on the phone |
| `allow_debugging` | The phone asks first | Press Allow on the Android phone |
| `incomplete_system` | Its system is not complete | Repair the emulator in Android Studio's Device Manager |
| `unplugged` | It is not connected, or *The cable came out* while it was shown | Put it on its cable; it goes on by itself |
| `in_use` | Another program uses it | Take another device, or stop the other program |
| `too_many` | *Two* devices run already | Allow one more (`device.max_booted`), or stop one |
| `switched_off` | Devices are switched off here | Switch them on (`enabled`) |
| `shut_down_elsewhere` | It was shut down somewhere else | Start it |
| `no_desktop` | Nobody is signed in on this Mac | Sign in once, and leave it so |
| `no_xcode` | Xcode is missing | Get Xcode. Android needs none |
| `unchosen` | No device is open | Choose one (`device.unchosen`) |
| `first_time` | Your devices, here | Choose a device, or start a simulator |
| `wireless` | It is connected without a cable | About one picture a second, and nothing can be pressed. A cable brings both |
| `camera_denied` | macOS asks for the camera | Allow it: it is macOS's name for reading a phone's screen over the cable |
| `trust_developer` | Trust yourself once | Settings › General › VPN & Device Management, on the phone |
| `ui_automation_off` | The phone does not allow it yet | Settings › Developer › Enable UI Automation, on the phone |
| `helper_version` | Its helper is from another version | Build it again with the command it copies |
| `presses_lost` | Presses do not arrive | Restart the simulator |
| `one_finger` | It takes one finger only | Another connector, where the device has one ([connectors](connectors.md)) |
| `text_refused` | The phone did not take the text | Use the keyboard on its screen |
| `app_crashed` | *The app* closed by itself | What it left in its log |
| `app_hangs` | *The app* does not answer | Wait, or start it again |
| `app_not_installed` | *The app* did not get onto the device | The reason stands under it |
| `agent_waits` | An agent wants this one too | Let the one that works on it finish (`device.exclusive`) |
| `agent_moved` | The agent went to another device | Go there, or stay |

`agent_waits`, `agent_moved` and what an app did come as a `notice`: the screen goes on, and nothing waits for an answer.

## What the viewer notices itself

| What it says | When |
|---|---|
| SimMirror does not answer | Nothing answered: the daemon stopped, or the Mac was restarted. A lost connection is tried again a few times first |
| This link was used already | A link from `sim-mirror open` opens once. Ask for a new one |
| Something else answers here | The answer was not SimMirror's: another program has its port |
| No device on this Mac yet | The list of devices is empty |
| Paused while you looked elsewhere | The page put the view away (`setActive(false)`). The device goes on |
| You can only look at this one | The connector shows the screen and cannot touch it; the reason stands under it |
| Single pictures, not a film | The browser cannot decode H.264 here ([only JPEG](troubleshooting.md#only-jpeg-never-h264)) |
| It stopped by itself after 5 minutes | A recording ran as long as `recording.max_seconds` allows ([Recording](recording.md)). The film is kept |
| The film stutters | The screen sent fewer pictures than the film has ([how smooth](recording.md#how-smooth)) |
| The film could not be made | What was recorded is kept as it came, and why is in the note ([what is kept](recording.md#what-is-kept)) |
| Do you hold the phone? | An agent began to work on a real device. SimMirror cannot see a finger on the phone itself |

A page of SimMirror's own also gives the command that helps, to be copied. A page that embeds the viewer has no terminal,
and the viewer names none there.
