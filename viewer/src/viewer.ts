// SPDX-License-Identifier: Apache-2.0
/**
 * A device's iOS Simulator: its live screen, a person's touches and keys, and what an agent is doing on it.
 *
 * `createViewer` draws into any element and talks to its server through a transport (`createHttpTransport`, or a
 * host's own). The screen is a real device's, frame by frame over a ticketed socket (`viewer-stream.ts`), drawn keeping
 * the device's shape (`screen-canvas.ts`). Nothing a person does reaches the device but the protocol's short list of
 * input (`viewer-input.ts`). What an agent does arrives on the same socket before it happens, and is drawn over the
 * screen (`agent-cursor.ts`): a pointer of the viewer's own, never the machine's. So is the text read from the screen's
 * pixels, outlined under that pointer (`text-overlay.ts`).
 *
 * The same view can dock beside a page, fill a window, or have a page of its own; a host moves its element between
 * those without the socket noticing, so a device is never reconnected to be moved.
 */
import { createAgentCursor } from './agent-cursor'
import { APPEARANCE_PATH, createAppearance } from './appearance'
import { barMarkup } from './bar'
import { createFoot, footMarkup } from './foot'
import { canDecodeH264 } from './h264-stream'
import { createHand } from './hand'
import type { HostAction, SavedFile, Usage } from './host'
import { lucideSvg, type IconRenderer } from './icons'
import { createLayers } from './popover'
import type { Capability, Device, Encoding, ServerHello } from './protocol.generated'
import { createScreenCanvas, fitRect, type FrameObserver } from './screen-canvas'
import { said } from './reasons'
import { createStage, pointsOf, type Room } from './stage'
import { createStatusView } from './status-view'
import { watchMedia } from './media'
import { adoptStyles } from './styles'
import { createTextOverlay } from './text-overlay'
import { topMarkup } from './top'
import type { SimMirrorTransport } from './transport'
import { createControls, type Placement } from './viewer-controls'
import { attachInput } from './viewer-input'
import { createViewerStream } from './viewer-stream'

export type { Placement } from './viewer-controls'

export interface ViewerState {
  device: Device | null
  connector: string | null
  capabilities: readonly Capability[]
  /** The connector can show the screen but not touch it. */
  viewOnly: boolean
  connected: boolean
}

export interface ViewerOptions {
  transport: SimMirrorTransport
  /** Where the view is shown; `page` when not given. */
  placement?: Placement
  /** Move the view between a dock and a window; not offered when absent, nor on a page. */
  onPlace?(next: 'dock' | 'window'): void
  /** Where the view has a page of its own; not offered when absent, nor on that page. */
  pageHref?: string
  onClose?(): void
  /** Whether the agent's pointer jumps rather than glides; the system setting when absent. */
  reducedMotion?(): boolean
  /** Whether this page can decode H.264 itself; WebCodecs in a secure page when absent. */
  canDecodeH264?(): boolean
  /** Draws the viewer's icons; Lucide's, inline, when absent. The agent's pointer is SimMirror's own drawing. */
  icon?: IconRenderer
  /** Told whenever the device, what the server offers, or the connection changes. */
  onState?(state: ViewerState): void
  /**
   * Told about each picture of the screen -- received, decoded, drawn, or thrown away before it was drawn -- for a
   * host measuring how smoothly it draws. Nothing of the picture itself is passed.
   */
  frames?: FrameObserver
  /** Show this one of the scope's devices, by UDID, instead of its own -- a view of its own device, told to the
   * transport (`use`) -- and come back to it after a restart. Absent, or through a transport that cannot show one, the
   * view follows the scope's own device. */
  device?: string | null
  /** Told when a person picks what this view shows: a device's UDID, or null to follow the scope's own again -- for a
   * page to keep it in its address. */
  onDevice?(udid: string | null): void
  /** `host` for a page that says itself who uses the device: the viewer leaves its own line about it out. */
  usage?: Usage
  /** What the page can do besides, behind the dots of the device and of each film and picture kept. */
  actions?: readonly HostAction[]
  /** Told of each film and picture made in this view, once it is kept. */
  onSaved?(saved: SavedFile): void
  /** The page is SimMirror's own, opened from a terminal: what helps there is said as its command. */
  terminal?: boolean
}

