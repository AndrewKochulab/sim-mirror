// SPDX-License-Identifier: Apache-2.0
/**
 * Set up touch: a real device that cannot be touched yet, or an Android one that is slow, is set up once by a person.
 *
 * While such a device is shown, the server is asked how it stands (`TouchSetup`), which stands in the note over it
 * (`standing.ts`). A person sets it up in a dialog, loaded the first time. Building takes a minute or two, so it is asked
 * about again until it is done, and the screen socket then restarts with a device that can be touched.
 */
import type { Dialog } from './dialog'
import type { IconRenderer } from './icons'
import { loadPlaces } from './load-places'
import type { Layers } from './popover'
import type { Device, TouchSetup } from './protocol.generated'
import type { SimMirrorTransport } from './transport'

const POLL_MS = 3000

export type TouchTransport = Required<Pick<SimMirrorTransport, 'touch' | 'setUpTouch'>>

export interface TouchSetupOptions {
  root: HTMLElement
  icon: IconRenderer
  layers: Layers
  transport: TouchTransport
  /** Told each time the server says how it stands. */
  onChange(): void
  /** Say what could not be asked or done. */
  tell(message: string): void
}

export interface TouchSetupControl {
  /** How touching the device shown stands: `asked` until the server said, null for one it is not asked about. */
  readonly setup: TouchSetup | 'asked' | null
  /** Ask about this device while it is shown; null for one that needs nothing. */
  follow(device: Device | null): void
  /** Set it up in a dialog, or see how far it is. */
  open(from: HTMLElement, device: Device): Promise<void>
  /** Try once more what a person has put right on the device. */
  again(): Promise<void>
  destroy(): void
}

export function createTouchSetup(options: TouchSetupOptions): TouchSetupControl {
  const { transport, icon } = options
  let device: Device | null = null
  let setup: TouchSetup | 'asked' | null = null
  let timer: number | null = null
  let asked = false
  let dialog: Dialog | null = null
  let content: ((state: TouchSetup) => Parameters<Dialog['draw']>[0]) | null = null

  function rest(): void {
    if (timer !== null) window.clearTimeout(timer)
    timer = null
  }

  function redraw(): void {
    if (content && setup && setup !== 'asked') dialog!.draw(content(setup))
  }

  function heard(next: TouchSetup): void {
    setup = next
    rest()
    if (next.state === 'building' || next.state === 'starting') timer = window.setTimeout(() => void ask(transport.touch), POLL_MS)
    redraw()
    options.onChange()
  }

  /** Ask or tell the server; what it answers about a device no longer shown says nothing. */
  async function ask(call: () => Promise<TouchSetup>, quiet = true): Promise<void> {
    const about = device?.udid
    try {
      const next = await call()
      if (about === device?.udid) heard(next)
    } catch (error) {
      rest()
      if (about === device?.udid && setup === 'asked') {
        setup = null
        options.onChange()
      }
      if (!quiet) options.tell((error as Error).message || 'Touch could not be set up.')
    }
  }

  async function setUp(): Promise<void> {
    if (asked) return
    asked = true
    redraw()
    await ask(transport.setUpTouch, false)
    asked = false
    redraw()
  }

  return {
    get setup() {
      return setup
    },
    follow(next) {
      if (next?.udid === device?.udid) return
      device = next
      setup = next && 'asked'
      rest()
      if (next) void ask(transport.touch)
    },
    async open(from, shown) {
      device = shown
      try {
        const [places, now] = await Promise.all([loadPlaces(options.root), transport.touch()])
        heard(now)
        content = (state) => places.touchDialog({ setup: state, device: shown, asked, icon, setUp: () => void setUp() })
        dialog ??= places.createDialog({
          root: options.root, icon, layers: options.layers, onClose: () => {
            content = null
          },
        })
        dialog.open(from, content(now))
      } catch (error) {
        options.tell((error as Error).message || 'Touch could not be set up.')
      }
    },
    again: setUp,
    destroy() {
      rest()
      dialog?.destroy()
    },
  }
}
