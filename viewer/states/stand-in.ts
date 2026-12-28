// SPDX-License-Identifier: Apache-2.0
/**
 * A server and a device that are not there: a transport the viewer talks to, and the screen socket it opens, both
 * answering from a state's own words. Nothing leaves the page. The device's screen is a drawing (`groceries.ts`), sent
 * as the pictures a server sends.
 */
import type { HandCalls } from '../src/bar'
import {
  CAPABILITIES, PROTOCOL_VERSION, TAG_JPEG, type Capability, type ClientInput, type Device, type DeviceChoice,
  type ReasonAbout, type Recording, type RecordingFile, type RecordingList, type RecordingPart, type ScopeStatus, type ServerHello, type Started,
} from '../src/protocol.generated'
import { TransportError } from '../src/http-transport'
import type { Standing } from '../src/status-view'
import type { SimMirrorTransport } from '../src/transport'
import { createSettings } from './settings'
import { paint, pressed, SCENE, type Scene } from './groceries'
import type { State } from './state'

/** What an iPhone's simulator can do through the native helper: all but what only a Mac app or an iOS build has. */
export const EVERYTHING: readonly Capability[] = CAPABILITIES.filter((one) => one !== 'build_preview' && one !== 'input_pointer')

/** What a real iPhone can do: it is turned in the hand, and it takes one finger (`MOST` in connectors/iphone/connector.py). */
export const ON_A_CABLE: readonly Capability[] = EVERYTHING.filter((one) => one !== 'rotate' && one !== 'input_multitouch')

export const IPHONE: Device = {
  udid: 'A1', name: 'iPhone 17 Pro', runtime: 'iOS 26.5', state: 'ready', reason: null, since_ms: 0, viewers: 1, busy: null,
  created: true, booted_by_us: true, screen: { points: { w: 402, h: 874 }, pixels: { w: 1206, h: 2622 }, scale: 3 },
  app_hierarchy: null, kind: 'simulator', connection: null, buttons: ['home', 'lock', 'side', 'siri'], recording: null,
  appearance: 'light',
}

/** A real iPhone on a cable. */
export const ROBINS: Partial<Device> = {
  udid: 'B1', name: 'Robin’s iPhone', runtime: 'iOS 27.0', kind: 'physical', connection: 'usb', created: false,
  booted_by_us: false, buttons: ['home', 'lock'],
}

/** What the picker lists. */
export const DEVICES: readonly DeviceChoice[] = [
  choice('A1', 'iPhone 17 Pro', 'iOS 26.5', { state: 'Booted' }),
  choice('A2', 'iPhone Air', 'iOS 27.0'),
  choice('A3', 'iPad mini', 'iOS 26.5'),
  choice('B1', 'Robin’s iPhone', 'iOS 27.0', { kind: 'physical', connection: 'usb', state: 'Booted' }),
  choice('B2', 'Kim’s iPhone', 'iOS 26.4', { kind: 'physical', usable: false, detail: 'Not connected' }),
  choice('C1', 'Pixel 10', 'Android 16', { kind: 'android', state: 'Booted', agents: [{ key: 'codex', title: 'Codex' }] }),
  choice('C2', 'Galaxy S25', 'Android 15', { kind: 'android', connection: 'usb', state: 'Booted' }),
  choice('D1', 'Groceries for Mac', 'macOS 26', { kind: 'mac', state: 'Booted' }),
]

function choice(udid: string, name: string, runtime: string, more: Partial<DeviceChoice> = {}): DeviceChoice {
  return {
    udid, name, runtime, state: 'Shutdown', created: false, kind: 'simulator', connection: null, usable: true,
    detail: null, agents: [], ...more,
  }
}

const file = (name: string, format: RecordingFile['format'], width: number, height: number, bytes: number): RecordingFile =>
  ({ name, path: `/Users/robin/Movies/SimMirror/${name}`, format, bytes, width, height })

const DAY_MS = 86_400_000
/** Where *Share* stands on the drawn list. */
const SHARE: RecordingPart = { x: 0.76, y: 0.065, width: 0.2, height: 0.045 }

