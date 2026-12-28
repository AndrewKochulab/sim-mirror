// SPDX-License-Identifier: Apache-2.0
/**
 * What the viewer says when something is in the way: one sentence, what it means, and at most two ways on.
 *
 * The server sends a reason as a sentence and, where it is one this viewer knows, a code (`ReasonCode`): the viewer then
 * says it in its own words, with what a person can do about it here. A reason without a code, or with a newer one, is said
 * as the server wrote it. What the viewer notices by itself -- nothing answers, a link was used, nobody looked -- stands
 * here too (`said`). The same words stand over the device while its picture is there (`note.ts`), and in its place while
 * it is not (`status-view.ts`).
 */
import { isReal } from './device-kind'
import type { IconName } from './icons'
import {
  REASON_CODES, type Connection, type DeviceKind, type ReasonAbout, type ReasonCode, type RecordingCapture, type TouchSetup,
} from './protocol.generated'

/** Something a person can press about it. */
export interface Way {
  label: string
  /** The one that helps, where there are two. */
  main?: boolean
  /** What the viewer hears of it: `{ smv: 'start' }` is `data-smv="start"`. */
  data?: Readonly<Record<string, string>>
  /** Where it goes instead. */
  href?: string
}

export interface Words {
  title: string
  more?: string
  icon: IconName
  /** It needs a person, or it is broken; neither when absent. */
  tone?: 'need' | 'bad'
  /** What the foot says of the device meanwhile; how it stands, when absent. */
  foot?: string
  /** The device is connected and on all the same, so its mark stays the one of a device that runs. */
  on?: boolean
  /** There is no device to draw it on: it is said on the empty stage. */
  blank?: boolean
  /** What helps at a terminal, to be copied. */
  command?: string
  /** It can be put away without choosing a way on. */
  closes?: boolean
  /** The server's own sentence, for whoever wants all of it. */
  full?: string
  /** Something is under way: a line that fills, or a wheel. */
  going?: 'line' | 'wheel'
  ways: readonly Way[]
}

/** What can be offered where this viewer stands. */
export interface Offers {
  /** The settings can be opened, or changed at once. */
  settings: boolean
  /** Another device can be picked. */
  pick: boolean
  /** Another device can be opened beside this one, moving nobody. */
  beside: boolean
  /** The page is SimMirror's own, so a command at a terminal helps. */
  terminal: boolean
  /** The page stands on the Mac the devices are on. */
  mac: boolean
}

export const NOTHING_OFFERED: Offers = { settings: false, pick: false, beside: false, terminal: false, mac: false }

export interface About {
  name: string
  kind: DeviceKind | null
  connection: Connection | null
}

const XCODE = 'https://apps.apple.com/app/xcode/id497799835'
const CAMERA = 'x-apple.systempreferences:com.apple.preference.security?Privacy_Camera'
const OTHER_PORT = 'sim-mirror config set server.port 7467'
export const TAKES_LONGER = 'The first time takes longer'
const NUMBERS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine']

const inWords = (count: number): string => NUMBERS[count] ?? String(count)

export const allRight = (label = 'All right'): Way => ({ label, data: { smvNoteClose: '' } })
const again = (label = 'Look again', main = true): Way => ({ label, main, data: { smv: 'start' } })
const pick = (label: string): Way => ({ label, main: true, data: { smv: 'which' } })
const settingsAt = (section: string, label = 'Open the settings'): Way =>
  ({ label, main: true, data: { smv: 'settings-at', smvSection: section } })
const copy = (command: string, main = true): Way => ({ label: 'Copy the command', main, data: { smv: 'copy', smvCopy: command } })
/** Change one setting, then start again. */
const change = (label: string, path: string, value: unknown, main = true): Way =>
  ({ label, main, data: { smv: 'change', smvPath: path, smvValue: JSON.stringify(value) } })

const lookAt = (id: string): Way => ({ label: 'Look at it', main: true, data: { smv: 'look-at-kept', smvKept: id, smvNoteClose: '' } })

