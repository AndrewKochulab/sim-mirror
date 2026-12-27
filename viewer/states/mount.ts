// SPDX-License-Identifier: Apache-2.0
/** Draw one state into an element, with the viewer's own code, and press what it says was pressed. */
import { APPEARANCE_PATH } from '../src/appearance'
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
/** How long before it is looked for behind *More*: a part of the viewer that is loaded first may still bring it. */
const BEHIND_MORE_MS = 400
const LOOK_AGAIN_MS = 10

const wait = (ms: number) => new Promise<void>((done) => { setTimeout(done, ms) })

/** The button called one of these, where a person could press it. */
function named(root: ParentNode, names: readonly string[]): HTMLElement | undefined {
  return [...root.querySelectorAll<HTMLElement>('button, a[href], [role^="menuitem"]')].find((one) => {
    if (one.closest('[hidden]') || (one as HTMLButtonElement).disabled) return false
    const words = one.querySelector('strong')?.textContent ?? one.textContent ?? ''
    const label = one instanceof HTMLButtonElement ? one.labels[0]?.textContent : undefined
    return names.some((name) => [one.title, one.getAttribute('aria-label'), label, words.trim()].includes(name))
  })
}

/** The field called this, where a person could write in it. */
function field(root: ParentNode, name: string): HTMLInputElement | undefined {
  return [...root.querySelectorAll<HTMLInputElement>('input, textarea')].find((one) => !one.closest('[hidden], [inert]')
    && [one.getAttribute('aria-label'), one.labels?.[0]?.textContent].includes(name))
}

/** Wait for what a person would look for, and do something with it. */
async function once<T>(look: (waited: number) => T | undefined, then: (found: T) => void, names: readonly string[]): Promise<void> {
  for (let waited = 0; waited <= PATIENCE_MS; waited += LOOK_AGAIN_MS) {
    const found = look(waited)
    if (found) return then(found)
    await wait(LOOK_AGAIN_MS)
  }
  throw new Error(`nothing here is called “${names.join('” or “')}”`)
}

const press = (root: ParentNode, names: readonly string[]) => once((waited) => {
  const button = named(root, names)
  if (!button && waited >= BEHIND_MORE_MS && !root.querySelector(':is([role="menu"], [role="dialog"]):not([hidden])')) named(root, ['More'])?.click()
  return button
}, (button) => {
  button.focus()
  button.click()
}, names)

const type = (root: ParentNode, name: string, words: string) => once(() => field(root, name), (input) => {
  input.focus()
  input.value = words
  input.dispatchEvent(new Event('input', { bubbles: true }))
}, [name])

export function mount(host: HTMLElement, state: State, { look, form }: { look: Look; form: Form }): Mounted {
  globalThis.WebSocket = StandInSocket as unknown as typeof WebSocket
  const server = createStandIn(state)
  const view = createViewer(host, {
    transport: {
      ...server.transport,
      start: () => server.transport.start().then((started) => ({ ...started, viewer: { appearance: look } })),
      // The settings say the same, or reading them would change the look.
      settings: () => server.transport.settings!().then((view) => ({ ...view, settings: view.settings.map((setting) =>
        (setting.path === APPEARANCE_PATH ? { ...setting, value: look } : setting)) })),
    },
    placement: SIZES[form].placement,
    onPlace: () => undefined,
    pageHref: '#',
    onClose: SIZES[form].placement === 'dock' ? () => undefined : undefined,
    canDecodeH264: () => false,
    terminal: state.terminal,
    device: state.pinned,
  })
  view.setActive(true)
  // This page is looked at with a pointer, whichever form it draws.
  view.el.toggleAttribute('data-touch', form === 'touch')
  // A server that starts nothing does not say how to look either.
  if (state.refused) view.el.dataset.look = look
  const hand = createHand(view.el.querySelector<HTMLElement>('[data-smv-hands]')!)
  return {
    view,
    server,
    stands: (async () => {
      await wait(0)
      if (state.left) view.setActive(false)
      for (const step of state.press ?? []) {
        if (typeof step === 'object' && 'into' in step) await type(view.el, step.into, step.type)
        else await press(view.el, [step].flat())
      }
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
