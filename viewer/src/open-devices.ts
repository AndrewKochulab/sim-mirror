// SPDX-License-Identifier: Apache-2.0
/**
 * Which devices are open in this view, and which of them it shows.
 *
 * Through a transport that can show any of the scope's devices (`use`), a device picked is opened beside the others and
 * shown in this view alone: the scope's own device and its agents stay where they are. The first one follows the scope's
 * own, unless the view was made for a device of its own. Through any other transport one device is open, the scope's
 * own, and picking another makes that the scope's own (`choose`).
 */
import type { Note } from './note'
import type { Device, DeviceChoice } from './protocol.generated'
import { said } from './reasons'
import type { StatusView } from './status-view'
import { opened, type OpenDevice } from './top'
import type { SimMirrorTransport } from './transport'
import type { ViewerStream } from './viewer-stream'

export interface OpenDevicesOptions {
  transport: SimMirrorTransport
  stream: ViewerStream
  status: StatusView
  note: Note
  /** The device this view was made to show instead of the scope's own, by UDID. */
  device?: string | null
  /** Told when a person picks what this view shows: a device's UDID, or null to follow the scope's own again. */
  onDevice?(udid: string | null): void
  /** Told when what is open, or which of it is shown, changed. */
  onChange(): void
}

export interface OpenDevices {
  readonly all: readonly OpenDevice[]
  readonly shown: OpenDevice
  /** The device shown instead of the scope's own; null while the view follows the scope's own. */
  readonly pinned: string | null
  /** The scope's own device, as the server last said; null when it did not say. */
  readonly own: string | null
  /** Whether more than one can be open. */
  readonly many: boolean
  /** How the device shown stands. */
  stands(device: Device | null): void
  /** The server said which device is the scope's own; null when it did not. */
  isOwn(udid: string | null): void
  /** Ask which devices there are. */
  list(): Promise<DeviceChoice[]>
  pick(udid: string): Promise<void>
  /** Show the device open as this one: by UDID, or -- with null -- the scope's own. */
  show(pin: string | null): Promise<void>
  /** Close one of several: the last one stays. */
  close(pin: string | null): void
  /** Make this device the scope's own: the views following the scope's own come to it, and its agents working on the old
   * one with them. */
  useForProject(udid: string): Promise<void>
}

export function createOpenDevices(options: OpenDevicesOptions): OpenDevices {
  const { transport, stream, status, note, onChange } = options
  // Bound, since a host's transport may be an object whose methods use `this`.
  const use = transport.use?.bind(transport)
  let pinned: string | null = use ? options.device ?? null : null
  let own: string | null = null
  let all: OpenDevice[] = [opened(pinned, null)]
  let listed: readonly DeviceChoice[] = []
  /** The device last on the screen, while the view goes to another: it says nothing of the one it goes to. */
  let left: Device | null = null

  /** What the list of devices says of one that was not seen yet. */
  function described(device: OpenDevice, udid: string | null): OpenDevice {
    const choice = listed.find((one) => one.udid === udid)
    return choice ? { ...device, udid, name: choice.name, kind: choice.kind, connection: choice.connection } : device
  }

  const at = (pin: string | null) => all.findIndex((device) => device.pin === pin)

  /** Choose this device for the scope; whether it could be. */
  async function choose(udid: string): Promise<boolean> {
    try {
      await transport.choose(udid)
      return true
    } catch (err) {
      // The device in use is still in use: its screen stays, and the note says why the other could not be.
      note.sayText((err as Error).message || 'That device could not be used.')
      return false
    }
  }

  async function connect(): Promise<void> {
    left = stream.device
    stream.close()
    status.say(said.switching())
    await stream.connect()
  }

  async function show(pin: string | null): Promise<void> {
    const here = stream.device?.udid
    if (pin !== null && pin === pinned && pin === here) return
    if (at(pin) < 0) all = [...all, described(opened(pin, null), pin)]
    pinned = pin
    onChange()
    await use!(pin)
    options.onDevice?.(pin)
    // A view already on that device's screen only changes where it comes back to.
    if (pin !== null ? pin === here : own !== null && own === here) return stands(stream.device)
    await connect()
  }

  function stands(device: Device | null): void {
    // A tab of one device says nothing of another, whatever the server answers it with.
    if (device && (device === left || (pinned !== null && device.udid !== pinned))) return onChange()
    if (device) {
      // One that is open twice -- the scope's own, and by itself -- stays as the one shown.
      all = all.filter((other) => other.pin === pinned || other.udid !== device.udid)
      all[at(pinned)] = opened(pinned, device)
    } else {
      all[at(pinned)] = { ...all[at(pinned)], state: status.on ? 'ready' : 'stopped', recording: false }
    }
    onChange()
  }

  return {
    get all() {
      return all
    },
    get shown() {
      return all[at(pinned)]
    },
    get pinned() {
      return pinned
    },
    get own() {
      return own
    },
    many: use !== undefined,
    stands,
    isOwn(udid) {
      own = udid
      onChange()
    },
    async list() {
      const listing = transport.devices()
      // Which device is the scope's own, for a view that can show another: an older server does not say.
      const standing = use ? transport.status().catch(() => null) : null
      listed = await listing
      own = (await standing)?.default_udid ?? null
      all = all.map((device) => {
        // One that follows the scope's own while another is shown, or that was never there, is whichever that now is.
        return described(device, device.pin === null && (pinned !== null || device.udid === null) ? own ?? device.udid : device.udid)
      })
      onChange()
      return [...listed]
    },
    async pick(udid) {
      if (use) return show((all.find((device) => device.udid === udid && device.pin !== pinned) ?? { pin: udid }).pin)
      if (udid === stream.device?.udid) return
      if (await choose(udid)) await connect()
    },
    show,
    close(pin) {
      const from = at(pin)
      all = all.filter((device) => device.pin !== pin)
      if (pin === pinned) void show(all[Math.min(from, all.length - 1)].pin)
      else onChange()
    },
    async useForProject(udid) {
      if (!await choose(udid)) return
      own = udid
      if (pinned !== null) await show(null)
      else onChange()
    },
  }
}