/** What was kept, newest first: a film with a small copy, a picture, and a film as a GIF. */
export function keptOf(now = Date.now()): Recording[] {
  const at = (days: number, hours: number, minutes: number) => new Date(new Date(now - days * DAY_MS).setHours(hours, minutes, 0, 0)).toISOString()
  const one = (more: Partial<Recording> & Pick<Recording, 'id' | 'files'>): Recording => ({
    kind: 'film', device: IPHONE.name, started_at: at(0, 0, 1), duration_ms: 42_000, title: null, by: 'person', small: `${more.id}.small.jpg`,
    notes: [], capture: null, ...more,
  })
  return [
    one({ id: 's1', title: 'Share a list', by: 'Claude', started_at: at(1, 14, 12), files: [
      file('s1.mp4', 'mp4', 1206, 2622, 28_600_000), file('s1.pr.mp4', 'mp4', 450, 978, 2_500_000),
    ] }),
    one({ id: 's2.png', kind: 'picture', title: 'Weekend, dark', started_at: at(1, 13, 50), duration_ms: 0, small: 's2.png', files: [
      file('s2.png', 'png', 1206, 2622, 412_000),
    ] }),
    one({ id: 's3', title: 'Adding an item', started_at: at(2, 9, 30), duration_ms: 9_000, files: [file('s3.gif', 'gif', 600, 1304, 2_000_000)] }),
  ]
}

/** What a server answers that keeps these, and may be making one more. */
export const listOf = (recordings: readonly Recording[], making = false): RecordingList => ({
  recordings: [...recordings], recording: null, offers: ['delete', 'copy', 'show'],
  finishing: making ? [{ id: 'r1', device: IPHONE.name, started_at: new Date().toISOString(), recorded_ms: 42_000, stopped_by_itself: false, paths: [] }] : [],
})

/** How large the pictures are, against the device's points: sharp on a screen with two pixels to each. */
const SHARP = 2
const SCHEME = 'stand-in:'

/** The state each socket on this page belongs to, by the ticket its address carries. */
const desks = new Map<string, StandIn>()
let tickets = 0

/** A screen after a quarter turn. */
function turned(screen: Device['screen']): Device['screen'] {
  if (!screen) return null
  const quarter = ({ w, h }: { w: number; h: number }) => ({ w: h, h: w })
  return { ...screen, points: quarter(screen.points), pixels: quarter(screen.pixels) }
}

/** Every reason speaks of the same things, most of them of none. */
export const about = (more: Partial<ReasonAbout> = {}): ReasonAbout =>
  ({ app: null, agent: null, other: null, device: null, udid: null, count: null, ...more })

function refusalOf(refused: NonNullable<State['refused']>): Error {
  if (typeof refused === 'string') return new Error(refused)
  if (refused instanceof Error) return refused
  const { code } = refused
  return new TransportError(code, 409, { detail: code, code, about: about(refused.about) })
}

/** One state's server and device. */
export interface StandIn {
  readonly transport: SimMirrorTransport & HandCalls
  /** Everything the viewer sent, for a test. */
  readonly heard: ClientInput[]
  hello(): ServerHello
  /** What a socket says once the two have agreed. */
  opened(socket: StandInSocket): void
  input(socket: StandInSocket, message: ClientInput): void
}

