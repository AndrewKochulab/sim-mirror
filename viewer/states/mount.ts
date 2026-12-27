// SPDX-License-Identifier: Apache-2.0
/** Draw one state into an element, with the viewer's own code, and press what it says was pressed. */
import { createHand } from '../src/hand'
import { createViewer, type ViewHandle } from '../src/viewer'
import { createStandIn, StandInSocket, type StandIn } from './stand-in'
import { SIZES, type Form, type Look, type State } from './state'

export interface Mounted {
  readonly view: ViewHandle
  readonly server: StandIn
  /** Resolves once the state stands: live, or as far as it comes, and everything pressed. */
  readonly stands: Promise<void>
  destroy(): void
}

/** How long a button is waited for before the state is called broken. */
const PATIENCE_MS = 2000
const LOOK_AGAIN_MS = 10

const wait = (ms: number) => new Promise<void>((done) => { setTimeout(done, ms) })

/** The button called one of these, where a person could press it. */
function named(root: ParentNode, names: readonly string[]): HTMLElement | undefined {
  return [...root.querySelectorAll<HTMLElement>('button, a[href], [role^="menuitem"]')].find((one) => {
    if (one.closest('[hidden]')) return false
    const words = one.querySelector('strong')?.textContent ?? one.textContent ?? ''
    return names.some((name) => [one.title, one.getAttribute('aria-label'), words.trim()].includes(name))
  })
}

async function press(root: ParentNode, names: readonly string[]): Promise<void> {
  for (let waited = 0; waited <= PATIENCE_MS; waited += LOOK_AGAIN_MS) {
    const button = named(root, names)
    if (button) {
      button.focus()
      button.click()
      return
    }
    await wait(LOOK_AGAIN_MS)
  }
  throw new Error(`nothing here is called “${names.join('” or “')}”`)
}

export function mount(host: HTMLElement, state: State, { look, form }: { look: Look; form: Form }): Mounted {
  globalThis.WebSocket = StandInSocket as unknown as typeof WebSocket
  const server = createStandIn(state)
  const view = createViewer(host, {
    transport: {
      ...server.transport,
      start: () => server.transport.start().then((started) => ({ ...started, viewer: { appearance: look } })),
    },
    placement: SIZES[form].placement,
    onPlace: () => undefined,
    pageHref: '#',
    onClose: SIZES[form].placement === 'dock' ? () => undefined : undefined,
    canDecodeH264: () => false,
  })
  view.setActive(true)
  const hand = createHand(view.el.querySelector<HTMLElement>('[data-smv-hands]')!)
  return {
    view,
    server,
    stands: (async () => {
      await wait(0)
      for (const name of state.press ?? []) await press(view.el, [name].flat())
      // Pressed with a pointer, nothing would have the keyboard's mark round it.
      if (state.press) await wait(LOOK_AGAIN_MS)
      if (state.press) (document.activeElement as HTMLElement | null)?.blur()
      for (const message of state.hand ?? []) hand.sent(message)
    })(),
    destroy() {
      hand.destroy()
      view.destroy()
    },
  }
}