/** How a real device is called in a sentence about it. */
const handheld = (device: About | null): 'iPad' | 'phone' => (/ipad/i.test(device?.name ?? '') ? 'iPad' : 'phone')

/** What a server puts between backticks is what to type. */
const typed = (text: string): string | null => /`([^`]+)`/.exec(text)?.[1] ?? null

interface Told {
  text: string
  about: ReasonAbout | null
  device: About | null
  can: Offers
}

const BY_CODE: Readonly<Record<ReasonCode, (told: Told) => Words>> = {
  locked: ({ device }) => ({
    foot: 'Locked', on: true, title: `The ${handheld(device)} is locked`, more: 'Unlock it. SimMirror never types a passcode.',
    icon: 'lock', tone: 'need', ways: [again()],
  }),
  untrusted: ({ device }) => ({
    foot: 'Not trusted yet', on: true, title: `The ${handheld(device)} does not know this Mac`,
    more: `Press Trust on the ${handheld(device)}, and type its passcode there.`, icon: 'shield', tone: 'need', ways: [again()],
  }),
  developer_mode_off: ({ device }) => ({
    foot: 'Not allowed yet', on: true, title: 'Developer Mode is off',
    more: `On the ${handheld(device)}: Settings, Privacy & Security, Developer Mode. It restarts once.`,
    icon: 'lock', tone: 'need', ways: [again()],
  }),
  allow_debugging: () => ({
    foot: 'It asks first', on: true, title: 'The phone asks first', more: 'Press Allow on the phone, for this Mac.',
    icon: 'shield', tone: 'need', ways: [again()],
  }),
  incomplete_system: () => ({
    foot: 'Not complete', on: true, title: 'Its system is not complete', more: 'Repair it in Android Studio, in the Device Manager.',
    icon: 'failed', tone: 'need', ways: [again()],
  }),
  unplugged: ({ device }) => ({
    foot: 'Not connected', title: 'It is not connected', more: `Put the ${handheld(device)} on its cable, and unlock it.`,
    icon: 'devices', tone: 'need', ways: [again()],
  }),
  in_use: ({ can }) => ({
    foot: 'In use', on: true, title: 'Another program uses it', more: 'Two programs never drive one device.', icon: 'users', tone: 'need',
    ways: can.pick ? [again('Look again', false), pick('Take another one')] : [again()],
  }),
  too_many: ({ about, can }) => {
    const count = about?.count ?? null
    return {
      foot: 'Waits', title: count === null ? 'Too many devices run already' : count === 1 ? 'One device runs already'
        : `${inWords(count)} devices run already`,
      more: 'Each one takes 2 to 3 GB of memory.', icon: 'devices_all', tone: 'need',
      ways: can.settings && count !== null
        ? [change(`Allow ${inWords(count + 1).toLowerCase()}`, 'device.max_booted', count + 1, false), again()] : [again()],
    }
  },
  switched_off: ({ can }) => ({
    foot: 'Switched off', on: true, title: 'Devices are switched off here', more: 'Only for this project.', icon: 'off',
    ways: [can.settings ? change('Switch them on', 'enabled', true) : again()],
  }),
  shut_down_elsewhere: () => ({
    foot: 'Stopped', title: 'It was shut down somewhere else', more: 'In Simulator, or in a terminal.', icon: 'power',
    ways: [again('Start it')],
  }),
  no_desktop: () => ({
    foot: 'Waits', on: true, title: 'Nobody is signed in on this Mac', more: 'A simulator needs a desktop. Sign in once, and leave it so.',
    icon: 'laptop', tone: 'need', ways: [again()],
  }),
  no_xcode: () => ({
    blank: true, title: 'Xcode is missing', more: 'iPhone and iPad need it. Android does not.', icon: 'box',
    ways: [again('Look again', false), { label: 'Get Xcode', main: true, href: XCODE }],
  }),
  unchosen: ({ can }) => ({
    blank: true, title: 'No device is open', more: 'Choose one, and it stands here.', icon: 'devices',
    ways: [can.pick ? pick('Choose a device') : again()],
  }),
  first_time: ({ can }) => ({
    blank: true, title: 'Your devices, here',
    more: 'Press and type on them as if you held them. Or watch an agent do it.', icon: 'devices',
    ways: [
      ...(can.pick ? [{ label: 'Choose a device', data: { smv: 'which' } }] : []), again('Start a simulator'),
    ],
  }),
  wireless: () => ({
    title: 'It is connected without a cable', more: 'About one picture a second, and you can only look.', icon: 'ask',
    ways: [allRight()],
  }),
  camera_denied: ({ device, can }) => ({
    title: 'macOS asks for the camera', icon: 'camera', tone: 'need',
    more: `That is its name for reading a ${handheld(device)}’s screen over the cable. Until then, one picture a second.`,
    ways: [can.mac ? { label: 'Open System Settings', main: true, href: CAMERA } : again()],
  }),
  trust_developer: ({ device }) => ({
    title: 'Trust yourself once', icon: 'shield', tone: 'need',
    more: `On the ${handheld(device)}: Settings, General, VPN & Device Management. Then press your name.`,
    ways: [{ label: 'Try again', main: true, data: { smv: 'set-up-touch' } }],
  }),
  ui_automation_off: ({ device }) => ({
    title: `The ${handheld(device)} does not allow it yet`, icon: 'lock', tone: 'need',
    more: `On the ${handheld(device)}: Settings, Developer, Enable UI Automation.`,
    ways: [{ label: 'Try again', main: true, data: { smv: 'set-up-touch' } }],
  }),
  helper_version: ({ text }) => {
    const command = typed(text)
    return {
      title: 'Its helper is from another version', more: 'You can look. To touch, it has to be built again.', icon: 'refresh',
      tone: 'need', ways: [command ? copy(command) : again('Try again')],
    }
  },
  presses_lost: () => ({
    title: 'Presses do not arrive', more: 'Another program reached this simulator first. A restart repairs it.', icon: 'hand',
    tone: 'bad', ways: [allRight('Leave it'), { label: 'Restart it', main: true, data: { smv: 'restart' } }],
  }),
  one_finger: () => ({
    title: 'It takes one finger only', more: 'The way this device is connected knows no second one.', icon: 'hand',
    ways: [allRight()],
  }),
  text_refused: ({ device }) => ({
    title: `The ${device && !isReal(device) ? 'device' : handheld(device)} did not take the text`, icon: 'pencil', tone: 'need',
    more: 'It can only be pasted, and this iOS refuses that. Use the keyboard on its screen.', ways: [allRight()],
  }),
  app_crashed: ({ about, text }) => ({
    title: `${about?.app ?? 'The app'} closed by itself`, more: text, icon: 'failed', tone: 'bad', ways: [allRight()],
  }),
  app_hangs: ({ about }) => ({
    title: `${about?.app ?? 'The app'} does not answer`, icon: 'clock', tone: 'need',
    more: about?.count ? `For ${about.count} seconds now.` : 'For a while now.', ways: [allRight('Wait')],
  }),
  app_not_installed: ({ about, text }) => ({
    title: `${about?.app ?? 'The app'} did not get onto the device`, more: text, icon: 'failed', tone: 'bad', closes: true,
    ways: [],
  }),
  agent_waits: ({ about }) => {
    const working = about?.agent ?? 'Another agent'
    return {
      title: `${about?.other ?? 'An agent'} wants this one too`, icon: 'users', tone: 'need',
      more: `${working} works on it. One agent at a time drives a device.`,
      ways: [allRight(about?.agent ? `Let ${about.agent} finish` : 'All right')],
    }
  },
  agent_moved: ({ about, can }) => ({
    title: `${about?.agent ?? 'The agent'} went to ${about?.device ?? 'another device'}`, more: 'This one stays open for you.',
    icon: 'bot',
    ways: about?.udid && can.beside
      ? [allRight('Stay here'), { label: 'Go there', main: true, data: { smvUdid: about.udid, smvNoteClose: '' } }]
      : [allRight()],
  }),
}

const known = (code: unknown): code is ReasonCode => (REASON_CODES as readonly unknown[]).includes(code)

export interface Reason {
  text: string
  code?: unknown
  about?: ReasonAbout | null
}

/** A reason in the viewer's words; null for one it has none for, which is said as the server wrote it. */
export function wordsOf({ text, code, about = null }: Reason, device: About | null, can: Offers): Words | null {
  return known(code) ? { ...BY_CODE[code]({ text, about, device, can }), full: text } : null
}

const running = (device: About | null) => device?.kind !== 'mac' && !isReal(device)

/** What the viewer says of itself: nothing the server gave a reason for. */
export const said = {
  /** What another part said in a sentence, over the device. */
  plainly: (text: string): Words => ({ title: text, icon: 'ask', closes: true, ways: [] }),

  starting: (name: string): Words => ({ title: `Starting ${name}`, more: TAKES_LONGER, icon: 'clock', going: 'line', ways: [] }),
  /** The connection was lost, or the device: the viewer tries by itself. */
  lost: (why: string): Words => ({ title: why, more: 'Connecting again', icon: 'refresh', going: 'wheel', ways: [] }),
  /** The view goes to another device. */
  switching: (): Words => ({ title: 'Opening the other one', icon: 'refresh', going: 'wheel', ways: [] }),
  failed: (why: string): Words => ({
    title: 'It could not start', more: why, icon: 'failed', tone: 'bad', ways: [again('Try again')],
  }),
  stopped: (device: About | null): Words => ({
    title: 'It is not running', icon: 'power',
    more: device?.kind === 'mac' ? 'The app is closed.' : isReal(device) ? 'Unlock it, and leave the cable in.'
      : 'Starting takes about 10 seconds.',
    ways: [again(device?.kind === 'mac' ? 'Open the app' : isReal(device) ? 'Show it' : 'Start it')],
  }),
  letGo: (device: About | null): Words => ({
    foot: 'Let go', title: 'Let go', icon: 'off', ways: [again('Show it')],
    more: running(device) ? 'It keeps running for next time.' : device?.kind === 'mac' ? 'The app stays open.'
      : 'It is as it was before.',
  }),
  hidden: (): Words => ({
    foot: 'Not shown', title: 'Paused while you looked elsewhere', more: 'The device goes on. Only its picture waits.',
    icon: 'eye', ways: [{ label: 'Show it', main: true, data: { smv: 'show' } }],
  }),
  offline: (can: Offers): Words => ({
    blank: true, title: 'SimMirror does not answer', icon: 'off',
    more: 'It stopped, or this Mac was restarted. Your devices are as they were.',
    ...(can.terminal ? { command: 'sim-mirror open' } : {}),
    ways: [...(can.terminal ? [copy('sim-mirror open', false)] : []), again('Try again')],
  }),
  linkUsed: (can: Offers): Words => ({
    blank: true, title: 'This link was used already', icon: 'link',
    ...(can.terminal
      ? { more: 'Each one opens once. Ask for a new one in the terminal.', command: 'sim-mirror open', ways: [copy('sim-mirror open')] }
      : { more: 'Each one opens once. Load the page that shows this again.', ways: [] }),
  }),
  otherProgram: (can: Offers): Words => ({
    blank: true, title: 'Something else answers here', icon: 'shield', more: 'Another program uses this port. SimMirror told it nothing.',
    ...(can.terminal ? { command: OTHER_PORT } : {}),
    ways: can.terminal ? [again('Try again', false), copy(OTHER_PORT)] : [again('Try again')],
  }),
  noDevice: (): Words => ({
    blank: true, title: 'No device on this Mac yet', more: 'Make a simulator, or put an iPhone on a cable.', icon: 'devices',
    ways: [again()],
  }),
  /** The device is shown and cannot be touched, and why. */
  viewOnly: (why: string, section: string, can: Offers): Words => ({
    title: 'You can only look at this one', more: why, icon: 'eye', tone: 'need',
    ...(can.settings ? { ways: [settingsAt(section)] } : { closes: true, ways: [] }),
  }),
  singlePictures: (): Words => ({
    title: 'Single pictures, not a film', more: 'This browser cannot show H.264, so it moves less smoothly.', icon: 'eye',
    ways: [allRight()],
  }),
  /** What should be recorded is chosen on the screen. */
  whatToFilm: (): Words => ({
    title: 'What should be in the film?', more: 'Press one thing on the screen. Only this part is recorded.', icon: 'scan',
    ways: [{ label: 'Never mind', data: { smv: 'record-all', smvNoteClose: '' } }],
  }),
  /** A film is kept, and something about it is worth saying. */
  limit: (id: string, minutes: string, can: Offers): Words => ({
    title: `It stopped by itself after ${minutes}`, icon: 'clock', closes: !can.settings,
    more: can.settings ? 'The film is kept. You can allow longer ones.' : 'The film is kept.',
    ways: [...(can.settings ? [{ ...settingsAt('recording', 'Allow longer'), main: false }] : []), lookAt(id)],
  }),
  stutters: (id: string, capture: RecordingCapture, device: About | null): Words => {
    const sent = `${capture.busiest_fps} picture${capture.busiest_fps === 1 ? '' : 's'} a second`
    return {
      title: 'The film stutters', icon: 'video', tone: 'need', closes: true, ways: [lookAt(id)],
      more: isReal(device) && device?.connection !== 'usb' ? `This ${handheld(device)} sent ${sent}. On the cable it sends 60.`
        : `The screen sent ${sent}. For a smooth film it takes ${capture.fps}.`,
    }
  },
  /** Nothing plays, and what was recorded is there all the same -- `id` names it where the Finder can show it. */
  notMade: (id: string | null, why: string): Words => ({
    title: 'The film could not be made', more: 'What was recorded is not lost. It is kept as it came.', full: why, icon: 'failed',
    tone: 'bad', closes: true, ways: id ? [{ label: 'Show it in Finder', main: true, data: { smv: 'show-kept', smvKept: id } }] : [],
  }),
  /** An agent works on a device that a person may be holding. */
  youHold: (device: About | null): Words => ({
    title: `Do you hold the ${handheld(device)}?`, icon: 'hand', ways: [allRight('I do not')],
    more: `SimMirror cannot see a finger on the ${handheld(device)} itself. Leave it alone while the agent works.`,
  }),
}

/** How touching a device stands, when it cannot be or is slow; null where there is nothing to say. */
export function touchWords(setup: TouchSetup, device: About | null, can: Offers): Words | null {
  const open = (label: string): Way => ({ label, main: true, data: { smv: 'mode' } })
  const android = device?.kind === 'android'
  const words = (title: string, more: string, ways: readonly Way[], rest: Partial<Words> = {}): Words =>
    ({ title, more, icon: 'hand', full: setup.message, ways, ...rest })
  switch (setup.state) {
    case 'offer':
      return android ? words('It shows a few pictures a second', 'With scrcpy it is live, and quick to touch.', [open('Set it up')], { closes: true })
        : words('Set it up once, and you can touch it', 'SimMirror builds a small helper for it, signed by your own team.', [open('Set up touch')])
    case 'needs_team':
      return words('Which team signs for it?', 'The helper needs an Apple development team.',
        [can.settings ? settingsAt('real_devices', 'Choose a team') : open('How to choose one')])
    case 'off':
      return words(android ? 'Its live picture is off' : 'Touching is off for real devices',
        android ? 'It shows a few pictures a second.' : 'You can look, and nothing more.',
        can.settings ? [settingsAt(android ? 'android' : 'real_devices')] : [], can.settings ? {} : { closes: true })
    case 'failed':
      return words('The helper could not start', setup.message, [open('Try again')], { icon: 'failed', tone: 'bad' })
    case 'building':
      return android ? words('Getting scrcpy', 'It is checked, and started on the phone.', [open('See how far')])
        : words('Getting the helper ready', 'About 2 minutes the first time.', [open('See how far')])
    case 'starting':
      return words(android ? 'Starting it on the phone' : 'Starting the helper', `Leave the ${handheld(device)} unlocked.`,
        [open('See how far')])
    default:
      return null
  }
}