export interface ViewHandle {
  readonly el: HTMLElement
  readonly device: Device | null
  readonly hello: ServerHello | null
  /** How frames come on this connection, once the server has said. */
  readonly encoding: Encoding | null
  connected(): boolean
  /** Connect while active; let the device's screen go while not. */
  setActive(on: boolean): void
  setPlacement(placement: Placement): void
  focus(): void
  destroy(): void
}

const menuMarkup = (name: string, label: string) =>
  `<div class="smv-picker smv-sheet" data-smv-${name} role="menu" aria-label="${label}" hidden></div>`

/** The whole view: the top, the stage with the device and what is under it, and the menus over all of it. */
const viewMarkup = (icon: IconRenderer) => `${topMarkup(icon)}
    <div class="smv-body" data-smv-row>
      <div class="smv-stage" data-smv-stage part="stage">
        <div class="smv-note" data-smv-note hidden></div>
        <div class="smv-room" data-smv-room>
          <div class="smv-device" data-smv-device>
            <canvas class="smv-canvas" data-smv-canvas tabindex="0" aria-label="iOS Simulator screen" part="screen"></canvas>
            <div class="smv-say" data-smv-say role="status" hidden></div>
            <div class="smv-overlay" data-smv-overlay></div>
            <div class="smv-hands" data-smv-hands aria-hidden="true"><i class="smv-part" data-smv-part hidden></i></div>
          </div>
        </div>
        <div class="smv-blank" data-smv-blank role="status" hidden></div>
        ${barMarkup(icon)}
        ${footMarkup(icon)}
      </div>
    </div>
    <div class="smv-settings" data-smv-settings role="dialog" hidden></div>
    ${menuMarkup('picker', 'Devices')}
    ${menuMarkup('display', 'How it looks')}
    ${menuMarkup('where', 'Where it is')}
    ${menuMarkup('record-size', 'How it is recorded')}
    ${menuMarkup('more', 'More')}`

/** Under this width a page has no room for all of its buttons, nor for a tab for each device. */
const NARROW = 700