export function createStandIn(state: State): StandIn {
  let device: Standing = { ...IPHONE, ...state.device }
  let scene: Scene = { ...SCENE, dark: device.appearance === 'dark', ...state.scene }
  const heard: ClientInput[] = []
  /** The socket the device is shown on. */
  let live: StandInSocket | null = null
  const capabilities = [...(state.capabilities ?? (device.kind === 'physical' ? ON_A_CABLE : EVERYTHING))]
  const connector = state.connector ?? 'native'
  const standing: Omit<ScopeStatus, 'device'> = {
    enabled: true, reason: null, stream: { encoding: 'auto', fps: 60 }, cursor: { enabled: true, lead_ms: 250 },
    viewer: { appearance: 'auto' }, connector, capabilities, fallback_reason: state.fallback?.reason ?? null,
    fallback_code: state.fallback?.code ?? null, code: device.code ?? null, about: device.about ?? null, default_udid: state.own ?? device.udid,
  }

  let kept = keptOf()
  const list = async (): Promise<RecordingList> => listOf(kept)

  /** A kept picture, or how a kept film begins: the drawn app, on the page it was on. */
  async function drawn(name: string): Promise<Blob | null> {
    const canvas = document.createElement('canvas')
    const ctx = canvas.getContext('2d')
    if (!ctx || name.endsWith('.mp4')) return null
    canvas.width = 402
    canvas.height = 874
    paint(ctx, { ...SCENE, page: 'list', over: name.startsWith('s1') ? 'menu' : null, dark: name.startsWith('s2') }, 402, 874)
    return new Promise((done) => canvas.toBlob(done, 'image/png'))
  }

  async function picture(socket: StandInSocket): Promise<void> {
    const points = device.screen?.points
    const canvas = document.createElement('canvas')
    const ctx = points ? canvas.getContext('2d') : null
    // A page that cannot draw -- a test's -- has a device without a picture.
    if (!points || !ctx) return
    canvas.width = points.w * SHARP
    canvas.height = points.h * SHARP
    ctx.scale(SHARP, SHARP)
    paint(ctx, scene, points.w, points.h)
    const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/jpeg', 0.95))
    if (!blob) return
    const bytes = new Uint8Array(blob.size + 1)
    bytes[0] = TAG_JPEG
    bytes.set(new Uint8Array(await blob.arrayBuffer()), 1)
    socket.hear(bytes.buffer)
  }

  function change(socket: StandInSocket, next: { device?: Partial<Standing>; scene?: Partial<Scene> }): void {
    device = { ...device, ...next.device }
    scene = { ...scene, ...next.scene }
    if (next.device) socket.hear({ type: 'status', ...device })
    void picture(socket)
  }

  const desk: StandIn = {
    heard,
    hello: () => ({
      type: 'hello', v: PROTOCOL_VERSION, server: 'sim-mirror/stand-in', encodings: [...(state.encodings ?? ['jpeg'])],
      connector, capabilities, fallback_reason: standing.fallback_reason, fallback_code: standing.fallback_code,
    }),
    opened(socket) {
      live = socket
      socket.hear({ type: 'status', ...device })
      void picture(socket)
      for (const message of state.says ?? []) socket.hear(message)
    },
    input(socket, message) {
      heard.push(message)
      if (message.type === 'button') change(socket, { scene: pressed(scene, message.name) })
      if (message.type === 'appearance') {
        const dark = message.mode === 'dark'
        change(socket, { device: { appearance: message.mode }, scene: { dark } })
      }
    },
    transport: {
      status: async () => ({ ...standing, device }),
      start: async () => {
        if (state.refused) throw refusalOf(state.refused)
        const ticket = `${SCHEME}//${++tickets}`
        desks.set(ticket, desk)
        return { ...standing, device, ticket } satisfies Started
      },
      stop: async () => true,
      devices: async () => [...(state.devices ?? DEVICES)],
      choose: async () => undefined,
      use: () => undefined,
      socketUrl: (ticket) => ticket,
      changeDevice: async (change) => `Changed: ${change.action.replaceAll('_', ' ')}.`,
      turn: async () => change(live!, { device: { screen: turned(device.screen) } }),
      keepPicture: async () => 's2.png',
      startRecording: async (_format, ask) => {
        // The one thing on the drawn list that can be recorded by itself: its *Share*.
        const part = ask?.around ? SHARE : null
        const recording = { id: 'r1', since_ms: 0, by: 'person', max_ms: 300_000, part }
        change(live!, { device: { recording } })
        return recording
      },
      stopRecording: async () => {
        change(live!, { device: { recording: null } })
        return { ...keptOf()[0], started_at: new Date().toISOString() }
      },
      recordings: list,
      recordingFile: async (name) => await drawn(name) ?? new Blob([]),
      kept: {
        list,
        delete: async (id) => { kept = kept.filter((one) => one.id !== id) },
        bringBack: async () => { kept = keptOf() },
        copy: async (id) => kept.find((one) => one.id === id)!,
        show: async () => undefined,
      },
      ...createSettings(),
      ...(typeof state.transport === 'function' ? state.transport() : state.transport),
    },
  }
  return desk
}

/** The screen socket of a stand-in: it opens by itself, says hello, and speaks for its state. */
export class StandInSocket {
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSING = 2
  static readonly CLOSED = 3

  readyState: number = StandInSocket.CONNECTING
  binaryType: BinaryType = 'blob'
  onopen: (() => void) | null = null
  onmessage: ((event: { data: unknown }) => void) | null = null
  onclose: ((event: { code: number; reason: string }) => void) | null = null
  readonly #desk: StandIn | undefined

  constructor(readonly url: string) {
    this.#desk = desks.get(url)
    desks.delete(url)
    queueMicrotask(() => {
      if (this.readyState !== StandInSocket.CONNECTING || !this.#desk) return
      this.readyState = StandInSocket.OPEN
      this.onopen?.()
      this.hear(this.#desk.hello())
    })
  }

  /** A message to the viewer: bytes as they are, anything else as JSON. Nothing after it closed. */
  hear(payload: object | ArrayBuffer): void {
    if (this.readyState !== StandInSocket.OPEN) return
    this.onmessage?.({ data: payload instanceof ArrayBuffer ? payload : JSON.stringify(payload) })
  }

  send(data: string): void {
    const message = JSON.parse(data) as ClientInput | { type: 'hello' }
    if (message.type === 'hello') {
      this.hear({ type: 'stream', encoding: 'jpeg' })
      this.#desk?.opened(this)
    } else {
      this.#desk?.input(this, message)
    }
  }

  close(): void {
    this.readyState = StandInSocket.CLOSED
  }
}