export function createViewer(host: HTMLElement | ShadowRoot, options: ViewerOptions): ViewHandle {
  // A host's own icons may be older than this viewer, and not know each name.
  const icon: IconRenderer = (name) => options.icon?.(name) || lucideSvg(name)
  const el = document.createElement('div')
  el.className = 'smv'
  // Before anything is asked of the server: every call is then about that device.
  if (options.device) void options.transport.use?.(options.device)
  el.innerHTML = viewMarkup(icon)
  host.appendChild(el)
  adoptStyles(el)
  const look = createAppearance(el)
  // Under a finger what is pressed is larger (`data-touch`).
  const touched = () => void el.toggleAttribute('data-touch', finger.matches)
  const finger = watchMedia('(pointer: coarse)', touched)
  touched()

  const q = <T extends Element>(selector: string) => el.querySelector<T>(selector)!
  const canvas = q<HTMLCanvasElement>('[data-smv-canvas]')
  const overlay = q<HTMLElement>('[data-smv-overlay]')
  let active = false
  let destroyed = false
  let placement: Placement = options.placement ?? 'page'

  /** How much room the view has. A page on a phone is laid out for a hand; beside or over a page, for a column. */
  const roomOf = (): Room => {
    const small = el.clientWidth > 0 && el.clientWidth < NARROW
    return placement !== 'page' ? 'narrow' : small ? 'phone' : 'wide'
  }
  const foot = createFoot(el)
  const stage = createStage({
    stage: q('[data-smv-stage]'), frame: q('[data-smv-device]'), note: q('[data-smv-note]'), room: roomOf,
    onScale: (scale) => foot.scaled(scale, stage.bigger),
  })
  const screen = createScreenCanvas(canvas, { fit: 'contain', frames: options.frames })
  const status = createStatusView({
    canvas, stage: q('[data-smv-stage]'), screen: q('[data-smv-say]'), blank: q('[data-smv-blank]'), badge: q('[data-smv-badge]'),
    state: q('[data-smv-state]'), app: q('[data-smv-app]'),
  }, { icon, can: () => controls.can() })
  /** The device shown, or the one this view is on its way to. */
  const shown = () => stream.device ?? controls.shown
  /** The screen's shape: the device's points once it says, the canvas's until then, and one like it while there is none. */
  const unitsOf = () => stream.device?.screen?.points
    ?? (canvas.hidden ? pointsOf(shown()) : { w: canvas.width, h: canvas.height })
  /** Where the device's screen is drawn inside the overlay. */
  const frameBox = () => {
    const box = overlay.getBoundingClientRect()
    return fitRect({ w: box.width, h: box.height }, unitsOf())
  }
  // Made before the agent's pointer, so the pointer is drawn over the boxes.
  const text = createTextOverlay(overlay, { frameBox, pointer: { target: canvas, at: (event) => screen.point(event) } })
  const cursor = createAgentCursor(overlay, {
    frameBox,
    reducedMotion: options.reducedMotion,
    onActive: (on, title, activity, color) => {
      if (options.usage !== 'host') status.setAgent(on ? title : null, activity, color)
      controls.agentActs(on)
    },
  })
  const decodes = options.canDecodeH264 ?? (() => canDecodeH264())
  const stream = createViewerStream({
    transport: options.transport, screen, cursor, text, status, unitsOf, frames: options.frames,
    canDecodeH264: decodes,
    wanted: () => active && !destroyed,
    onStarted: (started) => {
      look.choose(started.viewer?.appearance)
      controls.applyStart(started)
    },
    onHello: (hello) => {
      controls.applyHello(hello)
    },
    onChange: () => {
      controls.applyDevice(stream.device)
      stage.show(shown(), unitsOf())
      const hello = stream.hello
      options.onState?.({
        device: stream.device, connector: hello?.connector ?? null, capabilities: hello?.capabilities ?? [],
        viewOnly: hello !== null && !hello.capabilities.includes('input_touch'), connected: stream.open,
      })
    },
    onEnd: () => input.releaseFinger(),
    onInputRefused: (reason) => controls.hear(reason),
    onNotice: (reason) => controls.hear(reason),
    can: () => controls.can(), known: () => controls.shown, devices: () => controls.devices(),
  })
  /** Menus open over the screen; while one is, the screen's input holds back. */
  const layers = createLayers()
  const hand = createHand(q('[data-smv-hands]'))
  const input = attachInput({
    canvas, screen,
    send: (message) => {
      const sent = stream.send(message)
      if (sent) hand.sent(message)
      return sent
    }, allows: stream.allows, blocked: () => layers.open,
    onUnsent: () => controls.tell('That did not reach the device: its screen is not connected.'),
    onRefused: (message) => controls.tell(message),
  })
  const controls = createControls({
    // What the page gave for them goes on as it came.
    ...options,
    el, note: q('[data-smv-note]'), settingsPanel: q('[data-smv-settings]'),
    menus: {
      picker: q('[data-smv-picker]'), display: q('[data-smv-display]'), where: q('[data-smv-where]'),
      recordSize: q('[data-smv-record-size]'), more: q('[data-smv-more]'),
    },
    stream, status, input, stage, foot, icon, layers, decodes, onShow: () => setActive(true),
    narrow: () => roomOf() !== 'wide',
    placement: () => placement,
    onSettings: (view) => look.choose(view.settings.find((setting) => setting.path === APPEARANCE_PATH)?.value),
  })
  /** Lay the view out for the room it has. */
  function layOut(): void {
    el.dataset.room = roomOf()
    controls.paint()
    stage.fit()
  }
  layOut()
  const watch = typeof ResizeObserver === 'function'
    ? new ResizeObserver(() => {
      if (el.dataset.room !== roomOf()) layOut()
    }) : null
  watch?.observe(el)

  /** Connect, or let the device's screen go: the device goes on, and the view says that it waits. */
  function setActive(on: boolean): void {
    if (on === active || destroyed) return
    active = on
    if (on) {
      void stream.connect()
      return
    }
    input.flushTyped()
    stream.close()
    status.stopBootTimer()
    stream.cancelReconnect()
    status.say(said.hidden())
    controls.paint()
  }

  return {
    el,
    get device() {
      return stream.device
    },
    get hello() {
      return stream.hello
    },
    get encoding() {
      return stream.encoding
    },
    connected: () => stream.open,
    setActive,
    setPlacement(next) {
      placement = next
      layOut()
    },
    focus: () => canvas.focus(),
    destroy() {
      destroyed = true
      status.stopBootTimer()
      stream.cancelReconnect()
      watch?.disconnect()
      stage.destroy()
      input.destroy()
      hand.destroy()
      controls.destroy()
      look.destroy()
      finger.destroy()
      cursor.destroy()
      text.destroy()
      screen.destroy()
      stream.close()
      el.remove()
    },
  }
}
